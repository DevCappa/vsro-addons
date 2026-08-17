"""Generacion de iconos de item/mob para Media.pk2 (icon 32x32 e icon64 64x64).

Un icono de vSRO es un .ddj igual que cualquier textura: DDS + 20 bytes de
cabecera JMX. Como llevan transparencia se comprimen en DXT5 (BC3) en lugar
de DXT1, para que los bordes no salgan pixelados en el inventario.
"""

import math

from . import texbuild
from .texbuild import ImageRGBA, Noise


def _lerp(a, b, t):
    return a + (b - a) * t


def _mix(c1, c2, t):
    return tuple(_lerp(a, b, t) for a, b in zip(c1, c2))


def _over(back, front):
    """Compone dos (r,g,b,a) en [0,255]."""
    sr, sg, sb, sa = front
    dr, dg, db, da = back
    sa /= 255.0
    da /= 255.0
    a = sa + da * (1 - sa)
    if a <= 0:
        return (0, 0, 0, 0)
    return (
        (sr * sa + dr * da * (1 - sa)) / a,
        (sg * sa + dg * da * (1 - sa)) / a,
        (sb * sa + db * da * (1 - sa)) / a,
        a * 255)


def _point_in_polygon(x, y, poly):
    """Ray-casting para poligonos simples."""
    inside = False
    n = len(poly)
    for i in range(n):
        x1, y1 = poly[i]
        x2, y2 = poly[(i + 1) % n]
        if ((y1 > y) != (y2 > y)) and (x < (x2 - x1) * (y - y1) / (y2 - y1 + 1e-9) + x1):
            inside = not inside
    return inside


def _fill_polygon(img, poly, rgba, aa=True):
    """Rellena un poligono convexo o simple con un color solido."""
    xs = [p[0] for p in poly]
    ys = [p[1] for p in poly]
    x0, x1 = int(min(xs)), int(max(xs)) + 1
    y0, y1 = int(min(ys)), int(max(ys)) + 1
    for y in range(max(0, y0), min(img.h, y1)):
        for x in range(max(0, x0), min(img.w, x1)):
            if _point_in_polygon(x + 0.5, y + 0.5, poly):
                img.set(x, y, rgba)


def _fill_polygon_fn(img, poly, fn):
    """Rellena con fn(u, v) -> (r,g,b,a) mapeado al bounding box del poligono."""
    xs = [p[0] for p in poly]
    ys = [p[1] for p in poly]
    x0, x1 = int(min(xs)), int(max(xs)) + 1
    y0, y1 = int(min(ys)), int(max(ys)) + 1
    for y in range(max(0, y0), min(img.h, y1)):
        v = (y - y0) / max(1, y1 - y0)
        for x in range(max(0, x0), min(img.w, x1)):
            if _point_in_polygon(x + 0.5, y + 0.5, poly):
                u = (x - x0) / max(1, x1 - x0)
                img.set(x, y, fn(u, v))


def _draw_line(img, x0, y0, x1, y1, rgba, width=1.0):
    """Linea con grosor; acepta coords flotantes."""
    dx, dy = x1 - x0, y1 - y0
    length = math.hypot(dx, dy)
    if length < 1e-4:
        return
    nx, ny = -dy / length, dx / length
    samples = max(int(length * 2), 2)
    r = width / 2.0
    for i in range(samples + 1):
        t = i / samples
        cx, cy = x0 + dx * t, y0 + dy * t
        for y in range(int(cy - r - 1), int(cy + r + 2)):
            for x in range(int(cx - r - 1), int(cx + r + 2)):
                d = abs((x - cx) * nx + (y - cy) * ny)
                if d <= r:
                    k = 1.0 - d / r
                    alpha = list(rgba)
                    alpha[3] *= k
                    img.blend(x, y, alpha)


def _stroke_polygon(img, poly, rgba, width=1.0):
    n = len(poly)
    for i in range(n):
        x1, y1 = poly[i]
        x2, y2 = poly[(i + 1) % n]
        _draw_line(img, x1, y1, x2, y2, rgba, width)


def _fill_ellipse(img, cx, cy, rx, ry, rgba):
    for y in range(int(cy - ry - 1), int(cy + ry + 2)):
        for x in range(int(cx - rx - 1), int(cx + rx + 2)):
            if ((x - cx) / max(rx, 0.001)) ** 2 + ((y - cy) / max(ry, 0.001)) ** 2 <= 1:
                img.set(x, y, rgba)


def _rounded_rect_poly(cx, cy, w, h, r):
    """Poligono aproximado a rectangulo con esquinas redondeadas."""
    rx, ry = min(r, w / 2), min(r, h / 2)
    pts = []
    hw, hh = w / 2, h / 2
    steps = 6
    for corner in ((hw - rx, hh - ry, 0, math.pi / 2),
                   (-hw + rx, hh - ry, math.pi / 2, math.pi),
                   (-hw + rx, -hh + ry, math.pi, 3 * math.pi / 2),
                   (hw - rx, -hh + ry, 3 * math.pi / 2, 2 * math.pi)):
        cx_, cy_, a0, a1 = corner
        for s in range(steps + 1):
            t = s / steps
            ang = a0 + (a1 - a0) * t
            pts.append((cx + cx_ + rx * math.cos(ang),
                        cy + cy_ + ry * math.sin(ang)))
    return pts


# -------------------------------------------------------------------- pico


def build_pickaxe_icon(size=64, seed=7):
    """Icono de inventario para el pico."""
    img = ImageRGBA(size, size)
    n = Noise(seed)

    # Escala normalizada [0,1]
    s = size
    cx, cy = s * 0.5, s * 0.5

    # --- mango (madera)
    handle_w = s * 0.22
    handle_h = s * 0.62
    handle_poly = _rounded_rect_poly(cx, cy - s * 0.05, handle_w, handle_h, s * 0.04)
    # vetas de madera
    def wood_fn(u, v):
        band = 0.5 + 0.5 * math.sin((v * 12 + n.value(u * 3, v * 12) * 1.5) * math.pi)
        k = 0.78 + 0.22 * band
        base = (122 * k, 84 * k, 48 * k, 255)
        # reflejo lateral
        if 0.25 < u < 0.42:
            base = _mix(base, (170, 120, 75, 255), 0.25)
        return base
    _fill_polygon_fn(img, handle_poly, wood_fn)
    _stroke_polygon(img, handle_poly, (50, 34, 20, 255), max(1, s * 0.018))

    # --- anillo del pomo
    ring_h = s * 0.045
    ring_y = cy - s * 0.34
    ring_poly = [
        (cx - handle_w * 0.58, ring_y - ring_h),
        (cx + handle_w * 0.58, ring_y - ring_h),
        (cx + handle_w * 0.58, ring_y + ring_h),
        (cx - handle_w * 0.58, ring_y + ring_h),
    ]
    _fill_polygon(img, ring_poly, (90, 92, 98, 255))
    _stroke_polygon(img, ring_poly, (40, 42, 46, 255), max(1, s * 0.012))

    # --- cabeza del pico (metal)
    # Silueta reconocible: ojo central + punta curva hacia la derecha
    head_w = s * 0.52
    head_h = s * 0.28
    head_y = cy + s * 0.22
    eye_w = s * 0.10
    eye_h = s * 0.18
    hw = head_w / 2
    hh = head_h / 2
    head_poly = [
        (cx - hw, head_y - hh * 0.5),
        (cx - hw * 0.4, head_y - hh),
        (cx + hw * 0.2, head_y - hh),
        (cx + hw, head_y - hh * 0.2),
        (cx + hw * 0.95, head_y + hh * 0.3),
        (cx + hw * 0.5, head_y + hh),
        (cx - hw * 0.3, head_y + hh * 0.8),
        (cx - hw * 0.8, head_y + hh * 0.2),
    ]

    def metal_fn(u, v):
        # gradiente metalico
        k = 0.75 + 0.35 * (1 - v) + 0.15 * n.value(u * 8, v * 8)
        base = (170 * k, 173 * k, 182 * k, 255)
        # filo brillante en la punta
        if u > 0.75 and 0.35 < v < 0.65:
            base = _mix(base, (230, 232, 238, 255), 0.45)
        return base
    _fill_polygon_fn(img, head_poly, metal_fn)
    _stroke_polygon(img, head_poly, (50, 52, 58, 255), max(1, s * 0.018))

    # --- ojo donde entra el mango
    eye_poly = _rounded_rect_poly(cx, head_y, eye_w, eye_h, s * 0.01)
    _fill_polygon(img, eye_poly, (40, 42, 46, 255))

    # --- reflejo de luz en el mango
    _draw_line(img, cx - s * 0.05, cy - s * 0.28,
               cx - s * 0.05, cy + s * 0.18,
               (255, 255, 255, 40), width=max(1, s * 0.025))

    return img


# -------------------------------------------------------------------- hacha


def build_axe_icon(size=64, seed=13):
    """Icono de inventario para el hacha: mango y hoja en abanico."""
    img = ImageRGBA(size, size)
    n = Noise(seed)
    s = size
    cx, cy = s * 0.44, s * 0.5

    # --- mango
    handle_w = s * 0.15
    handle_h = s * 0.78
    handle_poly = _rounded_rect_poly(cx - s * 0.06, cy, handle_w, handle_h,
                                     s * 0.03)

    def wood_fn(u, v):
        band = 0.5 + 0.5 * math.sin((v * 14 + n.value(u * 3, v * 14) * 1.5) * math.pi)
        k = 0.76 + 0.24 * band
        base = (146 * k, 108 * k, 62 * k, 255)
        if 0.22 < u < 0.40:
            base = _mix(base, (196 * k, 152 * k, 92 * k, 255), 0.35)
        return base
    _fill_polygon_fn(img, handle_poly, wood_fn)
    _stroke_polygon(img, handle_poly, (56, 38, 20, 255), max(1, s * 0.018))

    # --- agarre de cuero
    grip = _rounded_rect_poly(cx - s * 0.06, cy + s * 0.26,
                              handle_w * 1.25, s * 0.22, s * 0.02)
    _fill_polygon(img, grip, (62, 40, 26, 255))
    _stroke_polygon(img, grip, (32, 20, 12, 255), max(1, s * 0.012))

    # --- hoja en abanico, filo hacia la derecha
    hx = cx + s * 0.02
    hy = cy - s * 0.20
    blade = [
        (hx, hy - s * 0.15),
        (hx + s * 0.16, hy - s * 0.21),
        (hx + s * 0.34, hy - s * 0.16),
        (hx + s * 0.42, hy),
        (hx + s * 0.34, hy + s * 0.16),
        (hx + s * 0.16, hy + s * 0.21),
        (hx, hy + s * 0.15),
    ]

    def steel_fn(u, v):
        k = 0.72 + 0.34 * (1.0 - abs(v - 0.5) * 2.0) + 0.12 * n.value(u * 8, v * 8)
        base = (196 * k, 200 * k, 208 * k, 255)
        if u > 0.72:                                   # filo pulido
            base = _mix(base, (244, 248, 255, 255), 0.55)
        return base
    _fill_polygon_fn(img, blade, steel_fn)
    _stroke_polygon(img, blade, (54, 58, 66, 255), max(1, s * 0.018))

    # --- ojo del hacha
    eye = _rounded_rect_poly(hx + s * 0.02, hy, s * 0.10, s * 0.22, s * 0.01)
    _fill_polygon(img, eye, (44, 46, 52, 255))

    return img


# ----------------------------------------------------------------- mineral


def build_ore_icon(size=64, seed=11, rock_tint=(158, 152, 143),
                   vein_tint=(196, 150, 62), vein_glow=(250, 226, 150)):
    """Icono de mob/quest para el nodo de mineral (color segun el tipo)."""
    img = ImageRGBA(size, size)
    n = Noise(seed)
    s = size
    cx, cy = s * 0.5, s * 0.55

    # roca irregular
    r = s * 0.38
    rock = []
    bumps = [(0.88, 0), (1.05, 0.25), (0.95, 0.55), (1.1, 0.78),
             (0.9, 1.0), (0.6, 1.15), (0.25, 1.05), (0.1, 0.75),
             (-0.05, 0.45), (0.05, 0.15), (0.3, -0.05), (0.6, -0.08)]
    steps = 5
    for k0, t in bumps:
        for j in range(steps):
            ang = 2 * math.pi * (t + j / steps / len(bumps))
            rr = r * (k0 + 0.12 * n.value(ang * 3, seed))
            rock.append((cx + rr * math.cos(ang), cy + rr * math.sin(ang) * 0.85))

    def rock_fn(u, v):
        k = 0.72 + 0.35 * n.fbm(u * 4, v * 4, octaves=3)
        return (rock_tint[0] * k, rock_tint[1] * k, rock_tint[2] * k, 255)
    _fill_polygon_fn(img, rock, rock_fn)
    _stroke_polygon(img, rock, tuple([c * 0.42 for c in rock_tint]) + (255,),
                    max(1, s * 0.02))

    # vetas de cristal
    crystals = [
        ((cx - s * 0.12, cy - s * 0.18), 0.15, 0.42),
        ((cx + s * 0.10, cy - s * 0.22), 0.12, 0.32),
        ((cx + s * 0.18, cy + s * 0.02), 0.10, 0.35),
        ((cx - s * 0.06, cy + s * 0.10), 0.08, 0.28),
    ]
    for base, dx, dy in crystals:
        tip = (base[0] + dx * s, base[1] - dy * s)
        perp = (-dy, dx)
        ln = math.hypot(perp[0], perp[1]) or 1
        perp = (perp[0] / ln * s * 0.06, perp[1] / ln * s * 0.06)
        crystal_poly = [
            (base[0] - perp[0], base[1] - perp[1]),
            (base[0] + perp[0], base[1] + perp[1]),
            (tip[0] + perp[0] * 0.2, tip[1] + perp[1] * 0.2),
            (tip[0], tip[1]),
        ]
        def crystal_fn(u, v):
            k = 0.55 + 0.75 * v + 0.2 * n.value(u * 10, v * 10)
            base = (vein_tint[0] * k, vein_tint[1] * k, vein_tint[2] * k, 230)
            if v > 0.85:
                base = _mix(base, tuple(vein_glow) + (255,), 0.5)
            return base
        _fill_polygon_fn(img, crystal_poly, crystal_fn)
        _stroke_polygon(img, crystal_poly,
                        tuple([c * 0.55 for c in vein_tint]) + (255,),
                        max(1, s * 0.008))

    return img
