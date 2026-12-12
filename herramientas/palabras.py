#!/usr/bin/env python3
"""Palabras clave que teclea el jugador en aventuras con intérprete de comandos (NNM.d88).

En estos juegos el jugador escribe una frase libre y el programa busca dentro de ella cada palabra clave:
    QK$="ﾅｲﾌ" : GOSUB 300        (300 reinicia el resultado y busca; 320 solo busca = OR con la anterior)
    ... INSTR(QZ$,QK$) ...        (distingue mayúsculas; el editor de línea ya ELIMINA los espacios que se teclean)

Reglas que impone este módulo sobre las filas con Traducir=K del TSV de traducción:
  * Traduccion = una o varias palabras separadas por coma:  CUCHILL,NAVAJA,ARMA
  * solo A-Z y 0-9 (sin tildes, ñ, espacios ni minúsculas) y de 1 a 23 caracteres (el editor admite 23)
  * la primera sustituye a la clave original; las demás se añaden como sinónimos (:QK$="NAVAJA":GOSUB <OR>)
  * se añade al editor de línea una conversión a MAYÚSCULAS, para que «cuchillo» y «CUCHILLO» valgan igual
Como el editor quita los espacios, una clave nunca puede contener uno; y como se busca por subcadena,
conviene usar raíces (CUCHILL) y evitar claves muy cortas que aparezcan dentro de otras palabras.
"""
import re
import sys

import inventario as I
import reinyectar as R
import entrada as _E

MAX_CLAVE = 23                              # longitud máxima del campo de texto del editor (QP% < 23)
RE_VALIDA = re.compile(r"[A-Z0-9]+\Z")
ENC = I.decode_pc88


def alternativas(texto):
    """'CUCHILL, NAVAJA' -> ['CUCHILL', 'NAVAJA'] (sin espacios alrededor)."""
    return [x.strip() for x in (texto or "").split(",")]


def validar_clave(id_, texto):
    """Errores y avisos de una traducción de palabra clave."""
    errores, avisos = [], []
    alts = alternativas(texto)
    for alt in alts:
        if not alt:
            errores.append(f"{id_}: palabra vacía en «{texto}» (¿coma sobrante?)")
        elif not RE_VALIDA.match(alt):
            errores.append(f"{id_}: «{alt}» no vale como palabra clave: solo A-Z y 0-9, en MAYÚSCULAS, sin espacios, "
                           f"tildes ni ñ (el editor del juego elimina los espacios y busca con INSTR, que distingue mayúsculas)")
        elif len(alt) > MAX_CLAVE:
            errores.append(f"{id_}: «{alt}» tiene {len(alt)} letras; el editor admite {MAX_CLAVE}")
        elif len(alt) < 3:
            avisos.append(f"{id_}: «{alt}» es muy corta: coincidiría dentro de muchas palabras (se busca por subcadena)")
    if len(set(alts)) != len(alts):
        avisos.append(f"{id_}: palabras repetidas en «{texto}»")
    return errores, avisos


def _entrada_or(lines):
    """Número de línea donde entrar para añadir (OR) sin reiniciar el resultado: la línea justo ANTES de la que
    contiene INSTR(texto$,clave$) (en NNM: la 320, que comprueba LEN)."""
    for k, (n, b) in enumerate(lines):
        if I.RE_BUSCA_CLAVE.search(b):
            if k and b"\xff\x92" in lines[k - 1][1]:        # LEN
                return lines[k - 1][0]
            return None
    return None


def _saltar(b, i):
    while i < len(b) and b[i] == 0x20:
        i += 1
    return i


def _gosub_tras_cadena(body, st, n):
    """(bytes entre la comilla de cierre y el fin del GOSUB, prefijo del GOSUB) si tras la cadena (que empieza en st
    y mide n) viene  [:] GOSUB <línea>; si no, None."""
    ini = st + n + 1
    i = _saltar(body, ini)
    if i < len(body) and body[i] == 0x3A:
        i = _saltar(body, i + 1)
    if i >= len(body) or body[i] != 0x8D:
        return None
    g0 = i
    i = _saltar(body, i + 1)
    if i + 2 >= len(body) or body[i] != 0x0E:
        return None
    return body[ini:i + 3], body[g0:i]


def _variable_antes(body, st):
    """Nombre (bytes, con '$') de la variable a la que se asigna la cadena que empieza en st."""
    before = body[:st - 1]
    k = len(before) - 2
    j = k
    while j > 0 and (before[j - 1:j].isalnum()):
        j -= 1
    return before[j:k + 1]


def parche_mayusculas(name, lines, vars_clave):
    """Parche (línea, antes, después) que convierte a mayúsculas la tecla leída por el editor, o (None, motivo)."""
    texto = None
    for _n, b in lines:
        m = I.RE_BUSCA_CLAVE.search(b)
        if m:
            texto = m.group(1)
            break
    if texto is None:
        return None, "no hay rutina INSTR(texto$,clave$)"
    car = None
    pat = re.compile(re.escape(texto) + rb"\$ *\xf1 *" + re.escape(texto) + rb"\$ *\xf3 *([A-Za-z][A-Za-z0-9]*)\$")
    for _n, b in lines:
        m = pat.search(b)
        if m:
            car = m.group(1)
            break
    if car is None:
        return None, "no encuentro dónde el editor añade la tecla al texto (texto$=texto$+tecla$)"
    lee = re.compile(re.escape(car) + rb"\$ *\xf1 *\x85\$\(")
    objetivo = [(n, b) for n, b in lines if lee.search(b)]
    if len(objetivo) != 1:
        return None, f"esperaba 1 línea con {car.decode()}$=INPUT$(...) y hay {len(objetivo)}"
    n, b = objetivo[0]
    if I.tokens_outside(b) & {I.TOK_IF, I.TOK_ELSE}:
        return None, f"la línea {n} ya tiene IF/ELSE; no se puede añadir la conversión al final"
    c = car + b"$"
    asc = b"\xff\x95(" + c + b")"
    extra = (b":\x8b " + asc + b"\xf0" + _E.enc_int(96) + b" \xf8 " + asc + b"\xf2" + _E.enc_int(123)
             + b" \xdd " + c + b"\xf1\xff\x96(" + asc + b"\xf4" + _E.enc_int(32) + b")")
    return (n, b, b + extra), None


def aplicar_palabras(progs, por_id, max_line, mayusculas=True):
    """Valida las traducciones K, prepara sinónimos y el parche de mayúsculas.
    Modifica por_id (deja solo la 1ª palabra en Traduccion). Devuelve (parches, errores, avisos, esperado)
    con esperado = [(programa, bytes que deben existir en el disco generado)]."""
    errores, avisos, parches, esperado = [], [], {}, []
    filas = [r for r in por_id.values() if r.get("Tipo") == "STR" and r.get("Uso") == "CLAVE"]
    hechas = [r for r in filas if (r.get("Traduccion") or "").strip()]
    if not filas:
        return parches, errores, avisos, esperado
    delta = {}                                           # (programa, línea) -> bytes añadidos (control de 255)
    usadas = {}
    por_prog = {}
    for r in hechas:
        por_prog.setdefault(r["Archivo"][:-4], []).append(r)
    for name, rs in sorted(por_prog.items()):
        lines = progs[name]["lines"]
        cuerpos = dict(lines)
        n_or = _entrada_or(lines)
        for r in rs:
            id_ = r["ID"]
            txt = r["Traduccion"].strip()
            e, a = validar_clave(id_, txt)
            errores += e
            avisos += a
            if e:
                continue
            alts = alternativas(txt)
            ln, idx = int(r["Linea"]), int(r["Idx"])
            usadas.setdefault((name, alts[0]), []).append(id_)
            esperado.append((name, b'"' + alts[0].encode() + b'"'))
            por_id[id_]["Traduccion"] = alts[0]
            if len(alts) == 1:
                continue
            body = cuerpos[ln]
            textos = [t for t in I.extract_texts(body) if I.has_meaningful_text(t[2])]
            _k, st, raw = textos[idx]
            if n_or is None:
                errores.append(f"{id_}: no encuentro la rutina de búsqueda OR (línea anterior a INSTR) para añadir sinónimos")
                continue
            g = _gosub_tras_cadena(body, st, len(raw))
            if g is None:
                errores.append(f"{id_}: la clave no va seguida de  GOSUB <línea>;  no se pueden añadir sinónimos (deja una sola palabra)")
                continue
            seg, pref = g
            var = _variable_antes(body, st)
            old = b'"' + alts[0].encode() + b'"' + seg
            extra = b""
            for alt in alts[1:]:
                extra += b":" + var + b"\xf1\"" + alt.encode() + b'"' + b":" + pref + b"\x0e" + n_or.to_bytes(2, "little")
                esperado.append((name, b'"' + alt.encode() + b'"'))
            clave = (name, ln)
            delta[clave] = delta.get(clave, 0) + len(extra)
            if len(body) + delta[clave] > max_line:
                errores.append(f"{id_}: con los sinónimos la línea {ln} pasaría de {max_line} bytes "
                               f"({len(body) + delta[clave]}); reparte los sinónimos o quita alguno")
                continue
            parches.setdefault(name, []).append((ln, old, old + extra))
    for (name, alt), ids in sorted(usadas.items()):
        if len(ids) > 1:
            avisos.append(f"{name}: la palabra «{alt}» se usa en {len(ids)} claves distintas ({', '.join(i.split(':', 1)[1] for i in ids[:4])}"
                          f"{'…' if len(ids) > 4 else ''}); puede disparar dos respuestas con una sola frase")
    if mayusculas:
        for name in sorted(por_prog):
            p, motivo = parche_mayusculas(name, progs[name]["lines"], I.VARS_CLAVE)
            if p is None:
                errores.append(f"{name}: no puedo añadir la conversión a mayúsculas ({motivo}); "
                               f"las claves en MAYÚSCULAS no coincidirían con lo que teclee el jugador en minúsculas")
                continue
            parches.setdefault(name, []).append(p)
            esperado.append((name, p[2][len(p[1]):]))
            avisos.append(f"{name}: añadida conversión a mayúsculas en la línea {p[0]} (editor de línea)")
    return parches, errores, avisos, esperado


def verificar(progs_out, esperado):
    """Comprueba en el disco ya generado que cada palabra / la conversión aparecen en el programa."""
    errores = []
    for name, trozo in esperado:
        if not any(trozo in b for _n, b in progs_out[name]["lines"]):
            errores.append(f"{name}: no aparece en el disco generado {trozo[:40]!r}")
    return errores



