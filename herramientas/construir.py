#!/usr/bin/env python3
"""Construye el parche de traducción a partir de ficheros editables (sin tocar el original).

Ficheros de entrada (TSV separados por tabuladores; las líneas que empiezan por # se ignoran):
  traduccion.tsv     inventario_cadenas.tsv con la columna Traduccion rellena (tu trabajo principal)
  diccionarios.tsv   ID  Palabras  Nota      -> diccionarios de INSTR generados desde listas de palabras
  claves.tsv         Origen  Palabra  Nota    -> contraseñas entre programas (DATA + constante de comprobación)
  parches.tsv        Archivo Linea Antes_hex Despues_hex Nota -> parches de bytes sueltos (avanzado)

Uso:
  python3 construir.py NNM.d88 --traduccion traduccion.tsv --diccionarios diccionarios.tsv \\
          --claves claves.tsv --parches parches.tsv --out NNM_es.d88
  python3 construir.py NNM.d88 --traduccion traduccion.tsv --estado
  python3 construir.py NNM.d88 --traduccion traduccion.tsv --pendientes pendientes.tsv

Genera: <out>.d88, <out>.ips, <out>_informe.tsv y <out>_traduccion_efectiva.tsv (lo que se aplicó).
Si algo es incoherente (diccionario que se pisa, contraseña que no cuadra, texto que desborda donde
la posición es conocida) termina con código 1 y NO escribe el disco, salvo con --continuar.
"""
import argparse
import os
import sys
from collections import Counter, defaultdict

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import entrada as E  # noqa: E402
import inventario as I  # noqa: E402
import reinyectar as R
import palabras as P  # noqa: E402


# ------------------------------------------------------------------ diccionarios
def construir_dicc(palabras):
    """INSTR distingue mayúsculas: se incluyen MAYÚSCULAS, minúsculas y Capitalizadas."""
    out = ""
    for fn in (str.upper, str.lower, str.capitalize):
        out += "".join(fn(w) for w in palabras)
    return out


def cargar_diccionarios(path, filas_por_id):
    """Devuelve (cfg, errores, pendientes): las filas sin palabras todavía se anotan como pendientes."""
    cfg, errores, vacios = [], [], []
    for r in I.leer_tsv(path)[1]:
        id_ = r["ID"].strip()
        cel = r["Palabras"]
        # con comas: cada elemento es una palabra O FRASE (puede llevar espacios); sin comas: palabras separadas por espacios
        palabras = [w.strip() for w in cel.split(",") if w.strip()] if "," in cel else cel.split()
        if not palabras and id_ in filas_por_id:
            vacios.append(id_)
            continue
        if id_ not in filas_por_id:
            errores.append(f"diccionarios.tsv: el ID {id_} no existe en el inventario")
            continue
        malas = [w for w in palabras if not w.isascii() or not all(c.isalnum() or c == " " for c in w)]
        if malas:
            errores.append(f"diccionarios.tsv {id_}: palabras no válidas (solo letras/cifras ASCII, sin tildes; los espacios solo dentro de frases separadas por comas): {malas}")
            continue
        uso_ = filas_por_id[id_].get("Uso")
        if uso_ == "COMPARA":
            errores.append(f"diccionarios.tsv {id_}: es una COMPARACIÓN de tecla/valor (IF X$=\"{filas_por_id[id_].get('Raw')}\"), no un diccionario. "
                           "Si quieres cambiarla, escríbela en la columna Traduccion de traduccion.tsv; si no la cambias, quítala de aquí")
            continue
        if uso_ not in ("INSTR_1", "INSTR_2"):
            errores.append(f"diccionarios.tsv {id_}: esa cadena no es un argumento de INSTR (Uso={uso_!r})")
            continue
        if uso_ == "INSTR_1" and len(filas_por_id[id_].get("Raw") or "") <= 3 and (filas_por_id[id_].get("Raw") or "").isascii():
            errores.append(f"diccionarios.tsv {id_}: «{filas_por_id[id_].get('Raw')}» parece una TABLA DE TECLAS (INSTR(\"..\",G$) devuelve la POSICIÓN de la tecla: "
                           "1ª = una dirección, 2ª = la otra). No es un diccionario: escribe las letras tal cual en la columna Traduccion de traduccion.tsv (p.ej. ID)")
            continue
        cfg.append((id_, palabras, filas_por_id[id_].get("Uso")))
    return cfg, errores, vacios


def instr_call_span(body, st):
    """(inicio, fin, arg1) de la llamada INSTR( ... ) que contiene la cadena que empieza en body[st];
    arg1 = bytes del primer argumento (hasta la coma). None si no se encuentra."""
    q, n = st - 1, len(body)
    stack, i = [], 0
    while i < q:                                    # pila de paréntesis abiertos hasta la cadena
        c = body[i]
        if c == 0x22:
            j = body.find(b"\x22", i + 1)
            i = n if j == -1 else j + 1
        elif c in I.OPERANDS:
            i += 1 + I.OPERANDS[c]
        elif c in I.PREFIXES:
            i += 2
        else:
            if c == 0xE8 and i + 1 < n and body[i + 1] == 0x28:
                stack.append(("I", i))
                i += 1
            elif c == 0x28:
                stack.append(("P", i))
            elif c == 0x29 and stack:
                stack.pop()
            i += 1
    inst = [x for x in stack if x[0] == "I"]
    if not inst:
        return None
    start = inst[-1][1]
    d = len(stack[stack.index(inst[-1]):])          # paréntesis abiertos desde el INSTR
    j = body.find(b"\x22", q + 1)                   # continuar tras la cadena hasta cerrar el INSTR
    i = n if j == -1 else j + 1
    while i < n and d > 0:
        c = body[i]
        if c == 0x22:
            j = body.find(b"\x22", i + 1)
            i = n if j == -1 else j + 1
            continue
        if c in I.OPERANDS:
            i += 1 + I.OPERANDS[c]
            continue
        if c in I.PREFIXES:
            i += 2
            continue
        if c == 0x28:
            d += 1
        elif c == 0x29:
            d -= 1
        i += 1
    if d != 0:
        return None
    # primer argumento: desde el '(' del INSTR hasta la primera coma de nivel 1
    k, lvl = start + 2, 1
    arg_start = k
    while k < q:
        c = body[k]
        if c == 0x22:
            j = body.find(b"\x22", k + 1)
            k = n if j == -1 else j + 1
            continue
        if c in I.OPERANDS:
            k += 1 + I.OPERANDS[c]
            continue
        if c in I.PREFIXES:
            k += 2
            continue
        if c == 0x28:
            lvl += 1
        elif c == 0x29:
            lvl -= 1
        elif c == 0x2C and lvl == 1:
            return start, i, body[arg_start:k]
        k += 1
    return None


def expandir_instr2(body, st, palabras):
    """Sustituye INSTR(X$,"viejo") por INSTR(X$,"V1") OR INSTR(X$,"v1") OR ... (todas las variantes)."""
    sp = instr_call_span(body, st)
    if not sp:
        return None
    start, end, arg1 = sp
    variantes = []
    for w in palabras:
        for fn in (str.upper, str.lower, str.capitalize):
            v = fn(w)
            if v not in variantes:
                variantes.append(v)
    nuevo = b" \xf9 ".join(b"\xe8\x28" + arg1 + b',"' + v.encode() + b'")' for v in variantes)
    return body[start:end], nuevo


# ------------------------------------------------------------------ claves (contraseñas entre programas)
def aplicar_claves(path, progs, filas_por_id, filas):
    """Devuelve (traducciones_data {ID: texto}, parches {prog: [(linea, antes, despues)]}, enlaces_usados, errores, avisos)."""
    enlaces = E.descubrir_enlaces(progs)
    tr, parches, usados, errores, avisos = {}, defaultdict(list), [], [], []
    for r in I.leer_tsv(path)[1]:
        origen, palabra = r["Origen"].strip(), (r.get("Palabra") or "").strip()
        if not palabra:
            avisos.append(f"contraseña pendiente (sin palabra todavía): {origen}")
            continue
        en = enlaces.get(origen)
        if en is None:
            errores.append(f"claves.tsv: {origen} no muestra ninguna contraseña (disponibles: {sorted(enlaces)})")
            continue
        if len(en["dest"]) != 1:
            errores.append(f"claves.tsv {origen}: la constante {en['old_sum']} aparece en {en['dest'] or 'ningún sitio'} (debe ser 1)")
            continue
        if not palabra.isascii() or not palabra.isalnum():
            errores.append(f"claves.tsv {origen}: la palabra «{palabra}» debe ser ASCII (letras/cifras, sin tildes)")
            continue
        if palabra != palabra.upper():
            avisos.append(f"claves.tsv {origen}: «{palabra}» lleva minúsculas; el jugador deberá teclearla igual (la suma usa el código ASCII)")
        nums = E.encode_keyword(palabra)
        data_id = f"{origen}:{en['data_line']}:{en['data_idx']}"
        orig_raw = bytes.fromhex(filas_por_id[data_id]["Hex"]) if data_id in filas_por_id else b""
        tr[data_id] = (" " if orig_raw.startswith(b" ") else "") + ",".join(map(str, nums))
        dprog, dline = en["dest"][0]
        parches[dprog].append((dline, en["pat"], b"\xf2\xf0" + E.enc_int(sum(nums))))
        if len(palabra) != en["n"]:
            parches[origen].append((en["read_line"], en["loop_old"], en["loop_prefix"] + E.enc_int(len(palabra))))
        antigua = en["old_word"]
        refs = [f["ID"] for f in filas
                if f["Tipo"] == "STR" and len(antigua) >= 3 and antigua in bytes.fromhex(f["Hex"]) and f["ID"] != data_id]
        usados.append((origen, I.decode_pc88(antigua), palabra, en["old_sum"], sum(nums), f"{dprog}:{dline}", len(palabra), en["n"], refs))
    return tr, parches, usados, errores, avisos


# ------------------------------------------------------------------ verificaciones sobre el disco generado
def grupos_instr(prog_lines, dict_line):
    """Líneas (en orden) que cuelgan del mismo INPUT que la línea del diccionario."""
    nums = [l for l, _ in prog_lines]
    i = nums.index(dict_line)

    def es_input(body):
        return any(c == I.TOK_INPUT and (pos + 1 >= len(body) or body[pos + 1] != 0x24) for pos, c in I.scan(body))
    j = i
    while j > 0 and not es_input(prog_lines[j][1]) and i - j < 40:
        j -= 1
    k = i + 1
    while k < len(prog_lines) and not es_input(prog_lines[k][1]) and k - i < 40:
        k += 1
    return prog_lines[j:k]


def verificar_dicc(progs_out, cfg):
    errores = []
    for id_, palabras, _uso in cfg:
        name, ln, _ = id_.rsplit(":", 2)
        ln = int(ln)
        lines = progs_out[name]["lines"]
        nodos = []
        for num, body in grupos_instr(lines, ln):
            for k, st, raw in I.extract_texts(body):
                if k == "STR":
                    role = I.string_role(body, st)
                    if role in ("INSTR_1", "INSTR_2"):
                        nodos.append((num, role, raw))
        for w in palabras:
            for typed in (w.upper(), w.lower(), w.capitalize()):
                t = typed.encode()
                hit = next((n for n, role, raw in nodos if (t in raw if role == "INSTR_1" else raw in t)), None)
                if hit != ln:
                    errores.append(f"{id_}: al teclear «{w}» (también en minúsculas/Capitalizada) se activa "
                                   f"{('la línea ' + str(hit)) if hit else 'ninguna rama'} en vez de la {ln}. "
                                   "Recuerda: en 'Palabras' cada palabra separada por espacio cuenta POR SEPARADO "
                                   "(«AGUJERO NEGRO» son dos palabras); usa una sola palabra distintiva (p.ej. NEGRO)")
                    break
    return errores


def verificar_clave_aceptada(progs_out, usados, filas_por_id, tocadas):
    """Si la contraseña ANTIGUA aparecía en una cadena de INSTR/comparación del original (se aceptaba como respuesta),
    comprueba que la NUEVA se acepta en el disco generado. Error si la fila ya está traducida; aviso si sigue siendo el original."""
    errores, avisos_ = [], []
    for origen, vieja, nueva, _s0, _s1, _dest, _ln, _n0, refs in usados:
        for rid in refs:
            r = filas_por_id.get(rid)
            if not r or r.get("Uso") not in ("INSTR_1", "INSTR_2", "COMPARA"):
                continue
            name, ln, idx = rid.rsplit(":", 2)
            body = dict(progs_out[name]["lines"])[int(ln)]
            texts = [t for t in I.extract_texts(body) if I.has_meaningful_text(t[2])]
            raw = texts[int(idx)][2] if int(idx) < len(texts) else b""
            nodos = [t[2] for t in texts if t[0] == "STR" and I.string_role(body, t[1]) == r["Uso"]]
            typed = nueva.encode()
            if r["Uso"] == "INSTR_1":
                ok = any(typed in n for n in nodos) or any(typed in raw for _ in [0])
            elif r["Uso"] == "INSTR_2":
                ok = any(n in typed for n in nodos if n)
            else:
                ok = raw == typed
            if not ok:
                msg = (f"{rid}: el original aceptaba la clave antigua «{vieja}» como respuesta, pero la nueva «{nueva}» NO se acepta "
                       f"({r['Uso']}). El jugador la acaba de aprender en {origen}: incluye «{nueva}» en las palabras de esa fila")
                if rid in tocadas:
                    errores.append(msg)
                else:                                   # aún sin traducir: no bloquea una construcción parcial
                    avisos_.append("PENDIENTE (esa fila todavía es el original): " + msg)
    return errores, avisos_


def verificar_claves(progs_out, usados):
    errores = []
    enlaces_out = E.descubrir_enlaces(progs_out)
    for origen, _old, palabra, _os, ns, dest, n, _n0, _refs in usados:
        en = enlaces_out.get(origen)
        if not en:
            errores.append(f"{origen}: no se encuentra la rutina de contraseña en el disco generado")
            continue
        leida = I.decode_pc88(en["old_word"])
        if leida != palabra:
            errores.append(f"{origen}: el disco muestra «{leida}» y no «{palabra}»")
        if sum(E.encode_keyword(palabra)) != sum(en["nums"]):
            errores.append(f"{origen}: la suma de lo que teclea el jugador no coincide con el DATA")
        pat = b"\xf2\xf0" + E.enc_int(sum(en["nums"]))
        dest_prog, dest_line = dest.rsplit(":", 1)[0], int(dest.rsplit(":", 1)[1])
        if pat not in dict(progs_out[dest_prog]["lines"])[dest_line]:
            errores.append(f"{dest}: la constante de comprobación no vale {sum(en['nums'])}")
    return errores


# ------------------------------------------------------------------ estado / pendientes
def filtrar(filas, solo):
    if not solo:
        return filas
    sel = {x.strip().upper() for x in solo.split(",") if x.strip()}
    return [r for r in filas if r["Archivo"].replace(".BAS", "").upper() in sel]


def estado(filas, solo=None):
    tab = defaultdict(Counter)
    for r in filtrar(filas, solo):
        if r["Tipo"] != "STR" or r["Traducir"] not in ("S", "L", "E", "K"):
            continue
        a = r["Archivo"].replace(".BAS", "")
        tab[a][(r["Traducir"], bool((r.get("Traduccion") or "").strip()))] += 1
    print(f"{'Programa':<8} {'S hechas':>9} {'S pend.':>8} {'L hechas':>9} {'L pend.':>8} {'E hechas':>9} {'E pend.':>8}"
          f" {'K hechas':>9} {'K pend.':>8}")
    anchos = (9, 8, 9, 8, 9, 8, 9, 8)
    tot = Counter()
    for a in sorted(tab):
        c = tab[a]
        v = [c[(k, h)] for k in "SLEK" for h in (True, False)]
        tot.update(dict(enumerate(v)))
        print(f"{a:<8} " + " ".join(f"{x:>{w}}" for x, w in zip(v, anchos)))
    print(f"{'TOTAL':<8} " + " ".join(f"{tot[i]:>{w}}" for i, w in enumerate(anchos)))
    print("S = texto libre · L = lógica (el juego lo compara con lo que teclea el jugador) · E = ya está en inglés (decides tú)"
          " · K = palabra clave que teclea el jugador (MAYÚSCULAS A-Z/0-9, sinónimos con coma)")


def pendientes(filas, path, solo=None):
    texto = [r for r in filas if r["Tipo"] == "STR" and r["Traducir"] in ("S", "L", "E", "K")]
    vecino = {}
    for i, r in enumerate(texto):
        ant = texto[i - 1] if i > 0 and texto[i - 1]["Archivo"] == r["Archivo"] else None
        sig = texto[i + 1] if i + 1 < len(texto) and texto[i + 1]["Archivo"] == r["Archivo"] else None
        vecino[r["ID"]] = (ant, sig)
    cols = ["ID", "Archivo", "Linea", "Traducir", "Uso", "Forma", "Normalizado", "Cols_max", "Ancho", "Col_ini",
            "Notas", "Anterior", "Siguiente", "Traduccion"]
    out = []
    for r in filtrar(texto, solo):
        if (r.get("Traduccion") or "").strip():
            continue
        ant, sig = vecino[r["ID"]]
        out.append(dict(r, Anterior=ant["Normalizado"][:70] if ant else "", Siguiente=sig["Normalizado"][:70] if sig else ""))
    I.escribir_tsv(path, cols, out)
    print(f"{len(out)} textos pendientes -> {path}")


# ------------------------------------------------------------------ main
def crear_parser():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("d88")
    ap.add_argument("--traduccion", required=True)
    ap.add_argument("--diccionarios")
    ap.add_argument("--claves")
    ap.add_argument("--parches")
    ap.add_argument("--out", default="NNM_es.d88")
    ap.add_argument("--estado", action="store_true", help="muestra cuántos textos faltan por programa")
    ap.add_argument("--pendientes", help="escribe un TSV con los textos aún sin traducir (con la línea anterior y siguiente)")
    ap.add_argument("--solo", help="limita --estado/--pendientes a estos programas, p.ej. AOKI-2,AOKI-3")
    ap.add_argument("--margen-der", type=int, default=R.MARGEN_DER_DEFAULT,
                    help="columnas libres a la derecha en los textos con sangría (por defecto: igual que la sangría)")
    ap.add_argument("--sin-wrap", action="store_true", help="no insertar espacios para no partir palabras en el borde")
    ap.add_argument("--sin-translit", action="store_true", help="no quitar tildes/ñ (fallará si hay caracteres no representables)")
    ap.add_argument("--max-line", type=int, default=R.MAX_LINE_DEFAULT)
    ap.add_argument("--autoarranque", help="comando de arranque para imágenes de PRUEBA")
    ap.add_argument("--sin-mayusculas", action="store_true",
                    help="NNM: no añadir al editor de línea la conversión a mayúsculas (las claves K deberían ir en el caso exacto)")
    ap.add_argument("--continuar", action="store_true", help="escribe el disco aunque haya errores")
    return ap


# ------------------------------------------------------------------ filas que comparten texto
ESCRIBE_O_MUEVE = {I.TOK_PRINT, I.TOK_LOCATE, I.TOK_INPUT}   # tokens que imprimen o cambian la posición del cursor


def _bytes_orig(fila):
    return len(bytes.fromhex(fila["Hex"]))


def _bytes_nuevos(trans, fila):
    v = trans.get(fila["ID"].rsplit(":", 2)[0], {}).get((int(fila["Linea"]), int(fila["Idx"])))
    return len(v[0]) if v else _bytes_orig(fila)


def _pos_token_print(body, idx):
    """Posición del token PRINT de la cadena número idx (solo textos con contenido) de la línea."""
    texts = [t for t in I.extract_texts(body) if I.has_meaningful_text(t[2])]
    return len(body[:texts[idx][1] - 1].rstrip(b" ")) - 1


def _texto_previo_en_fila(lines, li, pr_i, por_linea, name):
    """Si el PRINT de lines[li] (token en pr_i) sigue escribiendo en la fila de una rutina 'máquina de escribir'
    llamada al final de la línea anterior (sin PRINT, LOCATE ni INPUT entre medias), devuelve la fila TSV de ese texto;
    si no (o no se sabe), None."""
    if li == 0 or I.tokens_outside(lines[li][1][:pr_i]) & (ESCRIBE_O_MUEVE | {I.TOK_GOSUB}):
        return None
    pb = lines[li - 1][1]
    gosubs = I.gosub_positions(pb)
    if not gosubs or I.tokens_outside(pb[gosubs[-1][0] + 1:]) & ESCRIBE_O_MUEVE:
        return None
    destino = str(gosubs[-1][1])
    previas = [r for r in por_linea[(name, lines[li - 1][0])]
               if r["Forma"] == "ASIGNA_A$" and r.get("Rutina") == destino and r.get("Col_ini") not in (None, "")]
    return previas[0] if len(previas) == 1 else None


def verificar_fila_clave(progs, enlaces, por_id, trans, largo_clave):
    """La frase «la clave del siguiente programa es ...» se imprime con PRINT, y a continuación el juego imprime la clave
    (READ + CHR$) y un texto final, todo seguido en la MISMA fila. Si la suma no deja libre la última columna, la clave
    se parte o salta de fila y el PRINT final añade otra (scroll). Si el texto empieza donde terminó una rutina
    'máquina de escribir', esa frase también cuenta.
    largo_clave: {programa: letras} de las claves que cambian. Devuelve errores."""
    por_linea = defaultdict(list)
    for r in sorted((r for r in por_id.values() if r["Tipo"] == "STR"), key=lambda r: int(r["Idx"])):
        por_linea[(r["Archivo"][:-4], int(r["Linea"]))].append(r)
    errores = []
    for name, en in sorted(enlaces.items()):
        lines = progs[name]["lines"]
        nums = [n for n, _ in lines]
        li_r = nums.index(en["read_line"])
        antes = [r for li in range(max(0, li_r - 3), li_r) for r in por_linea[(name, nums[li])] if r["Forma"] == "PRINT"]
        despues = [r for r in por_linea[(name, en["read_line"])] if r["Forma"] == "PRINT"]
        if not antes:
            continue
        frase = antes[-1]                                     # PRINT justo antes de la clave
        li_f = nums.index(int(frase["Linea"]))
        piezas = []                                           # (nombre, bytes nuevos, bytes originales)
        if frase["Col_ini"] != "":
            col0 = int(frase["Col_ini"])
        else:
            previo = _texto_previo_en_fila(lines, li_f, _pos_token_print(lines[li_f][1], int(frase["Idx"])), por_linea, name)
            if previo is None:
                continue                                      # no se sabe dónde empieza la frase: no se opina
            col0 = int(previo["Indent"] or 0) + int(previo["Col_ini"])
            piezas.append((previo["ID"], _bytes_nuevos(trans, previo), _bytes_orig(previo)))
        piezas.append((frase["ID"], _bytes_nuevos(trans, frase), _bytes_orig(frase)))
        piezas.append(("la clave", largo_clave.get(name, en["n"]), en["n"]))
        piezas += [(r["ID"], _bytes_nuevos(trans, r), _bytes_orig(r)) for r in despues]
        ancho = int(frase.get("Ancho") or I.SCREEN_COLS)
        total, orig = col0 + sum(p[1] for p in piezas), col0 + sum(p[2] for p in piezas)
        if total >= ancho:
            suma = " + ".join(f"{n} ({b})" for n, b, _ in piezas)
            errores.append(
                f"{name}: estos textos se imprimen en la MISMA fila de {ancho} columnas: {suma}"
                f"{' (empieza en la columna ' + str(col0) + ')' if col0 else ''} = {total}. "
                f"Tienen que sumar como máximo {ancho - 1} (con {ancho} el cursor salta y el PRINT final añade otra fila): "
                f"recorta {total - ancho + 1} columna(s) en total. En el original sumaban {orig}")
    return errores


# ------------------------------------------------------------------ ejecución
def aplicar_configuracion(a, progs, por_id, filas):
    """Aplica diccionarios.tsv, claves.tsv y parches.tsv encima de la traducción manual (modifica por_id).
    Devuelve (cfg, usados, parches, errores, avisos)."""
    errores, avisos, usados = [], [], []
    sobre, cfg, parches = {}, [], defaultdict(list)
    if a.diccionarios:
        cfg, e, vacios = cargar_diccionarios(a.diccionarios, por_id)
        errores += e
        avisos += [f"diccionario pendiente (sin palabras todavía): {v}" for v in vacios]
        for id_, palabras, uso in cfg:
            if uso == "INSTR_1":
                sobre[id_] = construir_dicc(palabras)
                continue
            name, ln, idx = id_.rsplit(":", 2)              # INSTR_2: se expande la llamada con un parche de bytes
            body = dict(progs[name]["lines"])[int(ln)]
            texts = [t for t in I.extract_texts(body) if I.has_meaningful_text(t[2])]
            ex = expandir_instr2(body, texts[int(idx)][1], palabras)
            if ex is None:
                errores.append(f"{id_}: no se pudo localizar la llamada INSTR(...) para expandirla")
                continue
            parches[name].append((int(ln), ex[0], ex[1]))
            if (por_id[id_].get("Traduccion") or "").strip():
                avisos.append(f"{id_}: tiene traducción manual y también palabras en diccionarios.tsv; manda el diccionario")
                por_id[id_]["Traduccion"] = ""
    if a.claves:
        tr_d, p_c, usados, e, av = aplicar_claves(a.claves, progs, por_id, filas)
        errores += e
        avisos += av
        sobre.update(tr_d)
        for k, v in p_c.items():
            parches[k] += v
    for id_, texto in sobre.items():
        if (por_id[id_].get("Traduccion") or "").strip() and por_id[id_]["Traduccion"] != texto:
            avisos.append(f"{id_}: la traducción escrita a mano se sustituye por la generada (diccionarios/claves)")
        por_id[id_]["Traduccion"] = texto
    if a.parches:
        for k, v in R.read_parches(a.parches).items():
            parches[k] += v
    p_k, e_k, av_k, a.esperado_palabras = P.aplicar_palabras(progs, por_id, a.max_line, not getattr(a, "sin_mayusculas", False))
    for k, v in p_k.items():
        parches[k] += v
    errores += e_k
    avisos += av_k
    return cfg, usados, parches, errores, avisos


def revisar_desbordes(trans, por_id):
    """Textos más largos que su hueco. Error si la posición de inicio se conoce y el texto sale de un hueco fijo;
    aviso si es un diálogo que empieza en la columna 0 (solo pasa a una 2.ª fila), la posición se desconoce o es un
    PRINT que no cabe desde su columna pero sí en una fila completa (observado: pasa ENTERO a la fila
    siguiente, columna 0). Un PRINT más largo que una fila se parte a mitad de palabra: error."""
    errores, avisos = [], []
    for name, d in trans.items():
        for (ln, idx), v in d.items():
            r = por_id.get(f"{name}:{ln}:{idx}")
            if not (r and r.get("Cols_max") and len(v[0]) > int(r["Cols_max"]) and (v[2] if len(v) > 2 else "STR") == "STR"):
                continue
            msg = f"{r['ID']}: {len(v[0])} columnas y caben {r['Cols_max']} (ancho {r.get('Ancho') or 80}, empieza en la columna {r.get('Col_ini') or '?'})"
            ancho_r = int(r.get("Ancho") or I.SCREEN_COLS)
            fila_entera = (not r.get("Rutina")) and len(v[0]) <= ancho_r
            suave = (not r.get("Col_ini")) or (r.get("Rutina") and r["Col_ini"] == "0") or fila_entera
            extra = (" -> ocupa más de una fila" if r.get("Rutina") and r.get("Col_ini") == "0" else
                     " -> el PRINT pasaría ENTERO a la fila siguiente (columna 0), no se parte" if fila_entera else "")
            (avisos if suave else errores).append(msg + extra)
    return errores, avisos


def revisar_espacios_borde(trans, por_id):
    """Espacios de borde que son diseño (sangría / texto pegado a lo siguiente) y la traducción no conserva."""
    avisos = []
    for name, d in trans.items():
        for (ln, idx), v in d.items():
            r = por_id.get(f"{name}:{ln}:{idx}")
            if not r or (v[2] if len(v) > 2 else "STR") != "STR":
                continue
            orig, nuevo = bytes.fromhex(r["Hex"]), v[0]
            lo, ln_ = len(orig) - len(orig.lstrip(b" ")), len(nuevo) - len(nuevo.lstrip(b" "))
            ro, rn = len(orig) - len(orig.rstrip(b" ")), len(nuevo) - len(nuevo.rstrip(b" "))
            if lo >= 3 and ln_ != lo:
                avisos.append(f"{r['ID']}: el original empieza con {lo} espacios (sangría/alineación) y tu texto con {ln_}")
            if ro >= 2 and rn == 0:
                avisos.append(f"{r['ID']}: el original termina con {ro} espacios (lo que se imprime después va pegado) y tu texto con {rn}")
    return avisos


def ejecutar(a):
    """Devuelve 0 si todo bien, 1 si hay errores."""
    I.usar_original(a.d88)               # el TSV publicado solo trae Hash: el texto original se lee de este .d88
    cols, filas = I.leer_tsv(a.traduccion)
    por_id = {r["ID"]: r for r in filas}
    if a.estado or a.pendientes:
        if a.diccionarios:                       # lo que cubren los diccionarios cuenta como hecho
            for id_, _p, _u in cargar_diccionarios(a.diccionarios, por_id)[0]:
                por_id[id_]["Traduccion"] = "(diccionario)"
        if a.estado:
            estado(filas, a.solo)
        if a.pendientes:
            pendientes(filas, a.pendientes, a.solo)
        return 0

    img, secmap, files, fat, progs = R.load_all(a.d88)
    cfg, usados, parches, errores, avisos = aplicar_configuracion(a, progs, por_id, filas)

    base = os.path.splitext(a.out)[0]
    efectiva = base + "_traduccion_efectiva.tsv"
    I.escribir_tsv(efectiva, cols, filas)
    trans, problemas, av_lay, _vistas = R.read_tsv(efectiva, not a.sin_translit, False, not a.sin_wrap, a.margen_der)
    errores += [f"{i}: {m}" for i, m in problemas]
    e, av = revisar_desbordes(trans, por_id)
    errores += e
    avisos += av
    avisos += [f"{i}: {m}" for i, m in av_lay if "DESBORDA" not in m and "supuesta" not in m]
    avisos += revisar_espacios_borde(trans, por_id)
    errores += verificar_fila_clave(progs, E.descubrir_enlaces(progs), por_id, trans, {u[0]: u[6] for u in usados})

    try:
        out, report, omit, info = R.reinject(img, secmap, files, fat, progs, trans, a.max_line,
                                             continuar=True, patches=dict(parches))
    except ValueError as ex:
        print(f"[ERROR] {ex}")
        return 1
    errores += [f"{n}:{l} omitida: {m}" for n, l, m in omit]
    if a.autoarranque:
        out = R.set_autostart(out, secmap, a.autoarranque)

    # comprobaciones sobre el disco ya generado
    tmp = base + ".tmp_verif.d88"
    with open(tmp, "wb") as fo:
        fo.write(out)
    try:
        progs_out = R.load_all(tmp)[4]
    finally:
        os.unlink(tmp)
    errores += verificar_dicc(progs_out, cfg)
    errores += verificar_claves(progs_out, usados)
    errores += P.verificar(progs_out, getattr(a, "esperado_palabras", []))
    tocadas = {i for i, r in por_id.items() if (r.get("Traduccion") or "").strip()}
    e_acepta, av_acepta = verificar_clave_aceptada(progs_out, usados, por_id, tocadas)
    errores += e_acepta
    avisos += av_acepta

    # ---- informe en pantalla
    print(f"Textos aplicados: {sum(len(v) for v in trans.values())} | líneas modificadas: {len(report)} "
          f"({sum(1 for r in report if r[2] == 'DIVIDIDA')} divididas) | sectores extra: {info['sectores_extra']} "
          f"| clústeres nuevos: {info['clusters_nuevos']}")
    if cfg:
        print(f"Diccionarios: {len(cfg)} ({sum(len(p) for _, p, _u in cfg)} palabras, 3 variantes de mayúsculas cada una)")
    for origen, vieja, nueva, s0, s1, dest, ln, n0, refs in usados:
        print(f"Contraseña {origen} -> {dest.split(':')[0]}: «{vieja}» -> «{nueva}»  (suma {s0} -> {s1}"
              f"{', longitud ' + str(n0) + ' -> ' + str(ln) if ln != n0 else ''})")
        if refs:
            avisos.append(f"la contraseña antigua «{vieja}» aparece también en {refs[:6]}: revisa que coincidan con «{nueva}»")
    for m in avisos:
        print(f"[aviso] {m}")
    for m in errores:
        print(f"[ERROR] {m}")
    if errores and not a.continuar:
        print(f"\n{len(errores)} error(es): NO se ha escrito el disco (usa --continuar para forzarlo).")
        return 1

    base, nrec = R.escribir_salidas(a.out, img, out, report, omit)
    print(f"\n -> {a.out}\n -> {base}.ips ({nrec} registros)\n -> {base}_informe.tsv\n -> {efectiva}")
    return 0


def main():
    a = crear_parser().parse_args()
    sys.exit(ejecutar(a))


if __name__ == "__main__":
    main()
