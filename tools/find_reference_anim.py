"""Busca, entre las animaciones originales del juego, las que mejor sirven de
base para un gesto concreto.

Para cada .ban se reproduce la animacion sobre el esqueleto del personaje, se
engancha el pico al hueso de la mano (igual que hace el motor) y se mide la
trayectoria de la punta, la altura de las manos y si el arma se lleva a dos
manos. Con eso se puntua cuanto se parece a picar (alzar por encima de la
cabeza y descargar contra el suelo por delante) o a andar cargando el arma.

    python tools/find_reference_anim.py <chinaman_skel.bsk> <carpeta_ani> [golpe|andar]
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from genassets import charanim, pickaxe            # noqa: E402
from genassets.mathutil import Frame               # noqa: E402

from formats import ban as ban_fmt                 # noqa: E402
from formats import bsk as bsk_fmt                 # noqa: E402

ATTACH = pickaxe.ATTACH_BONE


def sample_worlds(rig, anim, kf):
    """Pose de mundo en un keyframe, usando SOLO las rotaciones de la
    animacion: las traslaciones se toman del esqueleto de destino para no
    importar las proporciones del personaje original."""
    local = {}
    for track in anim.tracks:
        if track.name not in rig.rest_local:
            continue
        rot, trans = track.keyframes[min(kf, len(track.keyframes) - 1)]
        keep = trans if track.name == rig.order[0] else rig.rest_local[track.name].t
        local[track.name] = Frame(rot, keep)
    worlds = {}
    for name in rig.order:
        f = local.get(name) or rig.rest_local[name]
        p = worlds.get(rig.parent[name])
        worlds[name] = (p @ f) if p is not None else f
    return worlds


def measure(rig, anim, samples=24):
    """Devuelve metricas de la trayectoria del pico y de las manos."""
    n = len(anim.key_times)
    step = max(1, n // samples)
    tips, hands, feet, wrists = [], [], [], []
    for kf in range(0, n, step):
        w = sample_worlds(rig, anim, kf)
        tips.append(w[ATTACH].apply(pickaxe.SPIKE_TIP))
        rh, lh = w["Bip01 R Hand"].t, w["Bip01 L Hand"].t
        hands.append(sum((a - b) ** 2 for a, b in zip(rh, lh)) ** 0.5)
        wrists.append(rh)
        feet.append(min(w["Bip01 L Toe0"].t[1], w["Bip01 R Toe0"].t[1]))
    ys = [t[1] for t in tips]
    return {
        "tip_max_y": max(ys),
        "tip_min_y": min(ys),
        "tip_low_z": tips[ys.index(min(ys))][2],
        "hands_min": min(hands),
        "hands_avg": sum(hands) / len(hands),
        "feet_min": min(feet),
        "dur": anim.duration_ms,
        "keys": n,
    }


def score_mining(m):
    """Cuanto se parece a picar: alzar alto y descargar contra el suelo."""
    if not 500 <= m["dur"] <= 3000:
        return -1.0
    s = 0.0
    s += min(m["tip_max_y"], 30.0)                    # cuanto sube
    s += max(0.0, 14.0 - m["tip_min_y"]) * 1.6        # cuanto baja
    s -= max(0.0, m["tip_low_z"] + 2.0) * 1.2         # golpear por delante
    s -= max(0.0, m["hands_avg"] - 6.0) * 2.5         # a dos manos
    return s


def score_walk(m):
    """Cuanto se parece a andar cargando el arma: pico arriba y estable."""
    if not 600 <= m["dur"] <= 2000:
        return -1.0
    s = 20.0 - abs(m["tip_max_y"] - m["tip_min_y"])   # recorrido corto
    s += min(m["tip_min_y"], 20.0) * 0.5              # no arrastra
    return s


def main(skel_path, roots, mode="golpe"):
    with open(skel_path, "rb") as f:
        rig = charanim.Rig(bsk_fmt.read(f.read()))
    score = score_mining if mode == "golpe" else score_walk

    rows = []
    for root in roots:
        for dirpath, _, files in os.walk(root):
            for fn in sorted(files):
                if not fn.lower().endswith(".ban"):
                    continue
                path = os.path.join(dirpath, fn)
                try:
                    with open(path, "rb") as f:
                        anim = ban_fmt.read(f.read())
                    m = measure(rig, anim)
                except Exception as exc:                      # noqa: BLE001
                    print(f"  !! {fn}: {exc}")
                    continue
                rows.append((score(m), fn, m, path))

    rows.sort(key=lambda r: -r[0])
    print(f"\n{len(rows)} animaciones medidas. Mejores para '{mode}':\n")
    print(f"{'punt':>6} {'animacion':46} {'dur':>5} {'punta Y max':>11} "
          f"{'min':>6} {'Z abajo':>8} {'manos':>6}")
    for s, fn, m, _ in rows[:18]:
        print(f"{s:6.1f} {fn[:46]:46} {m['dur']:5d} {m['tip_max_y']:11.1f} "
              f"{m['tip_min_y']:6.1f} {m['tip_low_z']:8.1f} "
              f"{m['hands_avg']:6.1f}")
    return rows


if __name__ == "__main__":
    if len(sys.argv) < 3:
        print(__doc__)
        sys.exit(1)
    mode = sys.argv[3] if len(sys.argv) > 3 else "golpe"
    main(sys.argv[1], sys.argv[2].split(os.pathsep), mode)
