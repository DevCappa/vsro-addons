"""Animaciones procedurales del pico como arma (esqueleto Bone01 + ai_start/ai_end).

A diferencia de las animaciones de personaje, estas se generan desde cero sin
necesitar archivos originales del cliente. El arma se mueve alrededor de su
puno (Bone01) para simular reposo, golpe y andar.

Los .ban guardan transformaciones relativas al padre; Bone01 es la raiz, asi
que basta girarla directamente en ejes de mundo (X=pitch, Y=yaw, Z=roll).
"""

from formats import ban as ban_fmt

from .charanim import PITCH, ROLL, YAW, Rig, build_ban, pose_from_spec


def _key(**rotaciones):
    """rotaciones: {hueso: [(eje, grados), ...]} -> pose resuelta."""
    spec = {}
    for bone, ops in rotaciones.items():
        spec[bone] = list(ops)
    return pose_from_spec(spec)


def build_stand(skel, name="pickaxe_stand", fps=30, cyclic=True):
    """Reposo: ligero balanceo para que el arma no este estatica."""
    rig = Rig(skel)
    return build_ban(rig, name, [
        (0, _key(Bone01=[(PITCH, 0.0), (ROLL, 0.0)])),
        (500, _key(Bone01=[(PITCH, 1.5), (ROLL, -0.8)])),
        (1000, _key(Bone01=[(PITCH, 0.0), (ROLL, 0.0)])),
        (1500, _key(Bone01=[(PITCH, -1.0), (ROLL, 0.6)])),
        (2000, _key(Bone01=[(PITCH, 0.0), (ROLL, 0.0)])),
    ], fps=fps, cyclic=cyclic)


def build_attack(skel, name="pickaxe_attack", fps=30):
    """Golpe de pico: arma baja desde la guardia hasta el suelo y vuelve."""
    rig = Rig(skel)
    return build_ban(rig, name, [
        (0, _key(Bone01=[(PITCH, 0.0), (ROLL, 0.0)])),
        (200, _key(Bone01=[(PITCH, -25.0), (ROLL, 5.0)])),
        (450, _key(Bone01=[(PITCH, 55.0), (ROLL, -8.0)])),
        (600, _key(Bone01=[(PITCH, 48.0), (ROLL, -6.0)])),
        (800, _key(Bone01=[(PITCH, 12.0), (ROLL, 2.0)])),
        (1000, _key(Bone01=[(PITCH, 0.0), (ROLL, 0.0)])),
    ], fps=fps, cyclic=False)


def build_walk(skel, name="pickaxe_walk", fps=30, cyclic=True):
    """Andar: balanceo del arma en contraste con el paso."""
    rig = Rig(skel)
    return build_ban(rig, name, [
        (0, _key(Bone01=[(ROLL, 0.0), (YAW, 0.0)])),
        (250, _key(Bone01=[(ROLL, 3.0), (YAW, 1.5)])),
        (500, _key(Bone01=[(ROLL, 0.0), (YAW, 0.0)])),
        (750, _key(Bone01=[(ROLL, -3.0), (YAW, -1.5)])),
        (1000, _key(Bone01=[(ROLL, 0.0), (YAW, 0.0)])),
    ], fps=fps, cyclic=cyclic)
