"""JMXVEFF 0012/0013 — efecto de partículas (.efp / .eff).

Formato recursivo y polimórfico: un EFStoredObject raíz con controladores,
listas de "sources" (comandos con parámetros despachados por nombre), grafos
de blend (escala/color) y objetos hijos anidados.

El parser modela cada estructura con fidelidad suficiente para reescribirla
byte-exacta (round-trip verificado contra archivos reales). Los parámetros
polimórficos se guardan como bytes crudos junto a su tipo, para poder
exponerlos/editarlos tipados sin perder round-trip.

Este módulo NO depende de bpy.
"""

from dataclasses import dataclass, field
from .binary import Reader, Writer

SIGNATURE = "JMXVEFF "

# --- Tipos de EEParameter por nombre de comando (ParameterByCommandName) ---
P_NONE = "none"
P_FLOAT = "float"          # 4
P_VECTOR = "vector"        # 12
P_MATRIX = "matrix"        # 64
P_ANGLEVEC1 = "anglevec1"  # 12 + 12 = 24
P_AXISVEC4 = "axisvec4"    # 16 + 64 = 80
P_ROTVEC = "rotvec"        # 12 + 64 = 76
P_STATICEMIT = "staticemit"
P_FRAMESCALE = "framescale"        # 4 + n*12
P_FRAMEDIFFUSE = "framediffuse"    # 4 + n*4
P_FRAMEBANROT = "framebanrot"      # 4 + n*64
P_FRAMEBANPOS = "framebanpos"      # 4 + n*12
P_FRAMETEXSLIDE = "frametexslide"  # 12 + 4 + n*16
P_BLENDSCALEPTR = "blendscaleptr"  # 4

PARAM_BY_COMMAND = {
    "NeverExtinct": P_NONE, "NormalTimeExtinct": P_NONE, "NormalTimeLoop": P_NONE,
    "StaticEmit": P_STATICEMIT, "ProgramUpdate": P_NONE,
    "SetRotationMat": P_MATRIX, "SetRVelocityMat": P_MATRIX,
    "SetRotation": P_ROTVEC, "SetBANRot": P_FRAMEBANROT, "SetRVelocity": P_ROTVEC,
    "SetRotationAxis": P_AXISVEC4, "SetRVelocityAxis": P_AXISVEC4,
    "SetPosition": P_VECTOR, "SetConePos": P_ANGLEVEC1, "SetBANPos": P_FRAMEBANPOS,
    "SetSpherePos": P_VECTOR, "SetVelocity": P_VECTOR, "SetConeVel": P_ANGLEVEC1,
    "Force": P_VECTOR, "ConeForce": P_ANGLEVEC1, "Attraction": P_FLOAT,
    "TextureSlide": P_FRAMETEXSLIDE, "SetGraphScale": P_FRAMESCALE,
    "SetGraphRandomScale": P_BLENDSCALEPTR, "SetGraphDiffuse": P_FRAMEDIFFUSE,
    "SetShapeRot": P_AXISVEC4, "SetShapeRotVel": P_AXISVEC4,
    "ViewNone": P_NONE, "ViewBillboard": P_NONE, "ViewYBillboard": P_NONE,
    "ViewVBillboard": P_NONE,
    "RenderNone": P_NONE, "RenderPlate": P_NONE, "RenderMesh": P_NONE,
    "RenderLinkDPipe": P_NONE, "RenderLinkPipe": P_NONE, "RenderLinkObj": P_NONE,
}

_FIXED = {P_FLOAT: 4, P_VECTOR: 12, P_MATRIX: 64, P_ANGLEVEC1: 24,
          P_AXISVEC4: 80, P_ROTVEC: 76, P_BLENDSCALEPTR: 4}


# ------------------------------------------------------------------- datos

@dataclass
class Parameter:
    kind: str = P_NONE
    raw: bytes = b""


@dataclass
class Source:
    has_data: bool = False
    command: str = ""
    byte0: int = 0
    byte1: int = 0
    start: float = 0.0
    end: float = 0.0
    float2: float = 0.0
    param: Parameter = field(default_factory=Parameter)


@dataclass
class Blend:
    """EEBlend<T>: begin, end, keys=[(time, value_raw)]. stride = bytes de T."""
    begin: float = 0.0
    end: float = 0.0
    stride: int = 4
    keys: list = field(default_factory=list)


@dataclass
class Resource:
    ints: tuple = (0,) * 9   # TwoSided + 8 blend/tex args
    meshes: list = field(default_factory=list)   # [(mesh_path, [tex_paths])]


@dataclass
class Controller:
    name: str = ""
    raw: bytes = b""                 # payload crudo (tipos no estructurados)
    # Vistas estructuradas según el nombre (None si no aplica):
    program: list = None             # Program -> [Source] (Force, SetConeVel...)
    blends: list = None              # ScaleGraph(3) / DiffuseGraph(2) -> [Blend]
    tail_floats: tuple = None        # ScaleGraph -> (float0, float1)


@dataclass
class GlobalData:
    int0: int = 0
    params: list = field(default_factory=list)   # [(name, Parameter-like raw)]


@dataclass
class EffObject:
    data_offset: int = 0
    name: str = ""
    controllers: list = field(default_factory=list)   # [Controller]

    # Cuerpo estructurado (editable, se re-serializa en write)
    global_data: GlobalData = field(default_factory=GlobalData)
    empty_sources0: list = field(default_factory=list)   # [Source]
    emitter_sources: list = field(default_factory=list)  # [Source] ("StaticEmit")
    empty_sources2: list = field(default_factory=list)
    lifetime_source: Source = field(default_factory=Source)
    program_sources: list = field(default_factory=list)  # SetConeVel, Force...
    b0: int = 0
    b1: int = 0
    i0: int = 0
    i1: int = 0
    i2: int = 0
    b2: int = 0
    i3: int = 0
    b3: int = 0
    view_source: Source = field(default_factory=Source)
    resource: Resource = field(default_factory=Resource)
    render_source: Source = field(default_factory=Source)
    empty_sources3: list = field(default_factory=list)
    render_sources: list = field(default_factory=list)

    children: list = field(default_factory=list)      # [EffObject]


@dataclass
class EFF:
    version: str = "0012"
    root_scale: float = 1.0
    v13_ints: tuple = (0, 0, 0)
    root: EffObject = None


# ------------------------------------------------------------------- lectura

def _read_param(r: Reader, kind: str) -> Parameter:
    start = r.tell()
    if kind == P_NONE:
        return Parameter(kind, b"")
    if kind in _FIXED:
        return Parameter(kind, r.read(_FIXED[kind]))
    if kind == P_STATICEMIT:
        # EFStaticEmit: Min,Max,BurstRate (int) + SpawnRate (float) + 1 extra
        # dword observado en archivos reales -> 20 bytes.
        return Parameter(kind, r.read(20))
    if kind == P_FRAMESCALE:
        n = r.u32(); return Parameter(kind, r.data[start:start+4] + r.read(n*12))
    if kind == P_FRAMEDIFFUSE:
        n = r.u32(); return Parameter(kind, r.data[start:start+4] + r.read(n*4))
    if kind == P_FRAMEBANROT:
        n = r.u32(); return Parameter(kind, r.data[start:start+4] + r.read(n*64))
    if kind == P_FRAMEBANPOS:
        n = r.u32(); return Parameter(kind, r.data[start:start+4] + r.read(n*12))
    if kind == P_FRAMETEXSLIDE:
        left = r.read(12); n = r.u32()
        return Parameter(kind, left + r.data[r.tell()-4:r.tell()] + r.read(n*16))
    raise ValueError(f"parámetro desconocido: {kind}")


def _read_source(r: Reader) -> Source:
    s = Source()
    s.has_data = bool(r.u8())
    if not s.has_data:
        return s
    s.command = r.string()
    s.byte0 = r.u8()
    s.byte1 = r.u8()
    s.start = r.f32()
    s.end = r.f32()
    s.float2 = r.f32()
    kind = PARAM_BY_COMMAND.get(s.command, P_NONE)
    s.param = _read_param(r, kind)
    return s


def _read_source_list(r: Reader) -> list:
    n = r.u32()
    return [_read_source(r) for _ in range(n)]


def _write_param(w: Writer, p: Parameter):
    w.raw(p.raw)


def _write_source(w: Writer, s: Source):
    w.u8(1 if s.has_data else 0)
    if not s.has_data:
        return
    w.string(s.command)
    w.u8(s.byte0)
    w.u8(s.byte1)
    w.f32(s.start)
    w.f32(s.end)
    w.f32(s.float2)
    _write_param(w, s.param)


def _write_source_list(w: Writer, sources: list):
    w.u32(len(sources))
    for s in sources:
        _write_source(w, s)


# --- EEBlend<T> ---

def _read_blend(r: Reader, stride: int) -> Blend:
    b = Blend(stride=stride)
    b.begin = r.f32()
    b.end = r.f32()
    n = r.i32()
    for _ in range(n):
        t = r.f32()
        val = r.read(stride)
        b.keys.append((t, val))
    return b


def _write_blend(w: Writer, b: Blend):
    w.f32(b.begin)
    w.f32(b.end)
    w.i32(len(b.keys))
    for t, val in b.keys:
        w.f32(t)
        w.raw(val)


# --- EEResource ---

def _read_resource(r: Reader) -> Resource:
    res = Resource()
    res.ints = tuple(r.i32() for _ in range(9))
    mesh_count = r.u32()
    for _ in range(mesh_count):
        mesh_path = r.string()
        tex_count = r.u32()
        texs = [r.string() for _ in range(tex_count)]
        res.meshes.append((mesh_path, texs))
    return res


def _write_resource(w: Writer, res: Resource):
    for v in res.ints:
        w.i32(v)
    w.u32(len(res.meshes))
    for mesh_path, texs in res.meshes:
        w.string(mesh_path)
        w.u32(len(texs))
        for t in texs:
            w.string(t)


# --- EFController (despacho por nombre) ---

def _read_controller(r: Reader) -> Controller:
    name = r.string()
    start = r.tell()
    c = Controller(name=name)
    if name in ("NormalTimeLife", "NormalTimeLoopLife"):
        pass  # vacío
    elif name == "StaticEmit":
        r.read(20)
    elif name == "LinkMode":
        r.read(16)
    elif name == "ViewMode":
        r.string()
    elif name == "Program":
        c.program = _read_source_list(r)
        return c
    elif name == "BAN":
        n = r.u32()
        for _ in range(n):
            r.string()
    elif name == "Shape":
        r.string()
        _read_resource(r)
    elif name == "ScaleGraph":
        c.blends = [_read_blend(r, 4), _read_blend(r, 4), _read_blend(r, 4)]
        c.tail_floats = (r.f32(), r.f32())
        return c
    elif name == "DiffuseGraph":
        # En los archivos reales (v0012) NO lleva los 2 floats finales que
        # sugiere la doc: es solo blendByte0 + blendColor.
        c.blends = [_read_blend(r, 1),   # EEBlend<byte>
                    _read_blend(r, 4)]   # EEBlend<Color> (ARGB32)
        return c
    else:
        raise ValueError(f"controlador desconocido: {name!r} @ {start}")
    c.raw = r.data[start:r.tell()]
    return c


def _write_controller(w: Writer, c: Controller):
    w.string(c.name)
    if c.name == "Program" and c.program is not None:
        _write_source_list(w, c.program)
    elif c.name == "ScaleGraph" and c.blends is not None:
        for b in c.blends:
            _write_blend(w, b)
        w.f32(c.tail_floats[0]); w.f32(c.tail_floats[1])
    elif c.name == "DiffuseGraph" and c.blends is not None:
        for b in c.blends:
            _write_blend(w, b)
    else:
        w.raw(c.raw)


# --- EEGlobalData ---

def _read_global_data(r: Reader) -> GlobalData:
    g = GlobalData()
    g.int0 = r.i32()
    n = r.u32()
    for _ in range(n):
        pname = r.string()
        pstart = r.tell()
        if pname == "BlendScaleGraph":
            _read_blend(r, 12)
        elif pname == "BlendDiffuseGraph":
            _read_blend(r, 4)
        elif pname == "BSAnimation":
            cnt = r.u32()
            for _ in range(cnt):
                r.string()
        else:
            raise ValueError(f"parámetro global desconocido: {pname!r} @ {pstart}")
        g.params.append((pname, r.data[pstart:r.tell()]))
    return g


def _write_global_data(w: Writer, g: GlobalData):
    w.i32(g.int0)
    w.u32(len(g.params))
    for pname, praw in g.params:
        w.string(pname)
        w.raw(praw)


# --- EFStoredObject (recursivo) ---

def _read_object(r: Reader) -> EffObject:
    o = EffObject()
    o.data_offset = r.i32()
    o.name = r.string()
    cc = r.u32()
    o.controllers = [_read_controller(r) for _ in range(cc)]

    o.global_data = _read_global_data(r)
    o.empty_sources0 = _read_source_list(r)
    o.emitter_sources = _read_source_list(r)
    o.empty_sources2 = _read_source_list(r)
    o.lifetime_source = _read_source(r)
    o.program_sources = _read_source_list(r)
    o.b0 = r.u8(); o.b1 = r.u8()
    o.i0 = r.i32(); o.i1 = r.i32(); o.i2 = r.i32()
    o.b2 = r.u8()
    o.i3 = r.i32()
    o.b3 = r.u8()
    o.view_source = _read_source(r)
    o.resource = _read_resource(r)
    o.render_source = _read_source(r)
    o.empty_sources3 = _read_source_list(r)
    o.render_sources = _read_source_list(r)

    child_count = r.u32()
    o.children = [_read_object(r) for _ in range(child_count)]
    return o


def _write_object(w: Writer, o: EffObject):
    w.i32(o.data_offset)
    w.string(o.name)
    w.u32(len(o.controllers))
    for c in o.controllers:
        _write_controller(w, c)

    _write_global_data(w, o.global_data)
    _write_source_list(w, o.empty_sources0)
    _write_source_list(w, o.emitter_sources)
    _write_source_list(w, o.empty_sources2)
    _write_source(w, o.lifetime_source)
    _write_source_list(w, o.program_sources)
    w.u8(o.b0); w.u8(o.b1)
    w.i32(o.i0); w.i32(o.i1); w.i32(o.i2)
    w.u8(o.b2)
    w.i32(o.i3)
    w.u8(o.b3)
    _write_source(w, o.view_source)
    _write_resource(w, o.resource)
    _write_source(w, o.render_source)
    _write_source_list(w, o.empty_sources3)
    _write_source_list(w, o.render_sources)

    w.u32(len(o.children))
    for c in o.children:
        _write_object(w, c)


# ------------------------------------------------------------- API pública

# ----------------------------------------------------- accesores editables

import struct as _struct


def staticemit_get(param: Parameter):
    """(Min, Max, BurstRate, unk, SpawnRate) desde un parámetro StaticEmit."""
    if param.kind != P_STATICEMIT or len(param.raw) != 20:
        return None
    a, b, c, d = _struct.unpack_from("<iiii", param.raw, 0)
    spawn = _struct.unpack_from("<f", param.raw, 16)[0]
    return (a, b, c, d, spawn)


def staticemit_set(param: Parameter, mn, mx, burst, unk, spawn):
    param.raw = _struct.pack("<iiiif", mn, mx, burst, unk, spawn)


def vector_get(param: Parameter):
    """Vector3 de un parámetro Vector (Force, SetSpherePos, SetPosition...)."""
    if param.kind != P_VECTOR or len(param.raw) < 12:
        return None
    return _struct.unpack_from("<3f", param.raw, 0)


def vector_set(param: Parameter, x, y, z):
    param.raw = _struct.pack("<3f", x, y, z) + param.raw[12:]


def find_source(sources: list, command: str):
    """Primer Source con el comando dado (None si no está)."""
    for s in sources:
        if s.has_data and s.command == command:
            return s
    return None


def iter_objects(o: EffObject, depth=0):
    """Recorre el árbol en preorden dando (objeto, profundidad)."""
    yield o, depth
    for c in o.children:
        yield from iter_objects(c, depth + 1)


def all_textures(eff: "EFF"):
    """Todas las rutas de textura del efecto (para inventario/edición)."""
    out = []
    for o, _d in iter_objects(eff.root):
        for _mesh, texs in o.resource.meshes:
            out.extend(texs)
    return out


def read(data: bytes) -> EFF:
    r = Reader(data)
    sig = r.read(8).decode("ascii", "replace")
    if not sig.startswith("JMXVEFF"):
        raise ValueError(f"firma inválida: {sig!r}")
    version = r.read(4).decode("ascii", "replace")
    eff = EFF(version=version)
    if version in ("0012", "0013"):
        eff.root_scale = r.f32()
    if version == "0013":
        eff.v13_ints = (r.i32(), r.i32(), r.i32())
    eff.root = _read_object(r)
    return eff


def write(eff: EFF) -> bytes:
    w = Writer()
    w.raw(SIGNATURE.encode("ascii"))
    w.raw(eff.version.encode("ascii"))
    if eff.version in ("0012", "0013"):
        w.f32(eff.root_scale)
    if eff.version == "0013":
        for v in eff.v13_ints:
            w.i32(v)
    _write_object(w, eff.root)
    return w.data()
