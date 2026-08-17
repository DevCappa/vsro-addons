"""Genera la animacion de picar (.ban) para el esqueleto de un personaje.

Como funciona un .ban (JMXVBAN 0102), medido contra los archivos originales:

* Cada pista guarda, para cada keyframe, la transformacion del hueso
  RELATIVA A SU PADRE (cuaternion + traslacion), no un delta sobre el reposo.
  En `chinaman_pickup.ban` las traslaciones coinciden exactamente con las del
  .bsk (los huesos no se estiran); lo unico que cambia es la rotacion, salvo
  en la raiz `Bip01`, que si se desplaza (root motion).
* Los tiempos son globales en ms; el motor interpola entre keyframes.
* `chinaman_pickup.ban` tiene 37 pistas para 38 huesos: `Spine_Base` no se
  anima nunca (el motor lo deja en su transformacion de reposo del .bsk).

La animacion se AUTORIZA EN ESPACIO DE MUNDO, que es lo unico legible. Para
cada hueso se pide "gira N grados alrededor del eje de mundo A"; como el
mundo animado de un hueso resulta ser

    W_hueso = E_padres * E_hueso * W_reposo_hueso

la conversion a lo que exige el archivo (relativo al padre) es directa:

    q_local = q_reposo_relativo * (conj(W_reposo) * E * W_reposo)

Ejes del esqueleto de personaje (medidos en chinaman_skel.bsk, pose en T):
    +X = izquierda del personaje    -X = su derecha
    +Y = arriba                     -Z = hacia delante (los dedos de los pies)

Verificado replicando animaciones reales con esta misma cadena: en
`chinaman_fighter_walkforward.ban` los pies alternan y pisan en Y=0, y en
`chinaman_standbattle.ban` no patinan (ver tools/verify_assets.py).
"""

import math

from formats import ban as ban_fmt

from .mathutil import (Frame, IDENTITY, add, cross, dot, mul, normalize, qaxis,
                       qbetween, qconj, qmul, qnorm, qrotate, qslerp, sub)

# Ejes de mundo con significado anatomico (personaje mirando a -Z)
PITCH = (1.0, 0.0, 0.0)   # + = un brazo ya bajado se va hacia delante
YAW = (0.0, 1.0, 0.0)     # + = el personaje gira a su derecha
ROLL = (0.0, 0.0, 1.0)    # + = el brazo derecho baja por su costado

SPINE_BASE = "Spine_Base"   # hueso que los .ban originales nunca animan

# Cuanto se separa la palma del eje del mango al agarrarlo (radio del mango
# mas el grosor de la mano)
GRIP_OFFSET = 0.55

R_ARM = ("Bip01 R UpperArm", "Bip01 R Forearm", "Bip01 R Hand")
L_ARM = ("Bip01 L UpperArm", "Bip01 L Forearm", "Bip01 L Hand")


class Rig:
    """Pose de reposo de un .bsk + resolucion de poses en espacio de mundo."""

    def __init__(self, skel):
        self.skel = skel
        self.order = [b.name for b in skel.bones]
        self.parent = {b.name: b.parent for b in skel.bones}
        self.rest_local = {b.name: Frame(b.rot_to_parent, b.trans_to_parent)
                           for b in skel.bones}
        self.rest_world = {}
        for b in skel.bones:
            local = self.rest_local[b.name]
            p = self.rest_world.get(b.parent)
            self.rest_world[b.name] = (p @ local) if p is not None else local

    def extra_to_local(self, name, q_extra):
        """Pasa una rotacion en ejes de mundo al espacio relativo al padre."""
        qw = self.rest_world[name].q
        return qnorm(qmul(self.rest_local[name].q,
                          qmul(qmul(qconj(qw), q_extra), qw)))

    def finger_dir(self, side):
        """Direccion mano->dedos en reposo (para orientar el agarre)."""
        return normalize(sub(self.rest_world[f"Bip01 {side} Finger1"].t,
                             self.rest_world[f"Bip01 {side} Hand"].t))

    def accumulated_extra(self, pose, name):
        """Producto de las E de todos los ancestros de `name`, incluido el."""
        chain = []
        cur = name
        while cur:
            chain.append(cur)
            cur = self.parent.get(cur)
        q = IDENTITY
        for bone in reversed(chain):          # de la raiz hacia abajo
            q = qmul(q, pose.get(bone, (IDENTITY, None))[0])
        return q

    def solve(self, pose):
        """pose: {hueso: (q_extra, offset_trans)} -> (locales, mundiales)."""
        locals_, worlds = {}, {}
        for name in self.order:
            q_extra, offset = pose.get(name, (IDENTITY, None))
            t = self.rest_local[name].t
            if offset:
                t = add(t, offset)
            f = Frame(self.extra_to_local(name, q_extra), t)
            locals_[name] = f
            p = worlds.get(self.parent[name])
            worlds[name] = (p @ f) if p is not None else f
        return locals_, worlds


# ------------------------------------------------------------------- posado

def pose_from_spec(spec):
    """{hueso: [(eje, grados) | ("move", vec)]} -> {hueso: (quat, offset)}.

    Las rotaciones van en ejes de MUNDO y en el orden dado: la primera se
    aplica sobre la pose de reposo y cada siguiente por fuera de las anteriores
    (girar el brazo hacia abajo y despues llevarlo hacia delante).
    """
    out = {}
    for bone, ops in spec.items():
        q = IDENTITY
        offset = None
        for op in ops:
            if op[0] == "move":
                offset = op[1]
                continue
            axis, deg = op
            q = qmul(qaxis(axis, deg), q)
        out[bone] = (q, offset)
    return out


def align_two(u1, u2, d1, d2):
    """Rotacion que lleva u1 a d1 y, en lo posible, u2 hacia d2."""
    q1 = qbetween(u1, d1)
    a = qrotate(q1, u2)
    # componentes perpendiculares al eje principal
    a_perp = normalize(sub(a, mul(d1, dot(a, d1))), (0.0, 0.0, 0.0))
    b_perp = normalize(sub(d2, mul(d1, dot(d2, d1))), (0.0, 0.0, 0.0))
    if a_perp == (0.0, 0.0, 0.0) or b_perp == (0.0, 0.0, 0.0):
        return q1
    ang = math.degrees(math.acos(max(-1.0, min(1.0, dot(a_perp, b_perp)))))
    if dot(cross(a_perp, b_perp), d1) < 0.0:
        ang = -ang
    return qmul(qaxis(d1, ang), q1)


def aim_extra(rig, pose, bone, u_rest, d_world, u2_rest=None, d2_world=None):
    """E de `bone` que lleva la direccion `u_rest` a apuntar a `d_world`.

    `u_rest` va expresada en el espacio de MUNDO de la pose de reposo (p. ej.
    la direccion tobillo->dedos del pie, o la del mango del arma). Se descuenta
    lo que ya rotan los ancestros, que en un .ban se heredan solos.
    """
    above = rig.accumulated_extra(pose, rig.parent[bone])
    inv = qconj(above)
    d1 = qrotate(inv, normalize(d_world))
    if u2_rest is None or d2_world is None:
        return qbetween(normalize(u_rest), d1)
    d2 = qrotate(inv, normalize(d2_world))
    return align_two(normalize(u_rest), normalize(u2_rest), d1, d2)


class WeaponAim:
    """Orienta la muneca para que el arma apunte a donde se quiere.

    El motor engancha el arma sustituyendo su frame raiz por el del hueso de
    enganche, asi que las coordenadas locales del arma pasan directamente por
    ese frame: basta resolver la rotacion de la mano.
    """

    def __init__(self, rig, hand="Bip01 R Hand", attach="Bip01 R HandMid",
                 shaft_local=(0.0, 0.0, -1.0), spike_local=(1.0, 0.0, 0.0)):
        self.rig = rig
        self.hand = hand
        self.attach = attach
        w_attach = rig.rest_world[attach].q
        self.u_shaft = qrotate(w_attach, shaft_local)
        self.u_spike = qrotate(w_attach, spike_local)

    def solve(self, pose, shaft_dir, spike_dir):
        """Devuelve la E de la mano que apunta el mango a `shaft_dir`."""
        return aim_extra(self.rig, pose, self.hand, self.u_shaft, shaft_dir,
                         self.u_spike, spike_dir)

    def point(self, worlds, local):
        return worlds[self.attach].apply(local)


def solve_chain(rig, pose, chain, target, bend_axis=YAW, bend_range=None,
                seeds=None):
    """IK numerica de una cadena de 3 huesos (hombro-codo-mano, cadera-rodilla-
    tobillo): coloca el hueso final en el punto `target` de mundo.

    Descenso por coordenadas sobre cuatro angulos (la raiz de la cadena en
    roll/pitch/yaw + la flexion de la articulacion intermedia) con varios
    puntos de partida, para no quedarse en un minimo local. La flexion esta
    acotada al lado en que la articulacion dobla de verdad: medido, con el
    brazo caido YAW negativo lleva la mano derecha hacia delante (el izquierdo
    es simetrico), y en la pierna PITCH negativo dobla la rodilla hacia atras.
    """
    upper, mid, end = chain
    right = " R " in upper
    if bend_range is None:
        bend_range = (-150.0, -5.0) if right else (5.0, 150.0)
    bounds = [(-180.0, 180.0), (-140.0, 140.0), (-120.0, 120.0), bend_range]
    if seeds is None:
        e0 = -45.0 if right else 45.0
        s = 1.0 if right else -1.0
        seeds = [[70.0 * s, 20.0, 0.0, e0],
                 [95.0 * s, -60.0, 0.0, e0],
                 [45.0 * s, 60.0, 0.0, e0]]

    def build(p):
        q = IDENTITY
        for axis, deg in zip((ROLL, PITCH, YAW), p[:3]):
            q = qmul(qaxis(axis, deg), q)
        trial = dict(pose)
        trial[upper] = (q, None)
        trial[mid] = (qaxis(bend_axis, p[3]), None)
        return trial

    def error(p):
        _, worlds = rig.solve(build(p))
        return sum((a - b) ** 2 for a, b in zip(worlds[end].t, target))

    best_p, best_e = None, None
    for seed in seeds:
        params = [max(lo, min(hi, v)) for v, (lo, hi) in zip(seed, bounds)]
        err = error(params)
        step = 32.0
        while step > 0.12:
            improved = False
            for i in range(4):
                for delta in (step, -step):
                    trial = list(params)
                    trial[i] = max(bounds[i][0],
                                   min(bounds[i][1], trial[i] + delta))
                    e = error(trial)
                    if e < err - 1e-7:
                        err, params, improved = e, trial, True
            if not improved:
                step *= 0.5
        if best_e is None or err < best_e:
            best_p, best_e = params, err
    return build(best_p), math.sqrt(best_e)


def solve_arm(rig, pose, arm, target, seeds=None):
    """Coloca la mano de un brazo en `target` (ver solve_chain)."""
    return solve_chain(rig, pose, arm, target, bend_axis=YAW, seeds=seeds)


# ------------------------------------------------------------------- piernas
# El pie en reposo va del tobillo a los dedos en (0, -1.26, -1.23): plano en el
# suelo y mirando hacia delante. Se usa como referencia para pisar.

FOOT_FLAT = normalize((0.0, -1.26, -1.23))
ANKLE_TOE_LEN = math.sqrt(1.26 ** 2 + 1.23 ** 2)


def foot_dir(yaw=0.0, pitch=0.0):
    """Direccion tobillo->dedos: `yaw` abre la punta hacia fuera, `pitch`
    levanta (talon) o baja (puntera) el pie."""
    d = qrotate(qaxis(YAW, yaw), FOOT_FLAT)
    return qrotate(qaxis(PITCH, pitch), d)


def solve_leg(rig, pose, side, toe_target, direction=None, yaw=0.0, pitch=0.0):
    """Clava un pie: los dedos en `toe_target` y la planta orientada.

    Primero se resuelve cadera+rodilla para llevar el TOBILLO a su sitio
    (deducido del punto de los dedos y de la orientacion pedida) y despues se
    gira el pie para apoyar la planta. Asi los pies no patinan ni se hunden
    aunque la cadera suba, baje o se incline.
    """
    d = normalize(direction) if direction else foot_dir(yaw, pitch)
    ankle_target = sub(toe_target, mul(d, ANKLE_TOE_LEN))
    thigh = f"Bip01 {side} Thigh"
    calf = f"Bip01 {side} Calf"
    foot = f"Bip01 {side} Foot"
    toe = f"Bip01 {side} Toe0"

    pose, err = solve_chain(
        rig, pose, (thigh, calf, foot), ankle_target,
        bend_axis=PITCH, bend_range=(-155.0, -1.0),
        seeds=[[0.0, 8.0, 0.0, -18.0], [0.0, 28.0, 0.0, -55.0],
               [0.0, -12.0, 0.0, -8.0]])

    u = sub(rig.rest_world[toe].t, rig.rest_world[foot].t)
    pose = dict(pose)
    pose[foot] = (aim_extra(rig, pose, foot, u, d), None)
    return pose, err


# --------------------------------------------------------------------- manos
# Dedos: medido en el esqueleto, ROLL positivo cierra los dedos de la mano
# derecha hacia la palma (y negativo los de la izquierda).

FINGER_CHAINS = ("Finger1", "Finger11", "Finger2", "Finger21")


def grip_fingers(side, amount=60.0, thumb=42.0):
    """Cierra los dedos alrededor del mango. `amount` en grados."""
    s = 1.0 if side == "R" else -1.0
    spec = {}
    for i, name in enumerate(FINGER_CHAINS):
        # la segunda falange cierra un poco mas que la primera
        k = 1.0 if name.endswith("1") and len(name) > 7 else 0.85
        spec[f"Bip01 {side} {name}"] = [(ROLL, s * amount * k)]
    spec[f"Bip01 {side} Finger0"] = [(YAW, -s * thumb), (ROLL, s * thumb * 0.5)]
    spec[f"Bip01 {side} Finger01"] = [(ROLL, s * thumb * 0.8)]
    return spec


# --------------------------------------------------------------- interpolado

def _ease(t):
    return 0.5 - 0.5 * math.cos(math.pi * max(0.0, min(1.0, t)))


def _blend(pose_a, pose_b, t, ease=True):
    k = _ease(t) if ease else t
    out = {}
    for name in set(pose_a) | set(pose_b):
        qa, oa = pose_a.get(name, (IDENTITY, None))
        qb, ob = pose_b.get(name, (IDENTITY, None))
        q = qslerp(qa, qb, k)
        if oa or ob:
            oa = oa or (0.0, 0.0, 0.0)
            ob = ob or (0.0, 0.0, 0.0)
            off = tuple(a + (b - a) * k for a, b in zip(oa, ob))
        else:
            off = None
        out[name] = (q, off)
    return out


def build_ban(rig, name, keyposes, fps=30, cyclic=False, sample_ms=None,
              skip_bones=(SPINE_BASE,), ease=True, post=None):
    """keyposes: [(t_ms, pose_resuelta)] -> BAN muestreado a `fps`.

    Entre poses clave se interpola con slerp y el archivo final lleva un
    keyframe cada 1/fps para no depender de como interpole el motor. Con
    `ease` se suaviza cada tramo con una coseno (util cuando las poses las pone
    uno a mano y estan muy separadas); al remontar una animacion original hay
    que dejarlo en False, porque el ritmo ya viene en la separacion de las
    muestras y suavizar cada tramo lo haria a saltos.
    """
    keys = sorted(keyposes, key=lambda k: k[0])
    duration = keys[-1][0]
    step = sample_ms or int(round(1000.0 / fps))

    times = list(range(0, duration + 1, step))
    if times[-1] != duration:
        times.append(duration)

    tracks = {b: ban_fmt.BoneTrack(name=b) for b in rig.order
              if b not in skip_bones}
    for t in times:
        i = 0
        while i + 1 < len(keys) and keys[i + 1][0] <= t:
            i += 1
        t0, p0 = keys[i]
        if i + 1 < len(keys):
            t1, p1 = keys[i + 1]
            u = (t - t0) / (t1 - t0) if t1 > t0 else 0.0
            pose = _blend(p0, p1, u, ease=ease)
        else:
            pose = p0
        if post is not None:
            pose = post(t, pose)
        locals_, _ = rig.solve(pose)
        for bone, track in tracks.items():
            f = locals_[bone]
            track.keyframes.append((f.q, f.t))

    a = ban_fmt.BAN()
    a.name = name
    a.duration_ms = duration
    a.fps = fps
    a.type = ban_fmt.TYPE_CYCLIC if cyclic else ban_fmt.TYPE_ONESHOT
    a.key_times = times
    a.tracks = [tracks[b] for b in rig.order if b in tracks]
    return a


# --------------------------------------------------------------- coreografia
# Un golpe de pico: guardia -> hundirse -> alzar sobre el hombro derecho ->
# descargar contra el suelo -> rebote -> guardia. De cada pose se declara el
# tronco, el brazo derecho (FK) y a donde apunta el pico; la muneca derecha y
# el brazo izquierdo se resuelven solos.

def _torso(lean, twist, head_pitch=0.0, hip=(0.0, 0.0, 0.0)):
    """lean>0 = inclinarse hacia DELANTE, twist>0 = girar hacia su derecha.

    Ojo con el signo: PITCH (+X) mueve hacia delante lo que cuelga hacia abajo
    (un brazo caido, un muslo) pero hacia ATRAS lo que apunta hacia arriba (la
    columna, el cuello). Por eso la columna lleva el angulo negado.

    Las piernas NO se tocan aqui: los pies van clavados con IK, asi que la
    cadera se mueve libre y las rodillas se adaptan solas.
    """
    return {
        "Bip01": [("move", tuple(hip))],
        "Bip01 Spine": [(PITCH, -lean * 0.45), (YAW, twist * 0.45)],
        "Bip01 Spine1": [(PITCH, -lean * 0.55), (YAW, twist * 0.55)],
        "Bip01 Neck": [(PITCH, -head_pitch * 0.4)],
        "Bip01 Head": [(PITCH, -head_pitch * 0.6)],
    }


class Foot:
    """Donde pisa un pie: punto de los dedos + orientacion de la planta."""

    __slots__ = ("toe", "yaw", "pitch")

    def __init__(self, toe, yaw=0.0, pitch=0.0):
        self.toe = toe
        self.yaw = yaw
        self.pitch = pitch


# Postura de picado: pie izquierdo adelantado, derecho atras y abierto, como
# quien va a descargar un golpe. Se mantiene igual en todas las poses clave,
# de modo que los pies no se mueven ni un milimetro durante el golpe.
MINING_STANCE = {
    "L": Foot(toe=(2.30, 0.0, -2.60), yaw=14.0),
    "R": Foot(toe=(-2.70, 0.0, 1.60), yaw=-20.0),
}


class KeyPose:
    """Pose clave declarativa: todo en coordenadas de MUNDO.

    Se dice donde pisa cada pie, donde esta la cadera, donde va la mano derecha
    y hacia donde apunta el pico; hombros, codos, munecas, rodillas y tobillos
    los resuelve la IK. Asi la coreografia se lee (y se verifica) en el mismo
    espacio en el que se mira la animacion.
    """

    def __init__(self, t, lean, twist, head, hip, r_hand_at, shaft_dir,
                 spike_dir, feet, grip_at=None, l_hand_at=None, clavicle=0.0,
                 fingers=(62.0, 58.0)):
        self.t = t
        self.hip = hip                    # desplazamiento de la cadera
        self.torso = _torso(lean, twist, head, hip)
        self.r_hand_at = r_hand_at        # posicion de la mano derecha
        self.shaft_dir = shaft_dir        # a donde mira el mango
        self.spike_dir = spike_dir        # a donde mira la pua de picar
        self.feet = feet                  # {"L": Foot, "R": Foot}
        self.grip_at = grip_at            # agarre de la izquierda en el mango
        self.l_hand_at = l_hand_at        # ...o mano izquierda suelta
        self.clavicle = clavicle
        self.fingers = fingers            # cierre de dedos (derecha, izquierda)

    def resolve(self, rig, aim, tolerance=0.4):
        spec = dict(self.torso)
        if self.clavicle:
            spec["Bip01 R Clavicle"] = [(ROLL, self.clavicle)]
        spec.update(grip_fingers("R", self.fingers[0]))
        spec.update(grip_fingers("L", self.fingers[1]))
        pose = pose_from_spec(spec)
        info = {}

        # 1) pies clavados: la cadera ya esta puesta, las piernas se adaptan
        for side, foot in self.feet.items():
            pose, info["leg_" + side] = solve_leg(
                rig, pose, side, foot.toe, yaw=foot.yaw, pitch=foot.pitch)

        # 2) brazo derecho hasta la posicion pedida
        pose, info["arm_R"] = solve_arm(rig, pose, R_ARM, self.r_hand_at)
        # 3) muneca derecha: orienta mango y pua
        pose["Bip01 R Hand"] = (aim.solve(pose, self.shaft_dir,
                                          self.spike_dir), None)

        # 4) mano izquierda: o agarra el mango, o va a su punto libre
        if self.grip_at is not None:
            # El brazo mide ~5.5 unidades, asi que un punto fijo del mango se
            # sale del alcance en algunas poses: se desliza el agarre hacia el
            # puno derecho hasta que la mano llega de verdad.
            _, worlds = rig.solve(pose)
            axis = normalize(self.shaft_dir)
            best = None
            d = self.grip_at
            while d > 0.05:
                # la mano no va CENTRADA en el eje del mango sino apoyada a un
                # lado (el que da al hombro), a la distancia que ocupa el propio
                # mango, para que los dedos lo puedan envolver
                base = aim.point(worlds, (0.0, 0.0, -d))
                to_shoulder = sub(worlds["Bip01 L UpperArm"].t, base)
                perp = normalize(sub(to_shoulder,
                                     mul(axis, dot(to_shoulder, axis))))
                target = add(base, mul(perp, GRIP_OFFSET))
                trial, err = solve_arm(rig, pose, L_ARM, target)
                if best is None or err < best[1]:
                    best = (trial, err, d)
                if err < tolerance:
                    break
                d -= 0.4
            pose, info["arm_L"], info["grip"] = best
            # Los dedos tienen que CRUZAR el mango para envolverlo: si se
            # apuntan a lo largo del mango se quedan sobresaliendo de punta.
            # La direccion de cruce es hacia donde alcanza el brazo, quitandole
            # la componente paralela al mango.
            _, worlds = rig.solve(pose)
            reach = sub(worlds["Bip01 L Hand"].t,
                        worlds["Bip01 L UpperArm"].t)
            across = sub(reach, mul(axis, dot(reach, axis)))
            pose["Bip01 L Hand"] = (
                aim_extra(rig, pose, "Bip01 L Hand", rig.finger_dir("L"),
                          across), None)
        else:
            pose, info["arm_L"] = solve_arm(rig, pose, L_ARM, self.l_hand_at)
            info["grip"] = 0.0
        return pose, info


# El brazo mide ~5.5 unidades y los hombros estan en X=+-1.5: para que las dos
# manos coincidan en el mango, el pico se sujeta CENTRADO delante del cuerpo,
# no al costado derecho (con la mano derecha en X=-3 la izquierda no llega).
# La cadera baja de 9.87 (reposo) a ~9.0 porque la postura es abierta.
MINING_KEYPOSES = [
    # guardia: pico delante, apuntando al suelo
    KeyPose(t=0, lean=15, twist=-6, head=16, hip=(0.0, -0.75, -0.2),
            r_hand_at=(-1.1, 12.4, -2.6), shaft_dir=(0.16, -0.50, -0.85),
            spike_dir=(0.0, -0.72, 0.69), grip_at=1.9, feet=MINING_STANCE),
    # anticipacion: el cuerpo se hunde antes de subir
    KeyPose(t=170, lean=21, twist=-11, head=18, hip=(0.0, -1.15, -0.35),
            r_hand_at=(-1.2, 11.6, -2.3), shaft_dir=(0.18, -0.38, -0.91),
            spike_dir=(0.0, -0.80, 0.60), grip_at=1.9, feet=MINING_STANCE),
    # alzado: el pico sube por encima del hombro derecho
    KeyPose(t=430, lean=-16, twist=24, head=6, hip=(0.0, -0.62, 0.25),
            r_hand_at=(-1.9, 16.1, 1.0), shaft_dir=(-0.16, 0.74, 0.65),
            spike_dir=(0.0, 0.55, -0.84), grip_at=2.0, feet=MINING_STANCE,
            clavicle=-10),
    # tope del alzado: se mantiene un instante (da lectura al golpe)
    KeyPose(t=530, lean=-19, twist=26, head=4, hip=(0.0, -0.58, 0.30),
            r_hand_at=(-1.8, 16.6, 1.4), shaft_dir=(-0.18, 0.76, 0.63),
            spike_dir=(0.0, 0.52, -0.85), grip_at=2.0, feet=MINING_STANCE,
            clavicle=-10),
    # golpe: descarga contra el suelo, tronco doblado hacia delante
    KeyPose(t=660, lean=46, twist=-12, head=26, hip=(0.0, -1.45, -0.55),
            r_hand_at=(-1.3, 11.0, -3.6), shaft_dir=(0.06, -0.74, -0.67),
            spike_dir=(0.0, -0.96, -0.28), grip_at=1.8, feet=MINING_STANCE),
    # rebote
    KeyPose(t=780, lean=37, twist=-10, head=22, hip=(0.0, -1.10, -0.40),
            r_hand_at=(-1.3, 11.6, -3.4), shaft_dir=(0.10, -0.62, -0.78),
            spike_dir=(0.0, -0.90, -0.44), grip_at=1.9, feet=MINING_STANCE),
    # vuelta a la guardia (identica a t=0: el ciclo encadena)
    KeyPose(t=1000, lean=15, twist=-6, head=16, hip=(0.0, -0.75, -0.2),
            r_hand_at=(-1.1, 12.4, -2.6), shaft_dir=(0.16, -0.50, -0.85),
            spike_dir=(0.0, -0.72, 0.69), grip_at=1.9, feet=MINING_STANCE),
]

IMPACT_MS = 660           # instante del golpe (evento del ani_group del .bsr)
DURATION_MS = MINING_KEYPOSES[-1].t


# ------------------------------------------------------- caminar con el pico
# Medido en `chinaman_fighter_walkforward.ban`: ciclo de 1166 ms, ciclica, la
# raiz NO avanza en Z (la animacion va "en el sitio" y el motor mueve al
# personaje), la cadera oscila entre 9.77 y 10.03 y el pie que pisa se desliza
# hacia atras unas 9 unidades. El .bsr declara cuanto avanza por ciclo en
# `walk_length` (17.0 en el andar con lanza del personaje original).

WALK_MS = 1166
WALK_STRIDE = 3.6          # media zancada: de -3.6 (delante) a +3.6 (detras)
WALK_LIFT = 1.35           # cuanto levanta el pie en el vuelo
WALK_STANCE = 0.62         # fraccion del ciclo con el pie en el suelo
WALK_WIDTH = 1.65          # separacion lateral de los pies
WALK_LENGTH = 2.0 * 2.0 * WALK_STRIDE    # avance por ciclo -> ani_group
# Fases muestreadas: las cuatro primeras reparten el apoyo y las cuatro
# ultimas el vuelo, de modo que los extremos de la zancada caen justo en
# una pose clave y no se redondean.
WALK_PHASES = sorted({round(p, 4) for p in
                      [0.0, 0.155, 0.31, 0.465, WALK_STANCE, 0.715,
                       0.81, 0.905]
                      for p in (p, (p + 0.5) % 1.0)})


def walk_foot(phase, side):
    """Trayectoria de un pie en el ciclo. phase 0 = pisa delante."""
    phase %= 1.0
    x = WALK_WIDTH if side == "L" else -WALK_WIDTH
    if phase < WALK_STANCE:                      # apoyo: se desliza hacia atras
        u = phase / WALK_STANCE
        z = -WALK_STRIDE + 2.0 * WALK_STRIDE * u
        # al pisar de talon la puntera aun esta levantada; baja enseguida
        y = 0.42 * max(0.0, 1.0 - u / 0.12)
        pitch = 14.0 * max(0.0, 1.0 - u / 0.18) - 26.0 * max(0.0, u - 0.75) * 4.0
    else:                                        # vuelo: vuelve hacia delante
        u = (phase - WALK_STANCE) / (1.0 - WALK_STANCE)
        z = WALK_STRIDE - 2.0 * WALK_STRIDE * u
        y = WALK_LIFT * math.sin(math.pi * u) ** 0.8
        pitch = -22.0 * (1.0 - u) + 12.0 * u
    yaw = 6.0 if side == "L" else -6.0
    return Foot(toe=(x, y, z), yaw=yaw, pitch=pitch)


def walk_keyposes(phases=None):
    """Ciclo de andar con el pico apoyado en el hombro derecho.

    La mano derecha lo sujeta a la altura de la cadera y el mango sale hacia
    arriba y atras, de modo que la cabeza del pico queda detras del hombro. El
    brazo izquierdo bracea libre, en oposicion a la pierna izquierda.
    """
    phases = list(phases or WALK_PHASES) + [1.0]
    poses = []
    for phase in phases:
        t = int(round(WALK_MS * phase))
        # el tronco acompana: la cadera baja en el doble apoyo (pies muy
        # separados) y sube a media zancada, y los hombros contrarrotan
        bob = -0.28 - 0.26 * math.cos(4.0 * math.pi * phase)
        sway = 0.22 * math.sin(2.0 * math.pi * phase)
        twist = 7.0 * math.sin(2.0 * math.pi * phase)
        # braceo izquierdo en oposicion a la pierna izquierda
        swing = math.sin(2.0 * math.pi * phase)
        l_hand = (2.35 + 0.25 * swing, 10.6 + 0.35 * abs(swing),
                  -2.2 * swing + 0.2)
        # el pico acompana el paso: sube y baja con la cadera y cabecea un poco
        poses.append(KeyPose(
            t=t, lean=6, twist=twist, head=2, hip=(sway, bob, 0.0),
            r_hand_at=(-3.05, 11.30 + bob * 0.8, -0.5),
            # el mango sale hacia arriba y hacia FUERA del hombro derecho: si
            # va pegado al cuerpo, la cabeza del pico roza la del personaje
            shaft_dir=(-0.36 + 0.05 * swing, 0.66, 0.66),
            spike_dir=(0.0, 0.10, -0.99),
            l_hand_at=l_hand, feet={"L": walk_foot(phase, "L"),
                                    "R": walk_foot(phase + 0.5, "R")},
            fingers=(66.0, 24.0)))
    return poses


def resolve_keyposes(rig, keyposes=None, hand="Bip01 R Hand",
                     attach="Bip01 R HandMid"):
    """Resuelve munecas, brazos y piernas de cada pose.

    Devuelve ([(t, pose)], [info por pose], aim).
    """
    aim = WeaponAim(rig, hand=hand, attach=attach)
    out, info = [], []
    for kp in (keyposes or MINING_KEYPOSES):
        pose, data = kp.resolve(rig, aim)
        out.append((kp.t, pose))
        info.append(data)
    return out, info, aim


def build_mining(skel, name="chinaman_mining", fps=30, cyclic=False):
    rig = Rig(skel)
    keys, info, aim = resolve_keyposes(rig)
    anim = build_ban(rig, name, keys, fps=fps, cyclic=cyclic)
    return rig, anim, aim, info


def build_walk(skel, name="chinaman_mining_walk", fps=30):
    rig = Rig(skel)
    keys, info, aim = resolve_keyposes(rig, walk_keyposes())
    anim = build_ban(rig, name, keys, fps=fps, cyclic=True)
    return rig, anim, aim, info
