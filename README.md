# Nehan no Mori — traducción al español (NEC PC-8801)

Parche de traducción al español de *Nehan no Mori* (涅槃の森, también conocido como 脱出・妖気の樹海), una aventura de texto con
intérprete de comandos de **CSK Research Institute** para **NEC PC-8801**. Mientras exploras una cueva del monte Fuji
te pierdes en Aokigahara, rodeado de espíritus que quieren hacerte vecino del Mundo de los Demonios, y debes escapar
con fuerza e ingenio tecleando frases libres. El juego es íntegramente japonés. La ficha completa (desarrollador, fecha, formato,
fuentes) está en [`docs/MANIFEST.md`](docs/MANIFEST.md) §1; también en [VNDB](https://vndb.org/v26977).

> **Este repositorio no incluye el juego.** Solo contiene el parche y las herramientas para construirlo.

## Estado

- Versión del parche: **0.1.0**.
- Traducido el texto de los 5 programas BASIC. Lo que no cubre está en [`docs/MANIFEST.md`](docs/MANIFEST.md) §4.
- Probado en el emulador **QUASI88**.

<img width="640" height="400" alt="NNM_es0000" src="https://github.com/user-attachments/assets/63be108b-c96e-4e85-bdca-e179e7a76b58" />
<img width="640" height="400" alt="NNM_es0005" src="https://github.com/user-attachments/assets/b4200950-9bb2-44e0-8bba-4090598020ad" />
<img width="640" height="400" alt="NNM_es0006" src="https://github.com/user-attachments/assets/fe290aa9-f01c-492d-87c2-f416451cca11" />
<img width="640" height="400" alt="NNM_es0009" src="https://github.com/user-attachments/assets/2f5a1916-296f-4470-8255-c8c674f66573" />

## Cómo usarlo

Necesitas Python **3.7 o superior** (solo biblioteca estándar) y tu `NNM.d88` **original, sin modificar**
(los SHA-256 esperados, de entrada y de salida, están en [`docs/MANIFEST.md`](docs/MANIFEST.md) §1).

```bash
python3 parche_NNM_es.py NNM.d88                # crea NNM_es.d88 junto al original
python3 parche_NNM_es.py NNM.d88 salida.d88     # o con el nombre que elijas
python3 parche_NNM_es.py --info                 # muestra qué hace el parche y el disco esperado
```

El original nunca se modifica. Si el disco no es el esperado, el script se detiene y no escribe nada.

Abre `NNM_es.d88` en un emulador de PC-8801 como **QUASI88** (hacen falta las ROM del sistema, que no se
distribuyen aquí).

También hay un parche .ips en Releases. Aplícalo solo sobre el .d88 original, con Flips, Rom Patcher JS o tu herramienta habitual.

## Cosas que debes saber al jugar

- **Escribes frases libres** de hasta 23 caracteres. El juego elimina los espacios y busca cada palabra clave *dentro*
  de la frase, así que «quiero ir al santuario» y «SANTUARIO» valen igual. Las palabras clave están en español, sin
  tildes ni eñes, y se aceptan en **mayúsculas y minúsculas** (el parche añade al editor una conversión a mayúsculas).
- **La palabra debe coincidir.** Se admite dentro de una frase, pero tiene que estar escrita tal cual: `CUCHILLO` vale y
  `CUCHILLA` no. Algunas acciones tienen sinónimos, y el juego acepta cualquiera de ellos.
- **Respuestas `Y`/`N`.** No cambian: el juego las compara letra a letra.
- **Los comandos en katakana del original ya no funcionan:** usa las palabras en español.
- **Sin tildes ni eñes.** El PC-8801 no las tiene en este modo de texto, así que se transliteran al construir.
  Es una limitación del hardware, no de la traducción (tabla en [`docs/MANIFEST.md`](docs/MANIFEST.md) §2).
- **¿Atascado?** [`docs/GUIA_JUEGO.md`](docs/GUIA_JUEGO.md) es una solución paso a paso (con spoilers).

## Para traductores: reconstruir el parche

Las herramientas están en `herramientas/`. Los cinco scripts y `traduccion.tsv` deben quedarse juntos en esa
carpeta, y tu `NNM.d88` original tiene que estar también ahí:

```bash
cd herramientas
cp /ruta/a/tu/NNM.d88 .          # tu copia original
python3 construir.py NNM.d88 --traduccion traduccion.tsv --out NNM_es.d88
```

Genera `NNM_es.d88`, `NNM_es.ips`, un informe y la traducción efectiva. Si algo no cuadra termina con error y no
escribe el disco (detalles y opciones en [`docs/MANIFEST.md`](docs/MANIFEST.md) §5).

`traduccion.tsv` **no contiene el texto original**, sino una huella (`Hash`) de cada cadena: las herramientas leen
el texto de tu `NNM.d88`.

## Contenido del repositorio

| Archivo | Para qué sirve |
|---|---|
| `parche_NNM_es.py` | Parche de un solo archivo para usuarios finales |
| `herramientas/construir.py` | Punto de entrada: orquesta las demás herramientas |
| `herramientas/inventario.py`, `reinyectar.py`, `entrada.py` | Lectura del disco y las cadenas; reinyección del texto e IPS; lógica de entrada |
| `herramientas/palabras.py` | Palabras clave que teclea el jugador: validación, sinónimos y conversión a mayúsculas |
| `herramientas/traduccion.tsv` | Datos de la traducción; formato en [`docs/MANIFEST.md`](docs/MANIFEST.md) §5 |
| [`docs/MANIFEST.md`](docs/MANIFEST.md) | Datos técnicos: ficha del juego, hashes, codificación, decisiones |
| [`docs/GUIA_JUEGO.md`](docs/GUIA_JUEGO.md) | Solución del juego (spoilers) |
| [`LICENSE`](LICENSE) | Licencia MIT |

## Créditos

- **Juego original:** CSK Research Institute. Todos los derechos del juego pertenecen a sus titulares.
- **Traducción y herramientas:** AnKassy Localization.

## Aviso legal y licencia

Este es un proyecto de aficionados, sin ánimo de lucro y sin vinculación con los titulares del juego original.
No se distribuye el juego ni ningún disco; el parche solo funciona sobre una copia que ya poseas.

Las herramientas y la traducción se publican bajo la licencia indicada en [`LICENSE`](LICENSE).
