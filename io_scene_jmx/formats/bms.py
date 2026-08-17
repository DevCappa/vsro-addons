"""JMXVBMS 0110 — malla 3D (.bms).

Estructura: cabecera con offsets absolutos a cada sección (vértices,
skinning, caras, cloth, bounding box, nav mesh...). Se parsean por completo
las secciones de geometría; las secciones no documentadas o que no se
editan en Blender (cloth, bbox, occlusion, navmesh) se preservan como bytes
crudos y se reemiten idénticas al guardar, recalculando los offsets.
"""

from dataclasses import dataclass, field
from .binary import Reader, Writer

SIGNATURE = "JMXVBMS 0110"

# Flags de VertexFlag
VF_LIGHTMAP_UV = 0x400
VF_MORPHING = 0x800
VF_EXTRA_VECTORS = 0x1000

# Nombres de secciones que se preservan crudas, en el orden de la cabecera
RAW_SECTIONS = (
    "cloth_vertex", "cloth_edge", "bounding_box",
    "occlusion_portals", "nav_mesh", "skinned_nav_mesh", "unk9",
)


@dataclass
class Vertex:
    position: tuple = (0.0, 0.0, 0.0)
    normal: tuple = (0.0, 0.0, 1.0)
    uv: tuple = (0.0, 0.0)
    uv_lightmap: tuple = None      # solo si VF_LIGHTMAP_UV
    morph_data: bytes = None       # 36 bytes, solo si VF_MORPHING
    float0: float = 1.0
    int0: int = 0xFFFFFFFF
    int1: int = 0xFFFFFFFF


@dataclass
class BMS:
    name: str = ""
    material: str = ""
    nav_flag: int = 0
    vertex_flag: int = 0
    sub_prim_count: int = 1
    unk0: int = 0
    unk2: int = 0
    unk3: int = 0

    vertices: list = field(default_factory=list)     # list[Vertex]
    lightmap_path: str = ""
    extra_vectors: list = field(default_factory=list)  # list[(vec3, vec3)] si VF_EXTRA_VECTORS

    bone_names: list = field(default_factory=list)   # nombres referenciando al .bsk
    # skin: por vértice (bone_index1, weight1, bone_index2, weight2); pesos ushort 0..0xFFFF
    skin: list = field(default_factory=list)

    faces: list = field(default_factory=list)        # list[(a, b, c)]

    # Secciones preservadas crudas: {nombre: bytes}
    raw_sections: dict = field(default_factory=dict)


def read(data: bytes) -> BMS:
    r = Reader(data)
    r.signature(SIGNATURE)

    offsets = {
        "vertex": r.u32(),
        "skin": r.u32(),
        "face": r.u32(),
        "cloth_vertex": r.u32(),
        "cloth_edge": r.u32(),
        "bounding_box": r.u32(),
        "occlusion_portals": r.u32(),
        "nav_mesh": r.u32(),
        "skinned_nav_mesh": r.u32(),
        "unk9": r.u32(),
    }

    m = BMS()
    m.unk0 = r.u32()
    m.nav_flag = r.u32()
    m.sub_prim_count = r.u32()
    m.vertex_flag = r.u32()
    m.unk2 = r.u32()
    m.name = r.string()
    m.material = r.string()
    m.unk3 = r.u32()

    # Límites de cada sección: offset ordenado siguiente (o EOF)
    sorted_offs = sorted(v for v in offsets.values() if v) + [len(data)]

    def section_end(start):
        for o in sorted_offs:
            if o > start:
                return o
        return len(data)

    # --- Vértices ---
    r.seek(offsets["vertex"])
    count = r.u32()
    for _ in range(count):
        v = Vertex()
        v.position = r.vec3()
        v.normal = r.vec3()
        v.uv = r.vec2()
        if m.vertex_flag & VF_LIGHTMAP_UV:
            v.uv_lightmap = r.vec2()
        if m.vertex_flag & VF_MORPHING:
            v.morph_data = r.read(36)
        v.float0 = r.f32()
        v.int0 = r.u32()
        v.int1 = r.u32()
        m.vertices.append(v)
    if m.vertex_flag & VF_LIGHTMAP_UV:
        m.lightmap_path = r.string()
    if m.vertex_flag & VF_EXTRA_VECTORS:
        n = r.u32()
        m.extra_vectors = [(r.vec3(), r.vec3()) for _ in range(n)]

    # --- Skinning (opcional: mallas estáticas tienen offset 0) ---
    if offsets["skin"]:
        r.seek(offsets["skin"])
        bone_count = r.u32()
        m.bone_names = [r.string() for _ in range(bone_count)]
        for _ in range(count):
            b1 = r.u8(); w1 = r.u16()
            b2 = r.u8(); w2 = r.u16()
            m.skin.append((b1, w1, b2, w2))

    # --- Caras ---
    r.seek(offsets["face"])
    face_count = r.u32()
    m.faces = [(r.u16(), r.u16(), r.u16()) for _ in range(face_count)]

    # --- Secciones preservadas crudas ---
    for key in RAW_SECTIONS:
        off = offsets[key]
        if off:
            m.raw_sections[key] = data[off:section_end(off)]

    return m


def write(m: BMS) -> bytes:
    w = Writer()
    w.signature(SIGNATURE)

    # Reservar los 10 offsets; se parchean al final
    header_pos = w.tell()
    for _ in range(10):
        w.u32(0)

    w.u32(m.unk0)
    w.u32(m.nav_flag)
    w.u32(m.sub_prim_count)
    w.u32(m.vertex_flag)
    w.u32(m.unk2)
    w.string(m.name)
    w.string(m.material)
    w.u32(m.unk3)

    offsets = {}

    # --- Vértices ---
    offsets["vertex"] = w.tell()
    w.u32(len(m.vertices))
    for v in m.vertices:
        w.vec3(v.position)
        w.vec3(v.normal)
        w.vec2(v.uv)
        if m.vertex_flag & VF_LIGHTMAP_UV:
            w.vec2(v.uv_lightmap or (0.0, 0.0))
        if m.vertex_flag & VF_MORPHING:
            w.raw(v.morph_data or bytes(36))
        w.f32(v.float0)
        w.u32(v.int0)
        w.u32(v.int1)
    if m.vertex_flag & VF_LIGHTMAP_UV:
        w.string(m.lightmap_path)
    if m.vertex_flag & VF_EXTRA_VECTORS:
        w.u32(len(m.extra_vectors))
        for a, b in m.extra_vectors:
            w.vec3(a)
            w.vec3(b)

    # --- Skinning ---
    if m.bone_names:
        offsets["skin"] = w.tell()
        w.u32(len(m.bone_names))
        for name in m.bone_names:
            w.string(name)
        for b1, w1, b2, w2 in m.skin:
            w.u8(b1); w.u16(w1)
            w.u8(b2); w.u16(w2)
    else:
        offsets["skin"] = 0

    # --- Caras ---
    offsets["face"] = w.tell()
    w.u32(len(m.faces))
    for a, b, c in m.faces:
        w.u16(a); w.u16(b); w.u16(c)

    # --- Secciones crudas ---
    for key in RAW_SECTIONS:
        blob = m.raw_sections.get(key)
        if blob:
            offsets[key] = w.tell()
            w.raw(blob)
        else:
            offsets[key] = 0

    # Parchear offsets en el orden de la cabecera
    order = ("vertex", "skin", "face", "cloth_vertex", "cloth_edge",
             "bounding_box", "occlusion_portals", "nav_mesh",
             "skinned_nav_mesh", "unk9")
    for i, key in enumerate(order):
        w.patch_u32(header_pos + i * 4, offsets[key])

    return w.data()
