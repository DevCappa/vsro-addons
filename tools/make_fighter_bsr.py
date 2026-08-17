#!/usr/bin/env python3
"""Da a las herramientas su PROPIO grupo de animacion, sin tocar ni una vanilla.

EL PROBLEMA QUE RESUELVE
------------------------
Hasta ahora las animaciones del oficio se metian SOBRESCRIBIENDO los `spear_*.ban` del cliente,
porque el pico es `tid4=5` (CH_TBLADE) y esa familia pide el grupo `spear`. Consecuencia: la
glavie y la lanza chinas perdian sus animaciones propias.

LA SALIDA
---------
El exe compila una lista FIJA de 17 nombres de grupo (`FUN_00d77650`), asi que un nombre inventado
no lo pediria nadie. Pero el chinaman/chinawoman solo definen 9 de esos 17:

    spear, bow, sword, default, cart, avatar_wing, avatar_nasrun1..3

Los otros 8 -- `dual_axe`, `twohand_sword`, `onehand_sword`, `dagger`, `onehand_staff`,
`twohand_staff` y dos mas -- son familias EUROPEAS que un personaje chino no puede pedir jamas.
Añadir uno de esos al `.bsr` del chinaman es, a efectos practicos, un grupo propio: nadie mas lo
va a pedir nunca.

Familia -> etiqueta y grupo (derivado de la itemdata del propio cliente):

    tid4  5 CH_TBLADE  -> grupo `spear`          (lo que usabamos: DEJA DE USARSE)
    tid4  7 EU_SWORD   -> grupo `onehand_sword`  <- PICO
    tid4  8 EU_TSWORD  -> grupo `twohand_sword`  <- HACHA

LA FAMILIA NO SOLO ELIGE ANIMACION: ELIGE CUANTOS MODELOS SE CARGAN
-------------------------------------------------------------------
El primer intento puso el pico en `tid4=9` (EU_AXE) y el cliente murio en la pantalla de
personajes:

    ASSERT("res\\item\\china\\weapon\\pickaxe_01_l.bsr Loading Failed."), 125, ResourceMgr.h

El `_l` es la mano IZQUIERDA. `FUN_00a5f4f0` del cliente lo tiene cableado:

    uVar1 = uVar1 >> 0xb;                  // la familia
    if ((uVar1 == 9) || (uVar1 == 0xd))    // 9 = EU_AXE, 13 = EU_DAGGER
        FUN_0046eb50("_l.bsr", 6);

Son las DOS unicas familias de doble arma, y los datos del cliente lo confirman: solo
`axe_NN_l.bsr` y `dagger_NN_l.bsr` existen. Una herramienta va en UNA mano, asi que 9 y 13 quedan
descartadas y cualquier otra familia sirve. Detalle completo en docs/CLIENT-WEAPON-FAMILIES.md
del repo del servidor.

SOLO SE AÑADE, NUNCA SE MODIFICA
--------------------------------
Las rutas de animacion existentes y los 9 grupos vanilla se dejan intactos byte a byte; lo nuestro
va APPENDEADO al final. Y para los huecos sin arte propio (reposo en ciudad, reposo en combate) el
grupo nuevo REFERENCIA el `.ban` vanilla por su indice -- referenciar no es sobrescribir, asi que
la lanza conserva sus ficheros.

Convencion de entradas, leida del grupo `spear` vanilla:

    type=0   reposo en ciudad
    type=1   andar        walk_length=17.0   evento (t, 2, 0, 1) = pisada
    type=2   ataque A     evento (t, 1, 0, 0) = impacto
    type=5   ataque B
    type=6   reposo en combate
    type=7   correr       walk_length=33.3   evento (t, 2, 0, 1)
    type=16  ataque C
    type=17  ataque D
    type=61  reposo en ciudad 2

    python tools/make_fighter_bsr.py
"""
import os
import shutil
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "io_scene_jmx"))
from formats import bsr  # noqa: E402

VANILLA = r"C:\Users\casa\Downloads\VSRO\VSRO_TestIn\VSRO_TestIn\Data"
RAIZ = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
SALIDA = os.path.join(RAIZ, "dist", "PARA-INYECTAR", "NUEVOS")
ASSETS = os.path.join(RAIZ, "dist", "assets", "prim", "ani", "char", "china", "man")

# grupo -> (fichero de ataque, milisegundo del impacto)
HERRAMIENTAS = {
    "onehand_sword": ("chinaman_mining.ban", 640),    # pico,  tid4 = 7
    "twohand_sword": ("chinaman_woodcut.ban", 760),   # hacha, tid4 = 8
}
ANDAR = "chinaman_mining_walk.ban"

# Reposos que se toman PRESTADOS del grupo `spear` vanilla POR SU TIPO, no por nombre de fichero:
# los dos sexos no usan los mismos ficheros (el hombre reposa en ciudad con
# `spear_stand_city_fighter.ban`, la mujer con `spear_stand_city.ban`). Pedirlos por tipo coge el
# que cada modelo use de verdad y no hay nada que adivinar.
PRESTADOS = (0, 6, 61)


def añade_ruta(res, ruta):
    """Appendea una ruta y devuelve su indice; si ya estaba, reutiliza la existente."""
    for i, p in enumerate(res.anim_paths):
        if p.lower() == ruta.lower():
            return i
    res.anim_paths.append(ruta)
    return len(res.anim_paths) - 1


def construye(sexo):
    rel = r"res\char\china\china%s_fighter.bsr" % sexo
    origen = os.path.join(VANILLA, rel)
    crudo = open(origen, "rb").read()
    res = bsr.read(crudo)

    # Invariante de partida: el escritor reproduce la vanilla byte a byte. Sin esto, cualquier
    # cambio que hagamos abajo estaria montado sobre un parseo que pierde informacion.
    assert bsr.write(res) == crudo, "%s: el round-trip vanilla NO es byte-identico" % rel

    grupos_antes = [g.name for g in res.ani_groups]
    rutas_antes = list(res.anim_paths)
    ya = {g.name for g in res.ani_groups}
    spear = next(g for g in res.ani_groups if g.name == "spear")

    dir_ani = "prim\\ani\\char\\china\\%s\\" % sexo
    idx_andar = añade_ruta(res, dir_ani + ANDAR)

    nuevos = []
    for grupo, (fichero, impacto) in HERRAMIENTAS.items():
        if grupo in ya:
            raise SystemExit("%s: el grupo `%s` YA existe en la vanilla -- elige otra familia libre"
                             % (rel, grupo))
        idx_atacar = añade_ruta(res, dir_ani + fichero)
        g = bsr.AniGroup(name=grupo, entries=[])

        for tipo in PRESTADOS:
            origen_tipo = next((e for e in spear.entries if e.type == tipo), None)
            if origen_tipo is None:
                raise SystemExit("%s: el grupo `spear` vanilla no trae el tipo %d" % (rel, tipo))
            g.entries.append(bsr.AniGroupEntry(type=tipo, file_index=origen_tipo.file_index))

        g.entries.append(bsr.AniGroupEntry(type=1, file_index=idx_andar,
                                           events=[(382, 2, 0, 1)], walk_length=17.0))
        g.entries.append(bsr.AniGroupEntry(type=7, file_index=idx_andar,
                                           events=[(312, 2, 0, 1)], walk_length=33.3))
        # Los cuatro huecos del ciclo de ataque basico apuntan al MISMO gesto: el cliente los
        # recorre en rotacion y con uno solo se ve un golpe consistente en vez de un salteado.
        for tipo in (2, 5, 16, 17):
            g.entries.append(bsr.AniGroupEntry(type=tipo, file_index=idx_atacar,
                                               events=[(impacto, 1, 0, 0)]))

        g.entries.sort(key=lambda e: e.type)
        res.ani_groups.append(g)
        nuevos.append((grupo, fichero, idx_atacar, len(g.entries)))

    # Nada vanilla se ha movido: mismas rutas en el mismo orden, mismos grupos en el mismo orden.
    assert res.anim_paths[:len(rutas_antes)] == rutas_antes, "se han tocado rutas vanilla"
    assert [g.name for g in res.ani_groups][:len(grupos_antes)] == grupos_antes, "se han tocado grupos vanilla"

    salida = os.path.join(SALIDA, rel)
    os.makedirs(os.path.dirname(salida), exist_ok=True)
    datos = bsr.write(res)
    open(salida, "wb").write(datos)

    # Releer lo escrito y comprobar que sobrevive el viaje completo.
    vuelta = bsr.read(datos)
    assert bsr.write(vuelta) == datos, "%s: lo escrito no vuelve a leerse igual" % rel
    assert [g.name for g in vuelta.ani_groups] == grupos_antes + list(HERRAMIENTAS)

    print("china%s_fighter.bsr  %d -> %d B   rutas %d -> %d   grupos %d -> %d"
          % (sexo, len(crudo), len(datos), len(rutas_antes), len(res.anim_paths),
             len(grupos_antes), len(res.ani_groups)))
    for grupo, fichero, idx, n in nuevos:
        print("    + %-14s idx=%-4d %-26s %d entradas" % (grupo, idx, fichero, n))
    return res


for _sexo in ("man", "woman"):
    construye(_sexo)

# Las tres animaciones nuestras, en las DOS carpetas: el `.ban` guarda los huesos por NOMBRE y los
# dos esqueletos animan el mismo conjunto de 37, asi que el mismo fichero vale para ambos modelos.
n = 0
for _sexo in ("man", "woman"):
    for _f in [ANDAR] + [v[0] for v in HERRAMIENTAS.values()]:
        _src = os.path.join(ASSETS, _f)
        if not os.path.exists(_src):
            print("   FALTA el asset %s" % _src)
            continue
        _dst = os.path.join(SALIDA, "prim", "ani", "char", "china", _sexo, _f)
        os.makedirs(os.path.dirname(_dst), exist_ok=True)
        shutil.copyfile(_src, _dst)
        n += 1
print("animaciones nuevas copiadas: %d" % n)
print("\nSalida: %s" % SALIDA)
