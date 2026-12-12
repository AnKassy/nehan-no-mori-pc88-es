#!/usr/bin/env python3
"""Reinyector de textos para programas N88-BASIC (.BAS) dentro de un D88 + autotest.

Usa inventario.py (mismo directorio) para leer el disco y localizar las cadenas.

  Autotest (prueba de ida y vuelta, no necesita traducciones):

  Reinyección real (rellena la columna Traduccion de inventario_cadenas.tsv):
      python3 reinyectar.py NNM.d88 --tsv inventario_cadenas.tsv --out NNM_es.d88 \
              [--translit] [--max-line 255] [--propagar] [--continuar]

Genera: <out>.d88 parcheado, <out>.ips y <out>_informe.tsv. El original nunca se toca.

Qué hace al reinyectar
  * Sustituye el contenido de las cadenas "..." (solo filas Tipo=STR con Traduccion).
  * Reserializa cada programa recalculando los punteros de línea (next_ptr = offset+1).
  * Si una línea supera --max-line, y es de la forma  X$="texto"[:resto]  sin IF/ELSE,
    la divide en  X$="parte1" / X$=X$+"parte2" ...  usando números de línea libres.
  * Si el archivo crece, amplía la cadena de clústeres en la FAT (3 copias) usando solo
    clústeres libres y vacíos. Nunca mueve ni borra datos existentes.
"""
import argparse
import hashlib
import os
import re
import struct
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import inventario as I  # noqa: E402

SECTOR = I.SECTOR
MAX_LINE_DEFAULT = 255   # HIPÓTESIS: límite de línea de N88-BASIC; verificar en emulador.
MARGEN_DER_DEFAULT = None  # None = margen derecho igual a la sangría de la rutina (SPC(8) -> 8, SPC(2) -> 2)
MAX_STR = 255            # límite habitual de longitud de una cadena BASIC.
LAST_LINE = 65529

TRANSLIT = {
    "á": "a", "é": "e", "í": "i", "ó": "o", "ú": "u", "ü": "u", "ñ": "n",
    "Á": "A", "É": "E", "Í": "I", "Ó": "O", "Ú": "U", "Ü": "U", "Ñ": "N",
    "¿": "", "¡": "", "“": "", "”": "", "«": "", "»": "", "’": "'", "—": "-", "…": "...",
}


# ------------------------------------------------------------------ códec de texto
def encode_pc88(text, translit=False):
    """Inverso exacto de inventario.decode_pc88 (+ transliteración opcional)."""
    out, i = bytearray(), 0
    while i < len(text):
        ch = text[i]
        if ch == "<":
            m = re.match(r"<([0-9A-Fa-f]{2})>", text[i:i + 4])
            if m:
                out.append(int(m.group(1), 16))
                i += 4
                continue
        if translit and ch in TRANSLIT:
            out.extend(TRANSLIT[ch].encode("ascii"))
            i += 1
            continue
        o = ord(ch)
        if o == 0x22:
            raise ValueError('el carácter " no puede ir dentro de una cadena BASIC')
        if 0x20 <= o <= 0x7E:
            out.append(o)
        elif 0xFF61 <= o <= 0xFF9F:          # katakana ancho medio -> 0xA1-0xDF
            out.append(o - 0xFEC0)
        else:
            raise ValueError(f"carácter no representable {ch!r} (U+{o:04X}); "
                             "usa --translit o reescribe")
        i += 1
    return bytes(out)


# ------------------------------------------------------------------ ajuste de línea (80 columnas)
def wrap_bytes(b, indent, cols=I.SCREEN_COLS, izq=0, der=0):
    """Inserta espacios antes de la palabra que cruzaría el borde derecho.
    La rutina del juego imprime carácter a carácter y la consola salta a la columna 0 al
    llegar a la 80 (verificado en QUASI88): sin esto las palabras se parten.

    izq: margen izquierdo de las filas de continuación (la rutina del juego solo escribe su SPC(n) en la
         primera fila; las demás empezarían en la columna 0). Se rellena con espacios tras el salto.
    der: columnas libres que se dejan a la derecha (el texto no pasa de la columna cols-der)."""
    limite = cols - der
    out, col, i, n = bytearray(), indent % cols, 0, len(b)
    while i < n:
        if b[i] == 0x20:
            out.append(0x20)
            col += 1
            i += 1
        else:
            j = i
            while j < n and b[j] != 0x20:
                j += 1
            length = j - i
            if col > izq and col + length > limite and length <= limite - izq:
                out.extend(b" " * (cols - col) + b" " * izq)   # hasta la columna 80 (salto) + margen izquierdo
                col = izq
            out.extend(b[i:j])
            col += length
            i = j
        col %= cols
    return bytes(out)


def render_rows(b, indent, cols=I.SCREEN_COLS):
    """Cómo quedaría en pantalla: lista de filas de 80 columnas (sangría incluida)."""
    rows, cur = [], " " * indent
    for ch in b:
        cur += chr(ch) if 0x20 <= ch < 0x7F else "?"
        if len(cur) >= cols:
            rows.append(cur[:cols])
            cur = cur[cols:]
    if cur:
        rows.append(cur)
    return rows


# ------------------------------------------------------------------ programa BASIC
def parse_program(data):
    lines_t, end = I.lines_of(data)
    if end is None:
        raise ValueError("programa sin marcador de fin válido")
    return [(t[1], bytes(t[3])) for t in lines_t], end + 2


def serialize(lines):
    out = bytearray()
    for num, body in lines:
        nxt = len(out) + 4 + len(body) + 1
        if nxt + 1 > 0xFFFF:
            raise ValueError("programa demasiado grande para punteros de 16 bits")
        out += struct.pack("<HH", nxt + 1, num) + body + b"\x00"
    out += b"\x00\x00"
    return bytes(out)


def try_split(num, body, span, next_num, max_line):
    """Divide  [antes]X$="texto"[:resto]  en varias líneas. Devuelve (lista, None) o (None, motivo)."""
    st, ln = span
    close = st + ln
    if close >= len(body) or body[close] != 0x22:
        return None, "cadena sin comilla de cierre"
    before, suffix, text = body[:st - 1], body[close + 1:], body[st:close]
    if not (len(before) >= 3 and before[-2] == 0x24 and before[-1] == I.TOK_EQ):
        return None, "no es una asignación X$=\"...\""
    if suffix and suffix[0] != 0x3A:
        return None, "la cadena es parte de una expresión más larga"
    k = len(before) - 2
    j = k
    while j > 0 and I.es_alnum(before[j - 1]):
        j -= 1
    name = before[j:k]
    if not name:
        return None, "variable no reconocida"
    head = name + b"$" + bytes([I.TOK_EQ]) + name + b"$" + bytes([I.TOK_PLUS]) + b'"'
    first_budget = max_line - (len(before) + 2)
    mid_budget = max_line - (len(head) + 1)
    if min(first_budget, mid_budget - len(suffix)) < 8:
        return None, "sin espacio útil en la línea para dividir"
    chunks, rest = [], text
    while True:
        budget = first_budget if not chunks else mid_budget
        if len(rest) <= budget - len(suffix):          # cabe como última parte (con el resto)
            chunks.append(rest)
            break
        cut = None
        for c in range(min(budget, len(rest) - 1), 0, -1):   # corta justo antes de un espacio
            if rest[c] == 0x20:
                cut = c
                break
        if cut is None:
            return None, "sin espacios donde cortar el texto"
        chunks.append(rest[:cut])
        rest = rest[cut:]
    need = len(chunks) - 1
    if num + need >= next_num or num + need > LAST_LINE:
        return None, f"faltan {need} números de línea libres tras {num} (siguiente: {next_num})"
    out = [(num, before + b'"' + chunks[0] + b'"' + (suffix if len(chunks) == 1 else b""))]
    for i, ch in enumerate(chunks[1:], 1):
        tail = b'"' + (suffix if i == len(chunks) - 1 else b"")
        out.append((num + i, head + ch + tail))
    return out, None


def apply_to_program(name, lines, trans, max_line):
    """trans: {(linea, idx): (bytes_nuevos, hex_esperado)}. Devuelve (lineas, informe, errores)."""
    out, report, errors = [], [], []
    for li, (num, body) in enumerate(lines):
        todo = {idx: v for (ln, idx), v in trans.items() if ln == num}
        if not todo:
            out.append((num, body))
            continue
        texts = [(k, st, raw) for k, st, raw in I.extract_texts(body) if I.has_meaningful_text(raw)]
        reps, bad = [], None
        for idx, v in sorted(todo.items()):
            newb, exp_hex = v[0], v[1]
            kind = v[2] if len(v) > 2 else "STR"
            if idx >= len(texts) or texts[idx][0] != kind:
                bad = f"idx {idx} no es un texto {kind} en la línea {num}"
                break
            if kind == "DATA" and body[texts[idx][1]:texts[idx][1] + len(texts[idx][2])] != texts[idx][2]:
                bad = f"DATA con comillas en {name}:{num}: no soportado"
                break
            if texts[idx][2].hex() != exp_hex:
                bad = f"el TSV está desactualizado en {name}:{num}:{idx} (Hex distinto)"
                break
            reps.append((idx, texts[idx][1], len(texts[idx][2]), newb))
        if bad:
            errors.append((name, num, bad))
            out.append((num, body))
            continue
        new, cur, spans = bytearray(), 0, []
        for idx, st, old_len, newb in sorted(reps, key=lambda r: r[1]):
            new += body[cur:st]
            spans.append((idx, len(new), len(newb)))
            new += newb
            cur = st + old_len
        new += body[cur:]
        new = bytes(new)
        if len(new) <= max_line:
            out.append((num, new))
            report.append((name, num, "REEMPLAZO", len(body), len(new), [num], ""))
            continue
        if I.tokens_outside(new) & {I.TOK_IF, I.TOK_ELSE}:
            errors.append((name, num, f"línea de {len(new)} bytes (>{max_line}) con IF/ELSE: no se divide; acorta el texto"))
            out.append((num, body))
            continue
        next_num = lines[li + 1][0] if li + 1 < len(lines) else LAST_LINE + 1
        split, why = None, "sin candidatos"
        for idx, nst, nln in sorted(spans, key=lambda s: -s[2]):
            split, why = try_split(num, new, (nst, nln), next_num, max_line)
            if split:
                break
        if not split or any(len(b) > max_line for _, b in split):
            errors.append((name, num, f"línea de {len(new)} bytes (>{max_line}): {why}"))
            out.append((num, body))
            continue
        out.extend(split)
        report.append((name, num, "DIVIDIDA", len(body), len(new), [n for n, _ in split], ""))
    return out, report, errors


# ------------------------------------------------------------------ disco
def build_image(img, secmap, files, fat, new_progs):
    """Escribe los programas nuevos en una copia de la imagen. Devuelve (imagen, info)."""
    out = bytearray(img)
    fat160 = bytearray(fat[:160])

    def uniform(c):
        vals = set()
        for s in range(I.CLUSTER_SECTORS):
            o = I.sector_off(secmap, c * I.CLUSTER_SECTORS + s)
            vals |= set(img[o:o + SECTOR])
        return len(vals) == 1

    free = [c for c in range(160) if fat160[c] == 0xFF and uniform(c)]
    info = {"clusters_nuevos": [], "sectores_extra": 0}
    for f in files:
        data = new_progs.get(f["name"])
        if data is None:
            continue
        orig = f["bytes"]
        if len(data) < len(orig):
            data += orig[len(data):]                     # conserva los restos tras el fin
        n_sec = max(-(-len(data) // SECTOR), len(f["sectors"]))
        data = data.ljust(n_sec * SECTOR, b"\x00")
        chain = list(f["chain"])
        need = -(-n_sec // I.CLUSTER_SECTORS)
        while len(chain) < need:
            if not free:
                raise ValueError(f"{f['name']}: no quedan clústeres libres y vacíos")
            c = free.pop(0)
            chain.append(c)
            info["clusters_nuevos"].append(c)
        for a, b in zip(chain, chain[1:]):
            fat160[a] = b
        fat160[chain[-1]] = 0xC0 + (n_sec - I.CLUSTER_SECTORS * (len(chain) - 1))
        info["sectores_extra"] += n_sec - len(f["sectors"])
        for s in range(n_sec):
            o = I.sector_off(secmap, chain[s // I.CLUSTER_SECTORS] * I.CLUSTER_SECTORS + s % I.CLUSTER_SECTORS)
            out[o:o + SECTOR] = data[s * SECTOR:(s + 1) * SECTOR]
    for r in I.FAT_SECTORS:                               # las 3 copias de la FAT
        o = secmap[(I.DIR_TRACK, r)]
        out[o:o + 160] = fat160
    return bytes(out), info


# ------------------------------------------------------------------ autoarranque
def set_autostart(img, secmap, cmd):
    """Cambia el comando de autoarranque (pista 37, sector 13: 00 00 + texto + ceros).
    Útil para imágenes de PRUEBA que salten a otro programa."""
    o = secmap[(I.DIR_TRACK, 13)]
    sec = bytes(img[o:o + SECTOR])
    if not sec.startswith(b"\x00\x00load "):
        raise ValueError("el sector 13 no contiene un comando de autoarranque reconocible")
    old_end = sec.index(b"\x00", 2)
    data = cmd.encode("ascii")
    if 2 + len(data) + 1 > SECTOR:
        raise ValueError("comando de autoarranque demasiado largo")
    new = bytearray(sec)
    new[2:max(old_end, 2 + len(data)) + 1] = b"\x00" * (max(old_end, 2 + len(data)) + 1 - 2)
    new[2:2 + len(data)] = data
    out = bytearray(img)
    out[o:o + SECTOR] = new
    return bytes(out)


# ------------------------------------------------------------------ IPS
def make_ips(orig, new):
    assert len(orig) == len(new)
    recs, i, n = [], 0, len(orig)
    while i < n:
        if orig[i] == new[i]:
            i += 1
            continue
        last, k = i, i
        while k < n and k - last <= 5:
            if orig[k] != new[k]:
                last = k
            k += 1
        start, end = i, last + 1
        if start == 0x454F46:
            start -= 1
        for s in range(start, end, 0xFFFF):
            e = min(end, s + 0xFFFF)
            recs.append((s, new[s:e]))
        i = end
    out = bytearray(b"PATCH")
    for off, data in recs:
        out += off.to_bytes(3, "big") + len(data).to_bytes(2, "big") + data
    out += b"EOF"
    return bytes(out), len(recs)


def apply_ips(orig, ips):
    out = bytearray(orig)
    assert ips[:5] == b"PATCH"
    p = 5
    while ips[p:p + 3] != b"EOF":
        off = int.from_bytes(ips[p:p + 3], "big")
        size = int.from_bytes(ips[p + 3:p + 5], "big")
        out[off:off + size] = ips[p + 5:p + 5 + size]
        p += 5 + size
    return bytes(out)


# ------------------------------------------------------------------ pipeline
def load_all(d88_path):
    img, secmap = I.load_d88(d88_path)
    files, _free, fat = I.read_filesystem(img, secmap)
    progs = {}
    for f in files:
        if f["attr"] & 0x80:
            lines, fin = parse_program(f["bytes"])
            progs[f["name"]] = {"file": f, "lines": lines, "fin": fin}
    return img, secmap, files, fat, progs


def apply_patches(name, lines, patches):
    """patches: [(linea, bytes_antes, bytes_despues)]. 'antes' debe aparecer exactamente una vez."""
    lines = list(lines)
    for ln, old, new in patches:
        idx = next((i for i, (n, _) in enumerate(lines) if n == ln), None)
        if idx is None:
            raise ValueError(f"{name}: la línea {ln} no existe")
        body = lines[idx][1]
        if body.count(old) != 1:
            raise ValueError(f"{name}:{ln}: el patrón {old.hex()} aparece {body.count(old)} veces (debe ser 1)")
        lines[idx] = (ln, body.replace(old, new))
    return lines


def read_parches(path):
    """TSV: Archivo, Linea, Antes_hex, Despues_hex[, Nota] -> {archivo: [(linea, antes, despues)]}."""
    out = {}
    for fila in I.leer_tsv(path)[1]:
        name = fila["Archivo"].strip()
        name = name[:-4] if name.upper().endswith(".BAS") else name
        out.setdefault(name, []).append((int(fila["Linea"]), bytes.fromhex(fila["Antes_hex"]),
                                         bytes.fromhex(fila["Despues_hex"])))
    return out


def reinject(img, secmap, files, fat, progs, trans_by_file, max_line, continuar=True, patches=None):
    new_progs, report, errors = {}, [], []
    for name, p in progs.items():
        lines, rep, err = apply_to_program(name, p["lines"], trans_by_file.get(name, {}), max_line)
        if err and not continuar:
            raise ValueError("; ".join(f"{n}:{l} {m}" for n, l, m in err))
        if patches and name in patches:
            lines = apply_patches(name, lines, patches[name])
        new_progs[name] = serialize(lines)
        report += rep
        errors += err
    out, info = build_image(img, secmap, files, fat, new_progs)
    return out, report, errors, info


def read_tsv(path, translit, propagar, wrap=False, margen_der=None):
    rows = I.leer_tsv(path)[1]
    by_hex = {}
    for r in rows:
        t = (r.get("Traduccion") or "").strip("\r\n")
        if len(t) >= 2 and t[0] == '"' and t[-1] == '"':
            t = t[1:-1]                       # comillas añadidas por una hoja de cálculo
        r["_t"] = t
        if t and r["Tipo"] == "STR":
            by_hex.setdefault(r["Hex"], t)
    trans, problems, avisos, vistas = {}, [], [], []
    rellenados = []
    for r in rows:
        if r["Tipo"] not in ("STR", "DATA"):
            continue
        t = r["_t"]
        if r["Tipo"] == "DATA":                    # texto crudo (cifras y comas), sin ajuste ni transliteración
            if not t:
                continue
            try:
                b = t.encode("ascii")
            except UnicodeEncodeError:
                problems.append((r["ID"], "DATA solo admite ASCII"))
                continue
            name, ln, idx = r["ID"].rsplit(":", 2)
            trans.setdefault(name, {})[(int(ln), int(idx))] = (b, r["Hex"], "DATA")
            continue
        if not t and propagar and r.get("Traducir") == "S":
            t = by_hex.get(r["Hex"], "")
        if not t:
            continue
        try:
            b = encode_pc88(t, translit)
        except ValueError as e:
            problems.append((r["ID"], str(e)))
            continue
        orig = bytes.fromhex(r["Hex"]) if r.get("Hex") else b""
        objetivo = min(len(orig), int(r["Cols_max"])) if (r.get("Cols_max") or "").isdigit() else len(orig)
        if len(orig) - len(orig.rstrip(b" ")) >= 2 and len(b) < objetivo:
            # El original termina en espacios a propósito: borran el texto anterior de la misma caja o dejan
            # hueco hasta lo siguiente. Se conserva la anchura total para que no queden restos ("brusco. ame.").
            b = b + b" " * (objetivo - len(b))
            rellenados.append(r["ID"])
        if r.get("Rutina") and r.get("Indent", "") != "":
            col0 = int(r["Col_ini"]) if r.get("Col_ini") else 0
            indent = int(r["Indent"]) + col0            # columna donde empieza a escribirse el texto
            ancho = int(r["Ancho"]) if r.get("Ancho") else I.SCREEN_COLS   # 40 u 80 columnas (WIDTH)
            if wrap:
                # Solo si el texto arranca en el margen de la rutina (Col_ini 0/vacío): las filas de continuación
                # conservan su sangría y se deja margen a la derecha. Con posición fija (Col_ini>0) no se toca.
                izq = int(r["Indent"]) if not col0 else 0
                b = wrap_bytes(b, indent, ancho, izq, (izq if margen_der is None else margen_der) if izq else 0)
            vista = render_rows(b, indent, ancho)
            vistas.append((r["ID"], vista))
            if r.get("Filas_orig") and len(vista) > int(r["Filas_orig"]):
                if col0:
                    avisos.append((r["ID"], f"DESBORDA: empieza en la columna {indent} y ocupa {len(b)}; "
                                            f"caben {r['Cols_max']}. El resto saldría en la fila siguiente, columna 0"))
                else:
                    avisos.append((r["ID"], f"{len(vista)} filas (original: {r['Filas_orig']}): hará scroll antes"))
            if "SANGRIA_SUPUESTA_0" in (r.get("Notas") or ""):
                avisos.append((r["ID"], "sangría supuesta 0: la columna inicial depende del LOCATE previo"))
        if len(b) > MAX_STR:
            problems.append((r["ID"], f"cadena de {len(b)} bytes (>{MAX_STR}, error 'String too long' en BASIC)"))
        name, ln, idx = r["ID"].rsplit(":", 2)
        trans.setdefault(name, {})[(int(ln), int(idx))] = (b, r["Hex"])
    if rellenados:
        avisos.append(("RELLENO", "relleno con espacios para igualar la anchura original: " + ", ".join(rellenados)))
    return trans, problems, avisos, vistas


def escribir_salidas(out_path, img, out, report, omitidas):
    """Escribe <out>.d88, <out>.ips y <out>_informe.tsv. Devuelve (ruta_base, nº de registros IPS)."""
    base = os.path.splitext(out_path)[0]
    with open(out_path, "wb") as fo:
        fo.write(out)
    ips, nrec = make_ips(img, out)
    with open(base + ".ips", "wb") as fo:
        fo.write(ips)
    with open(base + "_informe.tsv", "w", encoding="utf-8") as fo:
        fo.write("Archivo\tLinea\tAccion\tBytes_antes\tBytes_despues\tLineas_resultantes\tMotivo\n")
        for n, l, acc, b0, b1, nums, mot in report:
            fo.write(f"{n}.BAS\t{l}\t{acc}\t{b0}\t{b1}\t{','.join(map(str, nums))}\t{mot}\n")
        for n, l, mot in omitidas:
            fo.write(f"{n}.BAS\t{l}\tOMITIDA\t\t\t\t{mot}\n")
    return base, nrec


# ------------------------------------------------------------------ autotest
def synthetic_text(id_, n):
    words = ["ESTO", "ES", "UNA", "PRUEBA", "DE", "TRADUCCION", "AL", "ESPANOL", "CON", "TEXTO",
             "MAS", "LARGO", "QUE", "EL", "ORIGINAL", "PARA", "COMPROBAR", "EL", "REEMPLAZO"]
    h = int(hashlib.md5(id_.encode()).hexdigest(), 16)
    out = ""
    while len(out) < n:
        out += words[h % len(words)] + " "
        h //= 3 if h > 3 else 1
        h += len(out)
    return out[:n].rstrip() or "X"


def selftest(d88_path, max_line):
    img, secmap, files, fat, progs = load_all(d88_path)
    ok_all, rows = True, []

    def check(name, cond, detail=""):
        nonlocal ok_all
        ok_all &= bool(cond)
        print(f"  [{'OK' if cond else 'FALLO'}] {name} {detail}")

    print(f"Archivos BAS: {len(progs)}")
    # T1: parse -> serialize idéntico (por archivo, con el relleno final)
    same = sum(1 for p in progs.values()
               if serialize(p["lines"]) + p["file"]["bytes"][p["fin"]:] == p["file"]["bytes"])
    check("T1 parse->serialize idéntico por archivo", same == len(progs), f"({same}/{len(progs)})")

    # T2: escritura sin cambios -> imagen idéntica
    same_progs = {n: serialize(p["lines"]) for n, p in progs.items()}
    out, _ = build_image(img, secmap, files, fat, same_progs)
    check("T2 escribir sin cambios -> .d88 idéntico (sha256)", out == img,
          hashlib.sha256(img).hexdigest()[:12])

    # T3: códec decode->encode sobre todos los textos
    n_ok = n = 0
    for name, p in progs.items():
        for num, body in p["lines"]:
            idx = 0
            for kind, st, raw in I.extract_texts(body):
                if not I.has_meaningful_text(raw):
                    continue
                n += 1
                if encode_pc88(I.decode_pc88(raw)) == raw:
                    n_ok += 1
                if kind == "STR":
                    rows.append((name, num, idx, raw))
                idx += 1
    check("T3 códec decode->encode (todos los textos)", n_ok == n, f"({n_ok}/{n})")

    # T4: inyectar cada STR con su propio texto -> imagen idéntica
    trans = {}
    for name, num, idx, raw in rows:
        trans.setdefault(name, {})[(num, idx)] = (encode_pc88(I.decode_pc88(raw)), raw.hex())
    out, rep, err, info = reinject(img, secmap, files, fat, progs, trans, max_line)
    check("T4 inyección identidad (mismo texto) -> .d88 idéntico", out == img and not err,
          f"({len(rows)} cadenas, {len(rep)} líneas tocadas, {len(err)} errores)")

    # T5: traducción sintética más larga -> estructura válida
    trans, expected = {}, {}
    for name, num, idx, raw in rows:
        if not any(0xA1 <= b <= 0xDF for b in raw) or b"<" in I.decode_pc88(raw).encode():
            continue
        newb = encode_pc88(synthetic_text(f"{name}:{num}:{idx}", int(len(raw) * 2)))
        trans.setdefault(name, {})[(num, idx)] = (newb, raw.hex())
        expected[(name, num, idx)] = newb
    out, rep, err, info = reinject(img, secmap, files, fat, progs, trans, max_line)
    n_split = sum(1 for r in rep if r[2] == "DIVIDIDA")
    print(f"      T5: {len(rep)} líneas modificadas ({n_split} divididas), {len(err)} omitidas, "
          f"{info['sectores_extra']} sectores extra, clústeres nuevos {info['clusters_nuevos']}")
    import tempfile
    with tempfile.NamedTemporaryFile(suffix=".d88", delete=False) as tf:
        tf.write(out)
    try:
        _, sm2, files2, fat2, progs2 = load_all(tf.name)
    finally:
        os.unlink(tf.name)
    check("T5a mismos sectores/cabeceras D88 (solo cambian datos)", len(out) == len(img) and
          all(out[o - 16:o] == img[o - 16:o] for o in secmap.values()) and out[:0x2B0] == img[:0x2B0])
    chain_ok, used, dup = True, set(), False
    for f in files2:
        for c in f["chain"]:
            if c in used:
                dup = True
            used.add(c)
        chain_ok &= (fat2[f["chain"][-1]] >= 0xC1 and fat2[f["chain"][-1]] <= 0xC8)
    check("T5b cadenas FAT válidas, sin clústeres compartidos", chain_ok and not dup)
    check("T5c las 3 copias de la FAT coinciden", len({bytes(out[secmap[(37, r)]:secmap[(37, r)] + 160])
                                                       for r in I.FAT_SECTORS}) == 1)
    def order_ok(orig, new):
        """La secuencia original se conserva y cada línea insertada cae entre sus vecinas.
        (Cada programa trae de origen una línea 65535 en 2ª posición: no se exige orden global.)"""
        oset = set(orig)
        if [x for x in new if x in oset] != orig:
            return False
        prev = None
        for i, x in enumerate(new):
            if x in oset:
                prev = x
                continue
            nxt = next((y for y in new[i + 1:] if y in oset), None)
            if not (prev is not None and prev < x and (nxt is None or x < nxt)):
                return False
        return True
    asc = all(order_ok([l for l, _ in progs[n]["lines"]], [l for l, _ in progs2[n]["lines"]]) for n in progs2)
    check("T5d programas reparseables; orden original conservado, líneas nuevas bien situadas", asc)
    new_nums = {n: {l for l, _ in progs2[n]["lines"]} for n in progs2}
    orig_nums_present = all({l for l, _ in progs[n]["lines"]} <= new_nums[n] for n in progs)
    mod_lines = {(r[0], r[1]) for r in rep}
    untouched = all(dict(progs2[n]["lines"]).get(l) == b for n in progs for l, b in progs[n]["lines"]
                    if (n, l) not in mod_lines)
    check("T5e líneas no tocadas idénticas; ninguna línea original desaparece", orig_nums_present and untouched)
    # contenido leído de vuelta (por línea: reemplazo -> cada idx; división -> partes concatenadas)
    by_line = {}
    for (name, num, idx), newb in expected.items():
        by_line.setdefault((name, num), {})[idx] = newb
    back_ok = back_n = 0
    for (name, num), idxs in by_line.items():
        r = next((x for x in rep if x[0] == name and x[1] == num), None)
        if r is None:
            continue                                   # línea omitida por error
        lines2 = dict(progs2[name]["lines"])
        if r[2] == "REEMPLAZO":
            t = [x for x in I.extract_texts(lines2[num]) if I.has_meaningful_text(x[2])]
            for idx, newb in idxs.items():
                back_n += 1
                back_ok += (idx < len(t) and t[idx][2] == newb)
        else:
            parts = []
            for j, ln in enumerate(r[5]):
                strs = [x[2] for x in I.extract_texts(lines2[ln]) if x[0] == "STR"]
                parts.append(strs[-1] if j == 0 else strs[0])
            back_n += 1
            back_ok += (b"".join(parts) in idxs.values())
    check("T5f textos leídos de vuelta == textos inyectados", back_ok == back_n, f"({back_ok}/{back_n})")
    ips, nrec = make_ips(img, out)
    check("T5g el parche IPS reproduce exactamente la imagen", apply_ips(img, ips) == out,
          f"({nrec} registros, {len(ips)} bytes)")
    # T6: ajuste de línea
    import random
    rnd = random.Random(7)
    words = ["a", "de", "texto", "palabra", "traduccion", "extraordinariamente", "casa", "mar"]
    bad = 0
    for _ in range(400):
        text = " ".join(rnd.choice(words) for _ in range(rnd.randint(1, 60))).encode()
        ind = rnd.choice([0, 2, 8, 22])
        w = wrap_bytes(text, ind)
        same_words = w.split() == text.split()
        pos, ok = ind, True
        for tok in re.findall(rb" +|[^ ]+", w):
            if tok[0] != 0x20 and len(tok) <= 80 and pos % 80 + len(tok) > 80:
                ok = False
            pos += len(tok)
        idem = wrap_bytes(w, ind) == w
        bad += not (same_words and ok and idem)
    check("T6 wrap: mismas palabras, ninguna partida, idempotente", bad == 0, "(400 textos aleatorios)")
    # T7: DATA y parches de bytes
    d_rows = [(name, num, i, raw) for name, p in progs.items() for num, body in p["lines"]
              for i, (k, st, raw) in enumerate([x for x in I.extract_texts(body) if I.has_meaningful_text(x[2])])
              if k == "DATA"]
    tr = {}
    for name, num, i, raw in d_rows:
        tr.setdefault(name, {})[(num, i)] = (raw, raw.hex(), "DATA")
    out7, rep7, err7, _ = reinject(img, secmap, files, fat, progs, tr, max_line)
    check("T7a DATA con su propio texto -> .d88 idéntico", out7 == img and not err7, f"({len(d_rows)} DATA)")
    body100 = dict(progs["LDA-3A"]["lines"])[100]
    old = b"\x1c" + (1115).to_bytes(2, "little")
    out8, _, _, _ = reinject(img, secmap, files, fat, progs, {}, max_line,
                             patches={"LDA-3A": [(100, old, old)]})
    check("T7b parche identidad -> .d88 idéntico", out8 == img and body100.count(old) == 1)
    out9, _, _, _ = reinject(img, secmap, files, fat, progs, {}, max_line,
                             patches={"LDA-3A": [(100, old, b"\x1c" + (490).to_bytes(2, "little"))]})
    with tempfile.NamedTemporaryFile(suffix=".d88", delete=False) as tf:
        tf.write(out9)
    try:
        pr9 = load_all(tf.name)[4]
    finally:
        os.unlink(tf.name)
    changed = [n for n in progs if progs[n]["lines"] != pr9[n]["lines"]]
    check("T7c parche real: cambia solo LDA-3A:100 (1115 -> 490)",
          changed == ["LDA-3A"] and dict(pr9["LDA-3A"]["lines"])[100] == body100.replace(old, b"\x1c" + (490).to_bytes(2, "little")))
    same_boot = set_autostart(img, secmap, 'load "LDA",R') == img
    t_boot = set_autostart(img, secmap, 'CLEAR 600,48383:BLOAD "1:MAIN":BLOAD "1:TPDATA":load "LDA-2B",R')
    o13 = secmap[(I.DIR_TRACK, 13)]
    only13 = [i for i in range(len(img)) if img[i] != t_boot[i]]
    check("T8 autoarranque: el original se reconstruye; el cambio solo toca el sector 13",
          same_boot and only13 and all(o13 <= i < o13 + SECTOR for i in only13) and t_boot[o13 + 2:o13 + 7] == b"CLEAR")
    print("\nRESULTADO:", "TODAS LAS PRUEBAS OK" if ok_all else "HAY FALLOS")
    return ok_all


# ------------------------------------------------------------------ main
def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("d88")
    ap.add_argument("--test", action="store_true", help="autotest de ida y vuelta")
    ap.add_argument("--tsv", help="inventario_cadenas.tsv con la columna Traduccion rellena")
    ap.add_argument("--out", default="NNM_es.d88")
    ap.add_argument("--max-line", type=int, default=MAX_LINE_DEFAULT)
    ap.add_argument("--translit", action="store_true", help="á->a, ñ->n, ¿¡ eliminados...")
    ap.add_argument("--propagar", action="store_true", help="copia la traducción a textos repetidos")
    ap.add_argument("--wrap", action="store_true", help="evita que las palabras se partan en la columna 80")
    ap.add_argument("--vista", action="store_true", help="muestra cómo quedará cada diálogo en 80 columnas")
    ap.add_argument("--parches", help="TSV de parches de bytes por línea (Archivo, Linea, Antes_hex, Despues_hex)")
    ap.add_argument("--autoarranque", help='comando de arranque para imágenes de PRUEBA, p.ej. \'load "LDA-3A",R\'')
    ap.add_argument("--continuar", action="store_true", help="omite las líneas con error en vez de abortar")
    a = ap.parse_args()
    I.usar_original(a.d88)
    if a.test or not a.tsv:
        sys.exit(0 if selftest(a.d88, a.max_line) else 1)

    img, secmap, files, fat, progs = load_all(a.d88)
    trans, problems, avisos, vistas = read_tsv(a.tsv, a.translit, a.propagar, a.wrap)
    for id_, msg in problems:
        print(f"[!] {id_}: {msg}")
    if problems and not a.continuar:
        sys.exit("Corrige los problemas de texto (o usa --continuar).")
    if a.vista:
        for id_, vista in vistas:
            print(f"--- {id_}")
            for row in vista:
                print("|" + row.ljust(I.SCREEN_COLS) + "|")
    for id_, msg in avisos:
        print(f"[aviso] {id_}: {msg}")
    n_tr = sum(len(v) for v in trans.values())
    patches = read_parches(a.parches) if a.parches else None
    out, report, errors, info = reinject(img, secmap, files, fat, progs, trans, a.max_line,
                                         continuar=a.continuar, patches=patches)
    if a.autoarranque:
        out = set_autostart(out, secmap, a.autoarranque)
    base, nrec = escribir_salidas(a.out, img, out, report, errors)
    print(f"Traducciones leídas: {n_tr} | líneas modificadas: {len(report)} "
          f"({sum(1 for r in report if r[2] == 'DIVIDIDA')} divididas) | omitidas: {len(errors)}")
    print(f"Sectores extra: {info['sectores_extra']} | clústeres nuevos: {info['clusters_nuevos']}")
    print(f" -> {a.out}\n -> {base}.ips ({nrec} registros)\n -> {base}_informe.tsv")
    for n, l, m in errors[:15]:
        print(f"[omitida] {n}:{l}: {m}")


if __name__ == "__main__":
    main()
