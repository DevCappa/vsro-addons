# addons-vsro — Addon de Blender para formatos JMX de Silkroad Online

Addon (`io_scene_jmx`) para **leer, mostrar, editar y guardar** los formatos
binarios del motor propietario de Joymax ("BS engine", basado en DirectX 9)
usados por vSRO/iSRO.

> **Aclaración importante:** estos formatos **no son de Unity ni de Escape
> from Tarkov**. `.bsr/.bms/.bmt/.bsk/.ban/.ddj` son formatos JMX propios de
> Joymax: binarios little-endian con firma ASCII de 12 bytes
> (`"JMXVBMS 0110"`, etc.) y strings con prefijo de longitud uint32
> (codificación EUC-KR). No hacen falta AssetBundles ni herramientas de
> Unity: se parsean directo con `struct` en Python.

## Árbol de dependencias real

```
.bsr (JMXVRES) ─ raíz del objeto (personaje, item, edificio...)
 ├─ MaterialSets ──▶ .bmt (JMXVBMT) ─ materiales ──▶ .ddj (JMXVDDJ) ─ texturas (DDS + 20 bytes de cabecera)
 ├─ Meshes ───────▶ .bms (JMXVBMS) ─ geometría, UVs, pesos (2 huesos/vértice)
 ├─ Skeleton ─────▶ .bsk (JMXVBSK) ─ jerarquía de huesos (por nombre)
 └─ Animations ───▶ .ban (JMXVBAN) ─ keyframes quat+trans relativos al padre
```

Las rutas dentro de `.bsr`/`.bmt` son relativas a la raíz de `Data.pk2`
(extraído). En el panel **Sidebar ▸ SRO** se configura esa carpeta
("Data root") para que el importador de `.bsr` resuelva todo el árbol.

El `.bms` referencia huesos **por nombre**, y el `.ban` también: por eso un
`.bms` con skinning solo se anima correctamente junto al `.bsk` correcto.
No es que los archivos estén "fragmentados": es composición por referencia,
como un `.obj` + `.mtl`.

## Estructura del código

```
io_scene_jmx/
├── __init__.py          registro del addon (bl_info)
├── formats/             ← PARSERS PUROS, sin bpy (testeables fuera de Blender)
│   ├── binary.py        Reader/Writer little-endian, strings EUC-KR
│   ├── bms.py           malla     (read + write, round-trip)
│   ├── bmt.py           material  (read + write)
│   ├── bsk.py           esqueleto (read + write)
│   ├── ban.py           animación (read + write)
│   ├── bsr.py           recurso   (read + write)
│   └── ddj.py           textura   (DDJ ⇄ DDS)
└── blender/             ← capa bpy
    ├── coords.py        conversión DX9 (Y-up, mano izq.) ⇄ Blender (Z-up, mano der.)
    ├── import_ops.py    construcción de mesh/armature/action/material
    ├── export_ops.py    reconstrucción de binarios desde Blender
    └── ops.py           operadores, menús File>Import/Export, panel N "SRO"

tools/
└── inspect_jmx.py       CLI: inspecciona archivos y verifica round-trip
```

## Decisiones de diseño (la "lógica" del addon)

1. **Dos capas separadas.** `formats/` no importa `bpy`: los parsers se
   desarrollan y depuran con `tools/inspect_jmx.py` contra archivos reales,
   sin abrir Blender. La capa `blender/` solo traduce dataclasses ⇄ datos
   de Blender.

2. **Round-trip garantizado por preservación.** Los formatos tienen campos
   sin documentar y secciones que Blender no representa (cloth, bounding
   box, navmesh, ModPalette). Estrategia:
   - Secciones que no se editan → se guardan como **bytes crudos** en el
     dataclass y se reemiten idénticas, recalculando offsets de cabecera.
   - Campos escalares desconocidos → se conservan en el dataclass y en
     custom properties del objeto de Blender (`obj["jmx_*"]`).
   - Al exportar, si el objeto tiene `jmx_source`, se relee el archivo
     original como **plantilla** y solo se sustituye la geometría editada.
   - `python tools/inspect_jmx.py --roundtrip archivo.bms` debe dar
     byte-idéntico; si no, hay un campo mal parseado.

3. **Coordenadas.** SRO es D3D9: mano izquierda, Y arriba. Blender: mano
   derecha, Z arriba. Conversión = intercambiar Y⇄Z (posiciones),
   conjugar rotaciones con la matriz de intercambio, invertir el winding
   de los triángulos y voltear la V de las UVs.

4. **Skinning.** BMS: máx. 2 huesos por vértice, pesos `ushort/0xFFFF`,
   huesos por nombre → vertex groups de Blender con el nombre del hueso.
   Al exportar se toman los 2 grupos de mayor peso y se renormalizan.

5. **Vértices con UV integrada.** El BMS es un vertex buffer estilo D3D:
   la UV vive en el vértice, no en el loop. Al exportar se separan los
   vértices de Blender por combinación (vértice, UV) — límite de 65 535
   por malla (índices de 16 bits).

6. **Animación.** `.ban` guarda pistas (quat, trans) **relativas al hueso
   padre** con tiempos globales en ms. En Blender:
   `matrix_basis = rest_relativa⁻¹ @ anim_relativa`, con la rest pose
   tomada del `.bsk` (que además trae las transformadas a mundo listas
   para construir el armature).

## Uso

1. Copiar/enlazar `io_scene_jmx/` a la carpeta `addons` de Blender
   (o instalar como ZIP) y activarlo.
2. Extraer `Data.pk2` con cualquier extractor pk2 existente.
3. Panel `N ▸ SRO` → configurar **Data root** → `Importar ▸ Recurso (.bsr)`.

## Generar assets desde cero (`tools/genassets/`)

Además de leer/editar, el repo genera objetos **completos desde cero**: no
parte de ningún archivo del juego, escribe los binarios directamente con los
writers de `formats/`.

```bash
python tools/make_assets.py <carpeta_salida>
```

produce un árbol idéntico al de `Data.pk2`:

| Archivo | Qué es |
|---|---|
| **Pico** (`prim/.../pickaxe_01.*`, `res/item/china/weapon/pickaxe_01.bsr`) | malla, esqueleto con estela, material, textura 512 DXT1, iconos 32/64 |
| **Hacha** (`prim/.../axe_01.*`, `res/item/china/weapon/axe_01.bsr`) | igual que el pico, con hoja en abanico y filo |
| **4 minerales** `ore_{iron,copper,gold,diamond}` | roca + vetas, material, 2 texturas, iconos y `.bsr` de mob por tipo |
| `prim/skel/mob/ore/ore_node.bsk` + `ore_{stand,damage,die}.ban` | esqueleto y animaciones COMUNES a los 4 minerales |
| **2 árboles** `tree_{oak,pine}` | tronco (con tocón) + copa, material, 2 texturas y `.bsr` por tipo |
| `prim/skel/mob/tree/tree_node.bsk` + `tree_{stand,damage,fall}.ban` | esqueleto y animaciones comunes a los árboles |
| `prim/ani/char/china/man/chinaman_mining.ban` | golpe de pico (1150 ms, impacto en 640) |
| `prim/ani/char/china/man/chinaman_woodcut.ban` | hachazo de talar (1200 ms, impacto en 760) |
| `prim/ani/char/china/man/chinaman_mining_walk.ban` | andar con la herramienta a dos manos (1166 ms, cíclica) |
| `res/char/china/chinaman_pickaxe.bsr` | recurso del personaje con el `ani_group` enganchado |

Los minerales y los árboles comparten esqueleto y animaciones dentro de su
familia: en los formatos JMX el `.bms` y el `.ban` referencian los huesos **por
nombre**, así que cuatro rocas distintas se animan con el mismo `.ban`.

Módulos:

```
tools/genassets/
├── mathutil.py    vectores, cuaterniones y frames (sin dependencias)
├── meshbuild.py   primitivas (tubo, caja, púa, cuña, icosfera, cristal) -> .bms
├── texbuild.py    ruido fbm, compresores DXT1/DXT5, cabecera DDS -> .ddj
├── icon.py        renderizadores 2D para iconos de item/mob
├── weapon.py      andamiaje comun de un arma (esqueleto, material, .bsr)
├── pickaxe.py     el pico
├── axe.py         el hacha de talar
├── ore.py         los 4 minerales
├── tree.py        los 2 arboles talables
├── charanim.py    rig: poses en espacio de mundo, IK, apuntado de arma
├── weaponanim.py  animaciones procedurales del arma (Bone01 + estela)
└── retarget.py    animaciones de personaje a partir de las originales
tools/make_assets.py         CLI que lo genera todo
tools/find_reference_anim.py busca qué animación original sirve de base
tools/pk2_carve.py           rescata archivos JMX de un .pk2 sin descifrarlo
tools/verify_assets.py       verificación numérica (sin Blender)
```

### Las animaciones del pico

Hay dos familias, según qué hueso se anime:

1. **Del arma** (`pickaxe_stand/attack/walk.ban`): procedurales, animan solo
   `Bone01` del esqueleto del pico. No necesitan ningún archivo del cliente y
   van dentro del `.bsr` del arma en `anim_paths`/`ani_group`.
2. **Del personaje** (`chinaman_mining.ban`, `chinaman_mining_walk.ban`): se
   generan con `charanim.py` resolviendo poses en espacio de mundo sobre el
   esqueleto del personaje. No usan animaciones originales; bastan el
   `chinaman_skel.bsk` y las poses declaradas en `MINING_KEYPOSES` /
   `walk_keyposes`.

El rig de `charanim.py` permite posar en **espacio de mundo** y convertir:

```
q_local = q_reposo_relativo · (conj(W_reposo) · E · W_reposo)
```

Con eso se escriben poses a mano y la IK resuelve brazos, piernas y muñecas.
Para el pico se declaran: guardia, anticipación, alzado, golpe y vuelta a la
guardia (`MINING_KEYPOSES`), y un ciclo de andar con el pico apoyado en el
hombro (`walk_keyposes`). La conversión a `.ban` muestrea cada 1/30 s y
corrige que la punta no se hunda en el suelo ni roce la cabeza.

El enganche del arma es `Bip01 R HandMid`: el motor sustituye el frame raíz del
arma por el de ese hueso, así que las coordenadas locales del arma pasan
directamente por él. Verificado por dos caminos independientes que dan la misma
posición de la punta: el rig en Python puro y el importador del addon en Blender.

### Las texturas llevan el volumen horneado

El motor es D3D9 con iluminación por vértice y las mallas son de pocos
polígonos: si la textura no aporta volumen, todo sale plano. `texbuild.py`
hornea el sombreado en la propia textura:

- `cyl_shade(u)` da el redondeo de mangos y troncos. Usa un coseno porque la U
  da la vuelta al tubo y con cualquier otra función aparecería costura en u=0/1.
- `metal(edge=…)` sube el brillo hacia V=1, que es donde está el filo, y marca
  las aristas entre caras con `faces`.
- `stone(top_light=…)` oscurece según la V, que en la icosfera es la altura:
  da el volumen de una piedra iluminada desde el cielo.

Tres errores de UV que había y que se ven mucho más que el ruido de la textura:

- **Repetir un patrón estirando la U fuera de su rectángulo del atlas**
  (`uv_tile=2`) hacía que el agarre de cuero muestreara el cuadrante del metal.
  Si hay que repetir, se repite dentro de la textura.
- **La costura del tubo**: sin un vértice duplicado con U=1, la última cara del
  anillo va de U=0.875 a U=0 y muestrea la textura entera al revés.
- **La costura de la esfera**: la proyección esférica deja una fila de caras con
  el mismo problema. En una roca de ruido se usa proyección plana: el
  estiramiento lateral no se ve, la costura sí.

### Si se pierde la extracción de Data.pk2

`tools/pk2_carve.py` recupera archivos JMX del `.pk2` **sin descifrarlo**:
dentro de un pk2 solo van cifrados (Blowfish ECB) los bloques de directorio de
2560 bytes, el contenido de los archivos está tal cual. Se busca la firma de 12
bytes y se mide cada archivo con su propio parser — como los formatos hacen
round-trip byte-exacto, re-serializar lo leído da el tamaño real.

```bash
python tools/pk2_carve.py Data.pk2 salida --sig JMXVBAN --regex "chinaman|skill_eu"
```

Lo que no se recupera así es la RUTA de cada archivo (vive en el directorio
cifrado), solo su nombre interno. Para el árbol completo, extraer con
Pk2Extractor Lite. `retarget.py` acepta las dos formas: busca la animación
original por su ruta y, si no está, por su nombre en cualquier subcarpeta.

### Verificación

```bash
python tools/verify_assets.py --roundtrip <carpeta>   # 73 archivos byte-idénticos
python tools/verify_assets.py --anim <chinaman_skel.bsk> <carpeta>
```

`--anim` recorre los `.ban` **generados** (no las poses intermedias) y comprueba
19 condiciones: que el pico se alce por encima de la cabeza y descargue en el
suelo por delante, que no se hunda demasiado ni roce la cabeza, que se sujete a
dos manos, que los pies no atraviesen el suelo y siempre haya uno apoyado, que
el ciclo de andar cierre y las piernas no se crucen.

### Qué falta para verlo dentro del juego

Los assets están completos, pero el cliente no los usa hasta que se declaran:

1. Meter el árbol en `Data.pk2` con Pk2Editor (mismas rutas).
2. `Media.pk2`: alta del item en `itemdata_*.txt` apuntando a
   `res\item\china\weapon\pickaxe_01.bsr`, a sus iconos en
   `icon\item\china\weapon\pickaxe_01.ddj` e `icon64\...`, y al `textdata`
   del nombre; alta del mineral en `characterdata_*.txt` apuntando a
   `res\mob\ore\ore_node.bsr` y a sus iconos en `icon\mob\ore\` e `icon64\mob\ore\`.
3. Base de datos: `_RefObjCommon` / `_RefObjItem` para el pico y
   `_RefObjChar` + spawn para el mineral.
4. Para que el personaje use las animaciones nuevas hay que añadirlas al `.bsr`
   del personaje (`anim_paths` + una entrada en el `ani_group` del arma, con
   `walk_length=14.4` en la de andar y un evento de impacto en 660 ms en la de
   picar). El writer de `bsr.py` preserva todo lo demás, así que el parcheo es
   seguro y comprobable con `--roundtrip`.

## Roadmap

- [ ] Export de `.bsk` y `.ban` desde el armature (los writers binarios ya
      existen; falta la extracción desde Blender).
- [ ] Editor/reescritura de `.bmt` desde los materiales de Blender.
- [ ] Lectura directa de `Data.pk2` (JMXPACK, Blowfish) sin extraer.
- [ ] Formatos de mapa: `.m` (terreno), `.o2` (objetos), `.t` (texturas),
      `.nvm` (navmesh), `.dof` (dungeons).
- [ ] `.eff/.efp` (JMXVEFF, partículas) — solo inspección, no editable.
- [ ] Cabecera DDS generada al vuelo para DDJ sin depender de archivo DDS
      externo al exportar texturas.

## Referencias

- https://github.com/DummkopfOfHachtenduden/SilkroadDoc/wiki/Formats
- https://github.com/JellyBitz/srodevs-docs
- https://www.elitepvpers.com/forum/sro-coding-corner/1992824-wip-silkroad-file-formats-bsr-bms-bmt-bsk-ban.html
