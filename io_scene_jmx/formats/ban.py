"""JMXVBAN 0102 — animación esquelética (.ban).

Tiempos de keyframe globales en milisegundos + por cada hueso una pista de
(cuaternión, traslación) relativa al hueso padre. Las pistas se emparejan
con el .bsk por nombre de hueso.
"""

from dataclasses import dataclass, field
from .binary import Reader, Writer

SIGNATURE = "JMXVBAN 0102"

TYPE_ONESHOT = 0
TYPE_CYCLIC = 1


@dataclass
class BoneTrack:
    name: str = ""
    # keyframes: list[((x,y,z,w), (x,y,z))] — misma cantidad que key_times
    keyframes: list = field(default_factory=list)


@dataclass
class BAN:
    name: str = ""
    duration_ms: int = 0
    fps: int = 30
    type: int = TYPE_ONESHOT
    unk0: int = 0
    unk1: int = 0
    key_times: list = field(default_factory=list)   # ms, uno por keyframe
    tracks: list = field(default_factory=list)      # list[BoneTrack]


def read(data: bytes) -> BAN:
    r = Reader(data)
    r.signature(SIGNATURE)

    a = BAN()
    a.unk0 = r.i32()
    a.unk1 = r.i32()
    a.name = r.string()
    a.duration_ms = r.i32()
    a.fps = r.i32()
    a.type = r.i32()

    key_count = r.u32()
    a.key_times = [r.u32() for _ in range(key_count)]

    bone_count = r.u32()
    for _ in range(bone_count):
        t = BoneTrack()
        t.name = r.string()
        kf_count = r.u32()
        for _ in range(kf_count):
            rot = r.quat()
            trans = r.vec3()
            t.keyframes.append((rot, trans))
        a.tracks.append(t)

    return a


def write(a: BAN) -> bytes:
    w = Writer()
    w.signature(SIGNATURE)
    w.i32(a.unk0)
    w.i32(a.unk1)
    w.string(a.name)
    w.i32(a.duration_ms)
    w.i32(a.fps)
    w.i32(a.type)

    w.u32(len(a.key_times))
    for t in a.key_times:
        w.u32(t)

    w.u32(len(a.tracks))
    for track in a.tracks:
        w.string(track.name)
        w.u32(len(track.keyframes))
        for rot, trans in track.keyframes:
            w.quat(rot)
            w.vec3(trans)

    return w.data()
