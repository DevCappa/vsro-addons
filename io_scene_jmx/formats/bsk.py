"""JMXVBSK 0101 — esqueleto (.bsk).

Cada hueso guarda tres juegos de transformación (cuaternión DX x,y,z,w +
traslación): relativa al padre, al origen del mundo y al armature local.
Los huesos se referencian entre sí por nombre (padre e hijos).
"""

from dataclasses import dataclass, field
from .binary import Reader, Writer

SIGNATURE = "JMXVBSK 0101"

BONE_TYPE_BONE = 0    # CPrimBone
BONE_TYPE_DUMMY = 1   # CPrimDummy


@dataclass
class Bone:
    type: int = BONE_TYPE_BONE
    name: str = ""
    parent: str = ""                 # vacío = raíz

    rot_to_parent: tuple = (0.0, 0.0, 0.0, 1.0)
    trans_to_parent: tuple = (0.0, 0.0, 0.0)
    rot_to_world: tuple = (0.0, 0.0, 0.0, 1.0)
    trans_to_world: tuple = (0.0, 0.0, 0.0)
    rot_to_local: tuple = (0.0, 0.0, 0.0, 1.0)
    trans_to_local: tuple = (0.0, 0.0, 0.0)

    children: list = field(default_factory=list)  # nombres


@dataclass
class BSK:
    bones: list = field(default_factory=list)
    unk0: int = 0
    unk1: int = 0

    def find(self, name: str):
        for b in self.bones:
            if b.name == name:
                return b
        return None


def read(data: bytes) -> BSK:
    r = Reader(data)
    r.signature(SIGNATURE)

    skel = BSK()
    count = r.u32()
    for _ in range(count):
        b = Bone()
        b.type = r.u8()
        b.name = r.string()
        b.parent = r.string()
        b.rot_to_parent = r.quat()
        b.trans_to_parent = r.vec3()
        b.rot_to_world = r.quat()
        b.trans_to_world = r.vec3()
        b.rot_to_local = r.quat()
        b.trans_to_local = r.vec3()
        child_count = r.u32()
        b.children = [r.string() for _ in range(child_count)]
        skel.bones.append(b)

    skel.unk0 = r.u32()
    skel.unk1 = r.u32()
    return skel


def write(skel: BSK) -> bytes:
    w = Writer()
    w.signature(SIGNATURE)
    w.u32(len(skel.bones))
    for b in skel.bones:
        w.u8(b.type)
        w.string(b.name)
        w.string(b.parent)
        w.quat(b.rot_to_parent)
        w.vec3(b.trans_to_parent)
        w.quat(b.rot_to_world)
        w.vec3(b.trans_to_world)
        w.quat(b.rot_to_local)
        w.vec3(b.trans_to_local)
        w.u32(len(b.children))
        for c in b.children:
            w.string(c)
    w.u32(skel.unk0)
    w.u32(skel.unk1)
    return w.data()
