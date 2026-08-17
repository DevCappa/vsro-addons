"""JMXVRES 0109 — recurso compuesto (.bsr).

El .bsr es la RAÍZ del árbol de dependencias de un objeto del juego:

    .bsr ── materiales ──▶ .bmt ──▶ .ddj (texturas)
        ├── mallas ──────▶ .bms
        ├── esqueleto ───▶ .bsk
        └── animaciones ─▶ .ban

Todas las referencias son rutas relativas a la raíz del pk2 (Data.pk2).
Las secciones se localizan mediante offsets absolutos en la cabecera.

La sección ModPalette (y los datos extra no documentados que puedan seguir
a una sección) se preservan como bytes crudos para garantizar round-trip.
"""

from dataclasses import dataclass, field
from .binary import Reader, Writer

SIGNATURE = "JMXVRES 0109"

# Orden de los offsets en la cabecera
HEADER_OFFSET_KEYS = (
    "material", "mesh", "skeleton", "animation",
    "mesh_group", "ani_group", "mod_palette", "collision",
)


@dataclass
class AniGroupEntry:
    type: int = 0
    file_index: int = 0
    events: list = field(default_factory=list)       # list[(key_time, type, index, unk)]
    walk_length: float = 0.0
    walk_points: list = field(default_factory=list)  # list[(x, y)]


@dataclass
class AniGroup:
    name: str = ""
    entries: list = field(default_factory=list)


@dataclass
class MeshGroup:
    name: str = ""
    file_indices: list = field(default_factory=list)


@dataclass
class Collision:
    mesh_path: str = ""
    # bounding box: 24 bytes = 6 floats (min xyz + max xyz). La doc escribe
    # "24 float[]" pero el 24 son BYTES, no la cantidad de floats.
    box0: tuple = tuple([0.0] * 6)
    box1: tuple = tuple([0.0] * 6)
    matrix: bytes = None   # 64 bytes si existe


@dataclass
class BSR:
    # Flags de cabecera
    prim_mesh_flag: int = 0
    mod_data_flag: int = 0
    int2: int = 0
    int3: int = 0
    int4: int = 0

    # ObjectGeneralInfo
    type: int = 0
    category: int = 0
    name: str = ""
    unk0: int = 0
    unk1: int = 0
    reserved: bytes = bytes(40)

    collision: Collision = None
    material_sets: list = field(default_factory=list)  # list[(material_id, path)]
    mesh_paths: list = field(default_factory=list)      # list[(path, unk|None)]
    anim_type_version: int = 0x1000
    anim_user_define_type: int = 0
    anim_paths: list = field(default_factory=list)      # list[str]
    skeleton_path: str = ""
    attachment_bone: str = ""
    mesh_groups: list = field(default_factory=list)     # list[MeshGroup]
    ani_groups: list = field(default_factory=list)      # list[AniGroup]

    mod_palette_raw: bytes = b""       # sección no editable, preservada
    section_order: list = field(default_factory=list)  # orden original en archivo
    raw_extras: dict = field(default_factory=dict)      # bytes residuales por sección


def read(data: bytes) -> BSR:
    r = Reader(data)
    r.signature(SIGNATURE)

    offsets = {key: r.u32() for key in HEADER_OFFSET_KEYS}

    res = BSR()
    res.prim_mesh_flag = r.u32()
    res.mod_data_flag = r.u32()
    res.int2 = r.u32()
    res.int3 = r.u32()
    res.int4 = r.u32()

    # ObjectGeneralInfo (sigue inmediatamente a la cabecera)
    res.type = r.u16()
    res.category = r.u16()
    res.name = r.string()
    res.unk0 = r.u32()
    res.unk1 = r.u32()
    res.reserved = r.read(40)

    # Orden original de las secciones y límites de cada una
    present = [(off, key) for key, off in offsets.items() if off]
    present.sort()
    res.section_order = [key for _, key in present]
    sorted_offs = [off for off, _ in present] + [len(data)]

    def section_end(start):
        for o in sorted_offs:
            if o > start:
                return o
        return len(data)

    def keep_residual(key):
        """Preserva bytes entre el fin del parseo y el inicio de la siguiente sección."""
        end = section_end(offsets[key])
        if r.tell() < end:
            res.raw_extras[key] = data[r.tell():end]

    # --- Collision ---
    if offsets["collision"]:
        r.seek(offsets["collision"])
        c = Collision()
        c.mesh_path = r.string()
        c.box0 = tuple(r.f32() for _ in range(6))
        c.box1 = tuple(r.f32() for _ in range(6))
        if r.u32() == 1:
            c.matrix = r.read(64)
        res.collision = c
        keep_residual("collision")

    # --- Material sets ---
    if offsets["material"]:
        r.seek(offsets["material"])
        for _ in range(r.u32()):
            mat_id = r.u32()
            res.material_sets.append((mat_id, r.string()))
        keep_residual("material")

    # --- Mallas ---
    if offsets["mesh"]:
        r.seek(offsets["mesh"])
        for _ in range(r.u32()):
            path = r.string()
            unk = r.u32() if (res.prim_mesh_flag & 1) else None
            res.mesh_paths.append((path, unk))
        keep_residual("mesh")

    # --- Animaciones ---
    if offsets["animation"]:
        r.seek(offsets["animation"])
        res.anim_type_version = r.u32()
        res.anim_user_define_type = r.u32()
        res.anim_paths = [r.string() for _ in range(r.u32())]
        keep_residual("animation")

    # --- Esqueleto ---
    if offsets["skeleton"]:
        r.seek(offsets["skeleton"])
        if r.u32() == 1:
            res.skeleton_path = r.string()
            res.attachment_bone = r.string()
        keep_residual("skeleton")

    # --- Grupos de mallas ---
    if offsets["mesh_group"]:
        r.seek(offsets["mesh_group"])
        for _ in range(r.u32()):
            g = MeshGroup()
            g.name = r.string()
            g.file_indices = [r.u32() for _ in range(r.u32())]
            res.mesh_groups.append(g)
        keep_residual("mesh_group")

    # --- Grupos de animación ---
    if offsets["ani_group"]:
        r.seek(offsets["ani_group"])
        for _ in range(r.u32()):
            g = AniGroup()
            g.name = r.string()
            for _ in range(r.u32()):
                e = AniGroupEntry()
                e.type = r.u32()
                e.file_index = r.u32()
                e.events = [(r.u32(), r.u32(), r.u32(), r.u32())
                            for _ in range(r.u32())]
                wp_count = r.u32()
                e.walk_length = r.f32()
                e.walk_points = [r.vec2() for _ in range(wp_count)]
                g.entries.append(e)
            res.ani_groups.append(g)
        keep_residual("ani_group")

    # --- ModPalette: se preserva cruda (formato modular no editable aquí) ---
    if offsets["mod_palette"]:
        start = offsets["mod_palette"]
        res.mod_palette_raw = data[start:section_end(start)]

    return res


def write(res: BSR) -> bytes:
    w = Writer()
    w.signature(SIGNATURE)

    header_pos = w.tell()
    for _ in HEADER_OFFSET_KEYS:
        w.u32(0)

    w.u32(res.prim_mesh_flag)
    w.u32(res.mod_data_flag)
    w.u32(res.int2)
    w.u32(res.int3)
    w.u32(res.int4)

    w.u16(res.type)
    w.u16(res.category)
    w.string(res.name)
    w.u32(res.unk0)
    w.u32(res.unk1)
    w.raw(res.reserved)

    offsets = {key: 0 for key in HEADER_OFFSET_KEYS}

    def emit(key):
        # Secciones sin contenido conservan offset 0 en la cabecera
        if key == "collision" and not res.collision:
            return
        if key == "mod_palette" and not res.mod_palette_raw:
            return
        offsets[key] = w.tell()
        if key == "collision":
            c = res.collision
            w.string(c.mesh_path)
            for f in c.box0:
                w.f32(f)
            for f in c.box1:
                w.f32(f)
            if c.matrix:
                w.u32(1)
                w.raw(c.matrix)
            else:
                w.u32(0)
        elif key == "material":
            w.u32(len(res.material_sets))
            for mat_id, path in res.material_sets:
                w.u32(mat_id)
                w.string(path)
        elif key == "mesh":
            w.u32(len(res.mesh_paths))
            for path, unk in res.mesh_paths:
                w.string(path)
                if res.prim_mesh_flag & 1:
                    w.u32(unk or 0)
        elif key == "animation":
            w.u32(res.anim_type_version)
            w.u32(res.anim_user_define_type)
            w.u32(len(res.anim_paths))
            for path in res.anim_paths:
                w.string(path)
        elif key == "skeleton":
            if res.skeleton_path:
                w.u32(1)
                w.string(res.skeleton_path)
                w.string(res.attachment_bone)
            else:
                w.u32(0)
        elif key == "mesh_group":
            w.u32(len(res.mesh_groups))
            for g in res.mesh_groups:
                w.string(g.name)
                w.u32(len(g.file_indices))
                for i in g.file_indices:
                    w.u32(i)
        elif key == "ani_group":
            w.u32(len(res.ani_groups))
            for g in res.ani_groups:
                w.string(g.name)
                w.u32(len(g.entries))
                for e in g.entries:
                    w.u32(e.type)
                    w.u32(e.file_index)
                    w.u32(len(e.events))
                    for ev in e.events:
                        for v in ev:
                            w.u32(v)
                    w.u32(len(e.walk_points))
                    w.f32(e.walk_length)
                    for p in e.walk_points:
                        w.vec2(p)
        elif key == "mod_palette":
            w.raw(res.mod_palette_raw)

        extra = res.raw_extras.get(key)
        if extra:
            w.raw(extra)

    order = res.section_order or list(HEADER_OFFSET_KEYS)
    for key in order:
        emit(key)

    for i, key in enumerate(HEADER_OFFSET_KEYS):
        w.patch_u32(header_pos + i * 4, offsets[key])

    return w.data()
