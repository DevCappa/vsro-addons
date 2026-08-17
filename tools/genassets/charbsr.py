"""Recurso .bsr del personaje minero: chinaman con animaciones de picar.

No hay ningun .bsr de personaje en la Data extraida para medirlo, asi que la
estructura sigue la convencion propia del proyecto (pickaxe.py / ore.py):

* type=0, category=2 (personaje; los mobs usan type=1, las armas type=5).
* ani_group "default" con dos entradas: golpe de pico (type=1, como el ataque
  del pico) con un evento de impacto en MINING_IMPACT_MS, y andar (type=2,
  como en pickaxe.py) con walk_length 14.4 y la curva [(0,0), (1,1)].
* El nombre del recurso no pisa al hipotetico chinaman.bsr del cliente.
"""

from formats import bsr as bsr_fmt

from .retarget import MINING_IMPACT_MS

NAME = "chinaman_pickaxe"
RES_PATH = r"res\char\china\{}.bsr".format(NAME)
SKEL_PATH = r"prim\skel\char\china\chinaman_skel.bsk"
ANI_DIR = r"prim\ani\char\china\man"
ANIM_NAMES = ("chinaman_mining", "chinaman_mining_walk")

# Tipos de accion del ani_group (misma convencion que pickaxe.py)
ANI_ATTACK = 1
ANI_WALK = 2
WALK_LENGTH = 14.4
WALK_CURVE = [(0.0, 0.0), (1.0, 1.0)]

# Caja de colision de un humanoide de pie (el personaje mide ~16 u):
# medio cuerpo por delante/detras y altura completa con un poco de margen.
BOX = (-5.0, 0.0, -5.0, 5.0, 18.0, 5.0)


def build_character_bsr():
    """Devuelve el BSR del personaje minero (sin mallas: las da el cliente)."""
    res = bsr_fmt.BSR()
    res.type = 0              # personaje
    res.category = 2
    res.name = r"prim\char\china\{}.bsr".format(NAME)
    res.collision = bsr_fmt.Collision(mesh_path="", box0=BOX, box1=BOX)
    res.skeleton_path = SKEL_PATH
    res.attachment_bone = ""
    res.anim_type_version = 0x1000
    res.anim_paths = [ANI_DIR + "\\" + a + ".ban" for a in ANIM_NAMES]

    # Evento de impacto: (key_time, type, index, unk); type=1 = golpe.
    # El instante lo marca la animacion realescrita (retarget.MINING_IMPACT_MS).
    hit = bsr_fmt.AniGroupEntry(
        type=ANI_ATTACK, file_index=0,
        events=[(MINING_IMPACT_MS, 1, 0, 0)],
        walk_length=0.0, walk_points=list(WALK_CURVE))
    walk = bsr_fmt.AniGroupEntry(
        type=ANI_WALK, file_index=1, events=[],
        walk_length=WALK_LENGTH, walk_points=list(WALK_CURVE))
    res.ani_groups = [bsr_fmt.AniGroup(name="default", entries=[hit, walk])]

    # ModPalette vacia: dos contadores a cero, igual que los .bsr sin paleta
    res.mod_palette_raw = bytes(8)
    res.section_order = ["collision", "material", "mesh", "animation",
                         "skeleton", "mesh_group", "ani_group", "mod_palette"]
    return res


def generate(out_root):
    """Escribe el .bsr bajo `out_root` y devuelve la ruta."""
    import os

    p = os.path.join(out_root, RES_PATH.replace("\\", os.sep))
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "wb") as f:
        f.write(bsr_fmt.write(build_character_bsr()))
    return p
