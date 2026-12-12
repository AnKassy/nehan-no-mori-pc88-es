# Guía de juego: Nehan no Mori (versión en español)

> ⚠️ **Contiene spoilers:** solución completa, todas las palabras clave y todos los finales.
>
> 🔎 Esta guía se ha elaborado leyendo el código BASIC de los cinco programas del disco (`NNM.d88`).

## 1. Datos rápidos

- **Historia:** entras en una cueva prohibida del monte Fuji, las rocas ceden y sales a Aokigahara.
- **Estructura:** una introducción (`HOT`) y 4 escenas cortas, una por programa (`AOKI-2` a `AOKI-5`).
- **Finales:** 1 bueno y 6 muertes. No hay puntuación, tiempo límite, azar ni objetos que se gasten.
- **Sin guardado:** cada programa empieza con las variables a cero y no se arrastra nada de una escena a otra.
- **Al morir:** aparece «QUE LASTIMA! ES EL FIN!!» y «Intentar de nuevo? (Y/N)». El juego no se reinicia solo:
  `Y` te pide rebobinar la cinta y cargarlo desde el principio; `N` termina el programa.

## 2. Cómo se teclea

- Escribe una frase libre de **23 caracteres como máximo** y pulsa Enter.
- El juego **quita los espacios** y busca cada palabra clave *dentro* de la frase. `QUIERO CORRER` cuenta como `CORRER`.
- Las palabras deben escribirse tal como figuran en esta guía: `ESCONDERSE` vale, `ME ESCONDO` no.
- Se admiten mayúsculas y minúsculas. **No uses tildes ni eñes.**
- Si una frase contiene dos palabras clave, gana la que el programa comprueba primero. Lo más seguro es escribir una sola.
- Las preguntas de tipo `Y`/`N` (explicación inicial y reintentar) se responden con `Y` o `N`.

## 3. Mapa del juego

| Escena | Programa | Qué pasa | Cómo se resuelve |
|---|---|---|---|
| Introducción | `HOT` | La cueva, el derrumbe y la explicación de los objetos | — |
| 1 | `AOKI-2` | Avispas, santuario, parálisis, araña y jabalí | Elegir bien dónde esconderse |
| 2 | `AOKI-3` | Mano bajo tierra, fantasma suicida y chica sospechosa | Cuchillo, ofrendas, entierro y espejo |
| 3 | `AOKI-4` | Lluvia de piedras, suelo que te atrapa y oscuridad | Mochila, cuerda con piedra y espíritu guardián |
| 4 | `AOKI-5` | Tu doble, la estatua de Jizou y la salida | Sutra, hierba, ofrenda y cordel |

## 4. Objetos

| Objeto | Palabra | Uso |
|---|---|---|
| Encendedor | `ENCENDEDOR` | Escena 1: quemar la araña |
| Cuchillo | `CUCHILLO` | Escena 2: soltarte de la mano |
| Dinero o cartera | `DINERO`, `BILLETERA` | Escena 2: primera ofrenda al fantasma |
| Cigarros | `CIGARROS` | Escena 2: ofrenda opcional |
| Sake | `SAKE` | Escena 2: ofrenda obligatoria |
| Espejo | `ESPEJO` | Escena 2: comprobar el reflejo de la chica |
| Mochila | `MOCHILA` | Escena 3: cubrirte de las piedras |
| Cuerda | `CUERDA` | Escena 3: lanzarla al árbol. Escena 4: poder piramidal |
| Piedra | `PIEDRA` | Escena 3: lastre para la cuerda |
| Rama | `RAMA` | Escena 3: opción fallida |
| Manju | `MANJU` | Escena 4: ofrenda a Jizou |
| Cordel | `CORDEL` | Escena 4: poder piramidal |
| Cantimplora, linterna | — | No se usan nunca |

La lista de objetos de la introducción en español es «Cantimplora, cuerda, manju, sake, cuchillo, dinero, espejo,
encendedor y otros». Respecto al original, añade el dinero y omite la linterna, los cigarros, el cordel y las castañas.
Los cigarros y el cordel funcionan aunque no aparezcan en ella.

## 5. Solución paso a paso

Entre paréntesis figuran las alternativas que también valen.

### Escena 1: el enjambre (`AOKI-2`)

1. Las avispas te atacan: `HUIR` (`ESCONDERSE`).
2. Elige dónde esconderte: **`SANTUARIO`**. Si eliges `ARBOL` antes, te pican y vuelves a elegir.
3. Quedas paralizado y solo puedes mover la boca: `LENGUA` (`MORDER`, `GRITAR`, `ABAJO`, `VOZ ALTA`).
4. Una araña te ata: `ENCENDEDOR`.
5. Llega un jabalí furioso: `OCULTARSE` (`ESCAPAR`). **No escribas `LUCHAR`.**
6. Elige escondite otra vez: **`ARBOL`**. El jabalí se va y pasas a la escena 2.

### Escena 2: el fantasma del suicida (`AOKI-3`)

1. Una mano sale del suelo: `CUCHILLO`.
2. Entre bolas de fuego y niebla aparece un fantasma. Pregúntale: `PORQUE` (`COMO`, `MOTIVO`, `CAUSA DE MUERTE`,
   `SUICIDIO`, `EXPLICACION`, `MURIO`).
3. Culpa a los prestamistas. Ofrécele `DINERO` (`BILLETERA`).
4. Se calma, pero la niebla sigue: `SAKE`. Antes puedes ofrecerle `CIGARROS` (opcional).
5. Lleva cinco años colgado y quiere descansar: `DESCOLGAR` (`QUITAR`). Este paso se puede saltar.
6. `ENTERRAR` (`ENTIERRO`, `HOYO`, `SEPULTAR`). La niebla se disipa.
7. Aparece una chica: «¿La sigues? (Sí/No)». Responde solo **`NO`**.
8. Compruébala con `ESPEJO`: no tiene reflejo, es un fantasma errante y estalla.

### Escena 3: las piedras (`AOKI-4`)

En esta escena no se puede morir.

1. Llueven piedras: `RESGUARDAR` (`ESQUIVAR`, `PROTEGER`).
2. ¿Con qué?: `MOCHILA`.
3. Se te hunden los pies: `CUERDA`.
4. No llega al árbol: `PIEDRA`, para atarla a la cuerda. Con `RAMA`, la rama se rompe y vuelves a intentarlo.
5. Todo se oscurece y te falta el aire: `ESPIRITU GUARDIAN`. Si fallas, el juego va dando pistas.

### Escena 4: la salida (`AOKI-5`)

1. Tu doble amenaza con borrarte: `SUTRA CORAZON`. Al tercer fallo, el juego te da la respuesta.
2. El guardián te manda buscar una estatua de Jizou. ¿Dónde?: **`HIERBA`**. Con `ARBOL` o `SOMBRA` mueres.
3. Ofrenda: `MANJU`.
4. Poder piramidal: `CORDEL` (`CUERDA`). Sales a la carretera y termina el juego.

## 6. Finales

### Final bueno

Escapas a la carretera (`AOKI-5`, línea 1420). Aparecen «Saliste a la carretera», un cartel animado con
«FELICIDADES! ESCAPASTE CON EXITO!!» y la pregunta «Intentar de nuevo? (Y/N)».

### Muertes

| # | Escena | Cómo se llega | Qué ocurre |
|---|---|---|---|
| 1 | 1 | Ante las avispas: `CORRER` o `SPRINTAR` | Te metes sin salida en el mundo demoníaco |
| 2 | 1 | Escondite: `PANTANO`, `ESTANQUE` o `CHARCA` | Las sanguijuelas te desangran |
| 3 | 1 | Escondite: `CUEVA` | La cueva se derrumba |
| 4 | 1 | Ante el jabalí: `LUCHAR` | El jabalí te mata |
| 5 | 2 | Ante la chica: `SI` | Es un fantasma que te arrastra al infierno |
| 6 | 4 | Al buscar a Jizou: `ARBOL` o `SOMBRA` | Es el nido de un espíritu errante, que te mata |

## 7. Trampas y detalles

### Trampas con las palabras

- **«SI» dentro de otra frase:** `SI` se comprueba antes que `NO`. «No, así no» contiene «SI» y te mata.
- **«Árbol hueco»:** contiene `ARBOL` y cuenta como árbol. Para el tronco hueco, la palabra es `TRONCO`.
- **«Árbol» y «tronco» juntos:** gana `TRONCO`.
- **«Sutra del Corazón»:** el «del» impide que coincida. Escribe `SUTRA CORAZON`.
- **`ARBOL` cambia según la escena:** es la salida en la escena 1 y una muerte en la escena 4.

### Errores sin castigo

Estas respuestas, igual que cualquier palabra no reconocida, no tienen consecuencias graves:

- Ante las avispas, `TUMBARSE`, `CAERSE` o `SENTARSE`: te pican.
- Al esconderte, `TRONCO`, `MALEZA`, `MATORRAL`, `HIERBA`, `YERBA` o `PASTO`: el juego te avisa del peligro.
- En la escena 3, huir, esconderse, tumbarse o usar `RAMA`: no sirve, pero no mueres.
- En la escena 2, `CIGARROS` da un mensaje, pero sigue siendo necesario el `SAKE`.

### Curiosidades

- La aventura es lineal y se supera con unos 25 comandos.
- El único sonido es el `BEEP` del PC-8801.
- Los gráficos se dibujan con líneas y rellenos a partir de tablas `DATA`.