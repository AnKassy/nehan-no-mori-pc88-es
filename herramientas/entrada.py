#!/usr/bin/env python3
"""Lógica de entrada del jugador (INPUT, INPUT$, INSTR, comparaciones) y cadena de contraseñas
(keywords) entre programas.

Uso: python3 entrada.py NNM.d88 [directorio_salida]
Genera inventario_entrada.tsv (una fila por línea de programa con lógica de entrada) e imprime
la cadena de contraseñas: qué programa muestra cada una y dónde se comprueba.

También es la biblioteca de contraseñas que usa construir.py (descubrir_enlaces, enc_int, decode_keyword).
"""
import os
import re
import sys
from collections import Counter

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import inventario as I  # noqa: E402
import reinyectar as R  # noqa: E402

# nombres de token SOLO para mostrar líneas legibles (show); no se usan para analizar
NAMES = {
    0x81: "END", 0x82: "FOR", 0x83: "NEXT", 0x84: "DATA", 0x85: "INPUT", 0x87: "READ",
    0x89: "GOTO", 0x8A: "RUN", 0x8B: "IF", 0x8C: "RESTORE", 0x8D: "GOSUB", 0x8E: "RETURN",
    0x91: "PRINT", 0x95: "ON", 0x98: "POKE", 0x9F: "ELSE", 0xDC: "TO", 0xDD: "THEN",
    0xDE: "SPC(", 0xE8: "INSTR", 0xD7: "BEEP", 0xD6: "LOCATE", 0x9E: "WIDTH",
    0xF0: ">", 0xF1: "=", 0xF2: "<", 0xF3: "+", 0xF4: "-", 0xF5: "*", 0xF6: "/", 0xF7: "^",
    0xF8: "AND", 0xF9: "OR", 0xFA: "XOR", 0xFB: "EQV", 0xFC: "IMP", 0xFD: "MOD", 0xFE: "\\",
}
FUNCS = {0x81: "LEFT$", 0x82: "RIGHT$", 0x83: "MID$", 0x88: "RND", 0x85: "INT", 0x92: "LEN",
         0x93: "STR$", 0x94: "VAL", 0x95: "ASC", 0x96: "CHR$", 0x9A: "HEX$"}

# bytes que identifican las funciones de la rutina que COMPRUEBA la contraseña (ASC, MID$, LEN)
FF_ASC, FF_MID, FF_LEN, FF_CHR = b"\xff\x95", b"\xff\x83", b"\xff\x92", b"\xff\x96"


def show(b, width=60):
    """Línea tokenizada en texto legible (solo para inspección)."""
    out, i = [], 0
    while i < len(b):
        c = b[i]
        if c == 0x22:
            j = I.skip_string(b, i) - 1
            out.append('"' + I.decode_pc88(b[i + 1:j])[:width] + '"')
            i = j + 1
        elif c in I.OPERANDS:
            n = I.OPERANDS[c]
            out.append(str(int.from_bytes(b[i + 1:i + 1 + n], "little")))
            i += 1 + n
        elif c == 0xFF and i + 1 < len(b):
            out.append(FUNCS.get(b[i + 1], f"FF{b[i + 1]:02X}"))
            i += 2
        elif 0x11 <= c <= 0x1A:
            out.append(str(c - 0x11))
            i += 1
        elif c in NAMES:
            out.append(NAMES[c])
            i += 1
        elif 0x20 < c < 0x7F:
            out.append(chr(c))
            i += 1
        elif c == 0x20:
            i += 1
        else:
            out.append(f"{c:02X}")
            i += 1
    return " ".join(out)


# ------------------------------------------------------------------ contraseñas entre programas
def enc_int(n):
    """Constante entera tokenizada como la escribe N88-BASIC."""
    if n <= 9:
        return bytes([0x11 + n])
    if n < 256:
        return bytes([0x0F, n])
    return b"\x1c" + n.to_bytes(2, "little")


def decode_keyword(nums):
    """Fórmula del juego: CHR$(A - I - (I MOD 2)) con I desde 1."""
    return bytes((a - i - (i % 2)) & 0xFF for i, a in enumerate(nums, 1))


def encode_keyword(palabra):
    """Inverso de decode_keyword: los números del DATA para una palabra ASCII."""
    return [ord(c) + i + (i % 2) for i, c in enumerate(palabra, 1)]


def descubrir_enlaces(progs):
    """Programas que muestran una contraseña con READ + CHR$(A-I-(I MOD 2)) y dónde se comprueba su suma.
    progs: {nombre: {"lines": [(num, cuerpo)]}} (lo que devuelve reinyectar.load_all)."""
    enlaces = {}
    for name, p in progs.items():
        lines = p["lines"]
        for idx, (num, body) in enumerate(lines):
            if not (0x87 in I.tokens_outside(body) and FF_CHR in body):
                continue
            m = re.search(rb"\xdc\x20?", body)
            nn = I.number_at(body, m.end()) if m else None
            if not nn:
                continue
            n = nn[0]
            found = None
            for back in range(idx, max(-1, idx - 40), -1):
                texts = [t for t in I.extract_texts(lines[back][1]) if I.has_meaningful_text(t[2])]
                for ti, (k, st, raw) in enumerate(texts):
                    if k == "DATA":
                        nums = [int(x) for x in raw.decode("ascii", "replace").replace(" ", "").split(",")
                                if x.strip().lstrip("-").isdigit()]
                        if len(nums) == n:
                            found = (lines[back][0], ti, nums)
                            break
                if found:
                    break
            if not found:
                continue
            data_line, data_idx, nums = found
            old_sum = sum(nums)
            pat = b"\xf2\xf0" + enc_int(old_sum)         # '<>' seguido de la constante: IF x <> suma
            dest = [(n2, l2) for n2, p2 in progs.items() for l2, b2 in p2["lines"] if b2.count(pat) == 1]
            enlaces[name] = {
                "read_line": num, "data_line": data_line, "data_idx": data_idx, "n": n, "nums": nums,
                "old_word": decode_keyword(nums), "old_sum": old_sum, "pat": pat, "dest": dest,
                "loop_old": body[m.start():nn[1]], "loop_prefix": body[m.start():m.end()],
            }
    return enlaces


# ------------------------------------------------------------------ inventario de entrada
def tipos_de_entrada(body):
    """Tipos de lógica de entrada que contiene una línea (INPUT, INSTR, COMPARA, ...)."""
    tipos, toks = [], list(I.scan(body))
    for pos, c in toks:
        if c == I.TOK_INPUT:
            nxt = body[pos + 1] if pos + 1 < len(body) else 0
            tipos.append("INPUT$" if nxt == 0x24 else "INPUT")
        elif c == 0xE8 and pos + 1 < len(body) and body[pos + 1] == 0x28:
            tipos.append("INSTR")
    for k, st, _raw in I.extract_texts(body):
        if k == "STR":
            role = I.string_role(body, st)
            if role in ("COMPARA", "PROMPT_INPUT"):
                tipos.append(role)
    # rutina que comprueba la contraseña: suma ASC(MID$(..)) con LEN y sin INPUT
    if FF_ASC in body and FF_MID in body and FF_LEN in body and not any(c == I.TOK_INPUT for _, c in toks):
        tipos.append("KW_SUMA")
    return tipos


def main():
    if len(sys.argv) < 2:
        raise SystemExit(__doc__)
    out_dir = sys.argv[2] if len(sys.argv) > 2 else "work_dump/text"
    os.makedirs(out_dir, exist_ok=True)
    progs = R.load_all(sys.argv[1])[4]

    rows, counts = [], Counter()
    for name, p in sorted(progs.items()):
        for num, body in p["lines"]:
            tipos = tipos_de_entrada(body)
            if tipos:
                kinds = sorted(set(tipos))
                counts.update(kinds)
                rows.append((name + ".BAS", num, ",".join(kinds), show(body)))
    with open(os.path.join(out_dir, "inventario_entrada.tsv"), "w", encoding="utf-8") as fo:
        fo.write("Archivo\tLinea\tTipos\tLinea_decodificada\n")
        for r in rows:
            fo.write("\t".join(str(x) for x in r) + "\n")
    print(f"Líneas con lógica de entrada: {len(rows)} | por tipo: {dict(counts)}")

    print("\nCadena de contraseñas (keywords):")
    for name, en in sorted(descubrir_enlaces(progs).items()):
        donde = ", ".join(f"{n}:{l}" for n, l in en["dest"]) or "ninguna"
        print(f"  {name}:{en['data_line']} DATA {en['nums']} -> «{I.decode_pc88(en['old_word'])}»  "
              f"suma={en['old_sum']}  comprobada en: {donde}")
    print(f" -> {out_dir}/inventario_entrada.tsv")


if __name__ == "__main__":
    main()
