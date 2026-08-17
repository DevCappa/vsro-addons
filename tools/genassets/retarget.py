"""Construye animaciones nuevas GUIANDOSE por las originales del juego.

Hacer una animacion humana pose a pose sale rigida: las buenas ya estan hechas
por el animador de Joymax. Aqui se toma una original como base, se pasa al
esqueleto de destino y se corrige solo lo que el pico necesita.

Como funciona:

* Del .ban original se usan SOLO las rotaciones. Las traslaciones de cada hueso
  se toman del esqueleto de destino, asi que el personaje conserva SUS
  proporciones (la unica traslacion que se copia es la de la raiz `Bip01`, que
  es el movimiento del cuerpo). Comprobado: con las rotaciones europeas sobre
  el esqueleto chino los pies siguen pisando en Y=0 (-0.06 a 0.12).
* Las rotaciones se convierten al espacio de "extras" del rig
  (`E = W_reposo · conj(reposo_local) · q_original · conj(W_reposo)`), que es
  el mismo en el que trabajan la IK y el apuntado de arma. Asi las correcciones
  se aplican encima de la pose del animador sin tocar el resto.
* Un "guion" remonta la original en el tiempo: se eligen instantes de la
  animacion original y se les asigna un instante en la nueva. Sirve para
  recortar la preparacion de un skill de 2 s y dejar un ciclo de picar de 1.1 s.

Referencias elegidas midiendo las 712 animaciones del cliente con
`tools/find_reference_anim.py` (se engancha el pico y se mide la trayectoria de
la punta):

* golpe: `skill_eu_warrior_twohanda_attack01.ban` — arma a dos manos (manos a
  1.8 u), la punta sube a 21 u y descarga por delante.
* andar: `spear_walk_fighter.ban` — ciclo de 1166 ms con arma de asta a dos
  manos (agarre ancho de 6 u, como el mango de un pico).
"""

import os

from formats import ban as ban_fmt

from .charanim import (PITCH, Rig, _blend, build_ban, grip_fingers,
                       pose_from_spec)
from .mathutil import IDENTITY, Frame, qaxis, qconj, qmul, qnorm, qslerp, sub

# --------------------------------------------------------------- referencias

MINING_REF = os.path.join("prim", "ani", "char", "europe", "man",
                          "skill_eu_warrior_twohanda_attack01.ban")
WALK_REF = os.path.join("prim", "ani", "char", "china", "man",
                        "spear_walk_fighter.ban")
CHOP_REF = os.path.join("prim", "ani", "char", "europe", "man",
                        "skill_eu_warrior_twohanda_attack02.ban")
STAND_REF = os.path.join("prim", "ani", "char", "china", "man",
                         "spear_stand.ban")

# Guion del golpe: (instante nuevo, instante de la original). La original es un
# skill de 2000 ms con mucha preparacion; el arco util va de 466 ms (el arma
# abajo, empezando a subir) a 786 ms (rematado). El tramo final vuelve a la
# pose inicial para que el ciclo encadene.
# El remate de la original (613-666 ms) sigue bajando el arma hasta 4 u por
# debajo del suelo y la pasa por debajo del cuerpo: con un hacha corta no se
# nota, pero el pico mide 10.6 u y se entierra entero. Se salta ese tramo y del
# impacto se pasa a las poses de recuperacion, en las que el arma queda por
# delante a ras de suelo, que ademas es la lectura correcta al picar: el pico
# se para en la piedra en vez de seguir de largo.
MINING_SCRIPT = [
    (0, 466),        # guardia: el pico abajo, listo
    (120, 500),      # empieza a subir
    (300, 533),      # por encima de la cabeza
    (430, 553),      # tope del alzado
    (520, 573),      # cae
    (560, 585),
    (600, 597),      # justo antes de entrar
    (640, 604),      # impacto: la punta entra por delante
    (720, 700),      # el pico se queda clavado delante (se salta el remate)
    (800, 733),
    (880, 786),
    (1150, 466),     # vuelta a la guardia (mezcla suave con la pose inicial)
]

MINING_IMPACT_MS = 640
MINING_MS = MINING_SCRIPT[-1][0]

# Talar es un golpe HORIZONTAL, no vertical como picar: el filo tiene que
# entrar a la altura del tronco. En `skill_eu_warrior_twohanda_attack02` el
# tramo 1266-1766 ms es justo eso — el arma barre de la derecha al frente
# manteniendose entre 4 y 6 unidades de altura (medido enganchando el hacha).
CHOP_SCRIPT = [
    (0, 850),        # guardia, el hacha baja a la derecha
    (150, 1000),
    (320, 1266),     # armado atras
    (420, 1300),
    (560, 1466),     # entra el filo
    (640, 1500),
    (760, 1633),     # impacto en el tronco
    (860, 1700),     # sale
    (980, 1766),     # remate
    (1200, 850),     # vuelta a la guardia
]

CHOP_IMPACT_MS = 760
CHOP_MS = CHOP_SCRIPT[-1][0]

# El andar es ciclico y ya dura 1166 ms: se copia entero.
WALK_MS = 1166
WALK_SAMPLES = 24

# Las animaciones originales no posean los dedos (se quedan en la rotacion de
# reposo = mano abierta): se cierran sobre el mango como post-proceso, sobre
# cada frame ya corregido. Es el mismo agarre del camino procedural
# (`KeyPose.resolve`), compuesto en el espacio de extras del rig.
GRIP = pose_from_spec({**grip_fingers("R"), **grip_fingers("L")})


def grip(pose):
    """Compone el cierre de dedos sobre una pose en espacio de extras."""
    out = dict(pose)
    for bone, (q, _) in GRIP.items():
        base = out.get(bone, (IDENTITY, None))[0]
        out[bone] = (qmul(q, base), None)
    return out


def resolve(data_root, rel_path):
    """Busca la animacion original por su ruta y, si no esta, por su nombre.

    Asi vale tanto una extraccion completa de Data.pk2 (con su arbol de
    carpetas) como una carpeta plana rescatada con `tools/pk2_carve.py`.
    """
    direct = os.path.join(data_root, rel_path)
    if os.path.exists(direct):
        return direct
    target = os.path.basename(rel_path).lower()
    for dirpath, _, files in os.walk(data_root):
        for fn in files:
            if fn.lower() == target:
                return os.path.join(dirpath, fn)
    raise FileNotFoundError(
        f"no se encuentra la animacion original {rel_path!r} bajo {data_root!r}; "
        f"extrae Data.pk2 o rescatala con tools/pk2_carve.py")


def load(data_root, rel_path):
    with open(resolve(data_root, rel_path), "rb") as f:
        return ban_fmt.read(f.read())


def _sample_local(anim, t_ms):
    """Rotacion/traslacion de cada hueso de la original en un instante."""
    times = anim.key_times
    i = 0
    while i + 1 < len(times) and times[i + 1] <= t_ms:
        i += 1
    j = min(i + 1, len(times) - 1)
    span = times[j] - times[i]
    u = 0.0 if span <= 0 else (t_ms - times[i]) / span
    out = {}
    for track in anim.tracks:
        a = track.keyframes[min(i, len(track.keyframes) - 1)]
        b = track.keyframes[min(j, len(track.keyframes) - 1)]
        rot = qslerp(a[0], b[0], u)
        trans = tuple(x + (y - x) * u for x, y in zip(a[1], b[1]))
        out[track.name] = (rot, trans)
    return out


def pose_at(rig, anim, t_ms, root="Bip01"):
    """Pose de la original en `t_ms`, en el espacio de extras del rig.

    Se descartan los huesos que el esqueleto de destino no tiene (las
    animaciones europeas traen 4 huesos de capa, `cloak01..04`).
    """
    pose = {}
    for name, (rot, trans) in _sample_local(anim, t_ms).items():
        if name not in rig.rest_local:
            continue
        rest = rig.rest_local[name]
        w = rig.rest_world[name].q
        delta = qmul(qconj(rest.q), rot)
        extra = qnorm(qmul(qmul(w, delta), qconj(w)))
        offset = sub(trans, rest.t) if name == root else None
        pose[name] = (extra, offset)
    return pose


def _dense_keys(rig, ref, script, step_ms=33):
    """Muestra la original cada ~`step_ms` siguiendo el remap del guion.

    Con solo las ~12 poses del guion, los tramos largos se interpolan en
    linea recta y se ven a tirones. Aqui se toma la pose REAL de la original
    en cada instante intermedio (el instante fuente se interpola entre los
    puntos del guion), asi el arco del golpe conserva la curva del animador
    y el ritmo del remap (impacto en su instante, recorte de la preparacion).

    El ultimo tramo del guion da la vuelta en la original (vuelta a la
    guardia: 786 -> 466 ms): muestrearlo al reves volveria a alzar el arma,
    asi que ahi se mezcla directamente entre las poses de los extremos, que
    es lo que ya se hacia.
    """
    keys = []
    for (d0, s0), (d1, s1) in zip(script, script[1:]):
        n = max(1, int(round((d1 - d0) / step_ms)))
        for k in range(n):
            u = k / n
            if s1 >= s0:
                pose = pose_at(rig, ref, s0 + (s1 - s0) * u)
            else:
                pose = _blend(pose_at(rig, ref, s0), pose_at(rig, ref, s1),
                              u, ease=False)
            keys.append((int(round(d0 + (d1 - d0) * u)), pose))
    keys.append((script[-1][0], pose_at(rig, ref, script[-1][1])))
    return keys


# ---------------------------------------------------------------- correcciones

def raise_swing(rig, pose, aim, tip_local, min_y, max_deg=26.0):
    """Endereza el tronco lo justo para que la punta no se hunda en el suelo.

    El pico es mas largo que el arma para la que se hizo la animacion, asi que
    la punta baja de mas. Se corrige girando la columna (no los brazos), que es
    lo unico que mantiene intacto el agarre a dos manos: brazos y arma cuelgan
    de ella y giran en bloque.
    """
    def tip_y(deg):
        trial = dict(pose)
        for bone, share in (("Bip01 Spine", 0.45), ("Bip01 Spine1", 0.55)):
            base = pose.get(bone, (IDENTITY, None))[0]
            trial[bone] = (qmul(qaxis(PITCH, deg * share), base), None)
        _, worlds = rig.solve(trial)
        return aim.point(worlds, tip_local)[1], trial

    y0, _ = tip_y(0.0)
    if y0 >= min_y:
        return pose, 0.0
    lo, hi = 0.0, max_deg
    best = pose
    for _ in range(14):
        mid = 0.5 * (lo + hi)
        y, trial = tip_y(mid)
        best = trial
        if y < min_y:
            lo = mid
        else:
            hi = mid
    return best, 0.5 * (lo + hi)


def plant(rig, pose, tolerance=0.05, root="Bip01",
          bones=("Bip01 L Toe0", "Bip01 R Toe0")):
    """Sube o baja la cadera si el pie mas bajo no esta pisando."""
    _, worlds = rig.solve(pose)
    low = min(worlds[b].t[1] for b in bones)
    if abs(low) <= tolerance:
        return pose
    q, off = pose.get(root, (IDENTITY, None))
    off = off or (0.0, 0.0, 0.0)
    out = dict(pose)
    out[root] = (q, (off[0], off[1] - low, off[2]))
    return out


# ------------------------------------------------------------------ montaje

def build_mining(rig, data_root, aim, tip_local, name="chinaman_mining",
                 fps=30, min_tip_y=0.4, script=None, max_deg=28.0):
    """Golpe de pico a partir del ataque a dos manos original."""
    ref = load(data_root, MINING_REF)
    keys = _dense_keys(rig, ref, script or MINING_SCRIPT)
    corrections = []

    def fix(_t, pose):
        pose, deg = raise_swing(rig, pose, aim, tip_local, min_tip_y,
                                max_deg=max_deg)
        corrections.append(deg)
        return plant(rig, grip(pose))

    anim = build_ban(rig, name, keys, fps=fps, cyclic=False, ease=False,
                     post=fix)
    return anim, corrections


def build_chop(rig, data_root, name="chinaman_woodcut", fps=30, script=None):
    """Hachazo horizontal a partir del ataque a dos manos original.

    No necesita la correccion de altura del pico: el filo se mantiene a la
    altura del tronco durante todo el barrido, no baja al suelo.
    """
    ref = load(data_root, CHOP_REF)
    keys = _dense_keys(rig, ref, script or CHOP_SCRIPT)
    return build_ban(rig, name, keys, fps=fps, cyclic=False, ease=False,
                     post=lambda _t, pose: plant(rig, grip(pose)))


def build_walk(rig, data_root, name="chinaman_mining_walk", fps=30,
               samples=WALK_SAMPLES):
    """Andar con el pico a partir del andar con arma de asta original."""
    ref = load(data_root, WALK_REF)
    keys = [(int(round(WALK_MS * i / samples)),
             pose_at(rig, ref, min(int(round(WALK_MS * i / samples)), WALK_MS)))
            for i in range(samples + 1)]
    return build_ban(rig, name, keys, fps=fps, cyclic=True, ease=False,
                     post=lambda _t, pose: plant(rig, grip(pose)))


def build_stand(rig, data_root, name="chinaman_mining_stand", fps=30,
                samples=24):
    """Reposo con el pico a partir del reposo en combate original (ciclico)."""
    ref = load(data_root, STAND_REF)
    dur = ref.duration_ms
    keys = [(int(round(dur * i / samples)),
             pose_at(rig, ref, min(int(round(dur * i / samples)), dur)))
            for i in range(samples + 1)]
    return build_ban(rig, name, keys, fps=fps, cyclic=True, ease=False,
                     post=lambda _t, pose: plant(rig, grip(pose)))
