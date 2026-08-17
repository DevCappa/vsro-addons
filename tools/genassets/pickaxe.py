"""Genera un pico (arma de mano) completo: .bms + .bsk + .bmt + .ddj + .bsr.

Convenios copiados de las armas reales del cliente (`sword_01`, `blade_01`,
`spear_01`, extraidos de Data.pk2):

* Espacio local del arma: el mango sale del origen hacia -Z (el origen es el
  puno). Escala: la espada mide ~8.4 unidades, el personaje ~16.
* Esqueleto: `Bone01` raiz con rotacion (0,-1,0,0) (180 grados en Y) y dos
  huesos `ai_start` / `ai_end` que definen los extremos de la estela de golpe.
* La malla va rigida al 100% a `Bone01`.
* .bsr de arma: type=5, category=2, unk1=2, collision box0==box1==bbox de la
  malla y `attachment_bone = "Bip01 R HandMid"` (el motor engancha ahi el arma).
"""

import os

from formats import ban as ban_fmt
from formats import bmt as bmt_fmt
from formats import bms as bms_fmt
from formats import bsk as bsk_fmt
from formats import bsr as bsr_fmt

from .mathutil import Frame
from . import icon, texbuild, weaponanim
from .meshbuild import MeshBuilder

NAME = "pickaxe_01"

# Rutas dentro del pk2 (se usan tal cual dentro de los .bsr/.bmt)
MESH_PATH = r"prim\mesh\item\china\weapon\{}.bms"
SKEL_PATH = r"prim\skel\item\china\weapon\{}.bsk"
MTRL_PATH = r"prim\mtrl\item\china\weapon\{}.bmt"
RES_PATH = r"res\item\china\weapon\{}.bsr"
ICON32_PATH = r"icon\item\china\weapon\{}.ddj"
ICON64_PATH = r"icon64\item\china\weapon\{}.ddj"
ANI_DIR = r"prim\ani\item\china\weapon"
ANI_STAND = "pickaxe_stand"
ANI_ATTACK = "pickaxe_attack"
ANI_WALK = "pickaxe_walk"

ATTACH_BONE = "Bip01 R HandMid"

# Atlas de textura 256x256 dividido en cuatro cuadrantes (con margen de 1.5px
# para que el mipmapping no mezcle cuadrantes vecinos)
_M = 1.5 / 256.0
UV_WOOD = (0.0 + _M, 0.0 + _M, 0.5 - _M, 0.5 - _M)
UV_IRON = (0.5 + _M, 0.0 + _M, 1.0 - _M, 0.5 - _M)
UV_LEATHER = (0.0 + _M, 0.5 + _M, 0.5 - _M, 1.0 - _M)
UV_DARK = (0.5 + _M, 0.5 + _M, 1.0 - _M, 1.0 - _M)

# --- geometria (unidades del juego) --------------------------------------
BUTT_Z = 1.35          # extremo trasero del mango (detras del puno)
HEAD_Z = -8.80         # centro de la cabeza
SHAFT_END_Z = -9.35    # el mango sobresale un poco por encima de la cabeza
SHAFT_R = 0.26         # mango mas delgado que la primera version
GRIP_R = 0.38
SPIKE_TIP = (4.20, 0.0, -8.15)    # punta de picar, mas larga y afilada
ADZE_TIP = (-3.30, 0.0, -8.50)    # filo plano (azuela) del otro lado


def build_mesh():
    mb = MeshBuilder(NAME, NAME)

    # Mango: curva suave, mas delgado en el centro y engrosado junto a la
    # cabeza para que encaje bien en el ojo
    shaft_path = [(0.0, 0.0, BUTT_Z),
                  (0.0, 0.0, -1.2),
                  (0.0, 0.0, -3.8),
                  (0.0, 0.0, -6.5),
                  (0.0, 0.0, HEAD_Z),
                  (0.0, 0.0, SHAFT_END_Z)]
    shaft_r = [SHAFT_R * 0.90, SHAFT_R, SHAFT_R * 1.05,
               SHAFT_R * 1.12, SHAFT_R * 1.22, SHAFT_R * 0.95]
    mb.add_tube(shaft_path, shaft_r, sides=10, uv_rect=UV_WOOD)

    # Agarre de cuero: mas largo, con lomo central y bordes redondeados
    mb.add_tube([(0.0, 0.0, 1.10), (0.0, 0.0, -0.5), (0.0, 0.0, -2.60)],
                [GRIP_R * 0.88, GRIP_R, GRIP_R * 0.88], sides=10,
                uv_rect=UV_LEATHER, cap_start=False, cap_end=False)

    # Pomo: anillo doble metalico, mas detallado
    mb.add_tube([(0.0, 0.0, BUTT_Z + 0.12), (0.0, 0.0, 1.02)],
                [0.30, 0.36], sides=10, uv_rect=UV_DARK, cap_start=True,
                cap_end=False)
    mb.add_tube([(0.0, 0.0, 1.02), (0.0, 0.0, 0.68)],
                [0.36, 0.30], sides=10, uv_rect=UV_DARK, cap_start=False,
                cap_end=False)

    # Guarda metalica antes de la cabeza: protege la mano y da volumen
    mb.add_tube([(0.0, 0.0, -7.55), (0.0, 0.0, -7.95)],
                [0.52, 0.44], sides=10, uv_rect=UV_DARK, cap_start=True,
                cap_end=True)

    # Ojo de la cabeza: frustum central en lugar de caja, con biseles
    mb.add_frustum((0.0, 0.0, HEAD_Z - 0.28), (0.0, 0.0, HEAD_Z + 0.28),
                   width_axis=(0.0, 1.0, 0.0),
                   base_half=(0.58, 0.42), tip_half=(0.58, 0.42),
                   uv_rect=UV_DARK, segments=2, cap_base=True, cap_tip=True)

    # Pua de picar: piramide alargada con curvatura hacia el puno (+Z),
    # mas afilada y con seccion mas fina cerca de la punta
    mb.add_spike((0.50, 0.0, HEAD_Z), SPIKE_TIP, width_axis=(0.0, 0.0, 1.0),
                 half_w=0.44, half_h=0.30, uv_rect=UV_IRON, segments=5,
                 bend=(0.0, 0.0, 0.70), taper=0.18, tip_sharp=0.02)

    # Azuela: cuna mas ancha y baja, con filo muy fino
    mb.add_frustum((-0.50, 0.0, HEAD_Z), ADZE_TIP, width_axis=(0.0, 0.0, 1.0),
                   base_half=(0.46, 0.28), tip_half=(0.88, 0.03),
                   uv_rect=UV_IRON, segments=4, bend=(0.0, 0.0, 0.35))

    bad = mb.check()
    assert bad == 0, f"{bad} caras con winding invertido"
    return mb


def build_skeleton():
    """Bone01 + ai_start/ai_end (extremos de la estela), como las armas reales."""
    root = Frame(q=(0.0, -1.0, 0.0, 0.0), t=(0.0, 0.0, 0.0))

    # Los extremos de la estela se declaran en espacio de objeto y se pasan al
    # espacio local de su padre con la inversa del frame acumulado.
    trail_start_world = (0.0, 0.0, HEAD_Z + 0.4)
    trail_end_world = (SPIKE_TIP[0] * 0.98, 0.0, SPIKE_TIP[2])

    # ai_start se orienta hacia la punta (como en blade_01, que gira 90 en Y)
    ai_start_local = root.inverse().apply(trail_start_world)
    ai_start_rot = (0.0, -0.7071067811865476, 0.0, 0.7071067811865476)
    f_ai_start = root @ Frame(ai_start_rot, ai_start_local)
    ai_end_local = f_ai_start.inverse().apply(trail_end_world)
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
        bone("Bone01", "", root, root, ["ai_start"]),
        bone("ai_start", "Bone01", Frame(ai_start_rot, ai_start_local),
             f_ai_start, ["ai_end"]),
        bone("ai_end", "ai_start", Frame((0.0, 0.0, 0.0, 1.0), ai_end_local),
             f_ai_end, []),
    ]
    return skel


def build_material():
    """Mismos coeficientes que sword1_2_3.bmt (flag 0x340, especular alto)."""
    mat = bmt_fmt.Material(
        name=NAME,
        diffuse=(0.588235, 0.588235, 0.588235, 1.0),
        ambient=(0.588235, 0.588235, 0.588235, 1.0),
        specular=(0.9, 0.9, 0.9, 1.0),
        emissive=(0.0, 0.0, 0.0, 1.0),
        unk_float0=0.0,
        flag=0x340,
        diffuse_map=NAME + ".ddj",
        dm_unk_float1=1.0,
        dm_unk_byte0=32,
        dm_unk_byte1=8,
        dm_is_absolute=False)
    return bmt_fmt.BMT(materials=[mat])


def build_texture(size=512, seed=7):
    img = texbuild.Image(size, size)
    n = texbuild.Noise(seed)
    h = size // 2
    # Madera: tono mas rico, vetas mas marcadas
    img.fill_rect((0, 0, h, h), texbuild.wood(n, tint=(110, 72, 40), rings=11.0))
    # Hierro pulido: brillo alto, oxido sutil
    img.fill_rect((h, 0, size, h), texbuild.iron(n, tint=(190, 194, 202), rust=0.16))
    # Cuero: color mas oscuro y contraste
    img.fill_rect((0, h, h, size), texbuild.leather(n, tint=(58, 36, 24)))
    # Metal oscuro de la cabeza: mate, mas contrastado
    img.fill_rect((h, h, size, size), texbuild.iron(n, tint=(86, 88, 94),
                                                    rust=0.28))
    return img


def build_resource(mesh, anim_names=None):
    lo, hi = mesh.bounds()
    box = (lo[0], lo[1], lo[2], hi[0], hi[1], hi[2])

    res = bsr_fmt.BSR()
    res.type = 5              # recurso de item/arma
    res.category = 2
    res.name = NAME
    res.unk0 = 0
    res.unk1 = 2
    res.prim_mesh_flag = 0
    res.mod_data_flag = 0
    res.collision = bsr_fmt.Collision(mesh_path="", box0=box, box1=box,
                                      matrix=None)
    res.material_sets = [(0, MTRL_PATH.format(NAME))]
    res.mesh_paths = [(MESH_PATH.format(NAME), None)]
    res.skeleton_path = SKEL_PATH.format(NAME)
    res.attachment_bone = ATTACH_BONE
    res.anim_type_version = 0x1000
    res.anim_user_define_type = 0
    anim_names = anim_names or []
    res.anim_paths = [ANI_DIR + "\\" + a + ".ban" for a in anim_names]
    res.mesh_groups = [bsr_fmt.MeshGroup(name="default", file_indices=[0])]

    entries = []
    for ani_type, index in ((0, 0), (1, 1), (2, 2)):
        entries.append(bsr_fmt.AniGroupEntry(
            type=ani_type, file_index=index, events=[],
            walk_length=14.4 if ani_type == 2 else 0.0,
            walk_points=[(0.0, 0.0), (1.0, 1.0)]))
    res.ani_groups = [bsr_fmt.AniGroup(name="default", entries=entries)]
    # ModPalette vacia: dos contadores a cero, igual que los .bsr sin paleta
    res.mod_palette_raw = bytes(8)
    res.section_order = ["collision", "material", "mesh", "animation",
                         "skeleton", "mesh_group", "ani_group", "mod_palette"]
    return res


def generate(out_root):
    """Escribe los cinco archivos del pico bajo `out_root`. Devuelve rutas."""
    mesh = build_mesh()
    written = {}

    def path_for(template):
        p = os.path.join(out_root, template.format(NAME).replace("\\", os.sep))
        os.makedirs(os.path.dirname(p), exist_ok=True)
        return p

    p = path_for(MESH_PATH)
    with open(p, "wb") as f:
        f.write(bms_fmt.write(mesh.to_bms(["Bone01"])))
    written["bms"] = p

    p = path_for(SKEL_PATH)
    with open(p, "wb") as f:
        f.write(bsk_fmt.write(build_skeleton()))
    written["bsk"] = p

    p = path_for(MTRL_PATH)
    with open(p, "wb") as f:
        f.write(bmt_fmt.write(build_material()))
    written["bmt"] = p

    p = path_for(MTRL_PATH).replace(".bmt", ".ddj")
    texbuild.write_ddj(p, build_texture())
    written["ddj"] = p

    # Animaciones procedurales del arma (sin archivos del cliente)
    skel = build_skeleton()
    anims = [
        weaponanim.build_stand(skel, ANI_STAND),
        weaponanim.build_attack(skel, ANI_ATTACK),
        weaponanim.build_walk(skel, ANI_WALK),
    ]
    for anim in anims:
        p = os.path.join(out_root, ANI_DIR.replace("\\", os.sep),
                         anim.name + ".ban")
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "wb") as f:
            f.write(ban_fmt.write(anim))
        written[anim.name] = p

    p = path_for(RES_PATH)
    with open(p, "wb") as f:
        f.write(bsr_fmt.write(build_resource(mesh, [a.name for a in anims])))
    written["bsr"] = p

    # Iconos de inventario (Media.pk2)
    icon32 = icon.build_pickaxe_icon(size=32, seed=7)
    icon64 = icon.build_pickaxe_icon(size=64, seed=7)
    p32 = path_for(ICON32_PATH)
    p64 = path_for(ICON64_PATH)
    texbuild.write_ddj(p32, icon32, fmt="DXT5")
    texbuild.write_ddj(p64, icon64, fmt="DXT5")
    written["icon32"] = p32
    written["icon64"] = p64

    written["_mesh"] = mesh
    return written
