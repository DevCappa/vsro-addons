"""Genera desde cero los assets del pico, el mineral y la animacion de picar.

    python tools/make_assets.py <carpeta_salida> [--skel <chinaman_skel.bsk>]

Escribe un arbol identico al de Data.pk2, listo para meter con Pk2Editor:

    prim/mesh/item/china/weapon/pickaxe_01.bms      malla del pico
    prim/skel/item/china/weapon/pickaxe_01.bsk      huesos + estela de golpe
    prim/mtrl/item/china/weapon/pickaxe_01.bmt      material
    prim/mtrl/item/china/weapon/pickaxe_01.ddj      textura (DDS DXT1)
    res/item/china/weapon/pickaxe_01.bsr            recurso del arma

    prim/mesh/mob/ore/ore_rock.bms                  roca
    prim/mesh/mob/ore/ore_crystal.bms               vetas de mineral
    prim/skel/mob/ore/ore_node.bsk                  huesos del nodo
    prim/ani/mob/ore/ore_{stand,damage,die}.ban     reposo / golpe / derrumbe
    prim/mtrl/mob/ore/ore_node.bmt + 2 .ddj         materiales y texturas
    res/mob/ore/ore_node.bsr                        recurso del mineral

    prim/ani/char/china/man/chinaman_mining.ban       golpe de pico
    prim/ani/char/china/man/chinaman_woodcut.ban      hachazo (talar)
    prim/ani/char/china/man/chinaman_mining_walk.ban  andar con el pico
    prim/ani/char/china/man/chinaman_mining_stand.ban reposo con el pico
    prim/ani/char/china/woman/...                     copias identicas
    res/char/china/chinaman_pickaxe.bsr               recurso del personaje

La animacion del personaje necesita el .bsk del esqueleto (para tomar la pose
de reposo); por defecto se busca en la carpeta Data extraida.
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from genassets import axe, charanim, charbsr, ore, pickaxe, retarget, tree   # noqa: E402

from formats import ban as ban_fmt                  # noqa: E402
from formats import bsk as bsk_fmt                  # noqa: E402

DEFAULT_DATA = r"C:\Users\casa\Downloads\VSRO\Pk2 Tool Lite\Data"
DEFAULT_SKEL = os.path.join(DEFAULT_DATA,
                            r"prim\skel\char\china\chinaman_skel.bsk")

CHAR_ANI_DIRS = (r"prim\ani\char\china\man", r"prim\ani\char\china\woman")
MINING_NAME = "chinaman_mining"


def _write_char_anim(out_root, anim):
    """Escribe el .ban en man\\ y en woman\\ (mismo set de huesos por nombre)."""
    paths = []
    for d in CHAR_ANI_DIRS:
        rel = os.path.join(d.replace("\\", os.sep), anim.name + ".ban")
        path = os.path.join(out_root, rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb") as f:
            f.write(ban_fmt.write(anim))
        paths.append(path)
    return paths[0]


def generate_char_anims(out_root, skel_path, data_root, name=MINING_NAME):
    """Golpe de pico + andar con el pico, remontando animaciones ORIGINALES.

    Posarlas a mano sale rigido; las buenas ya estan hechas por el animador del
    juego. Ver genassets/retarget.py: se toman sus rotaciones, se recorta el
    tiempo y se corrige solo lo que el pico necesita.
    """
    with open(skel_path, "rb") as f:
        skel = bsk_fmt.read(f.read())
    rig = charanim.Rig(skel)
    aim = charanim.WeaponAim(rig)
    mining, corrections = retarget.build_mining(
        rig, data_root, aim, pickaxe.SPIKE_TIP, name=name)
    chop = retarget.build_chop(rig, data_root)
    walk = retarget.build_walk(rig, data_root, name=name + "_walk")
    stand = retarget.build_stand(rig, data_root, name=name + "_stand")
    return ((_write_char_anim(out_root, mining), mining, corrections),
            (_write_char_anim(out_root, chop), chop, None),
            (_write_char_anim(out_root, walk), walk, None),
            (_write_char_anim(out_root, stand), stand, None))


def main(argv):
    if not argv:
        print(__doc__)
        return 1
    out_root = argv[0]
    skel_path = DEFAULT_SKEL
    data_root = DEFAULT_DATA
    if "--skel" in argv:
        skel_path = argv[argv.index("--skel") + 1]
    if "--data" in argv:
        data_root = argv[argv.index("--data") + 1]

    print(f"Generando en {out_root}\n")

    written = pickaxe.generate(out_root)
    mesh = written.pop("_mesh")
    lo, hi = mesh.bounds()
    print(f"PICO   {len(mesh.pos)} vertices, {len(mesh.faces)} caras, "
          f"largo {hi[2] - lo[2]:.1f} u (la espada del juego mide 8.4)")
    for key, path in written.items():
        tag = " [icon]" if key in ("icon32", "icon64") else ""
        print(f"   {os.path.getsize(path):8d} B  {os.path.relpath(path, out_root)}{tag}")

    o = ore.generate(out_root)
    shared = o.pop("_shared")
    anims = o.pop("_anims")
    print(f"\nMINERALES ({len(ore.ORE_TYPES)} tipos) — esqueleto y animaciones "
          f"comunes, porque el .bms y el .ban referencian los huesos por nombre")
    for anim in anims:
        print(f"   animacion {anim.name}: {anim.duration_ms} ms, "
              f"{len(anim.key_times)} keyframes, "
              f"{'ciclica' if anim.type else 'una pasada'}")
    for key, path in shared.items():
        print(f"   {os.path.getsize(path):8d} B  {os.path.relpath(path, out_root)}")
    for ot in ore.ORE_TYPES:
        w = o[ot.key]
        meshes = w.pop("_meshes")
        bounds = w.pop("_bounds")
        print(f"   -- {ot.label.upper()} ({ot.key}): "
              f"{sum(len(m.pos) for m in meshes)} vertices, "
              f"{sum(len(m.faces) for m in meshes)} caras, "
              f"{len(ot.crystals)} vetas, "
              f"alto {bounds[1][1] - bounds[0][1]:.1f} u")
        for key, path in w.items():
            tag = " [icon]" if key.startswith("icon") else ""
            print(f"      {os.path.getsize(path):8d} B  "
                  f"{os.path.relpath(path, out_root)}{tag}")

    a = axe.generate(out_root)
    amesh = a.pop("_mesh")
    alo, ahi = amesh.bounds()
    print(f"\nHACHA  {len(amesh.pos)} vertices, {len(amesh.faces)} caras, "
          f"largo {ahi[2] - alo[2]:.1f} u")
    for key, path in a.items():
        tag = " [icon]" if key.startswith("icon") else ""
        print(f"   {os.path.getsize(path):8d} B  "
              f"{os.path.relpath(path, out_root)}{tag}")

    t = tree.generate(out_root)
    tshared = t.pop("_shared")
    tanims = t.pop("_anims")
    print(f"\nARBOLES ({len(tree.TREE_TYPES)} tipos) - el tocon va pegado al "
          f"hueso raiz, asi que al caer el arbol se queda plantado")
    for anim in tanims:
        print(f"   animacion {anim.name}: {anim.duration_ms} ms, "
              f"{len(anim.key_times)} keyframes, "
              f"{'ciclica' if anim.type else 'una pasada'}")
    for key, path in tshared.items():
        print(f"   {os.path.getsize(path):8d} B  {os.path.relpath(path, out_root)}")
    for tt in tree.TREE_TYPES:
        w = t[tt.key]
        meshes = w.pop("_meshes")
        bounds = w.pop("_bounds")
        print(f"   -- {tt.label.upper()} ({tt.key}): "
              f"{sum(len(m.pos) for m in meshes)} vertices, "
              f"{sum(len(m.faces) for m in meshes)} caras, "
              f"alto {bounds[1][1] - bounds[0][1]:.1f} u")
        for key, path in w.items():
            print(f"      {os.path.getsize(path):8d} B  "
                  f"{os.path.relpath(path, out_root)}")

    if os.path.exists(skel_path):
        (mp, mining, minfo), (cp, chop, _), (wp, walk, _), (sp, stand, _) = \
            generate_char_anims(out_root, skel_path, data_root)
        print(f"\nGOLPE DE PICO  {mining.duration_ms} ms, "
              f"{len(mining.key_times)} keyframes, {len(mining.tracks)} pistas,"
              f" impacto en {retarget.MINING_IMPACT_MS} ms")
        print(f"   base: {os.path.basename(retarget.MINING_REF)} "
              f"(columna enderezada hasta {max(minfo):.0f} grados para "
              f"que la punta no se hunda)")
        print(f"   {os.path.getsize(mp):8d} B  {os.path.relpath(mp, out_root)}")
        print(f"\nANDAR CON EL PICO  {walk.duration_ms} ms, ciclica, "
              f"{len(walk.key_times)} keyframes")
        print(f"   base: {os.path.basename(retarget.WALK_REF)} "
              f"(ciclo original con arma de asta a dos manos)")
        print(f"   {os.path.getsize(wp):8d} B  {os.path.relpath(wp, out_root)}")
        print(f"\nHACHAZO (talar)  {chop.duration_ms} ms, "
              f"{len(chop.key_times)} keyframes, impacto en "
              f"{retarget.CHOP_IMPACT_MS} ms")
        print(f"   base: {os.path.basename(retarget.CHOP_REF)} "
              f"(barrido horizontal a la altura del tronco)")
        print(f"   {os.path.getsize(cp):8d} B  {os.path.relpath(cp, out_root)}")
        print(f"\nREPOSO CON EL PICO  {stand.duration_ms} ms, ciclica, "
              f"{len(stand.key_times)} keyframes")
        print(f"   base: {os.path.basename(retarget.STAND_REF)} "
              f"(reposo en combate con arma de asta)")
        print(f"   {os.path.getsize(sp):8d} B  {os.path.relpath(sp, out_root)}")
        print("   (los 4 .ban se escriben tambien, identicos, en "
              "prim\\ani\\char\\china\\woman\\)")

        bp = charbsr.generate(out_root)
        print(f"\nRECURSO DEL PERSONAJE  golpe (impacto en "
              f"{retarget.MINING_IMPACT_MS} ms) + andar")
        print(f"   {os.path.getsize(bp):8d} B  {os.path.relpath(bp, out_root)}")
    else:
        print(f"\nAVISO: no se encuentra el esqueleto {skel_path}; "
              f"las animaciones de personaje no se generan (usa --skel <ruta>)")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
