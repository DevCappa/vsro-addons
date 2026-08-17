"""Verificacion numerica de los assets generados (no necesita Blender).

    python tools/verify_assets.py --calibrate <chinaman_skel.bsk>
        prueba ejes de giro sueltos e imprime a donde va la mano derecha

    python tools/verify_assets.py --anim <chinaman_skel.bsk> <carpeta_salida>
        traza el pico, las manos y los pies en las animaciones generadas

    python tools/verify_assets.py --roundtrip <carpeta>
        relee todos los archivos generados y comprueba round-trip binario
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from genassets import charanim, pickaxe          # noqa: E402
from genassets.mathutil import Frame, qaxis      # noqa: E402

from formats import ban as ban_fmt               # noqa: E402
from formats import bsk as bsk_fmt               # noqa: E402
from formats import detect                       # noqa: E402

ATTACH = pickaxe.ATTACH_BONE


def _load(path):
    with open(path, "rb") as f:
        return f.read()


def calibrate(skel_path):
    """Aplica un giro suelto a cada hueso y muestra donde acaba la mano."""
    rig = charanim.Rig(bsk_fmt.read(_load(skel_path)))
    rest = rig.rest_world
    print("Reposo:")
    for b in ("Bip01 R UpperArm", "Bip01 R Forearm", "Bip01 R Hand", ATTACH):
        t = rest[b].t
        print(f"  {b:20s} ({t[0]:7.2f},{t[1]:7.2f},{t[2]:7.2f})")

    axes = {"ROLL +Z": charanim.ROLL, "PITCH +X": charanim.PITCH,
            "YAW +Y": charanim.YAW}
    for bone in ("Bip01 R UpperArm", "Bip01 R Forearm"):
        print(f"\n{bone}: giro de +60 grados")
        for label, axis in axes.items():
            pose = {bone: (qaxis(axis, 60.0), None)}
            _, worlds = rig.solve(pose)
            h = worlds["Bip01 R Hand"].t
            print(f"  {label:9s} -> R Hand ({h[0]:7.2f},{h[1]:7.2f},{h[2]:7.2f})")


def _shaft_distance(worlds, aim, point, length=9.0):
    """Distancia de un punto al eje del mango del pico."""
    a = aim.point(worlds, (0.0, 0.0, 0.0))
    b = aim.point(worlds, (0.0, 0.0, -length))
    return _dist_to_segment(point, a, b)


def _frames(rig, anim):
    """Recorre el .ban generado y mide el pico, las manos y los pies."""
    aim = charanim.WeaponAim(rig)
    rows = []
    for kf, t in enumerate(anim.key_times):
        local = {}
        for track in anim.tracks:
            rot, trans = track.keyframes[min(kf, len(track.keyframes) - 1)]
            local[track.name] = Frame(rot, trans)
        w = {}
        for name in rig.order:
            f = local.get(name) or rig.rest_local[name]
            p = w.get(rig.parent[name])
            w[name] = (p @ f) if p is not None else f
        rh, lh = w["Bip01 R Hand"].t, w["Bip01 L Hand"].t
        rows.append({
            "t": t,
            "tip": aim.point(w, pickaxe.SPIKE_TIP),
            "hands": _dist(rh, lh),
            "toes": {s: w[f"Bip01 {s} Toe0"].t for s in ("L", "R")},
            "head": w["Bip01 Head"].t,
            "clearance": min(
                [_shaft_distance(w, aim, w["Bip01 Head"].t)] +
                [_dist(w["Bip01 Head"].t, aim.point(w, q)) for q in
                 (pickaxe.SPIKE_TIP, pickaxe.ADZE_TIP,
                  (0.0, 0.0, pickaxe.HEAD_Z))]),
        })
    return rows


def _print_rows(rows, every=1):
    print(f"{'t(ms)':>6} | {'punta del pico (x,y,z)':>23} | {'manos':>6} | "
          f"{'pie L y':>8} {'pie R y':>8} | {'holgura cabeza':>14}")
    for r in rows[::every]:
        print(f"{r['t']:6d} | ({r['tip'][0]:6.2f},{r['tip'][1]:6.2f},"
              f"{r['tip'][2]:6.2f}) | {r['hands']:6.2f} | "
              f"{r['toes']['L'][1]:8.2f} {r['toes']['R'][1]:8.2f} | "
              f"{r['clearance']:14.2f}")


def trace_mining(skel_path, ban_path):
    """Comprueba el golpe de pico ya generado."""
    rig = charanim.Rig(bsk_fmt.read(_load(skel_path)))
    anim = ban_fmt.read(_load(ban_path))
    rows = _frames(rig, anim)
    print(f"=== GOLPE DE PICO ({anim.name}, {anim.duration_ms} ms, "
          f"{len(anim.key_times)} keyframes) ===")
    _print_rows(rows, every=3)

    ys = [r["tip"][1] for r in rows]
    top = rows[ys.index(max(ys))]
    low = rows[ys.index(min(ys))]
    checks = [
        (f"el pico se alza por encima de la cabeza ({max(ys):.1f} u)",
         max(ys) > 17.0),
        (f"descarga hasta el suelo ({min(ys):.1f} u)", min(ys) < 2.0),
        ("no se hunde demasiado bajo el suelo", min(ys) > -2.5),
        (f"golpea por delante (z={low['tip'][2]:.1f})", low["tip"][2] < -3.0),
        (f"se sujeta a dos manos (max {max(r['hands'] for r in rows):.1f} u)",
         max(r["hands"] for r in rows) < 4.5),
        ("los pies no atraviesan el suelo",
         min(r["toes"][s][1] for r in rows for s in ("L", "R")) > -0.35),
        ("siempre hay un pie apoyado",
         all(min(r["toes"]["L"][1], r["toes"]["R"][1]) < 0.5 for r in rows)),
        (f"el pico no roza la cabeza "
         f"({min(r['clearance'] for r in rows):.1f} u)",
         min(r["clearance"] for r in rows) > 1.5),
        (f"el ciclo encadena (empieza y acaba igual)",
         _dist(rows[0]["tip"], rows[-1]["tip"]) < 1.5),
        (f"el alzado va antes del golpe ({top['t']} ms < {low['t']} ms)",
         top["t"] < low["t"]),
    ]
    return _report(checks)


def trace_walk(skel_path, ban_path):
    """Comprueba el ciclo de andar con el pico ya generado."""
    rig = charanim.Rig(bsk_fmt.read(_load(skel_path)))
    anim = ban_fmt.read(_load(ban_path))
    rows = _frames(rig, anim)
    print(f"\n=== ANDAR CON EL PICO ({anim.name}, {anim.duration_ms} ms, "
          f"{'ciclica' if anim.type else 'una pasada'}) ===")
    _print_rows(rows, every=4)

    zs = {s: [r["toes"][s][2] for r in rows] for s in ("L", "R")}
    ys = {s: [r["toes"][s][1] for r in rows] for s in ("L", "R")}
    checks = [
        (f"zancada de {min(max(zs[s]) - min(zs[s]) for s in ('L', 'R')):.1f} u",
         min(max(zs[s]) - min(zs[s]) for s in ("L", "R")) > 4.0),
        ("ningun pie atraviesa el suelo",
         min(min(ys[s]) for s in ("L", "R")) > -0.35),
        ("cada pie se levanta en el vuelo",
         all(max(ys[s]) > 0.8 for s in ("L", "R"))),
        ("siempre hay al menos un pie en el suelo",
         all(min(r["toes"]["L"][1], r["toes"]["R"][1]) < 0.4 for r in rows)),
        # el andar original ya lleva los pies a 1.1-1.5 u de separacion
        # lateral; lo unico que hay que descartar es que se crucen
        ("las piernas no se cruzan",
         all(r["toes"]["L"][0] - r["toes"]["R"][0] > 0.5 for r in rows)),
        ("el ciclo cierra", _dist(rows[0]["tip"], rows[-1]["tip"]) < 0.6),
        (f"el pico se lleva en alto ({min(r['tip'][1] for r in rows):.1f} u)",
         min(r["tip"][1] for r in rows) > 5.0),
        (f"el pico no roza la cabeza "
         f"({min(r['clearance'] for r in rows):.1f} u)",
         min(r["clearance"] for r in rows) > 1.5),
        (f"se lleva a dos manos (max {max(r['hands'] for r in rows):.1f} u)",
         max(r["hands"] for r in rows) < 8.0),
    ]
    return _report(checks)


def _report(checks):
    print()
    ok = True
    for label, cond in checks:
        print(f"  [{'OK ' if cond else 'MAL'}] {label}")
        ok = ok and cond
    return ok


def _sub(a, b):
    return tuple(x - y for x, y in zip(a, b))


def _angle(a, b):
    """Angulo en grados entre dos vectores."""
    import math
    na = math.sqrt(sum(c * c for c in a))
    nb = math.sqrt(sum(c * c for c in b))
    if na < 1e-9 or nb < 1e-9:
        return 90.0
    c = sum(x * y for x, y in zip(a, b)) / (na * nb)
    return math.degrees(math.acos(max(-1.0, min(1.0, c))))


def _dist(a, b):
    return sum((x - y) ** 2 for x, y in zip(a, b)) ** 0.5


def _dist_to_segment(p, a, b):
    """Distancia de un punto al segmento a-b (el torso, para detectar manos
    metidas dentro del cuerpo)."""
    ab = [y - x for x, y in zip(a, b)]
    ap = [y - x for x, y in zip(a, p)]
    denom = sum(c * c for c in ab)
    t = 0.0 if denom < 1e-9 else max(0.0, min(1.0, sum(x * y for x, y in zip(ap, ab)) / denom))
    proj = [x + t * y for x, y in zip(a, ab)]
    return _dist(p, proj)


def roundtrip(folder):
    """Relee cada archivo generado y verifica escritura byte-identica."""
    ok = True
    # los .ban de personaje tienen que estar en man\\ y en woman\\
    char_bans = [os.path.join("prim", "ani", "char", "china", sex,
                              f"chinaman_{name}.ban")
                 for sex in ("man", "woman")
                 for name in ("mining", "woodcut", "mining_walk",
                              "mining_stand")]
    for rel in char_bans:
        if not os.path.exists(os.path.join(folder, rel)):
            print(f"  [MAL] falta {rel}")
            ok = False
    count = 0
    for root, _, files in os.walk(folder):
        for fn in sorted(files):
            path = os.path.join(root, fn)
            data = _load(path)
            module = detect(data)
            if module is None:
                print(f"  ?? {fn}: firma desconocida")
                ok = False
                continue
            out = module.write(module.read(data))
            same = out == data
            count += 1
            print(f"  [{'OK ' if same else 'MAL'}] {fn:34s} {len(data):8d} B "
                  f"({module.__name__.rsplit('.', 1)[-1]})")
            ok = ok and same
    print(f"\n{count} archivos verificados")
    return ok


if __name__ == "__main__":
    if len(sys.argv) < 3:
        print(__doc__)
        sys.exit(1)
    mode, arg = sys.argv[1], sys.argv[2]
    if mode == "--calibrate":
        calibrate(arg)
    elif mode == "--anim":
        build = sys.argv[3]
        ani = os.path.join(build, "prim", "ani", "char", "china", "man")
        ok = trace_mining(arg, os.path.join(ani, "chinaman_mining.ban"))
        ok = trace_walk(arg, os.path.join(ani, "chinaman_mining_walk.ban")) and ok
        sys.exit(0 if ok else 1)
    elif mode == "--roundtrip":
        sys.exit(0 if roundtrip(arg) else 1)
    else:
        print(__doc__)
        sys.exit(1)
