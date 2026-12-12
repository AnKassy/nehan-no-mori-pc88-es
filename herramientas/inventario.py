#!/usr/bin/env python3
"""Inventario ampliado de textos de programas N88-BASIC tokenizados dentro de un D88.

Lee el .d88 directamente (directorio, FAT, mapa de sectores), de modo que cada
cadena queda ubicada en tres sitios: línea de programa, offset dentro del archivo
.BAS y offset dentro del .d88. Genera:
  - inventario_cadenas.tsv   una fila por texto (STR / REM / DATA)
  - inventario_archivos.tsv  una fila por .BAS (tamaño, fin de programa, holguras)
Y valida que los bytes leídos en cada offset del .d88 coinciden con la cadena.

Uso: python3 inventario.py NNM.d88 [directorio_salida] [--limpio] [--nombre traduccion.tsv]
     python3 inventario.py NNM.d88 --publicar traduccion_local.tsv traduccion.tsv

--publicar convierte un inventario completo en el TSV que se distribuye: quita las columnas con el
texto original (Hex, Raw, Normalizado) y pone en su lugar Hash (huella SHA-256 recortada del texto
original). Las demás herramientas reconstruyen ese texto leyéndolo del .d88 original del usuario y
comprueban que coincide con Hash, así que el TSV publicado no contiene el texto del juego.

Si inventario_cadenas.tsv ya existe, CONSERVA la columna Traduccion de las filas cuyo texto original
no ha cambiado (mismo ID y mismo Hex) y deja una copia .bak. Con --limpio empieza de cero.
"""
import csv
import hashlib
import os
import re
import shutil
import struct
import sys
import unicodedata
from collections import Counter

SECTOR = 256
TRACK_SECTORS = 16
CLUSTER_SECTORS = 8
CLUSTER_BYTES = CLUSTER_SECTORS * SECTOR
DIR_TRACK = 37          # C18 H1
DIR_SECTORS = range(1, 13)
FAT_SECTORS = range(14, 17)

TOK_REM = 0x8F
TOK_DATA = 0x84
TOK_APOS = 0xE9
TOK_EQ = 0xF1           # '='  (verificado: 82 20 49 F1 11 20 DC 20 1C 40 1F = FOR I=0 TO 8000)
TOK_PLUS = 0xF3         # '+'  (verificado: VAL("&H"+HEX$(..)) = ff 94 28 22 26 48 22 F3 ff 82 ..)
TOK_PRINT = 0x91        # PRINT (inferido: 91 20 22 "...";)
TOK_IF, TOK_THEN, TOK_ELSE = 0x8B, 0xDD, 0x9F
TOK_WIDTH = 0x9E        # WIDTH n[,m]: 40 u 80 columnas (visto en las líneas 20/30 de cada programa)
TOK_INPUT = 0x85
TOK_LOCATE = 0xD6       # LOCATE x,y (verificado: LOCATE 0,22 coincide con la fila del texto en QUASI88)
TOK_GOSUB = 0x8D        # verificado: lo más llamado, y RETURN = 0x8E cierra las rutinas
TOK_SPC = 0xDE          # 'SPC(' (inferido: PRINT SPC(n); como sangría)
SCREEN_COLS = 80        # WIDTH 80,25 en la línea 30 de los programas
PREFIXES = {0xFF}  # solo FF es prefijo de función; FD=MOD y FE='\\' son operadores (FD va seguido de espacio; MOD verificado al descifrar las contraseñas)
OPERANDS = {0x0B: 2, 0x0C: 2, 0x0E: 2, 0x0F: 1, 0x1C: 2, 0x1D: 4, 0x1F: 8}
MAX_LINE_HYP = 255      # HIPÓTESIS: límite de línea de N88-BASIC. Verificar antes de fiarse.


# ---------------------------------------------------------------- recorrido de líneas tokenizadas
def skip_string(body, i):
    """Índice justo después de la cadena cuya comilla de apertura está en body[i] (len(body) si no cierra)."""
    j = body.find(b'"', i + 1)
    return len(body) if j == -1 else j + 1


def skip_spaces(body, k):
    while k < len(body) and body[k] == 0x20:
        k += 1
    return k


def es_alnum(c):
    return 0x30 <= c <= 0x39 or 0x41 <= c <= 0x5A or 0x61 <= c <= 0x7A


def scan(body, start=0, end=None, stop=(TOK_REM, TOK_DATA)):
    """Recorre el CÓDIGO de body[start:end] y devuelve (posición, byte) de cada token.
    Se saltan las cadenas, los operandos numéricos tokenizados y el byte que sigue a un prefijo FF;
    termina al llegar a REM o DATA. Es el único bucle de este tipo: el resto lo reutiliza."""
    i, n = start, len(body) if end is None else min(end, len(body))
    while i < n:
        c = body[i]
        if c == 0x22:
            i = skip_string(body, i)
        elif c in stop:
            return
        elif c in OPERANDS:
            i += 1 + OPERANDS[c]
        elif c in PREFIXES:
            yield i, c
            i += 2
        else:
            yield i, c
            i += 1


# ---------------------------------------------------------------- D88 / FAT
def load_d88(path):
    with open(path, "rb") as fh:
        data = fh.read()
    offsets = struct.unpack_from("<164I", data, 0x20)
    secmap = {}  # (pista_lineal, R) -> offset de los datos en el .d88
    for t, off in enumerate(offsets):
        if off == 0 or off >= len(data):
            continue
        pos = off
        nsec = struct.unpack_from("<H", data, pos + 4)[0]
        for _ in range(nsec):
            c, h, r, n, _ns, _d, _del, _st, size = struct.unpack_from("<BBBBHBBB5xH", data, pos)
            if size != SECTOR:
                raise SystemExit(f"Sector de {size} bytes en pista {t}: no soportado")
            secmap[(c * 2 + h, r)] = pos + 16
            pos += 16 + size
    return data, secmap


def sector_off(secmap, linear_sector):
    return secmap[(linear_sector // TRACK_SECTORS, linear_sector % TRACK_SECTORS + 1)]


def read_filesystem(data, secmap):
    base = DIR_TRACK * TRACK_SECTORS
    directory = b"".join(data[secmap[(DIR_TRACK, r)]:secmap[(DIR_TRACK, r)] + SECTOR] for r in DIR_SECTORS)
    fat = b"".join(data[secmap[(DIR_TRACK, r)]:secmap[(DIR_TRACK, r)] + SECTOR] for r in FAT_SECTORS)
    files, seen = [], set()
    for i in range(0, len(directory), 16):
        e = bytes(directory[i:i + 16])
        if e[0] in (0x00, 0xFF) or e in seen:
            continue
        seen.add(e)
        name = e[0:6].decode("ascii", "replace").strip()
        ext = e[6:9].decode("ascii", "replace").strip()
        attr, cluster = e[9], e[10]
        sectors, chain, visited = [], [], set()   # sectors: offsets .d88 de cada trozo de 256 B
        while cluster < 0xC0 and cluster not in visited:
            visited.add(cluster)
            nxt = fat[cluster]
            chain.append(cluster)
            used = CLUSTER_SECTORS if nxt < 0xC0 else min(nxt - 0xC0, CLUSTER_SECTORS)
            for s in range(used):
                sectors.append(sector_off(secmap, cluster * CLUSTER_SECTORS + s))
            if nxt >= 0xC0:
                break
            cluster = nxt
        files.append({"name": f"{name}_{ext}" if ext else name, "attr": attr,
                      "chain": chain, "sectors": sectors,
                      "bytes": b"".join(data[o:o + SECTOR] for o in sectors)})
    free_clusters = sum(1 for c in range(160) if fat[c] == 0xFF)
    return files, free_clusters, fat


def d88_range(f, start, length):
    """Offsets .d88 (inicio) y si el rango cruza de sector; lee los bytes reales."""
    first, last = start // SECTOR, (start + max(length, 1) - 1) // SECTOR
    return f["sectors"][first] + start % SECTOR, first != last


def d88_read(data, f, start, length):
    out = bytearray()
    for p in range(start, start + length):
        out.append(data[f["sectors"][p // SECTOR] + p % SECTOR])
    return bytes(out)


# ---------------------------------------------------------------- BASIC
def lines_of(data):
    """(líneas, offset del puntero final 0000 o None). Línea = (pos, número, pos_cuerpo, cuerpo, siguiente)."""
    out, pos = [], 0
    while pos + 2 <= len(data):
        if data[pos:pos + 2] == b"\x00\x00":      # marcador de fin (solo 2 bytes: puede caer en los ultimos del sector)
            return out, pos
        if pos + 4 > len(data):
            break
        next_ptr, line_num = struct.unpack("<HH", data[pos:pos + 4])
        nxt = next_ptr - 1
        if not (pos + 4 <= nxt - 1 < len(data) and data[nxt - 1] == 0):
            print(f"    [!] puntero inválido en offset {pos}")
            return out, None
        out.append((pos, line_num, pos + 4, data[pos + 4:nxt - 1], nxt))
        pos = nxt
    return out, None


def extract_texts(body):
    """[(tipo, inicio_en_cuerpo, bytes)] respetando operandos y tokens."""
    out, i, n = [], 0, len(body)
    while i < n:
        b = body[i]
        if b == 0x22:
            j = body.find(b"\x22", i + 1)
            if j == -1:
                j = n
            out.append(("STR", i + 1, body[i + 1:j]))
            i = j + 1
        elif b == TOK_REM:
            i += 1
            if i < n and body[i] == TOK_APOS:
                i += 1
            out.append(("REM", i, body[i:]))
            break
        elif b == TOK_DATA:
            i += 1
            start, cur, in_q = i, bytearray(), False
            while i < n and (in_q or body[i] != 0x3A):
                if body[i] == 0x22:
                    in_q = not in_q
                else:
                    cur.append(body[i])
                i += 1
            out.append(("DATA", start, bytes(cur)))
        elif b in OPERANDS:
            i += 1 + OPERANDS[b]
        elif b in PREFIXES:
            i += 2
        else:
            i += 1
    return out


def tokens_outside(body):
    """Conjunto de bytes-token que aparecen fuera de cadenas, operandos, REM y DATA."""
    toks, i, n = set(), 0, len(body)
    while i < n:
        b = body[i]
        if b == 0x22:
            j = body.find(b"\x22", i + 1)
            i = n if j == -1 else j + 1
        elif b == TOK_REM:
            break
        elif b == TOK_DATA:
            i += 1
            in_q = False
            while i < n and (in_q or body[i] != 0x3A):
                if body[i] == 0x22:
                    in_q = not in_q
                i += 1
        elif b in OPERANDS:
            i += 1 + OPERANDS[b]
        elif b in PREFIXES:
            toks.add(b)
            i += 2
        else:
            toks.add(b)
            i += 1
    return toks


def gosub_positions(body, start=0):
    """[(posición del token, destino)] de los GOSUB n en body[start:]."""
    out = []
    for i, c in scan(body, start):
        if c == TOK_GOSUB:
            k = skip_spaces(body, i + 1)
            if k + 2 < len(body) and body[k] == 0x0E:
                out.append((i, int.from_bytes(body[k + 1:k + 3], "little")))
    return out


def last_locate_pos(body, end):
    """(columna, posición del token) del último LOCATE antes de body[end]; (None, None) si no hay.
    La columna es None si el argumento no es una constante."""
    col = at = None
    for i, c in scan(body, 0, end):
        if c == TOK_LOCATE:
            num = number_at(body, skip_spaces(body, i + 1))
            col, at = (num[0] if num else None), i
    return col, at


def widths_in(body):
    """[(posición, columnas)] de los WIDTH con constante numérica en la línea."""
    out = []
    for i, c in scan(body):
        if c == TOK_WIDTH:
            num = number_at(body, skip_spaces(body, i + 1))
            if num and num[0] in (40, 80):
                out.append((i, num[0]))
    return out


def split_statements(body):
    """[(inicio, fin)] de las sentencias separadas por ':' (fuera de cadenas y operandos)."""
    out, s0, i, n = [], 0, 0, len(body)
    while i < n:
        c = body[i]
        if c == 0x22:
            j = body.find(b"\x22", i + 1)
            i = n if j == -1 else j + 1
            continue
        if c in OPERANDS:
            i += 1 + OPERANDS[c]
            continue
        if c in PREFIXES:
            i += 2
            continue
        if c == 0x3A:
            out.append((s0, i))
            s0 = i + 1
        i += 1
    out.append((s0, n))
    return out


def locate_xy(body, at):
    """(x, y) del LOCATE cuyo token está en body[at]; None si algún argumento no es constante."""
    x = number_at(body, skip_spaces(body, at + 1))
    if not x:
        return None
    k = skip_spaces(body, x[1])
    if k >= len(body) or body[k] != 0x2C:
        return None
    y = number_at(body, skip_spaces(body, k + 1))
    return (x[0], y[0]) if y else None


def first_locate_after(body, start):
    """Primer LOCATE (x, y) en body[start:] antes de cualquier PRINT/INPUT/GOSUB; None si no hay."""
    for i, c in scan(body, start):
        if c in (TOK_PRINT, TOK_INPUT, TOK_GOSUB):
            return None
        if c == TOK_LOCATE:
            return locate_xy(body, i)
    return None


def cursor_en_columna_0(lines, li, upto):
    """True si, justo antes de body[upto] de la línea li, el cursor está al principio de una fila
    (la última sentencia que imprime es un PRINT sin ';' ni ','); None si no se sabe."""
    seq = []
    for k in (li - 2, li - 1):
        if k >= 0:
            pb = lines[k][3]
            seq += [pb[a:b] for a, b in split_statements(pb)]
    cur = lines[li][3][:upto]
    seq += [cur[a:b] for a, b in split_statements(cur)]
    for ch in reversed(seq):
        t = tokens_outside(ch)
        if t & {TOK_LOCATE, TOK_GOSUB, TOK_INPUT}:
            return None
        if TOK_PRINT in t:
            tail = ch.rstrip(b" ")
            return not (tail.endswith(b";") or tail.endswith(b","))
    return None


def number_at(b, i):
    """Constante numérica tokenizada en b[i:] -> (valor, siguiente) o None."""
    if i >= len(b):
        return None
    c = b[i]
    if 0x11 <= c <= 0x1A:
        return c - 0x11, i + 1
    if c == 0x0F and i + 1 < len(b):
        return b[i + 1], i + 2
    if c == 0x1C and i + 2 < len(b):
        return int.from_bytes(b[i + 1:i + 3], "little"), i + 3
    return None


def typewriter_info(ldict, target):
    """Si 'target' es una rutina 'máquina de escribir' (FOR..LEN(A$)..MID$) devuelve
    (sangria, sangria_supuesta, usa_chr) o None."""
    body = ldict.get(target)
    if body is None or b"\xff\x92" not in body or b"\xff\x83" not in body:
        return None
    i = 0
    while i < len(body) and body[i] == 0x20:
        i += 1
    indent, assumed = 0, True
    if i < len(body) and body[i] == 0x91:                 # PRINT
        i += 1
        while i < len(body) and body[i] == 0x20:
            i += 1
        if i < len(body) and body[i] == TOK_SPC:
            num = number_at(body, i + 1)
            if num:
                indent, assumed = num[0], False
    uses_chr = any(b"\xff\x96" in ldict.get(t, b"") for t in (target, target + 10, target + 20))
    return indent, assumed, uses_chr


LOGICA = {"INSTR_1", "INSTR_2", "COMPARA"}   # cadenas que el juego COMPARA con lo que teclea el jugador
# Aventuras con intérprete de comandos (NNM): una rutina busca la palabra con INSTR(texto$, clave$) y el resto del
# programa la rellena con  clave$="ﾅｲﾌ" : GOSUB ...  Esas cadenas son palabras clave que el jugador debe teclear igual.
RE_BUSCA_CLAVE = re.compile(rb"\xe8\x28 *([A-Za-z][A-Za-z0-9]*)\$ *, *([A-Za-z][A-Za-z0-9]*)\$ *\)")
VARS_CLAVE = set()      # nombres (sin '$') de las variables clave detectadas; vacío si el juego no es de este tipo


def detectar_vars_clave(bodies):
    """Variables que reciben las palabras clave: el SEGUNDO argumento de INSTR(var$, var$) cuando ambos son variables.
    bodies: iterable de cuerpos de línea. Devuelve el conjunto (y lo guarda en VARS_CLAVE)."""
    VARS_CLAVE.clear()
    for b in bodies:
        for m in RE_BUSCA_CLAVE.finditer(b):
            VARS_CLAVE.add(m.group(2).decode("ascii"))
    return set(VARS_CLAVE)


def string_role(body, st):
    """Uso de la cadena que empieza en body[st]: PROMPT_INPUT, INSTR_1 (diccionario, 1er arg),
    INSTR_2 (2º arg), COMPARA (X$="...", dentro de un IF) o ''."""
    q, ev, i, n = st - 1, [], 0, len(body)
    while i < q:
        c = body[i]
        if c == 0x22:
            j = body.find(b"\x22", i + 1)
            ev.append("S")
            i = n if j == -1 else j + 1
        elif c in (TOK_REM, TOK_DATA):
            break
        elif c in OPERANDS:
            ev.append("N")
            i += 1 + OPERANDS[c]
        elif c in PREFIXES:
            ev.append(("F", body[i + 1] if i + 1 < n else 0))
            i += 2
        elif c == 0x20:
            i += 1
        else:
            ev.append(c)
            i += 1
    if ev and ev[-1] == 0x85:
        return "PROMPT_INPUT"
    if ev and ev[-1] == 0xC1:
        return "ARCHIVO"                        # LOAD "programa",R: nombre de archivo, no se traduce
    for k in range(len(ev) - 1, -1, -1):
        if ev[k] == 0xE8 and k + 1 < len(ev) and ev[k + 1] == 0x28:
            depth = commas = 0
            for e in ev[k + 1:]:
                if e == 0x28:
                    depth += 1
                elif e == 0x29:
                    depth -= 1
                elif e == 0x2C and depth == 1:
                    commas += 1
                if depth == 0:
                    break
            else:
                return "INSTR_1" if commas == 0 else "INSTR_2"
    in_cond = False
    for e in ev:
        if e == TOK_IF:
            in_cond = True
        elif e in (TOK_THEN, TOK_ELSE, 0x3A):
            in_cond = False
    if in_cond and ev and ev[-1] in (0xF0, 0xF1, 0xF2):
        return "COMPARA"
    return ""


# ---------------------------------------------------------------- texto
def has_meaningful_text(raw):
    return any((0x21 <= b <= 0x7E) or (0xA1 <= b <= 0xDF) for b in raw)


def decode_pc88(raw):
    chars = []
    for b in raw:
        if 0x20 <= b <= 0x7E:
            chars.append(chr(b))
        elif 0xA1 <= b <= 0xDF:
            chars.append(bytes([b]).decode("cp932"))
        else:
            chars.append(f"<{b:02X}>")
    return "".join(chars)


CODE_RE = re.compile(r"^(&[Hh][0-9A-Fa-f]*|[A-Za-z0-9]{1,6}[.\-][A-Za-z0-9]+|[A-Za-z0-9]{1,2})$")


def classify(kind, raw):
    has_kata = any(0xA1 <= b <= 0xDF for b in raw)
    if kind == "REM":
        return "COMENTARIO_JP" if has_kata else "COMENTARIO"
    if kind == "DATA":
        return "DATOS"
    if has_kata:
        return "TEXTO_JP"
    txt = raw.decode("ascii", "replace").strip()
    if CODE_RE.match(txt):
        return "CODIGO"
    if re.search(r"[A-Za-z]{3,}", txt):
        return "ASCII_TEXTO"
    return "OTRO"


def hexb(v):
    return "" if v is None else f"{v:02X}"


# ---------------------------------------------------------------- TSV
def leer_tsv(path):
    """(columnas, filas) de un TSV; se ignoran las líneas que empiezan por # y las filas sin primera columna."""
    with open(path, encoding="utf-8", newline="") as fh:
        lineas = [ln for ln in fh if not ln.lstrip().startswith("#")]
    rd = csv.DictReader(lineas, delimiter="\t", quoting=csv.QUOTE_NONE)
    cols = rd.fieldnames
    filas = [r for r in rd if (r.get(cols[0]) or "").strip()]
    # El traduccion.tsv publicado no lleva el texto original (Hex/Raw/Normalizado), solo su Hash:
    # Hex se lee del .d88 original (ver usar_original) y Raw/Normalizado se derivan de Hex, en memoria.
    if "Hash" in cols and "Hex" not in cols:
        _rellenar_hex(filas)
    if filas and "Hex" in filas[0]:
        for r in filas:
            directo = decode_pc88(bytes.fromhex((r.get("Hex") or "").replace(" ", "")))
            r.setdefault("Raw", directo)
            r.setdefault("Normalizado", unicodedata.normalize("NFKC", directo))
    return cols, filas


# ---------------------------------------------------------------- texto original solo en el .d88
_ORIGINAL = {"ruta": None, "archivos": None}


def hash_texto(raw):
    """Huella corta del texto original de una cadena (lo único que lleva el TSV publicado)."""
    return hashlib.sha256(raw).hexdigest()[:16]


def usar_original(path):
    """Indica el .d88 ORIGINAL del que leer el texto cuando el TSV solo trae Hash."""
    if _ORIGINAL["ruta"] != path:
        data, secmap = load_d88(path)
        files, _free, _fat = read_filesystem(data, secmap)
        _ORIGINAL["archivos"] = {f["name"]: f["bytes"] for f in files if f["attr"] & 0x80}
        _ORIGINAL["ruta"] = path


def _rellenar_hex(filas):
    if not _ORIGINAL["archivos"]:
        raise SystemExit("Este TSV no incluye el texto original (solo su Hash): hace falta el .d88 original "
                         "para reconstruirlo. Pásalo como primer argumento de la herramienta.")
    malas = []
    for r in filas:
        fb = _ORIGINAL["archivos"].get(r["Archivo"].rsplit(".", 1)[0])
        ini, n = int(r["Off_BAS"]), int(r["Bytes"])
        raw = fb[ini:ini + n] if fb is not None else b""
        if len(raw) != n or hash_texto(raw) != r["Hash"]:
            malas.append(r["ID"])
            continue
        r["Hex"] = raw.hex()
    if malas:
        raise SystemExit(f"El .d88 indicado no es el original que corresponde a este TSV: {len(malas)} cadenas "
                         f"no coinciden con su Hash (p. ej. {malas[:5]}). Usa el NNM.d88 original sin modificar.")


def publicar(d88_path, entrada, salida):
    """Escribe en `salida` el inventario de `entrada` sin Hex/Raw/Normalizado y con Hash."""
    usar_original(d88_path)
    _cols, filas = leer_tsv(entrada)
    for r in filas:
        raw = bytes.fromhex(r["Hex"])
        fb = _ORIGINAL["archivos"].get(r["Archivo"].rsplit(".", 1)[0], b"")
        ini = int(r["Off_BAS"])
        if fb[ini:ini + len(raw)] != raw:
            raise SystemExit(f"{r['ID']}: el texto del TSV no coincide con el .d88 indicado")
        r["Hash"] = hash_texto(raw)
    escribir_tsv(salida, COLUMNAS_PUBLICAS, filas)
    print(f"{len(filas)} filas -> {salida} (sin texto original; con Hash)")


def escribir_tsv(path, cols, rows):
    with open(path, "w", encoding="utf-8", newline="") as fo:
        fo.write("\t".join(cols) + "\n")
        for r in rows:
            fo.write("\t".join(str(r.get(c, "")) for c in cols) + "\n")


# ---------------------------------------------------------------- posición en pantalla de cada texto
def forma_de(body, st, prev_b, next_b):
    """Cómo se usa la cadena que empieza en body[st]: ASIGNA_<var>$ (X$="..."), PRINT, CONCAT o ''."""
    before = body[:st - 1]
    if len(before) >= 3 and before[-2] == 0x24 and before[-1] == TOK_EQ:
        k = j = len(before) - 2                           # posición del '$'
        while j > 0 and es_alnum(before[j - 1]):
            j -= 1
        return "ASIGNA_" + before[j:k].decode("ascii", "replace") + "$"
    if before.rstrip(b" ")[-1:] == bytes([TOK_PRINT]):
        return "PRINT"
    if prev_b == TOK_PLUS or next_b == TOK_PLUS:
        return "CONCAT"
    return ""


def ancho_en(width_state, li, st):
    """Columnas de la pantalla (WIDTH) vigentes al llegar a la cadena que empieza en body[st] de la línea li."""
    w0, wl = width_state[li]
    antes = [w for p_, w in wl if p_ < st]
    return antes[-1] if antes else w0


def locate_heredado(lines, li):
    """(columna, fila) del último LOCATE de la línea anterior si después no imprime ni llama a nada; None si no."""
    if li == 0:
        return None
    pb = lines[li - 1][3]
    pc, pp = last_locate_pos(pb, len(pb))
    if pc is None or ({TOK_PRINT, TOK_GOSUB, TOK_INPUT} & tokens_outside(pb[pp:])):
        return None
    xy = locate_xy(pb, pp)
    return pc, (xy[1] if xy else None)


def layout_typewriter(lines, li, ldict, width_state, st, raw):
    """Posición de X$="texto" cuando le sigue un GOSUB a una rutina 'máquina de escribir'.
    Devuelve (campos, notas) o None si no es ese caso."""
    body = lines[li][3]
    cands = [(body, p_, t_) for p_, t_ in gosub_positions(body, st + len(raw) + 1)]
    if li + 1 < len(lines):                                  # el GOSUB puede estar en la línea siguiente
        nb = lines[li + 1][3]
        cands += [(nb, p_, t_) for p_, t_ in gosub_positions(nb)]
    info = None
    for cb, cp, tgt in cands:
        info = typewriter_info(ldict, tgt)
        if info:
            loc, at_ = last_locate_pos(cb, cp)
            xy_ = locate_xy(cb, at_) if loc is not None else None
            ly = xy_[1] if xy_ else None
            break
    if not info:
        return None
    indent, assumed, uses_chr = info
    notas = []
    if loc is None:
        h = locate_heredado(lines, li)
        if h:
            loc, ly = h
            notas.append("COL_HEREDADA")
    ancho = ancho_en(width_state, li, st)
    start = indent + (loc or 0)
    filas = max(1, -(-(start + len(raw)) // ancho))
    cols_max = filas * ancho - start
    if loc is not None and ly is not None and filas == 1:
        # (a) el siguiente LOCATE de la MISMA fila tras el GOSUB (p.ej. donde se escribirá la respuesta)
        nx = first_locate_after(cb, cp + 1)
        if nx is None and cb is body and li + 1 < len(lines):
            nx = first_locate_after(lines[li + 1][3], 0)
        if nx and nx[1] == ly and nx[0] > start:
            cols_max = min(cols_max, nx[0] - start)
            notas.append("LIMITE_LOCATE_SIGUIENTE")
        # (b) el juego borra el mensaje imprimiendo N espacios en el mismo LOCATE: solo se borran N columnas
        for k2, st2, raw2 in extract_texts(cb):
            if k2 != "STR" or st2 <= cp or not raw2 or raw2.strip(b" "):
                continue
            g2 = gosub_positions(cb, st2 + len(raw2) + 1)
            if not g2:
                continue
            c2, a2 = last_locate_pos(cb, g2[0][0])
            xy2 = locate_xy(cb, a2) if a2 is not None else None
            if c2 == loc and xy2 and xy2[1] == ly:
                cols_max = min(cols_max, len(raw2))
                notas.append("LIMITE_BORRADO")
                break
    if assumed and loc is None:
        notas.append("SANGRIA_SUPUESTA_0")
    if uses_chr:
        notas.append("RUTINA_CON_CHR$")
    return ({"Rutina": tgt, "Indent": indent, "Col_ini": "" if loc is None else loc, "Ancho": ancho,
             "Filas_orig": filas, "Cols_max": cols_max}, notas)


def layout_print(lines, li, width_state, st, raw):
    """Posición de PRINT "texto" fuera de un IF. Devuelve (campos, notas) o None si la columna no se conoce."""
    body = lines[li][3]
    pr_i = len(body[:st - 1].rstrip(b" ")) - 1                # posición del token PRINT
    loc, at = last_locate_pos(body, pr_i)
    y, notas = None, []
    if loc is not None and 0x22 not in body[at:st - 1]:
        xy = locate_xy(body, at)
        y = xy[1] if xy else None
    else:
        loc = None
        h = locate_heredado(lines, li)
        if h:
            loc, y = h
            notas.append("COL_HEREDADA")
        if loc is None and cursor_en_columna_0(lines, li, pr_i):
            loc = 0
            notas.append("COL_FILA_NUEVA")
    if loc is None:
        return None
    ancho = ancho_en(width_state, li, st)
    cols_max = ancho - loc
    nx = first_locate_after(body, st + len(raw) + 1)
    if nx is None and li + 1 < len(lines):
        nx = first_locate_after(lines[li + 1][3], 0)
    if nx and y is not None and nx[1] == y and nx[0] > loc:   # el siguiente LOCATE de la misma fila
        cols_max = min(cols_max, nx[0] - loc)
        notas.append("LIMITE_LOCATE_SIGUIENTE")
    return {"Col_ini": loc, "Filas_orig": 1, "Ancho": ancho, "Cols_max": cols_max}, notas


# ---------------------------------------------------------------- inventario
COLUMNAS = ["ID", "Archivo", "Linea", "Tipo", "Idx", "Clase", "Traducir", "Off_BAS", "Off_D88",
            "Cruza_sector", "Bytes", "Hex", "Raw", "Normalizado", "Linea_bytes", "Holgura_255",
            "N_str_linea", "Byte_previo", "Byte_sig", "Forma", "Uso", "En_IF", "Rutina", "Indent", "Col_ini", "Ancho",
            "Filas_orig", "Cols_max", "Controles", "Repeticiones",
            "Notas", "Traduccion"]


COLUMNAS_PUBLICAS = [c for c in COLUMNAS if c not in ("Hex", "Raw", "Normalizado")]
COLUMNAS_PUBLICAS.insert(COLUMNAS_PUBLICAS.index("Bytes") + 1, "Hash")


def inventariar_programa(d88, f):
    """Filas del inventario de un .BAS. Devuelve (filas, fila_de_archivo, comprobados, discrepancias)."""
    data = f["bytes"]
    lines, end_ptr = lines_of(data)
    fin = (end_ptr + 2) if end_ptr is not None else None
    cap = len(f["chain"]) * CLUSTER_BYTES
    file_row = [f["name"] + ".BAS", hex(f["attr"]), len(f["chain"]), len(data), len(lines),
                "" if fin is None else fin, "" if fin is None else len(data) - fin,
                "" if fin is None else cap - fin]
    ldict = {l[1]: l[3] for l in lines}
    width_state, cur_w = [], SCREEN_COLS            # (ancho al empezar la línea, [(pos, ancho)])
    for l in lines:
        ws = widths_in(l[3])
        width_state.append((cur_w, ws))
        if ws:
            cur_w = ws[-1][1]
    rows, checked, mismatches = [], 0, 0
    for li, (lpos, lnum, boff, body, nxt) in enumerate(lines):
        texts = extract_texts(body)
        n_str = sum(1 for k, _, _ in texts if k == "STR")
        in_if = bool({TOK_IF, TOK_ELSE} & tokens_outside(body))
        idx = 0
        for kind, st, raw in texts:
            if not has_meaningful_text(raw):
                continue
            foff = boff + st
            doff, cross = d88_range(f, foff, len(raw))
            checked += 1
            mismatches += d88_read(d88, f, foff, len(raw)) != raw
            prev_b = body[st - 2] if kind == "STR" and st - 2 >= 0 else None
            nxt_i = st + len(raw) + 1
            next_b = body[nxt_i] if kind == "STR" and nxt_i < len(body) else None
            direct = decode_pc88(raw)
            forma = forma_de(body, st, prev_b, next_b) if kind == "STR" else ""
            row = {
                "ID": f"{f['name']}:{lnum}:{idx}", "Archivo": f["name"] + ".BAS",
                "Linea": lnum, "Tipo": kind, "Idx": idx, "Clase": classify(kind, raw),
                "Off_BAS": foff, "Off_D88": f"0x{doff:X}", "Cruza_sector": "S" if cross else "",
                "Bytes": len(raw), "Hex": raw.hex(), "Raw": direct,
                "Normalizado": unicodedata.normalize("NFKC", direct),
                "Linea_bytes": len(body), "Holgura_255": MAX_LINE_HYP - len(body),
                "N_str_linea": n_str, "Byte_previo": hexb(prev_b), "Byte_sig": hexb(next_b),
                "Forma": forma, "Uso": string_role(body, st) if kind == "STR" else "",
                "En_IF": "S" if in_if else "",
                "Controles": " ".join(sorted(set(re.findall(r"<[0-9A-F]{2}>", direct)))),
            }
            if forma.startswith("ASIGNA_") and forma[7:-1] in VARS_CLAVE and not row["Uso"]:
                row["Uso"] = "CLAVE"                  # palabra clave que el jugador teclea (se busca con INSTR)
            lay = None
            if forma == "ASIGNA_A$":
                lay = layout_typewriter(lines, li, ldict, width_state, st, raw)
            elif forma == "PRINT" and not in_if:
                lay = layout_print(lines, li, width_state, st, raw)
            row["_notas"] = ""
            if lay:
                row.update(lay[0])
                row["_notas"] = ",".join(lay[1])
            rows.append(row)
            idx += 1
    return rows, file_row, checked, mismatches


def clasificar(rows, previas):
    """Rellena Traducir, Repeticiones y Notas, y recupera las traducciones previas cuyo texto no cambió.
    Devuelve (conservadas, obsoletas)."""
    dup = Counter(r["Hex"] for r in rows if r["Clase"] == "TEXTO_JP" and r["Tipo"] == "STR")
    conservadas, obsoletas = 0, []
    for r in rows:
        pv = previas.get(r["ID"])
        if pv and pv[0] == r["Hex"]:
            r["Traduccion"] = pv[1]
            conservadas += 1
        elif pv:
            obsoletas.append(r["ID"])
        jp = r["Clase"] == "TEXTO_JP" and r["Tipo"] == "STR"
        if r["Tipo"] == "STR" and r["Uso"] == "CLAVE":
            r["Traducir"] = "K"                      # palabra clave: MAYÚSCULAS ASCII sin espacios (ver palabras.py)
        elif r["Tipo"] == "STR" and r["Uso"] in LOGICA:
            r["Traducir"] = "L"                      # el juego la compara con lo que teclea el jugador
        elif jp:
            r["Traducir"] = "S"
        elif (r["Tipo"] == "STR" and r["Clase"] == "ASCII_TEXTO" and r["Forma"] not in ("ASIGNA_G$", "ASIGNA_NA$")
              and r["Uso"] != "ARCHIVO"
              and not re.fullmatch(r"[0-9A-Fa-f]{6,}", r["Raw"])):
            r["Traducir"] = "E"                      # texto ya en inglés: decides tú si se traduce
        else:
            r["Traducir"] = "N"
        r["Repeticiones"] = dup[r["Hex"]] if jp else ""
        notes = []
        if jp and r["Raw"] != r["Raw"].strip():
            notes.append("ESPACIO_BORDE")
        if r["Controles"]:
            notes.append("CTRL")
        if r["En_IF"]:
            notes.append("EN_IF")
        if r["Cruza_sector"]:
            notes.append("CRUZA_SECTOR")
        notes += [x for x in r["_notas"].split(",") if x]
        r["Notas"] = ",".join(notes)
    return conservadas, obsoletas


def traducciones_previas(path):
    """{ID: (Hex, Traduccion)} del TSV que ya existe, y copia .bak antes de reescribirlo."""
    previas = {pr["ID"]: (pr["Hex"], pr["Traduccion"]) for pr in leer_tsv(path)[1]
               if (pr.get("Traduccion") or "").strip()}
    if previas:
        shutil.copy(path, path + ".bak")
    return previas


def main():
    argv = sys.argv[1:]
    nombre_tsv = "inventario_cadenas.tsv"
    if "--nombre" in argv:                          # --nombre traduccion.tsv: refresca ESE fichero conservando lo traducido
        k = argv.index("--nombre")
        nombre_tsv = argv[k + 1]
        del argv[k:k + 2]
    if "--publicar" in argv:                        # --publicar entrada.tsv salida.tsv
        k = argv.index("--publicar")
        d88_ = [a for a in argv[:k] if not a.startswith("--")]
        if not d88_ or len(argv) < k + 3:
            raise SystemExit(__doc__)
        publicar(d88_[0], argv[k + 1], argv[k + 2])
        return
    args = [a for a in argv if not a.startswith("--")]
    if not args:
        raise SystemExit(__doc__)
    usar_original(args[0])
    out_dir = args[1] if len(args) > 1 else "work_dump/text"
    os.makedirs(out_dir, exist_ok=True)

    d88, secmap = load_d88(args[0])
    files, free_clusters, _fat = read_filesystem(d88, secmap)
    bas = sorted((f for f in files if f["attr"] & 0x80), key=lambda x: x["name"])
    vars_clave = detectar_vars_clave(b for f in bas for _p, _n, _o, b, _x in lines_of(f["bytes"])[0])
    if vars_clave:
        print("Aventura con palabras clave tecleadas (INSTR texto$,clave$): variables", sorted(v + "$" for v in vars_clave))
    rows, file_rows, checked, mismatches = [], [], 0, 0
    for f in bas:
        r_, fr_, c_, m_ = inventariar_programa(d88, f)
        rows += r_
        file_rows.append(fr_)
        checked += c_
        mismatches += m_

    out_tsv = os.path.join(out_dir, nombre_tsv)
    previas = traducciones_previas(out_tsv) if os.path.exists(out_tsv) and "--limpio" not in sys.argv else {}
    conservadas, obsoletas = clasificar(rows, previas)
    escribir_tsv(out_tsv, COLUMNAS, rows)
    with open(os.path.join(out_dir, "inventario_archivos.tsv"), "w", encoding="utf-8") as fo:
        fo.write("Archivo\tAttr\tClusters\tBytes\tLineas\tFin_programa\tRelleno_tras_fin\t"
                 "Margen_hasta_fin_cluster\n")
        for fr in file_rows:
            fo.write("\t".join(str(x) for x in fr) + "\n")

    huerfanas = sorted(set(previas) - {r["ID"] for r in rows})
    if previas:
        print(f"Traducciones conservadas: {conservadas} de {len(previas)} (copia en {nombre_tsv}.bak)")
        if obsoletas or huerfanas:
            print(f"  [!] NO conservadas: {len(obsoletas)} con el texto original cambiado y {len(huerfanas)} cuyo ID ya no existe: "
                  f"{(obsoletas + huerfanas)[:8]}")
    print(f"Archivos BAS: {len(bas)} | filas: {len(rows)} | clusters libres en FAT: {free_clusters}")
    print("Por clase:", dict(Counter(r["Clase"] for r in rows)))
    print(f"Validación offsets .d88: {checked - mismatches}/{checked} coinciden")
    print(f"Cruzan sector: {sum(1 for r in rows if r['Cruza_sector'])}")
    print(f" -> {out_dir}/{nombre_tsv}\n -> {out_dir}/inventario_archivos.tsv")


if __name__ == "__main__":
    main()
