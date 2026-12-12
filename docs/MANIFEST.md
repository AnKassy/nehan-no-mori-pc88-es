# MANIFEST — Traducción al español de «Nehan no Mori» (PC-88)

> Los datos de esta ficha se han extraído de los propios archivos del proyecto, de una
> compilación real y de la ficha de [VNDB](https://vndb.org/v26977).

## 1. Identificación

| Campo | Valor |
|---|---|
| Juego | **Nehan no Mori** (título original 涅槃の森) |
| Otros nombres | 脱出・妖気の樹海 |
| Desarrollador y editor | CSK Research Institute (CSK総合研究所) |
| Lanzamiento | 1983 según VNDB (release r67513); otras fuentes lo sitúan en enero de 1984. |
| Género | Aventura de texto con intérprete de comandos |
| Formato comercial | Comercial (no libre) |
| Código interno | `NNM` (programas `HOT.BAS`, `AOKI-2` … `AOKI-5`) |
| Plataforma | NEC PC-8801, programas en N88-BASIC tokenizado |
| Imagen de disco | `NNM.d88`, 348 848 bytes, 5 programas BASIC |
| Cabecera D88 | nombre vacío, sin protección contra escritura, tipo de medio `0x00` (2D) |
| Región | Japón |
| Versión del original | Sin metadatos de versión en la imagen |
| Idioma destino | Español |
| Fecha del parche | 2026-12-12 (versión y autoría: ver README) |

Las filas de desarrollador, otros nombres, fecha, género y formato **no salen del disco**: proceden de bases de datos
externas (§6) y la fecha tiene fuentes discordantes. La imagen `NNM.d88` es la única fuente de todo lo demás.

### Checksums

SHA-256 del `.d88` original (comprueba que tu imagen es exactamente esta antes de parchear):

```
d17f6ba632489f69633f0d1d899b17cb0064e6bbfaac4e02032a2c335a7f905c  NNM.d88
```

```bash
echo "d17f6ba632489f69633f0d1d899b17cb0064e6bbfaac4e02032a2c335a7f905c  NNM.d88" | sha256sum -c
```

CRC32 del original: `15a31627`.

Salidas de referencia con el TSV actual:

| Archivo | SHA-256 |
|---|---|
| `NNM_es.d88` | `0d4b86bbc46eca9c6ddd8fb8f65ebd2a410e028fe5f193d9ce4940d201924e96` |

CRC32 de `NNM_es.d88`: `5b758087`.

## 2. Codificación de texto

### Lo que usa realmente este proyecto

No hay tabla personalizada: el juego usa **JIS X 0201 estándar**, y el código lo asume así.

- `0x20–0x7E` → ASCII.
- `0xA1–0xDF` → katakana de ancho medio, `U+FF61–U+FF9F` (`decode_pc88` en `inventario.py`; `encode_pc88` en
  `reinyectar.py` es su inverso exacto).
- Cualquier otro byte (`0x80–0x9F`, `0xA0`, `0xE0–0xFF`) **no se interpreta**: se muestra y se reinyecta como escape
  literal `<XX>`.
- `"` no puede aparecer dentro de una cadena BASIC.

Las 1417 posiciones del inventario coinciden con los bytes del `.d88`. Eso valida las posiciones y la lectura del
texto, pero no sustituye una comprobación visual en emulador.

### Texto en español

El PC-88 no tiene tildes ni eñe en este modo de texto, así que el constructor **translitera por defecto**
(`reinyectar.TRANSLIT`):

| Origen | Salida | | Origen | Salida |
|---|---|---|---|---|
| á é í ó ú ü (y mayúsculas) | a e i o u u | | `¿` `¡` | se eliminan |
| ñ / Ñ | n / N | | `“ ” « »` | se eliminan |
| `’` | `'` | | `—` / `…` | `-` / `...` |

Cualquier otro carácter no representable aborta la compilación. `--sin-translit` desactiva la transliteración.
El texto de la traducción usa «espanhol» a mano en lugar de «español» (`HOT:4730:1`).

## 3. Decisiones de traducción

### Qué se traduce (columna `Traducir`)

| Código | Qué es | Filas |
|---|---|---|
| S | texto libre (diálogos, descripciones) | 276 |
| K | palabra clave que teclea el jugador | 63 (AOKI-2: 24, AOKI-3: 21, AOKI-4: 11, AOKI-5: 7) |
| L | lógica: respuestas que el juego compara (`Y`/`N`) | 20 |
| E | texto en inglés | 5 |
| N | no se traduce (comentarios, datos, nombres de archivo) | 1053 |

### Palabras clave (K)

El juego busca cada clave dentro de la frase que teclea el jugador con `INSTR(texto$, clave$)`; el editor de línea
**elimina los espacios** y `INSTR` **distingue mayúsculas**. Por eso las traducciones K (módulo `palabras.py`):

- Solo **A–Z y 0–9, en MAYÚSCULAS**, sin tildes, ñ ni espacios, de 1 a 23 letras; si no, `construir.py` da error.
- Varios sinónimos separados por coma: el primero sustituye a la clave original y los demás se añaden como
  alternativas (`:QK$="…":GOSUB <línea OR>`); si la línea pasara de 255 bytes, se aborta.
- Se usan **raíces** porque la búsqueda es por subcadena. Las claves de menos de 3 letras avisan (falsos positivos).
- `construir.py` añade al editor de línea (línea 120 de `AOKI-2` … `AOKI-5`) una conversión a mayúsculas, para que
  «cuchillo» y «CUCHILLO» valgan igual. `--sin-mayusculas` la desactiva.
- Una clave sin traducir se queda en katakana: el juego sigue funcionando, pero ese comando solo se podría teclear así.

Ejemplos reales: `ｷﾉﾎｺﾗ` → `SANTUARIO`, `ﾇﾏ` → `PANTANO`, `ｲｹ` → `ESTANQUE`, `ﾄﾞｳｸﾂ` → `CUEVA`.

### Lógica (L) y teclas de respuesta

Las respuestas `Y`/`N` (y `y`/`n`) **no se tocan**: el juego las compara literalmente. Si algún día se pasa a `S`/`N`
habría que traducir también el mensaje y la comparación.

### Registro y estilo

- Frases cortas, por el ancho de la pantalla (p. ej. «Explicar el juego?», «Serás embrujado?»).
- `HIT SPACE KEY !` → `PULSA ESPACIO!`.

## 4. Diferencias respecto al original

Resultado de la compilación de referencia: **340 textos aplicados, 173 líneas modificadas, 0 líneas divididas,
0 sectores extra, 0 clústeres nuevos** (533 registros en el `.ips`; el parche de un solo archivo los agrupa en 9395
bloques).

1. **Nada se acorta automáticamente.** Ninguna herramienta recorta texto; se comprueba que cada línea quede en
   ≤ 255 bytes y se aborta si algo desborda donde la posición es conocida.
2. **Se pierden tildes, eñes y signos de apertura** (§2). Es una limitación del hardware.
3. **Las palabras clave pasan a ASCII latino** (§3). Las claves en katakana ya no funcionan.
4. **Ajuste de línea automático**: el constructor inserta espacios para que ninguna palabra se parta en la
   columna 80.
5. **Avisos de la compilación de referencia** (no impiden compilar):
   - `AOKI-3:1540:0` («SI») y `AOKI-3:1560:0` («NO») son claves de 2 letras: coinciden dentro de muchas palabras.
   - `AOKI-4:1060:1`: el original terminaba con 4 espacios y la traducción con 0.
   - Conversión a mayúsculas añadida en la línea 120 de `AOKI-2`, `AOKI-3`, `AOKI-4` y `AOKI-5`.
6. **Alcance**: solo se cubren las cadenas de los 5 programas `.BAS` (1417 filas inventariadas). El texto que
   viniera dentro de código máquina o de gráficos no está inventariado.

## 5. Requisitos, reproducción y formato de datos

**Solo biblioteca estándar de Python; no existe `requirements.txt`.**

- **Python mínimo: 3.7.** Probado con Python 3.12. Los cinco scripts deben estar en el mismo directorio porque se
  importan entre sí (`construir` → `entrada`, `inventario`, `reinyectar`, `palabras`).
- Los comandos para aplicar el parche y reconstruirlo están en el README.

### Comportamiento de `construir.py`

Genera `NNM_es.d88`, `NNM_es.ips`, `NNM_es_informe.tsv` y `NNM_es_traduccion_efectiva.tsv`. Si hay incoherencias
(palabra clave inválida, texto que desborda…) termina con código 1 y no escribe el disco, salvo con `--continuar`.

Otras opciones: `--estado`, `--pendientes pendientes.tsv`, `--solo AOKI-2`, `--margen-der N`, `--sin-wrap`, `--sin-translit`, `--sin-mayusculas`, `--max-line N`.

### Formato de los datos

- **`traduccion.tsv`**: inventario de 1417 cadenas con la columna `Traduccion`. **No contiene el texto original**: en
  lugar de `Hex`/`Raw`/`Normalizado` lleva `Hash` (SHA-256 recortado a 16 caracteres). Las herramientas leen el texto del
  `NNM.d88` original del usuario, comprueban que coincide con `Hash` y se niegan a seguir si el disco no es el correcto.
  `inventario.py --publicar` genera este TSV desde un inventario de trabajo completo.
- **`parche_NNM_es.py`** comprueba CRC32 y SHA-256 del disco de entrada y del de salida (valores en §1).
- **`NNM.d88`**: imagen original; no se modifica y **no se distribuye**.

## 6. Fuentes de los datos externos (§1)

- VNDB: <https://vndb.org/v26977> (título, alias, desarrollador y editor, año 1983, plataforma PC-88, etiquetas y descripción).
- gamepres.org (biblioteca PC-8801, enero de 1984): lista el juego como «脱出・妖気の樹海», de CSK, con fecha de enero de 1984.
