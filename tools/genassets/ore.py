"""Genera nodos de mineral: hierro, cobre, oro y diamante.

Cada tipo es un MOB completo (type=1, category=2, igual que `flame_captain.bsr`
y que el NPC `easteuropequest_soldier_masimus.bsr`), que es lo que lo hace un
objeto vivo del mundo: se puede spawnear, golpear y "matar". Un objeto estatico
de mapa no admite animaciones ni recibir golpes.

Los cuatro comparten esqueleto y animaciones (los huesos se llaman igual, y en
los formatos JMX el .bms y el .ban referencian los huesos POR NOMBRE), asi que
solo se escriben una vez. Lo que cambia por tipo son las mallas, el material,
las texturas, los iconos y el .bsr.

Convenios copiados de los mobs originales:

* Esqueleto con raiz `Bip01` (todos los mobs del cliente empiezan por ahi).
* Animaciones a 30 fps; la de reposo es ciclica (type=1) y las de golpe/muerte
  de una sola pasada (type=0).
* En el .bsr, cada entrada de `ani_group` lleva el tipo de accion (0=reposo,
  3=recibir golpe, 4=morir; medido en flame_captain.bsr) y una curva de dos
  puntos [(0,0), (1,1)].
"""

import os

from formats import ban as ban_fmt
from formats import bms as bms_fmt
from formats import bmt as bmt_fmt
from formats import bsk as bsk_fmt
from formats import bsr as bsr_fmt

from . import icon, texbuild
from .charanim import PITCH, ROLL, YAW, Rig, build_ban, pose_from_spec
from .mathutil import Frame, add, mul, normalize
from .meshbuild import MeshBuilder
from .texbuild import Noise

MESH_DIR = r"prim\mesh\mob\ore"
SKEL_PATH = r"prim\skel\mob\ore\ore_node.bsk"
MTRL_PATH = r"prim\mtrl\mob\ore\{}.bmt"
TEX_DIR = r"prim\mtrl\mob\ore"
ANI_DIR = r"prim\ani\mob\ore"
RES_PATH = r"res\mob\ore\{}.bsr"
ICON32_PATH = r"icon\mob\ore\{}.ddj"
ICON64_PATH = r"icon64\mob\ore\{}.ddj"

BONE_ROOT = "Bip01"
BONE_BODY = "ore_body"
BONE_CRYSTAL = "ore_crystal"

# Tipos de accion dentro del ani_group (medidos en flame_captain.bsr)
ANI_STAND = 0
ANI_DAMAGE = 3
ANI_DIE = 4
WALK_CURVE = [(0.0, 0.0), (1.0, 1.0)]

ANIM_NAMES = ("ore_stand", "ore_damage", "ore_die")

ROCK_CENTER = (0.0, 3.4, 0.0)
# Los cristales se colocan por DIRECCION desde el centro de la roca: si se dan
# como posiciones sueltas quedan medio enterrados, porque la superficie de la
# roca esta a 4-6.5 unidades del centro segun la direccion.
CRYSTAL_BASE_DIST = 2.8


class OreType:
    """Un tipo de mineral: color, forma de las vetas y acabado."""

    def __init__(self, key, label, rock_tint, rock_dark, vein_tint, vein_glow,
                 crystals, diffuse, specular, emissive=(0.0, 0.0, 0.0, 1.0),
                 facets=7.0, sparkle=0.06, matte=0.0, rock_radius=5.6,
                 seed=11):
        self.key = key
        self.label = label
        self.rock_tint = rock_tint
        self.rock_dark = rock_dark
        self.vein_tint = vein_tint
        self.vein_glow = vein_glow
        self.crystals = crystals          # [(direccion, largo, radio)]
        self.diffuse = diffuse
        self.specular = specular
        self.emissive = emissive
        self.facets = facets
        self.sparkle = sparkle
        self.matte = matte
        self.rock_radius = rock_radius
        self.seed = seed

    @property
    def rock_mesh(self):
        return self.key + "_rock"

    @property
    def crystal_mesh(self):
        return self.key + "_crystal"


ORE_TYPES = [
    # Hierro: vetas gruesas y cortas, gris pardo, nada brillante.
    OreType(
        key="ore_iron", label="hierro",
        rock_tint=(150, 142, 132), rock_dark=(52, 48, 44),
        vein_tint=(146, 132, 118), vein_glow=(196, 184, 168),
        crystals=[((0.30, 1.00, 0.15), 4.6, 1.05),
                  ((-0.60, 0.80, 0.35), 3.9, 0.88),
                  ((0.10, 0.70, -0.80), 4.1, 0.80),
                  ((0.95, 0.50, -0.25), 3.2, 0.70)],
        diffuse=(0.66, 0.64, 0.62, 1.0), specular=(0.22, 0.22, 0.22, 1.0),
        facets=5.0, sparkle=0.02, matte=0.55, seed=11),

    # Cobre: naranja con la roca teñida de verdin, vetas medianas.
    OreType(
        key="ore_copper", label="cobre",
        rock_tint=(140, 146, 132), rock_dark=(46, 54, 44),
        vein_tint=(196, 112, 52), vein_glow=(255, 186, 116),
        crystals=[((0.28, 1.00, 0.18), 5.2, 0.86),
                  ((-0.55, 0.85, 0.35), 4.5, 0.72),
                  ((0.10, 0.75, -0.75), 4.8, 0.66),
                  ((0.90, 0.55, -0.30), 3.9, 0.58),
                  ((-0.60, 0.45, -0.80), 3.4, 0.50)],
        diffuse=(0.82, 0.66, 0.52, 1.0), specular=(0.66, 0.44, 0.26, 1.0),
        emissive=(0.06, 0.03, 0.0, 1.0), facets=7.0, sparkle=0.06, seed=17),

    # Oro: vetas mas finas y largas, muy brillantes.
    OreType(
        key="ore_gold", label="oro",
        rock_tint=(152, 146, 130), rock_dark=(54, 50, 42),
        vein_tint=(220, 174, 52), vein_glow=(255, 240, 168),
        crystals=[((0.30, 1.00, 0.15), 5.8, 0.72),
                  ((-0.55, 0.85, 0.35), 4.9, 0.60),
                  ((0.10, 0.75, -0.75), 5.1, 0.56),
                  ((0.90, 0.55, -0.30), 4.3, 0.48),
                  ((-0.60, 0.45, -0.80), 3.7, 0.42)],
        diffuse=(0.94, 0.84, 0.52, 1.0), specular=(1.0, 0.92, 0.55, 1.0),
        emissive=(0.16, 0.12, 0.02, 1.0), facets=8.0, sparkle=0.10, seed=23),

    # Diamante: muchos prismas finos y altos sobre roca oscura, azul palido.
    OreType(
        key="ore_diamond", label="diamante",
        rock_tint=(112, 116, 126), rock_dark=(34, 36, 46),
        vein_tint=(186, 214, 236), vein_glow=(255, 255, 255),
        crystals=[((0.20, 1.00, 0.10), 6.4, 0.56),
                  ((-0.45, 0.95, 0.25), 5.6, 0.46),
                  ((0.35, 0.90, -0.35), 5.9, 0.44),
                  ((-0.15, 0.85, -0.70), 5.0, 0.40),
                  ((0.80, 0.65, 0.20), 4.4, 0.36),
                  ((-0.75, 0.60, -0.35), 4.1, 0.34),
                  ((0.15, 0.70, 0.85), 4.6, 0.32)],
        diffuse=(0.86, 0.92, 1.0, 1.0), specular=(1.0, 1.0, 1.0, 1.0),
        emissive=(0.12, 0.16, 0.22, 1.0), facets=9.0, sparkle=0.16,
        rock_radius=5.2, seed=29),
]


# ------------------------------------------------------------------- mallas

def build_rock_mesh(ore):
    """Roca irregular: icosfera deformada con ruido y aplanada por abajo."""
    noise = Noise(ore.seed)
    mb = MeshBuilder(ore.rock_mesh, ore.rock_mesh)
    radius = ore.rock_radius

    def deform(d):
        n = noise.fbm(d[0] * 1.7 + 3.0, d[2] * 1.7 + 5.0, octaves=4)
        r = radius * (0.74 + 0.42 * n)
        y = d[1] * r * 0.92
        if y < 0.0:
            y *= 0.55                     # la parte enterrada es mas chata
        return (d[0] * r * 1.06, y, d[2] * r)

    center = ROCK_CENTER
    rng = mb.add_icosphere(center, radius, subdiv=2, deform=deform,
                           uv_rect=(0.02, 0.02, 0.98, 0.98))
    mb.smooth_normals(rng)
    assert mb.check(center=center, index_range=rng) == 0, "roca: winding"

    # cascotes sueltos alrededor de la base
    for i, (x, z, s) in enumerate([(4.4, 2.9, 1.5), (-4.9, -1.6, 1.2),
                                   (1.2, -5.2, 1.0), (-3.0, 4.6, 0.8)]):
        c = (x, s * 0.55, z)
        r0 = mb.add_icosphere(c, s, subdiv=1,
                              deform=lambda d, s=s, i=i: (
                                  d[0] * s * (1.1 + 0.3 * noise.value(i, d[0])),
                                  d[1] * s * 0.7,
                                  d[2] * s * (0.9 + 0.3 * noise.value(i, d[2]))),
                              uv_rect=(0.02, 0.02, 0.98, 0.98))
        mb.smooth_normals(r0)
        assert mb.check(center=c, index_range=r0) == 0, f"cascote {i}: winding"
    return mb


def build_crystal_mesh(ore):
    """Vetas de mineral que asoman de la roca."""
    mb = MeshBuilder(ore.crystal_mesh, ore.crystal_mesh)
    for direction, length, radius in ore.crystals:
        d = normalize(direction)
        base = add(ROCK_CENTER, mul(d, CRYSTAL_BASE_DIST))
        mb.add_crystal(base, d, length, radius, sides=6, tip_ratio=0.34,
                       uv_rect=(0.02, 0.02, 0.98, 0.98), twist=0.4)
    assert mb.check() == 0, "cristales: winding invertido"
    return mb


def build_skeleton():
    """Raiz + cuerpo + cristales (lo justo para temblar y desmoronarse)."""
    frames = {
        BONE_ROOT: Frame(),
        BONE_BODY: Frame(t=(0.0, 0.0, 0.0)),
        BONE_CRYSTAL: Frame(t=(0.0, 4.2, 0.0)),
    }
    parents = {BONE_ROOT: "", BONE_BODY: BONE_ROOT, BONE_CRYSTAL: BONE_BODY}
    children = {BONE_ROOT: [BONE_BODY], BONE_BODY: [BONE_CRYSTAL],
                BONE_CRYSTAL: []}

    skel = bsk_fmt.BSK()
    world = {}
    for name in (BONE_ROOT, BONE_BODY, BONE_CRYSTAL):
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

def _key(body=(), crystal=(), root=()):
    spec = {}
    if root:
        spec[BONE_ROOT] = list(root)
    if body:
        spec[BONE_BODY] = list(body)
    if crystal:
        spec[BONE_CRYSTAL] = list(crystal)
    return pose_from_spec(spec)


def build_animations(skel):
    """Reposo (ciclica), golpe recibido y derrumbe. Comunes a los 4 tipos."""
    rig = Rig(skel)

    stand = build_ban(rig, "ore_stand", [
        (0, _key(crystal=[(YAW, 0.0)])),
        (800, _key(crystal=[(YAW, 1.6), (ROLL, 0.8)])),
        (1600, _key(crystal=[(YAW, -1.4), (ROLL, -0.7)])),
        (2400, _key(crystal=[(YAW, 0.0)])),
    ], cyclic=True, sample_ms=100, skip_bones=())

    damage = build_ban(rig, "ore_damage", [
        (0, _key()),
        (60, _key(body=[(ROLL, 5.0), (PITCH, -3.0)],
                  crystal=[(ROLL, 9.0), (PITCH, -6.0)])),
        (140, _key(body=[(ROLL, -4.0), (PITCH, 2.5)],
                   crystal=[(ROLL, -8.0), (PITCH, 5.0)])),
        (240, _key(body=[(ROLL, 2.0)], crystal=[(ROLL, 4.5)])),
        (400, _key()),
    ], cyclic=False, skip_bones=())

    die = build_ban(rig, "ore_die", [
        (0, _key()),
        (120, _key(body=[(ROLL, -6.0)], crystal=[(ROLL, -11.0)],
                   root=[("move", (0.0, 0.4, 0.0))])),
        (420, _key(body=[(ROLL, 14.0), (PITCH, 7.0)],
                   crystal=[(ROLL, 26.0), (PITCH, 12.0)],
                   root=[("move", (0.0, -1.2, 0.0))])),
        (900, _key(body=[(ROLL, 24.0), (PITCH, 11.0)],
                   crystal=[(ROLL, 40.0), (PITCH, 18.0)],
                   root=[("move", (0.0, -6.5, 0.0))])),
        (1200, _key(body=[(ROLL, 26.0), (PITCH, 12.0)],
                    crystal=[(ROLL, 44.0), (PITCH, 20.0)],
                    root=[("move", (0.0, -9.5, 0.0))])),
    ], cyclic=False, skip_bones=())

    return [stand, damage, die]


# --------------------------------------------------------------- materiales

def build_material(ore):
    def mat(name, tex, diffuse, specular, emissive):
        return bmt_fmt.Material(
            name=name, diffuse=diffuse, ambient=diffuse, specular=specular,
            emissive=emissive, unk_float0=0.0, flag=0x340,
            diffuse_map=tex, dm_unk_float1=1.0, dm_unk_byte0=32,
            dm_unk_byte1=8, dm_is_absolute=False)

    return bmt_fmt.BMT(materials=[
        mat(ore.rock_mesh, ore.rock_mesh + ".ddj",
            (0.62, 0.62, 0.62, 1.0), (0.12, 0.12, 0.12, 1.0),
            (0.0, 0.0, 0.0, 1.0)),
        mat(ore.crystal_mesh, ore.crystal_mesh + ".ddj",
            ore.diffuse, ore.specular, ore.emissive),
    ])


def build_textures(ore, size=512):
    n = Noise(ore.seed)
    rock = texbuild.Image(size, size)
    rock.fill_rect((0, 0, size, size),
                   texbuild.stone(n, tint=ore.rock_tint, dark=ore.rock_dark))
    vein = texbuild.Image(size, size)
    vein.fill_rect((0, 0, size, size),
                   texbuild.vein(n, tint=ore.vein_tint, glow=ore.vein_glow,
                                 facets=ore.facets, sparkle=ore.sparkle,
                                 matte=ore.matte))
    return {ore.rock_mesh: rock, ore.crystal_mesh: vein}


def build_resource(ore, bounds):
    lo, hi = bounds
    box = (lo[0], lo[1], lo[2], hi[0], hi[1], hi[2])

    res = bsr_fmt.BSR()
    res.type = 1               # mob / npc
    res.category = 2
    res.name = ore.key
    res.collision = bsr_fmt.Collision(mesh_path="", box0=box, box1=box)
    res.material_sets = [(0, MTRL_PATH.format(ore.key))]
    res.mesh_paths = [(MESH_DIR + "\\" + ore.rock_mesh + ".bms", None),
                      (MESH_DIR + "\\" + ore.crystal_mesh + ".bms", None)]
    res.skeleton_path = SKEL_PATH
    res.attachment_bone = ""
    res.anim_type_version = 0x1000
    res.anim_paths = [ANI_DIR + "\\" + a + ".ban" for a in ANIM_NAMES]
    res.mesh_groups = [bsr_fmt.MeshGroup(name="default", file_indices=[0, 1])]

    entries = []
    for ani_type, index in ((ANI_STAND, 0), (ANI_DAMAGE, 1), (ANI_DIE, 2)):
        entries.append(bsr_fmt.AniGroupEntry(
            type=ani_type, file_index=index, events=[],
            walk_length=0.0, walk_points=list(WALK_CURVE)))
    res.ani_groups = [bsr_fmt.AniGroup(name="default", entries=entries)]
    res.mod_palette_raw = bytes(8)
    res.section_order = ["collision", "material", "mesh", "animation",
                         "skeleton", "mesh_group", "ani_group", "mod_palette"]
    return res


def generate(out_root, types=None):
    """Escribe los 4 tipos de mineral. Devuelve {tipo: {clave: ruta}}."""
    types = types or ORE_TYPES

    def out(rel):
        p = os.path.join(out_root, rel.replace("\\", os.sep))
        os.makedirs(os.path.dirname(p), exist_ok=True)
        return p

    # esqueleto y animaciones: comunes a todos los tipos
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
    for ore in types:
        rock = build_rock_mesh(ore)
        crystal = build_crystal_mesh(ore)
        written = {}

        for mesh, bone in ((rock, BONE_BODY), (crystal, BONE_CRYSTAL)):
            p = out(MESH_DIR + "\\" + mesh.name + ".bms")
            with open(p, "wb") as f:
                f.write(bms_fmt.write(mesh.to_bms([bone])))
            written[mesh.name] = p

        p = out(MTRL_PATH.format(ore.key))
        with open(p, "wb") as f:
            f.write(bmt_fmt.write(build_material(ore)))
        written["bmt"] = p

        for name, img in build_textures(ore).items():
            p = out(TEX_DIR + "\\" + name + ".ddj")
            texbuild.write_ddj(p, img)
            written[name + ".ddj"] = p

        lo_r, hi_r = rock.bounds()
        lo_c, hi_c = crystal.bounds()
        bounds = (tuple(min(a, b) for a, b in zip(lo_r, lo_c)),
                  tuple(max(a, b) for a, b in zip(hi_r, hi_c)))

        p = out(RES_PATH.format(ore.key))
        with open(p, "wb") as f:
            f.write(bsr_fmt.write(build_resource(ore, bounds)))
        written["bsr"] = p

        for size, template in ((32, ICON32_PATH), (64, ICON64_PATH)):
            img = icon.build_ore_icon(size=size, seed=ore.seed,
                                      rock_tint=ore.rock_tint,
                                      vein_tint=ore.vein_tint,
                                      vein_glow=ore.vein_glow)
            p = out(template.format(ore.key))
            texbuild.write_ddj(p, img, fmt="DXT5")
            written[f"icon{size}"] = p

        written["_meshes"] = (rock, crystal)
        written["_bounds"] = bounds
        result[ore.key] = written
    return result
