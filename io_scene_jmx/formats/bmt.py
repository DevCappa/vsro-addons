"""JMXVBMT 0102 — set de materiales (.bmt).

Un .bmt contiene N materiales; cada .bms referencia uno de ellos por nombre
(campo `material` de la malla). Colores estilo D3D9 (diffuse, ambient,
specular, emissive) + ruta de textura difusa y normal map opcional.
"""

from dataclasses import dataclass, field
from .binary import Reader, Writer

SIGNATURE = "JMXVBMT 0102"

# Bit del flag que habilita normal map
FLAG_NORMAL_MAP = 0x2000


@dataclass
class Material:
    name: str = ""
    diffuse: tuple = (1.0, 1.0, 1.0, 1.0)
    ambient: tuple = (1.0, 1.0, 1.0, 1.0)
    specular: tuple = (0.0, 0.0, 0.0, 1.0)
    emissive: tuple = (0.0, 0.0, 0.0, 1.0)
    unk_float0: float = 0.0
    flag: int = 0

    diffuse_map: str = ""
    dm_unk_float1: float = 0.0
    dm_unk_byte0: int = 0
    dm_unk_byte1: int = 0
    dm_is_absolute: bool = False   # ruta absoluta dentro del pk2

    normal_map: str = ""           # solo si flag & FLAG_NORMAL_MAP
    nm_unk_int0: int = 0


@dataclass
class BMT:
    materials: list = field(default_factory=list)

    def find(self, name: str):
        for m in self.materials:
            if m.name == name:
                return m
        return None


def read(data: bytes) -> BMT:
    r = Reader(data)
    r.signature(SIGNATURE)

    bmt = BMT()
    count = r.u32()
    for _ in range(count):
        m = Material()
        m.name = r.string()
        m.diffuse = r.color4()
        m.ambient = r.color4()
        m.specular = r.color4()
        m.emissive = r.color4()
        m.unk_float0 = r.f32()
        m.flag = r.u32()

        m.diffuse_map = r.string()
        m.dm_unk_float1 = r.f32()
        m.dm_unk_byte0 = r.u8()
        m.dm_unk_byte1 = r.u8()
        m.dm_is_absolute = bool(r.u8())

        if m.flag & FLAG_NORMAL_MAP:
            m.normal_map = r.string()
            m.nm_unk_int0 = r.u32()

        bmt.materials.append(m)

    return bmt


def write(bmt: BMT) -> bytes:
    w = Writer()
    w.signature(SIGNATURE)
    w.u32(len(bmt.materials))
    for m in bmt.materials:
        w.string(m.name)
        w.color4(m.diffuse)
        w.color4(m.ambient)
        w.color4(m.specular)
        w.color4(m.emissive)
        w.f32(m.unk_float0)
        w.u32(m.flag)

        w.string(m.diffuse_map)
        w.f32(m.dm_unk_float1)
        w.u8(m.dm_unk_byte0)
        w.u8(m.dm_unk_byte1)
        w.u8(1 if m.dm_is_absolute else 0)

        if m.flag & FLAG_NORMAL_MAP:
            w.string(m.normal_map)
            w.u32(m.nm_unk_int0)

    return w.data()
