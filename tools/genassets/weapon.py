"""Andamiaje comun de un arma de mano (pico, hacha...).

Todas las armas del cliente comparten convenios, medidos en `sword_01`,
`blade_01` y `spear_01` extraidos de Data.pk2:

* Espacio local: el mango sale del origen hacia -Z (el origen es el puno).
  La espada mide 8.4 unidades y el personaje ~16.
* Esqueleto de 3 huesos: `Bone01` raiz con rotacion (0,-1,0,0) (180 grados en
  Y) y `ai_start`/`ai_end`, que son los dos extremos de la estela de golpe.
* La malla va rigida al 100% a `Bone01`.
* .bsr: type=5, category=2, unk1=2, collision box0==box1==bbox de la malla y
  `attachment_bone = "Bip01 R HandMid"` (el motor engancha ahi el arma
  sustituyendo su frame raiz por el de ese hueso).
* ModPalette minima valida: dos contadores a cero (8 bytes).
"""

import os

from formats import bmt as bmt_fmt
from formats import bms as bms_fmt
from formats import bsk as bsk_fmt
from formats import bsr as bsr_fmt

from .mathutil import Frame

ATTACH_BONE = "Bip01 R HandMid"
ROOT_BONE = "Bone01"
ROOT_ROT = (0.0, -1.0, 0.0, 0.0)
TRAIL_ROT = (0.0, -0.7071067811865476, 0.0, 0.7071067811865476)

MESH_PATH = r"prim\mesh\item\china\weapon\{}.bms"
SKEL_PATH = r"prim\skel\item\china\weapon\{}.bsk"
MTRL_PATH = r"prim\mtrl\item\china\weapon\{}.bmt"
ANI_DIR = r"prim\ani\item\china\weapon"
RES_PATH = r"res\item\china\weapon\{}.bsr"
ICON32_PATH = r"icon\item\china\weapon\{}.ddj"
ICON64_PATH = r"icon64\item\china\weapon\{}.ddj"


def build_skeleton(trail_start, trail_end):
    """`Bone01` + los dos huesos de la estela, dados en espacio de objeto.

    Los extremos de la estela se declaran donde se ven (en el espacio de la
    malla) y se pasan al espacio local de su padre con la inversa del frame
    acumulado, que es lo que guarda el archivo.
    """
    root = Frame(q=ROOT_ROT, t=(0.0, 0.0, 0.0))

    ai_start_local = root.inverse().apply(trail_start)
    f_ai_start = root @ Frame(TRAIL_ROT, ai_start_local)
    ai_end_local = f_ai_start.inverse().apply(trail_end)
    f_ai_end = f_ai_start @ Frame((0.0, 0.0, 0.0, 1.0), ai_end_local)

    def bone(name, parent, local, world, children):
        inv = world.inverse()
        return bsk_fmt.Bone(
            type=bsk_fmt.BONE_TYPE_BONE, name=name, parent=parent,
            rot_to_parent=local.q, trans_to_parent=local.t,
            rot_to_world=world.q, trans_to_world=world.t,
            rot_to_local=inv.q, trans_to_local=inv.t,
            children=list(children))

    skel = bsk_fmt.BSK()
    skel.bones = [
        bone(ROOT_BONE, "", root, root, ["ai_start"]),
        bone("ai_start", ROOT_BONE, Frame(TRAIL_ROT, ai_start_local),
             f_ai_start, ["ai_end"]),
        bone("ai_end", "ai_start", Frame((0.0, 0.0, 0.0, 1.0), ai_end_local),
             f_ai_end, []),
    ]
    return skel


def build_material(name, diffuse=(0.588235, 0.588235, 0.588235, 1.0),
                   specular=(0.9, 0.9, 0.9, 1.0)):
    """Mismos coeficientes que sword1_2_3.bmt (flag 0x340, especular alto)."""
    mat = bmt_fmt.Material(
        name=name, diffuse=diffuse, ambient=diffuse, specular=specular,
        emissive=(0.0, 0.0, 0.0, 1.0), unk_float0=0.0, flag=0x340,
        diffuse_map=name + ".ddj", dm_unk_float1=1.0, dm_unk_byte0=32,
        dm_unk_byte1=8, dm_is_absolute=False)
    return bmt_fmt.BMT(materials=[mat])


def build_resource(name, bounds, anim_names=(), ani_entries=()):
    lo, hi = bounds
    box = (lo[0], lo[1], lo[2], hi[0], hi[1], hi[2])

    res = bsr_fmt.BSR()
    res.type = 5              # recurso de item/arma
    res.category = 2
    res.name = name
    res.unk0 = 0
    res.unk1 = 2
    res.collision = bsr_fmt.Collision(mesh_path="", box0=box, box1=box,
                                      matrix=None)
    res.material_sets = [(0, MTRL_PATH.format(name))]
    res.mesh_paths = [(MESH_PATH.format(name), None)]
    res.skeleton_path = SKEL_PATH.format(name)
    res.attachment_bone = ATTACH_BONE
    res.anim_type_version = 0x1000
    res.anim_user_define_type = 0
    res.anim_paths = [ANI_DIR + "\\" + a + ".ban" for a in anim_names]
    res.mesh_groups = [bsr_fmt.MeshGroup(name="default", file_indices=[0])]
    res.ani_groups = list(ani_entries)
    res.mod_palette_raw = bytes(8)
    res.section_order = ["collision", "material", "mesh", "animation",
                         "skeleton", "mesh_group", "ani_group", "mod_palette"]
    return res


def write_weapon(out_root, name, mesh, skel, material, texture, resource,
                 anims=(), icons=()):
    """Escribe los archivos de un arma y devuelve {clave: ruta}."""
    from . import texbuild
    from formats import ban as ban_fmt

    written = {}

    def out(rel):
        p = os.path.join(out_root, rel.replace("\\", os.sep))
        os.makedirs(os.path.dirname(p), exist_ok=True)
        return p

    p = out(MESH_PATH.format(name))
    with open(p, "wb") as f:
        f.write(bms_fmt.write(mesh.to_bms([ROOT_BONE])))
    written["bms"] = p

    p = out(SKEL_PATH.format(name))
    with open(p, "wb") as f:
        f.write(bsk_fmt.write(skel))
    written["bsk"] = p

    p = out(MTRL_PATH.format(name))
    with open(p, "wb") as f:
        f.write(bmt_fmt.write(material))
    written["bmt"] = p

    p = out(MTRL_PATH.format(name).replace(".bmt", ".ddj"))
    texbuild.write_ddj(p, texture)
    written["ddj"] = p

    for anim in anims:
        p = out(ANI_DIR + "\\" + anim.name + ".ban")
        with open(p, "wb") as f:
            f.write(ban_fmt.write(anim))
        written[anim.name] = p

    p = out(RES_PATH.format(name))
    with open(p, "wb") as f:
        f.write(bsr_fmt.write(resource))
    written["bsr"] = p

    for size, img in icons:
        template = ICON32_PATH if size <= 32 else ICON64_PATH
        p = out(template.format(name))
        texbuild.write_ddj(p, img, fmt="DXT5")
        written[f"icon{size}"] = p

    return written
