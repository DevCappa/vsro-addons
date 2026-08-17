"""JMXVDDJ 1000 — textura (.ddj).

Un .ddj es simplemente un archivo DDS (DirectDraw Surface) con una cabecera
JMX de 20 bytes por delante. Blender puede cargar DDS directamente, así que
la conversión es quitar/añadir esa cabecera.

Layout:
    12 bytes  firma "JMXVDDJ 1000"
     4 bytes  int   tamaño del buffer de textura
     4 bytes  int   tipo D3D9 (3=Texture 2D, 4=VolumeTexture, 5=CubeTexture)
     * bytes  payload DDS crudo
"""

from dataclasses import dataclass
from .binary import Reader, Writer

SIGNATURE = "JMXVDDJ 1000"

TYPE_TEXTURE = 3
TYPE_VOLUME = 4
TYPE_CUBE = 5


@dataclass
class DDJ:
    texture_type: int = TYPE_TEXTURE
    dds_data: bytes = b""


def read(data: bytes) -> DDJ:
    r = Reader(data)
    r.signature(SIGNATURE)
    buffer_size = r.i32()
    tex_type = r.i32()
    # buffer_size a veces incluye los 4 bytes del campo de tipo; usar el
    # resto real del archivo es lo robusto.
    payload = data[r.tell():]
    return DDJ(texture_type=tex_type, dds_data=payload)


def write(d: DDJ) -> bytes:
    w = Writer()
    w.signature(SIGNATURE)
    w.i32(len(d.dds_data) + 4)
    w.i32(d.texture_type)
    w.raw(d.dds_data)
    return w.data()


def to_dds(ddj_path: str, dds_path: str):
    with open(ddj_path, "rb") as f:
        d = read(f.read())
    with open(dds_path, "wb") as f:
        f.write(d.dds_data)


def from_dds(dds_path: str, ddj_path: str, texture_type: int = TYPE_TEXTURE):
    with open(dds_path, "rb") as f:
        payload = f.read()
    with open(ddj_path, "wb") as f:
        f.write(write(DDJ(texture_type=texture_type, dds_data=payload)))
