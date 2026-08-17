"""Genera arboles talables: pino y roble.

Igual que los minerales, cada arbol es un MOB (type=1, category=2): eso es lo
que permite spawnearlo, golpearlo y "matarlo". Un objeto de mapa estatico no
recibe golpes ni tiene animaciones.

Dos detalles que hacen que se lea como talar y no como "un mob que se cae":

* El TOCON no se mueve. Los dos primeros metros del tronco van pegados al hueso
  raiz `Bip01` y el resto al hueso `tree_trunk`, que es el que gira: al caer el
  arbol queda el tocon plantado con su cara de corte (con anillos de
  crecimiento, textura aparte con UV radial).
* El hueso que gira esta a la altura del corte, no en el origen, asi que el
  arbol pivota por donde lo han cortado.

Comparten esqueleto y animaciones los dos tipos (el .bms y el .ban referencian
los huesos por nombre), asi que solo se escriben una vez.
"""

import math
import os

from formats import ban as ban_fmt
from formats import bms as bms_fmt
from formats import bmt as bmt_fmt
from formats import bsk as bsk_fmt
from formats import bsr as bsr_fmt

from . import texbuild
from .charanim import PITCH, ROLL, YAW, Rig, build_ban, pose_from_spec
from .mathutil import Frame, add, mul, normalize
from .meshbuild import MeshBuilder
from .texbuild import Noise

MESH_DIR = r"prim\mesh\mob\tree"
SKEL_PATH = r"prim\skel\mob\tree\tree_node.bsk"
MTRL_PATH = r"prim\mtrl\mob\tree\{}.bmt"
TEX_DIR = r"prim\mtrl\mob\tree"
ANI_DIR = r"prim\ani\mob\tree"
RES_PATH = r"res\mob\tree\{}.bsr"

BONE_ROOT = "Bip01"          # el tocon: no se mueve
BONE_TRUNK = "tree_trunk"    # gira al caer
BONE_CANOPY = "tree_canopy"  # copa: acompana con retardo

ANI_STAND = 0
ANI_DAMAGE = 3
ANI_DIE = 4
WALK_CURVE = [(0.0, 0.0), (1.0, 1.0)]
ANIM_NAMES = ("tree_stand", "tree_damage", "tree_fall")

CUT_HEIGHT = 2.2             # altura del corte (donde pivota al caer)

# Atlas 512: corteza / hojas / cara de corte / hojas oscuras
_M = 1.5 / 512.0
UV_BARK = (0.0 + _M, 0.0 + _M, 0.5 - _M, 0.5 - _M)
UV_LEAF = (0.5 + _M, 0.0 + _M, 1.0 - _M, 0.5 - _M)
UV_CUT = (0.0 + _M, 0.5 + _M, 0.5 - _M, 1.0 - _M)
UV_LEAF2 = (0.5 + _M, 0.5 + _M, 1.0 - _M, 1.0 - _M)


class TreeType:
    """Un tipo de arbol: porte, copa y color."""

    def __init__(self, key, label, height, trunk_r0, trunk_r1, branches,
                 canopy, bark_tint, bark_dark, leaf_tint, leaf_dark, leaf_light,
                 seed=31, conical=False):
        self.key = key
        self.label = label
        self.height = height
        self.trunk_r0 = trunk_r0
        self.trunk_r1 = trunk_r1
        self.branches = branches      # [(altura, direccion, largo, radio)]
        self.canopy = canopy          # [(centro, radio, escala_y)]
        self.bark_tint = bark_tint
        self.bark_dark = bark_dark
        self.leaf_tint = leaf_tint
        self.leaf_dark = leaf_dark
        self.leaf_light = leaf_light
        self.seed = seed
        self.conical = conical        # copa en conos apilados (pino)

    @property
    def trunk_mesh(self):
        return self.key + "_trunk"

    @property
    def canopy_mesh(self):
        return self.key + "_canopy"


TREE_TYPES = [
    # Roble: tronco grueso, ramas abiertas y copa redonda.
    TreeType(
        key="tree_oak", label="roble", height=25.0,
        trunk_r0=1.85, trunk_r1=0.95,
        branches=[(11.5, (0.90, 0.42, 0.15), 8.5, 0.55),
                  (13.0, (-0.80, 0.45, -0.30), 8.0, 0.50),
                  (14.5, (0.20, 0.40, -0.90), 7.4, 0.45),
                  (12.0, (-0.30, 0.35, 0.92), 7.8, 0.48)],
        canopy=[((0.0, 19.5, 0.0), 8.8, 0.80),
                ((6.4, 16.0, 1.4), 6.2, 0.78),
                ((-6.0, 15.4, -1.8), 6.0, 0.78),
                ((1.8, 14.6, -6.0), 5.6, 0.76),
                ((-1.6, 14.2, 5.8), 5.4, 0.76)],
        bark_tint=(112, 84, 54), bark_dark=(44, 32, 22),
        leaf_tint=(96, 138, 54), leaf_dark=(44, 74, 30),
        leaf_light=(172, 198, 96), seed=31),

    # Pino: tronco recto y alto, copa en conos apilados.
    TreeType(
        key="tree_pine", label="pino", height=34.0,
        trunk_r0=1.45, trunk_r1=0.42,
        branches=[],
        canopy=[((0.0, 11.0, 0.0), 6.6, 7.5),
                ((0.0, 17.0, 0.0), 5.4, 7.0),
                ((0.0, 22.5, 0.0), 4.2, 6.5),
                ((0.0, 27.5, 0.0), 2.9, 6.0)],
        bark_tint=(88, 62, 44), bark_dark=(34, 24, 16),
        leaf_tint=(62, 108, 62), leaf_dark=(28, 56, 34),
        leaf_light=(124, 162, 88), seed=37, conical=True),
]


# ------------------------------------------------------------------- mallas

def build_trunk_mesh(tree):
    """Tocon (hueso raiz) + tronco y ramas (hueso que gira)."""
    noise = Noise(tree.seed)
    mb = MeshBuilder(tree.trunk_mesh, tree.trunk_mesh)
    h = tree.height

    def radius_at(y):
        t = min(1.0, max(0.0, y / h))
        return tree.trunk_r0 + (tree.trunk_r1 - tree.trunk_r0) * t ** 0.75

    # --- tocon: bone 0 (Bip01), se queda plantado al caer el arbol
    mb.add_tube([(0.0, 0.0, 0.0), (0.0, CUT_HEIGHT, 0.0)],
                [radius_at(0.0) * 1.12, radius_at(CUT_HEIGHT)],
                sides=10, uv_rect=UV_BARK, bone=0, cap_end=False)
    mb.add_disk((0.0, CUT_HEIGHT, 0.0), (0.0, 1.0, 0.0),
                radius_at(CUT_HEIGHT), sides=10, uv_rect=UV_CUT, bone=0)

    # --- tronco: bone 1 (tree_trunk). Arranca justo en el corte.
    steps = 6
    path, radii = [], []
    for i in range(steps + 1):
        y = CUT_HEIGHT + (h - CUT_HEIGHT) * i / steps
        lean = 0.55 * math.sin(y * 0.18 + tree.seed)      # tronco no recto
        path.append((lean * 0.6, y, lean))
        radii.append(radius_at(y))
    mb.add_tube(path, radii, sides=10, uv_rect=UV_BARK, bone=1,
                cap_start=False, cap_end=not tree.conical)

    # --- ramas
    for y, direction, length, r in tree.branches:
        d = normalize(direction)
        base = (0.0, y, 0.0)
        mid = add(base, mul(d, length * 0.55))
        tip = add(add(base, mul(d, length)), (0.0, length * 0.22, 0.0))
        mb.add_tube([base, mid, tip], [r, r * 0.7, r * 0.35], sides=6,
                    uv_rect=UV_BARK, bone=1, cap_start=False)

    assert mb.check() == 0, f"{tree.key}: tronco con winding invertido"
    return mb


def build_canopy_mesh(tree):
    """Copa: conos apilados (pino) o grumos redondos (roble)."""
    noise = Noise(tree.seed + 5)
    mb = MeshBuilder(tree.canopy_mesh, tree.canopy_mesh)

    for i, (center, radius, scale) in enumerate(tree.canopy):
        rect = UV_LEAF if i % 2 == 0 else UV_LEAF2
        if tree.conical:
            # cono: base ancha y punta arriba
            tip = (center[0], center[1] + scale, center[2])
            mb.add_tube([center, tip], [radius, 0.06], sides=10,
                        uv_rect=rect, bone=0, cap_end=False)
        else:
            def deform(d, radius=radius, scale=scale, i=i):
                n = noise.fbm(d[0] * 2.0 + i * 3.0, d[2] * 2.0 + i * 5.0,
                              octaves=3)
                r = radius * (0.78 + 0.40 * n)
                return (d[0] * r, d[1] * r * scale, d[2] * r)

            rng = mb.add_icosphere(center, radius, subdiv=1, deform=deform,
                                   uv_rect=rect, bone=0)
            mb.smooth_normals(rng)
            assert mb.check(center=center, index_range=rng) == 0, \
                f"{tree.key}: copa {i} con winding invertido"
    return mb


def build_skeleton():
    """Raiz (tocon) -> tronco (gira en el corte) -> copa."""
    frames = {
        BONE_ROOT: Frame(),
        BONE_TRUNK: Frame(t=(0.0, CUT_HEIGHT, 0.0)),
        BONE_CANOPY: Frame(t=(0.0, 12.0, 0.0)),
    }
    parents = {BONE_ROOT: "", BONE_TRUNK: BONE_ROOT, BONE_CANOPY: BONE_TRUNK}
    children = {BONE_ROOT: [BONE_TRUNK], BONE_TRUNK: [BONE_CANOPY],
                BONE_CANOPY: []}

    skel = bsk_fmt.BSK()
    world = {}
    for name in (BONE_ROOT, BONE_TRUNK, BONE_CANOPY):
        local = frames[name]
        parent = parents[name]
        world[name] = (world[parent] @ local) if parent else local
        inv = world[name].inverse()
        skel.bones.append(bsk_fmt.Bone(
            type=bsk_fmt.BONE_TYPE_BONE, name=name, parent=parent,
            rot_to_parent=local.q, trans_to_parent=local.t,
            rot_to_world=world[name].q, trans_to_world=world[name].t,
            rot_to_local=inv.q, trans_to_local=inv.t,
            children=children[name]))
    return skel


# ------------------------------------------------------------- animaciones

def _key(trunk=(), canopy=()):
    spec = {}
    if trunk:
        spec[BONE_TRUNK] = list(trunk)
    if canopy:
        spec[BONE_CANOPY] = list(canopy)
    return pose_from_spec(spec)


def build_animations(skel):
    """Balanceo, sacudida al hachazo y caida. Comunes a los dos tipos."""
    rig = Rig(skel)

    # El balanceo es lento y minimo: un arbol de 25 u que oscila 2 grados ya
    # mueve la copa mas de medio metro.
    stand = build_ban(rig, "tree_stand", [
        (0, _key(trunk=[(ROLL, 0.0)], canopy=[(ROLL, 0.0)])),
        (1200, _key(trunk=[(ROLL, 0.7), (PITCH, 0.4)],
                    canopy=[(ROLL, 1.6), (PITCH, 0.9)])),
        (2400, _key(trunk=[(ROLL, -0.5), (PITCH, -0.3)],
                    canopy=[(ROLL, -1.3), (PITCH, -0.8)])),
        (3600, _key(trunk=[(ROLL, 0.0)], canopy=[(ROLL, 0.0)])),
    ], cyclic=True, sample_ms=120, skip_bones=())

    damage = build_ban(rig, "tree_damage", [
        (0, _key()),
        (70, _key(trunk=[(ROLL, 1.4)], canopy=[(ROLL, 3.6), (PITCH, 1.2)])),
        (170, _key(trunk=[(ROLL, -1.0)], canopy=[(ROLL, -3.0), (PITCH, -0.9)])),
        (280, _key(trunk=[(ROLL, 0.5)], canopy=[(ROLL, 1.6)])),
        (450, _key()),
    ], cyclic=False, skip_bones=())

    # Caida: cruje, se inclina despacio, acelera y rebota al tocar el suelo.
    # PITCH negativo tumba el arbol hacia -Z (hacia donde mira el personaje).
    fall = build_ban(rig, "tree_fall", [
        (0, _key()),
        (260, _key(trunk=[(PITCH, 2.0)], canopy=[(PITCH, 3.0)])),
        (620, _key(trunk=[(PITCH, -7.0)], canopy=[(PITCH, -4.0)])),
        (980, _key(trunk=[(PITCH, -26.0)], canopy=[(PITCH, -10.0)])),
        (1240, _key(trunk=[(PITCH, -55.0)], canopy=[(PITCH, -14.0)])),
        (1450, _key(trunk=[(PITCH, -84.0)], canopy=[(PITCH, -10.0)])),
        (1560, _key(trunk=[(PITCH, -88.0)], canopy=[(PITCH, 6.0)])),
        (1700, _key(trunk=[(PITCH, -86.0)], canopy=[(PITCH, -3.0)])),
        (1900, _key(trunk=[(PITCH, -88.0)], canopy=[(PITCH, 0.0)])),
    ], cyclic=False, skip_bones=())

    return [stand, damage, fall]


# --------------------------------------------------------------- materiales

def build_material(tree):
    def mat(name, tex, diffuse, specular):
        return bmt_fmt.Material(
            name=name, diffuse=diffuse, ambient=diffuse, specular=specular,
            emissive=(0.0, 0.0, 0.0, 1.0), unk_float0=0.0, flag=0x340,
            diffuse_map=tex, dm_unk_float1=1.0, dm_unk_byte0=32,
            dm_unk_byte1=8, dm_is_absolute=False)

    return bmt_fmt.BMT(materials=[
        mat(tree.trunk_mesh, tree.trunk_mesh + ".ddj",
            (0.68, 0.66, 0.62, 1.0), (0.06, 0.06, 0.06, 1.0)),
        mat(tree.canopy_mesh, tree.canopy_mesh + ".ddj",
            (0.74, 0.80, 0.66, 1.0), (0.04, 0.05, 0.03, 1.0)),
    ])


def build_textures(tree, size=512):
    """Un atlas para el tronco (corteza + cara de corte) y otro para la copa."""
    n = Noise(tree.seed)
    h = size // 2

    trunk = texbuild.Image(size, size)
    bark_fn = texbuild.bark(n, tint=tree.bark_tint, dark=tree.bark_dark)
    trunk.fill_rect((0, 0, h, h), bark_fn)
    trunk.fill_rect((h, 0, size, h), bark_fn)
    trunk.fill_rect((0, h, h, size), texbuild.wood_cut(
        n, tint=(186, 152, 104)))
    trunk.fill_rect((h, h, size, size), bark_fn)

    leaves = texbuild.Image(size, size)
    leaf_fn = texbuild.foliage(n, tint=tree.leaf_tint, dark=tree.leaf_dark,
                               light=tree.leaf_light)
    dark_fn = texbuild.foliage(n, tint=tree.leaf_dark,
                               dark=tuple(int(c * 0.6) for c in tree.leaf_dark),
                               light=tree.leaf_tint)
    leaves.fill_rect((0, 0, h, h), leaf_fn)
    leaves.fill_rect((h, 0, size, h), leaf_fn)
    leaves.fill_rect((0, h, h, size), leaf_fn)
    leaves.fill_rect((h, h, size, size), dark_fn)
    return {tree.trunk_mesh: trunk, tree.canopy_mesh: leaves}


def build_resource(tree, bounds):
    lo, hi = bounds
    box = (lo[0], lo[1], lo[2], hi[0], hi[1], hi[2])

    res = bsr_fmt.BSR()
    res.type = 1
    res.category = 2
    res.name = tree.key
    res.collision = bsr_fmt.Collision(mesh_path="", box0=box, box1=box)
    res.material_sets = [(0, MTRL_PATH.format(tree.key))]
    res.mesh_paths = [(MESH_DIR + "\\" + tree.trunk_mesh + ".bms", None),
                      (MESH_DIR + "\\" + tree.canopy_mesh + ".bms", None)]
    res.skeleton_path = SKEL_PATH
    res.attachment_bone = ""
    res.anim_type_version = 0x1000
    res.anim_paths = [ANI_DIR + "\\" + a + ".ban" for a in ANIM_NAMES]
    res.mesh_groups = [bsr_fmt.MeshGroup(name="default", file_indices=[0, 1])]
    entries = [bsr_fmt.AniGroupEntry(type=t, file_index=i, events=[],
                                     walk_length=0.0,
                                     walk_points=list(WALK_CURVE))
               for t, i in ((ANI_STAND, 0), (ANI_DAMAGE, 1), (ANI_DIE, 2))]
    res.ani_groups = [bsr_fmt.AniGroup(name="default", entries=entries)]
    res.mod_palette_raw = bytes(8)
    res.section_order = ["collision", "material", "mesh", "animation",
                         "skeleton", "mesh_group", "ani_group", "mod_palette"]
    return res


def generate(out_root, types=None):
    types = types or TREE_TYPES

    def out(rel):
        p = os.path.join(out_root, rel.replace("\\", os.sep))
        os.makedirs(os.path.dirname(p), exist_ok=True)
        return p

    skel = build_skeleton()
    shared = {}
    p = out(SKEL_PATH)
    with open(p, "wb") as f:
        f.write(bsk_fmt.write(skel))
    shared["bsk"] = p
    anims = build_animations(skel)
    for anim in anims:
        p = out(ANI_DIR + "\\" + anim.name + ".ban")
        with open(p, "wb") as f:
            f.write(ban_fmt.write(anim))
        shared[anim.name] = p

    result = {"_shared": shared, "_anims": anims}
    for tree in types:
        trunk = build_trunk_mesh(tree)
        canopy = build_canopy_mesh(tree)
        written = {}

        # El tronco usa dos huesos: tocon (Bip01) y tronco (tree_trunk)
        p = out(MESH_DIR + "\\" + trunk.name + ".bms")
        with open(p, "wb") as f:
            f.write(bms_fmt.write(trunk.to_bms([BONE_ROOT, BONE_TRUNK])))
        written[trunk.name] = p

        p = out(MESH_DIR + "\\" + canopy.name + ".bms")
        with open(p, "wb") as f:
            f.write(bms_fmt.write(canopy.to_bms([BONE_CANOPY])))
        written[canopy.name] = p

        p = out(MTRL_PATH.format(tree.key))
        with open(p, "wb") as f:
            f.write(bmt_fmt.write(build_material(tree)))
        written["bmt"] = p

        for name, img in build_textures(tree).items():
            p = out(TEX_DIR + "\\" + name + ".ddj")
            texbuild.write_ddj(p, img)
            written[name + ".ddj"] = p

        lo_t, hi_t = trunk.bounds()
        lo_c, hi_c = canopy.bounds()
        bounds = (tuple(min(a, b) for a, b in zip(lo_t, lo_c)),
                  tuple(max(a, b) for a, b in zip(hi_t, hi_c)))

        p = out(RES_PATH.format(tree.key))
        with open(p, "wb") as f:
            f.write(bsr_fmt.write(build_resource(tree, bounds)))
        written["bsr"] = p

        written["_meshes"] = (trunk, canopy)
        written["_bounds"] = bounds
        result[tree.key] = written
    return result
