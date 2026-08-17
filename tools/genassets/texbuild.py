"""Generacion de texturas procedurales -> JMXVDDJ (.ddj).

Un .ddj es un DDS con 20 bytes de cabecera JMX por delante (ver formats/ddj.py).
Aqui se genera el DDS entero desde cero: pixeles procedurales, mipmaps por
filtro de caja y compresion DXT1 (BC1), que es el formato mayoritario en los
archivos originales del juego (DXT1/DXT3 con mipmaps).

Sin dependencias externas: numpy no hace falta para 256x256.
"""

import math
import struct

# ------------------------------------------------------------------- ruido


class Noise:
    """Ruido de valor con interpolacion suave + fbm. Determinista por semilla."""

    def __init__(self, seed=1):
        self.seed = seed & 0xFFFFFFFF

    def _hash(self, x, y):
        h = (x * 374761393 + y * 668265263 + self.seed * 1274126177) & 0xFFFFFFFF
        h = (h ^ (h >> 13)) * 1274126177 & 0xFFFFFFFF
        return ((h ^ (h >> 16)) & 0xFFFFFFFF) / 0xFFFFFFFF

    def value(self, x, y):
        xi, yi = math.floor(x), math.floor(y)
        xf, yf = x - xi, y - yi
        u = xf * xf * (3 - 2 * xf)
        v = yf * yf * (3 - 2 * yf)
        a = self._hash(xi, yi)
        b = self._hash(xi + 1, yi)
        c = self._hash(xi, yi + 1)
        d = self._hash(xi + 1, yi + 1)
        return (a * (1 - u) + b * u) * (1 - v) + (c * (1 - u) + d * u) * v

    def fbm(self, x, y, octaves=4, gain=0.5, lac=2.0):
        total, amp, norm = 0.0, 1.0, 0.0
        for _ in range(octaves):
            total += amp * self.value(x, y)
            norm += amp
            amp *= gain
            x *= lac
            y *= lac
        return total / norm


def clamp8(v):
    return 0 if v < 0 else (255 if v > 255 else int(v))


class Image:
    """Imagen RGB de 8 bits por canal. Fila 0 = arriba (convenio DDS/D3D)."""

    def __init__(self, w, h, fill=(0, 0, 0)):
        self.w = w
        self.h = h
        self.px = bytearray(w * h * 3)
        for i in range(w * h):
            self.px[i * 3:i * 3 + 3] = bytes(fill)

    def set(self, x, y, rgb):
        i = (y * self.w + x) * 3
        self.px[i] = clamp8(rgb[0])
        self.px[i + 1] = clamp8(rgb[1])
        self.px[i + 2] = clamp8(rgb[2])

    def get(self, x, y):
        i = (y * self.w + x) * 3
        return self.px[i], self.px[i + 1], self.px[i + 2]

    def fill_rect(self, rect_px, fn):
        """fn(u, v) -> (r, g, b) con u, v en [0, 1) dentro del rectangulo."""
        x0, y0, x1, y1 = rect_px
        for y in range(y0, y1):
            v = (y - y0) / (y1 - y0)
            for x in range(x0, x1):
                u = (x - x0) / (x1 - x0)
                self.set(x, y, fn(u, v))

    def downsample(self):
        w2 = max(1, self.w // 2)
        h2 = max(1, self.h // 2)
        out = Image(w2, h2)
        for y in range(h2):
            for x in range(w2):
                acc = [0, 0, 0]
                for dy in (0, 1):
                    for dx in (0, 1):
                        p = self.get(min(x * 2 + dx, self.w - 1),
                                     min(y * 2 + dy, self.h - 1))
                        for c in range(3):
                            acc[c] += p[c]
                out.set(x, y, [c // 4 for c in acc])
        return out

    def to_ppm(self, path):
        """Guarda un PPM (para inspeccion visual rapida fuera del juego)."""
        with open(path, "wb") as f:
            f.write(b"P6\n%d %d\n255\n" % (self.w, self.h))
            f.write(bytes(self.px))


class ImageRGBA:
    """Imagen RGBA de 8 bits por canal. Fila 0 = arriba."""

    def __init__(self, w, h, fill=(0, 0, 0, 0)):
        self.w = w
        self.h = h
        self.px = bytearray(w * h * 4)
        for i in range(w * h):
            self.px[i * 4:i * 4 + 4] = bytes(fill)

    def set(self, x, y, rgba):
        if not (0 <= x < self.w and 0 <= y < self.h):
            return
        i = (y * self.w + x) * 4
        self.px[i] = clamp8(rgba[0])
        self.px[i + 1] = clamp8(rgba[1])
        self.px[i + 2] = clamp8(rgba[2])
        self.px[i + 3] = clamp8(rgba[3])

    def get(self, x, y):
        i = (y * self.w + x) * 4
        return self.px[i], self.px[i + 1], self.px[i + 2], self.px[i + 3]

    def blend(self, x, y, rgba):
        """Alpha-over de rgba sobre el pixel existente."""
        if not (0 <= x < self.w and 0 <= y < self.h):
            return
        sr, sg, sb, sa = clamp8(rgba[0]), clamp8(rgba[1]), clamp8(rgba[2]), clamp8(rgba[3]) / 255.0
        if sa <= 0:
            return
        dr, dg, db, da = self.get(x, y)
        da = da / 255.0
        a = sa + da * (1 - sa)
        if a <= 0:
            return
        r = (sr * sa + dr * da * (1 - sa)) / a
        g = (sg * sa + dg * da * (1 - sa)) / a
        b = (sb * sa + db * da * (1 - sa)) / a
        self.set(x, y, (r, g, b, a * 255))

    def fill_rect(self, rect_px, fn):
        """fn(u, v) -> (r, g, b, a) con u, v en [0, 1) dentro del rectangulo."""
        x0, y0, x1, y1 = rect_px
        for y in range(y0, y1):
            v = (y - y0) / max(1, y1 - y0)
            for x in range(x0, x1):
                u = (x - x0) / max(1, x1 - x0)
                self.set(x, y, fn(u, v))

    def downsample(self):
        """Downsample 2x usando pre-multiplied alpha para evitar bordes oscuros."""
        w2 = max(1, self.w // 2)
        h2 = max(1, self.h // 2)
        out = ImageRGBA(w2, h2)
        for y in range(h2):
            for x in range(w2):
                acc = [0.0, 0.0, 0.0, 0.0]
                for dy in (0, 1):
                    for dx in (0, 1):
                        r, g, b, a = self.get(min(x * 2 + dx, self.w - 1),
                                              min(y * 2 + dy, self.h - 1))
                        a /= 255.0
                        acc[0] += r * a
                        acc[1] += g * a
                        acc[2] += b * a
                        acc[3] += a
                a = acc[3] / 4.0
                if a > 0:
                    inv = 1.0 / a
                    out.set(x, y, (acc[0] * inv, acc[1] * inv, acc[2] * inv, a * 255))
                else:
                    out.set(x, y, (0, 0, 0, 0))
        return out

    def to_ppm(self, path):
        """Guarda como PAM RGBA para inspeccion rapida."""
        with open(path, "wb") as f:
            f.write(b"P7\nWIDTH %d\nHEIGHT %d\nDEPTH 4\nMAXVAL 255\nTUPLTYPE RGBA\nENDHDR\n"
                    % (self.w, self.h))
            f.write(bytes(self.px))


# ------------------------------------------------------------------- DXT1


def _rgb565(r, g, b):
    return ((r >> 3) << 11) | ((g >> 2) << 5) | (b >> 3)


def _from565(c):
    r = (c >> 11) & 0x1F
    g = (c >> 5) & 0x3F
    b = c & 0x1F
    return (r << 3) | (r >> 2), (g << 2) | (g >> 4), (b << 3) | (b >> 2)


def compress_dxt1(img):
    """Comprime una Image a BC1. 8 bytes por bloque de 4x4."""
    out = bytearray()
    for by in range(0, max(4, img.h), 4):
        for bx in range(0, max(4, img.w), 4):
            block = []
            for y in range(4):
                for x in range(4):
                    block.append(img.get(min(bx + x, img.w - 1),
                                         min(by + y, img.h - 1)))
            # Ejes extremos: se toman los dos pixeles mas separados en el eje
            # de mayor varianza (aproximacion por caja de color).
            lo = [min(p[c] for p in block) for c in range(3)]
            hi = [max(p[c] for p in block) for c in range(3)]
            # refina hacia la media para reducir el error en bloques planos
            c0 = _rgb565(*hi)
            c1 = _rgb565(*lo)
            if c0 == c1:
                out += struct.pack("<HHI", c0, c1, 0)
                continue
            if c0 < c1:
                c0, c1 = c1, c0
            e0 = _from565(c0)
            e1 = _from565(c1)
            pal = [e0, e1,
                   tuple((2 * e0[c] + e1[c]) // 3 for c in range(3)),
                   tuple((e0[c] + 2 * e1[c]) // 3 for c in range(3))]
            bits = 0
            for i, p in enumerate(block):
                best, bd = 0, None
                for k, q in enumerate(pal):
                    d = sum((p[c] - q[c]) ** 2 for c in range(3))
                    if bd is None or d < bd:
                        best, bd = k, d
                bits |= best << (2 * i)
            out += struct.pack("<HHI", c0, c1, bits)
    return bytes(out)


def _color_block_dxt1(block_rgba):
    """Devuelve los 8 bytes de color de un bloque DXT1/DXT5 a partir de RGBA."""
    block = [(p[0], p[1], p[2]) for p in block_rgba]
    lo = [min(p[c] for p in block) for c in range(3)]
    hi = [max(p[c] for p in block) for c in range(3)]
    c0 = _rgb565(*hi)
    c1 = _rgb565(*lo)
    if c0 == c1:
        return struct.pack("<HHI", c0, c1, 0)
    if c0 < c1:
        c0, c1 = c1, c0
    e0 = _from565(c0)
    e1 = _from565(c1)
    pal = [e0, e1,
           tuple((2 * e0[c] + e1[c]) // 3 for c in range(3)),
           tuple((e0[c] + 2 * e1[c]) // 3 for c in range(3))]
    bits = 0
    for i, p in enumerate(block):
        best, bd = 0, None
        for k, q in enumerate(pal):
            d = sum((p[c] - q[c]) ** 2 for c in range(3))
            if bd is None or d < bd:
                best, bd = k, d
        bits |= best << (2 * i)
    return struct.pack("<HHI", c0, c1, bits)


def compress_dxt5(img):
    """Comprime una ImageRGBA a BC3. 16 bytes por bloque de 4x4."""
    out = bytearray()
    for by in range(0, max(4, img.h), 4):
        for bx in range(0, max(4, img.w), 4):
            block = []
            for y in range(4):
                for x in range(4):
                    block.append(img.get(min(bx + x, img.w - 1),
                                         min(by + y, img.h - 1)))
            # ---- alpha ----
            alphas = [p[3] for p in block]
            a0, a1 = max(alphas), min(alphas)
            if a0 == a1:
                alpha_bytes = struct.pack("<BB", a0, a1) + bytes(6)
            else:
                if a0 > a1:
                    levels = [a0, a1,
                              (6 * a0 + 1 * a1) // 7,
                              (5 * a0 + 2 * a1) // 7,
                              (4 * a0 + 3 * a1) // 7,
                              (3 * a0 + 4 * a1) // 7,
                              (2 * a0 + 5 * a1) // 7,
                              (1 * a0 + 6 * a1) // 7]
                else:
                    levels = [a0, a1,
                              (4 * a0 + 1 * a1) // 5,
                              (3 * a0 + 2 * a1) // 5,
                              (2 * a0 + 3 * a1) // 5,
                              (1 * a0 + 4 * a1) // 5,
                              0, 255]
                bits = 0
                for i, a in enumerate(alphas):
                    best = min(range(8), key=lambda k: abs(levels[k] - a))
                    bits |= best << (3 * i)
                alpha_bytes = struct.pack("<BB", a0, a1) + bits.to_bytes(6, "little")
            out += alpha_bytes
            out += _color_block_dxt1(block)
    return bytes(out)


# -------------------------------------------------------------------- DDS

DDSD_CAPS = 0x1
DDSD_HEIGHT = 0x2
DDSD_WIDTH = 0x4
DDSD_PIXELFORMAT = 0x1000
DDSD_MIPMAPCOUNT = 0x20000
DDSD_LINEARSIZE = 0x80000
DDPF_FOURCC = 0x4
DDSCAPS_COMPLEX = 0x8
DDSCAPS_TEXTURE = 0x1000
DDSCAPS_MIPMAP = 0x400000


def build_dds(img, mipmaps=True, fmt=None):
    """Devuelve un DDS completo con cadena de mipmaps.

    fmt: "DXT1" (RGB opaco) o "DXT5" (RGBA con alpha). Si no se indica y la
    imagen tiene alpha (ImageRGBA), usa DXT5.
    """
    has_alpha = isinstance(img, ImageRGBA)
    if fmt is None:
        fmt = "DXT5" if has_alpha else "DXT1"
    fmt = fmt.upper()
    if fmt == "DXT1":
        compress = compress_dxt1
        block_size = 8
    elif fmt == "DXT5":
        compress = compress_dxt5
        block_size = 16
    else:
        raise ValueError(f"Formato DDS no soportado: {fmt}")

    levels = [img]
    if mipmaps:
        cur = img
        while cur.w > 1 or cur.h > 1:
            cur = cur.downsample()
            levels.append(cur)

    payload = b"".join(compress(lv) for lv in levels)
    linear = max(1, ((img.w + 3) // 4) * ((img.h + 3) // 4)) * block_size

    flags = (DDSD_CAPS | DDSD_HEIGHT | DDSD_WIDTH | DDSD_PIXELFORMAT |
             DDSD_LINEARSIZE)
    caps = DDSCAPS_TEXTURE
    if len(levels) > 1:
        flags |= DDSD_MIPMAPCOUNT
        caps |= DDSCAPS_COMPLEX | DDSCAPS_MIPMAP

    header = struct.pack(
        "<4sIIIIIII44sIIIIIIIIIIIII",
        b"DDS ", 124, flags, img.h, img.w, linear, 0, len(levels),
        bytes(44),                       # dwReserved1[11]
        32, DDPF_FOURCC,                 # DDS_PIXELFORMAT: size, flags
        int.from_bytes(fmt.encode("ascii"), "little"),
        0, 0, 0, 0, 0,                   # bitcount + mascaras
        caps, 0, 0, 0, 0)                # caps1..4 + reserved2
    assert len(header) == 128, len(header)
    return header + payload


def write_ddj(path, img, mipmaps=True, fmt=None):
    """Escribe la imagen como .ddj (DDS + cabecera JMX)."""
    from formats import ddj

    data = ddj.write(ddj.DDJ(texture_type=ddj.TYPE_TEXTURE,
                             dds_data=build_dds(img, mipmaps, fmt=fmt)))
    with open(path, "wb") as f:
        f.write(data)
    return len(data)


# -------------------------------------------------- materiales procedurales
#
# El motor es D3D9 con iluminacion por vertice y las mallas son de pocos
# poligonos, asi que la textura tiene que aportar el volumen: se hornea en ella
# el sombreado (cilindrico en mangos, cenital en rocas) y los brillos de filo.
# Sin eso todo sale plano por muy bueno que sea el ruido.


def cyl_shade(u, light=0.30, ambient=0.42, power=0.75):
    """Sombreado cilindrico horneado: `u` da la vuelta al tubo.

    Se usa el coseno (periodico) para que no aparezca costura en u=0/1.
    """
    lam = math.cos(2.0 * math.pi * (u - light))
    return ambient + (1.0 - ambient) * max(0.0, lam) ** power


def _mix(a, b, t):
    return tuple(x + (y - x) * t for x, y in zip(a, b))


def wood(noise, tint=(122, 84, 48), rings=9.0, dark=(58, 36, 20), shade=True):
    """Mango de madera: vetas a lo largo, fibra fina y volumen cilindrico."""
    def fn(u, v):
        g = noise.fbm(u * 4.0, v * 22.0, octaves=4)
        band = 0.5 + 0.5 * math.sin((v * rings + g * 1.6) * 2.0 * math.pi)
        fibre = noise.value(u * 12.0, v * 260.0)           # fibra fina
        base = _mix(dark, tint, 0.35 + 0.55 * band + 0.18 * (g - 0.5))
        k = 0.90 + 0.16 * fibre
        knot = noise.fbm(u * 3.0 + 5.0, v * 8.0 + 2.0, octaves=2)
        if knot > 0.80:                                    # nudos
            k *= 1.0 - 0.55 * (knot - 0.80) / 0.20
        if shade:
            k *= cyl_shade(u)
        return tuple(c * k for c in base)
    return fn


def metal(noise, tint=(172, 175, 184), rust=0.18, polish=0.35, edge=0.0,
          faces=4.0, rust_tint=(132, 74, 38)):
    """Metal: pulido por caras, desgaste en el filo y oxido.

    `faces` es el numero de caras que recorre la U (las puas y cunas se generan
    con cuatro), asi que el brillo cae en el centro de cada cara y se oscurece
    en las aristas. `edge` sube el brillo hacia la punta (v=1), que es donde el
    filo esta gastado y refleja mas.
    """
    def fn(u, v):
        g = noise.fbm(u * 8.0, v * 8.0, octaves=5)
        facet = 0.5 + 0.5 * math.cos(2.0 * math.pi * (u * faces - 0.5))
        k = 0.62 + 0.30 * g + polish * facet
        if edge:
            k += edge * max(0.0, v - 0.55) / 0.45
        k += 0.06 * math.sin(v * 90.0 + g * 12.0)          # rayaduras
        r, gr, b = (c * k for c in tint)
        if rust:
            rr = noise.fbm(u * 5.0 + 11.0, v * 5.0 + 7.0, octaves=3)
            if rr > 1.0 - rust:
                m = (rr - (1.0 - rust)) / max(rust, 1e-6)
                r, gr, b = _mix((r, gr, b), rust_tint, m * 0.85)
        return (r, gr, b)
    return fn


def iron(noise, tint=(172, 175, 184), rust=0.22):
    """Nombre anterior, mantenido para las llamadas ya escritas."""
    return metal(noise, tint=tint, rust=rust)


def leather(noise, tint=(74, 48, 34), turns=6.0, shade=True):
    """Agarre de cuero: vueltas en espiral con canto y volumen."""
    light = (118, 84, 58)

    def fn(u, v):
        phase = (u + v * turns) % 1.0                      # vuelta en espiral
        lip = 1.0 - abs(phase - 0.5) * 2.0                 # canto de la vuelta
        g = noise.fbm(u * 20.0, v * 20.0, octaves=3)
        base = _mix(tint, light, 0.25 + 0.55 * lip ** 1.5)
        k = 0.86 + 0.22 * (g - 0.5)
        if phase < 0.06 or phase > 0.94:                   # ranura entre vueltas
            k *= 0.55
        if shade:
            k *= cyl_shade(u)
        return tuple(c * k for c in base)
    return fn


def stone(noise, tint=(158, 152, 143), dark=(52, 50, 48), top_light=0.30):
    """Roca: manchas, grano, grietas y luz cenital horneada.

    En la icosfera la V es la latitud (0 arriba, 1 abajo), asi que oscurecer
    con V da el volumen de una piedra iluminada desde el cielo.
    """
    def fn(u, v):
        g = noise.fbm(u * 6.0, v * 6.0, octaves=5)
        mottle = noise.fbm(u * 18.0 + 3.0, v * 18.0 + 9.0, octaves=3)
        grain = noise.value(u * 120.0, v * 120.0)
        base = _mix(dark, tint, 0.30 + 0.70 * g)
        k = 0.80 + 0.30 * mottle + 0.10 * grain
        crack = abs(noise.fbm(u * 3.5, v * 3.5, octaves=3) - 0.5)
        if crack < 0.022:                                  # grietas finas
            k *= 0.45 + 0.55 * (crack / 0.022)
        k *= 1.0 + top_light * (0.5 - v)                   # luz cenital
        return tuple(c * k for c in base)
    return fn


def vein(noise, tint=(196, 150, 62), glow=(250, 226, 150), facets=7.0,
         sparkle=0.06, matte=0.0):
    """Veta de mineral: facetas, brillo de canto y destellos.

    En los cristales la U da la vuelta al prisma y la V va de la base (0) a la
    punta (1): se aclara hacia la punta y se marcan las aristas entre caras.
    """
    def fn(u, v):
        facet = 0.5 + 0.5 * math.cos(2.0 * math.pi * (u * facets - 0.5))
        g = noise.fbm(u * 5.0, v * 5.0, octaves=4)
        k = 0.42 + 0.72 * facet * (0.65 + 0.5 * g) + 0.30 * v
        k *= 1.0 - matte * (1.0 - facet) * 0.6
        base = tuple(c * k for c in tint)
        if facet > 0.90 - sparkle:
            t = (facet - (0.90 - sparkle)) / max(sparkle + 0.10, 1e-6)
            base = _mix(base, glow, min(1.0, t))
        return base
    return fn


def crystal(noise, tint=(196, 150, 62), glow=(250, 226, 150)):
    """Nombre anterior, mantenido para las llamadas ya escritas."""
    return vein(noise, tint=tint, glow=glow)


def bark(noise, tint=(96, 72, 48), dark=(38, 28, 18), ridges=26.0):
    """Corteza: surcos verticales irregulares y volumen cilindrico."""
    def fn(u, v):
        warp = noise.fbm(u * 4.0, v * 3.0, octaves=3)
        groove = 0.5 + 0.5 * math.sin((u * ridges + warp * 3.0) * 2.0 * math.pi)
        g = noise.fbm(u * 14.0, v * 9.0, octaves=4)
        base = _mix(dark, tint, 0.25 + 0.75 * groove ** 1.6)
        k = (0.82 + 0.30 * g) * cyl_shade(u, ambient=0.52)
        return tuple(c * k for c in base)
    return fn


def foliage(noise, tint=(74, 116, 46), dark=(30, 54, 22),
            light=(146, 178, 82)):
    """Masa de hojas: grumos de dos tonos con luz por arriba."""
    def fn(u, v):
        clump = noise.fbm(u * 9.0, v * 9.0, octaves=4)
        fine = noise.value(u * 70.0, v * 70.0)
        base = _mix(dark, tint, 0.25 + 0.75 * clump)
        if clump + 0.25 * fine > 1.05:
            base = _mix(base, light, 0.55)
        k = (0.85 + 0.25 * fine) * (1.0 + 0.28 * (0.5 - v))
        return tuple(c * k for c in base)
    return fn


def wood_cut(noise, tint=(178, 146, 98), rings=16.0):
    """Cara de un tronco cortado: anillos concentricos (U y V son radiales)."""
    def fn(u, v):
        dx, dy = u - 0.5, v - 0.5
        r = math.sqrt(dx * dx + dy * dy) * 2.0
        wobble = noise.fbm(u * 6.0, v * 6.0, octaves=3)
        ring = 0.5 + 0.5 * math.sin((r * rings + wobble * 1.2) * 2.0 * math.pi)
        k = 0.72 + 0.34 * ring
        if r > 0.94:
            k *= 0.6                                       # canto de la corteza
        return tuple(c * k for c in tint)
    return fn
