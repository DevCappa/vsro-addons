"""Genera un hacha de talar completa: .bms + .bsk + .bmt + .ddj + .ban + .bsr.

Comparte todos los convenios de arma con el pico (ver `weapon.py`): mango hacia
-Z desde el puno, `Bone01` + estela, .bsr type=5 enganchado a
`Bip01 R HandMid`.

Lo que la distingue del pico es la cabeza: en vez de dos puas, una HOJA en
abanico con filo curvo. La hoja se hace con `add_profile_prism`, extruyendo su
silueta con un semiespesor que cae de 0.55 junto al ojo a 0.05 en el filo, que
es lo que hace que se lea como algo afilado y no como una tabla.
"""

from formats import bmt as bmt_fmt

from . import icon, texbuild, weapon
from .meshbuild import MeshBuilder

NAME = "axe_01"

# Atlas de textura dividido en cuatro cuadrantes (con margen para que el
# mipmapping no mezcle cuadrantes vecinos)
_M = 1.5 / 512.0
UV_WOOD = (0.0 + _M, 0.0 + _M, 0.5 - _M, 0.5 - _M)
UV_STEEL = (0.5 + _M, 0.0 + _M, 1.0 - _M, 0.5 - _M)
UV_LEATHER = (0.0 + _M, 0.5 + _M, 0.5 - _M, 1.0 - _M)
UV_DARK = (0.5 + _M, 0.5 + _M, 1.0 - _M, 1.0 - _M)

# --- geometria (unidades del juego; la espada del juego mide 8.4) ---------
BUTT_Z = 1.05
HEAD_Z = -8.10           # centro del ojo del hacha
SHAFT_END_Z = -8.75
SHAFT_R = 0.29
GRIP_R = 0.40

# Silueta de la hoja en el plano X-Z: sale del ojo (x pequena) y se abre en
# abanico hasta el filo curvo (x grande).
BLADE_PROFILE = [
    (0.42, -7.30), (0.95, -6.90), (1.90, -6.55), (2.75, -6.55),
    (3.35, -7.05), (3.58, -8.10), (3.35, -9.15), (2.75, -9.65),
    (1.90, -9.65), (0.95, -9.30), (0.42, -8.90),
]
BLADE_ROOT_X = 0.42
BLADE_EDGE_X = 3.58
EDGE_TIP = (BLADE_EDGE_X, 0.0, HEAD_Z)     # punto medio del filo
POLL_TIP = (-1.45, 0.0, HEAD_Z)            # peto (parte trasera de la cabeza)


def _blade_thickness(a, _b):
    """Semiespesor de la hoja: gruesa junto al ojo, fina en el filo."""
    t = min(1.0, max(0.0, (a - BLADE_ROOT_X) / (BLADE_EDGE_X - BLADE_ROOT_X)))
    return 0.55 - 0.50 * t ** 0.75


def build_mesh():
    mb = MeshBuilder(NAME, NAME)

    # Mango: ligeramente curvado hacia atras en el extremo, como los de verdad
    shaft_path = [(0.0, 0.0, BUTT_Z),
                  (0.0, 0.0, -1.4),
                  (0.0, 0.05, -4.6),
                  (0.0, 0.10, HEAD_Z),
                  (0.0, 0.10, SHAFT_END_Z)]
    shaft_r = [SHAFT_R * 0.92, SHAFT_R, SHAFT_R * 1.0, SHAFT_R * 1.05,
               SHAFT_R * 0.95]
    mb.add_tube(shaft_path, shaft_r, sides=8, uv_rect=UV_WOOD)

    # Agarre de cuero junto al puno
    mb.add_tube([(0.0, 0.0, 0.85), (0.0, 0.0, -0.7), (0.0, 0.0, -2.4)],
                [GRIP_R * 0.92, GRIP_R, GRIP_R * 0.92], sides=8,
                uv_rect=UV_LEATHER, cap_start=False, cap_end=False)

    # Anillo metalico del pomo
    mb.add_tube([(0.0, 0.0, BUTT_Z + 0.10), (0.0, 0.0, 0.62)],
                [0.33, 0.39], sides=8, uv_rect=UV_DARK, cap_end=False)

    # Ojo: bloque donde encaja el mango
    mb.add_box((0.0, 0.08, HEAD_Z), (0.55, 0.50, 0.95), uv_rect=UV_DARK)

    # Hoja en abanico con filo
    mb.add_profile_prism(BLADE_PROFILE, ((1.0, 0.0, 0.0), (0.0, 0.0, 1.0)),
                         _blade_thickness, uv_rect=UV_STEEL,
                         origin=(0.0, 0.08, 0.0), uv_swap=True)

    # Peto: contrapeso trasero
    mb.add_frustum((-0.50, 0.08, HEAD_Z), POLL_TIP, width_axis=(0.0, 0.0, 1.0),
                   base_half=(0.62, 0.44), tip_half=(0.42, 0.30),
                   uv_rect=UV_DARK, segments=2)

    bad = mb.check()
    assert bad == 0, f"{bad} caras con winding invertido"
    return mb


def build_texture(size=512, seed=13):
    img = texbuild.Image(size, size)
    n = texbuild.Noise(seed)
    h = size // 2
    # Madera del mango: fresno claro
    img.fill_rect((0, 0, h, h), texbuild.wood(n, tint=(146, 108, 62),
                                              dark=(74, 50, 26), rings=13.0))
    # Acero de la hoja: pulido, con el filo mas claro (edge sube el brillo
    # hacia V=1, que en la hoja es el lado del filo)
    img.fill_rect((h, 0, size, h), texbuild.metal(
        n, tint=(178, 184, 194), rust=0.10, polish=0.22, edge=0.55, faces=1.0))
    # Cuero del agarre
    img.fill_rect((0, h, h, size), texbuild.leather(n, tint=(62, 40, 26),
                                                    turns=5.0))
    # Hierro oscuro del ojo y el pomo
    img.fill_rect((h, h, size, size), texbuild.metal(
        n, tint=(92, 94, 100), rust=0.26, polish=0.18))
    return img


def build_material():
    return weapon.build_material(NAME, diffuse=(0.62, 0.62, 0.62, 1.0),
                                 specular=(0.95, 0.95, 0.95, 1.0))


def generate(out_root):
    """Escribe los archivos del hacha bajo `out_root`. Devuelve rutas."""
    mesh = build_mesh()
    # La estela recorre el filo: del canto superior de la hoja al inferior
    skel = weapon.build_skeleton(trail_start=(1.2, 0.08, -6.75),
                                 trail_end=(3.5, 0.08, -9.4))
    resource = weapon.build_resource(NAME, mesh.bounds())
    icons = [(32, icon.build_axe_icon(size=32, seed=13)),
             (64, icon.build_axe_icon(size=64, seed=13))]
    written = weapon.write_weapon(out_root, NAME, mesh, skel, build_material(),
                                  build_texture(), resource, icons=icons)
    written["_mesh"] = mesh
    return written
