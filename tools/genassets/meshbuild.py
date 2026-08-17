"""Constructor de mallas -> JMXVBMS (.bms).

Convenios verificados contra las mallas reales del juego (1600+ .bms de
`prim/mesh/item`):

* El winding es CCW respecto de la normal: para toda cara (a, b, c) se cumple
  cross(b-a, c-a) . normal > 0 (comprobado en 2153 de 2166 triangulos de
  `prim/mesh/item/china/weapon`).
* Campos escalares de un item: unk0=0, nav_flag=0, sub_prim_count=1,
  vertex_flag=0, unk2=0, unk3=0.
* Vertice: float0=0.0, int0=0xFFFFFFFF, int1=0x0.
* Secciones crudas presentes: cloth_vertex(0), cloth_edge(0),
  bounding_box(6 floats = min xyz + max xyz), occlusion_portals(0), unk9(0).
* Skinning rigido: (bone_index, 0xFFFF, 255, 0) por vertice.
* La V de las UV va de arriba a abajo (convenio D3D); el importador de Blender
  la voltea al leer.
"""

import math
import struct

from .mathutil import add, cross, dot, lerp, mul, normalize, qrotate, sub

VERTEX_FLOAT0 = 0.0
VERTEX_INT0 = 0xFFFFFFFF
VERTEX_INT1 = 0x0
FULL_WEIGHT = 0xFFFF
NO_BONE = 255


def uv_in(rect, u, v):
    """Mapea (u, v) en [0,1]^2 dentro del rectangulo (u0, v0, u1, v1)."""
    u0, v0, u1, v1 = rect
    return (u0 + (u1 - u0) * u, v0 + (v1 - v0) * v)


class MeshBuilder:
    """Acumula vertices/caras y produce un objeto BMS listo para escribir."""

    def __init__(self, name, material):
        self.name = name
        self.material = material
        self.pos = []
        self.nrm = []
        self.uv = []
        self.bone = []
        self.faces = []

    # ------------------------------------------------------------ primitivas

    def vertex(self, pos, normal, uv, bone=0):
        self.pos.append(tuple(float(c) for c in pos))
        self.nrm.append(tuple(float(c) for c in normal))
        self.uv.append((float(uv[0]), float(uv[1])))
        self.bone.append(bone)
        return len(self.pos) - 1

    def tri(self, a, b, c):
        self.faces.append((a, b, c))

    def quad(self, a, b, c, d):
        """a,b,c,d en orden CCW vistos desde fuera."""
        self.faces.append((a, b, c))
        self.faces.append((a, c, d))

    def face_normal(self, a, b, c):
        return normalize(cross(sub(self.pos[b], self.pos[a]),
                               sub(self.pos[c], self.pos[a])))

    # --------------------------------------------------------------- helpers

    def add_polygon_strip(self, ring_a, ring_b, closed=True):
        """Une dos anillos del mismo tamano con quads (b delante de a)."""
        n = len(ring_a)
        count = n if closed else n - 1
        for i in range(count):
            j = (i + 1) % n
            self.quad(ring_a[i], ring_a[j], ring_b[j], ring_b[i])

    def add_fan(self, ring, center_pos, normal, uv_center, flip=False):
        """Tapa un anillo con un abanico de triangulos."""
        c = self.vertex(center_pos, normal, uv_center, self.bone[ring[0]])
        n = len(ring)
        for i in range(n):
            j = (i + 1) % n
            if flip:
                self.tri(c, ring[j], ring[i])
            else:
                self.tri(c, ring[i], ring[j])
        return c

    # ------------------------------------------------------------- volumenes

    def add_box(self, center, half, uv_rect=(0, 0, 1, 1), bone=0, taper=None):
        """Caja alineada a ejes. `taper` escala la cara +X (para cunas)."""
        cx, cy, cz = center
        hx, hy, hz = half
        sy, sz = taper if taper else (1.0, 1.0)

        def corner(sx_, sy_, sz_):
            f = (sy, sz) if sx_ > 0 else (1.0, 1.0)
            return (cx + sx_ * hx, cy + sy_ * hy * f[0], cz + sz_ * hz * f[1])

        # (signo x, signo y, signo z) de los 8 vertices
        c000 = corner(-1, -1, -1)
        c001 = corner(-1, -1, +1)
        c010 = corner(-1, +1, -1)
        c011 = corner(-1, +1, +1)
        c100 = corner(+1, -1, -1)
        c101 = corner(+1, -1, +1)
        c110 = corner(+1, +1, -1)
        c111 = corner(+1, +1, +1)

        faces = [
            # (4 esquinas CCW vistas desde fuera, normal)
            ((c100, c110, c111, c101), (1, 0, 0)),    # +X
            ((c001, c011, c010, c000), (-1, 0, 0)),   # -X
            ((c011, c111, c110, c010), (0, 1, 0)),    # +Y
            ((c100, c101, c001, c000), (0, -1, 0)),   # -Y
            ((c101, c111, c011, c001), (0, 0, 1)),    # +Z
            ((c010, c110, c100, c000), (0, 0, -1)),   # -Z
        ]
        for corners, nrm in faces:
            uvs = [(0, 0), (0, 1), (1, 1), (1, 0)]
            idx = [self.vertex(p, nrm, uv_in(uv_rect, *uv), bone)
                   for p, uv in zip(corners, uvs)]
            self.quad(*idx)

    def add_tube(self, path, radii, sides=8, uv_rect=(0, 0, 1, 1), bone=0,
                 cap_start=True, cap_end=True):
        """Prisma barrido a lo largo de `path` (lista de puntos) con radios.

        Cada anillo se construye en el plano perpendicular a la direccion
        local del camino. Las normales son radiales (superficie suave).

        Cada anillo lleva un vertice DE MAS, duplicado del primero pero con
        U=1: sin el, la ultima cara del anillo iria de U=0.875 a U=0 y
        muestrearia la textura entera al reves, dejando una franja visible en
        la costura. Si hace falta repetir un patron alrededor del tubo se
        repite dentro de la propia textura, no estirando la U fuera de su
        rectangulo del atlas (eso muestrearia el cuadrante de al lado).
        """
        assert len(path) == len(radii) >= 2
        rings = []
        # Marco de referencia transportado para evitar giros bruscos
        d0 = normalize(sub(path[1], path[0]))
        up = (0.0, 1.0, 0.0) if abs(dot(d0, (0.0, 1.0, 0.0))) < 0.9 else (1.0, 0.0, 0.0)
        side = normalize(cross(up, d0))
        up = normalize(cross(d0, side))

        total = 0.0
        lengths = [0.0]
        for i in range(1, len(path)):
            total += ((path[i][0] - path[i - 1][0]) ** 2 +
                      (path[i][1] - path[i - 1][1]) ** 2 +
                      (path[i][2] - path[i - 1][2]) ** 2) ** 0.5
            lengths.append(total)

        for i, (center, r) in enumerate(zip(path, radii)):
            if i == 0:
                d = normalize(sub(path[1], path[0]))
            elif i == len(path) - 1:
                d = normalize(sub(path[-1], path[-2]))
            else:
                d = normalize(sub(path[i + 1], path[i - 1]))
            # reortogonaliza el marco contra la nueva direccion
            side = normalize(sub(side, mul(d, dot(side, d))))
            up = normalize(cross(d, side))

            v = lengths[i] / total if total > 1e-9 else 0.0
            ring = []
            for s in range(sides + 1):                 # +1 = vertice de costura
                ang = 2.0 * math.pi * (s % sides) / sides
                nrm = normalize(add(mul(side, math.cos(ang)), mul(up, math.sin(ang))))
                p = add(center, mul(nrm, r))
                ring.append(self.vertex(p, nrm, uv_in(uv_rect, s / sides, v),
                                        bone))
            rings.append(ring)

        for a, b in zip(rings, rings[1:]):
            self.add_polygon_strip(a, b, closed=False)

        # Las tapas se cierran con el anillo sin duplicar (los N primeros)
        if cap_start:
            d = normalize(sub(path[0], path[1]))
            ring = [self.vertex(self.pos[i], d, uv_in(uv_rect, 0.5, 0.0), bone)
                    for i in rings[0][:sides]]
            self.add_fan(ring, path[0], d, uv_in(uv_rect, 0.5, 0.0), flip=True)
        if cap_end:
            d = normalize(sub(path[-1], path[-2]))
            ring = [self.vertex(self.pos[i], d, uv_in(uv_rect, 0.5, 1.0), bone)
                    for i in rings[-1][:sides]]
            self.add_fan(ring, path[-1], d, uv_in(uv_rect, 0.5, 1.0))
        return rings

    def add_spike(self, base_center, tip, width_axis, half_w, half_h,
                  uv_rect=(0, 0, 1, 1), bone=0, segments=3, tip_sharp=0.04,
                  bend=(0.0, 0.0, 0.0), taper=0.25):
        """Punta piramidal de 4 caras desde una base rectangular hasta `tip`.

        `bend` desplaza el punto medio del eje (curvatura de la pua).
        """
        axis = sub(tip, base_center)
        w = normalize(width_axis)
        h = normalize(cross(axis, w))
        w = normalize(cross(h, axis))

        rings = []
        for s in range(segments + 1):
            t = s / segments
            center = add(lerp(base_center, tip, t), mul(bend, 4.0 * t * (1.0 - t)))
            k = (1.0 - t) + taper * t * (1.0 - t) * 4.0
            hw = max(half_w * k, tip_sharp)
            hh = max(half_h * k, tip_sharp)
            if s == segments:
                hw = hh = tip_sharp
            corners = [add(add(center, mul(w, sx * hw)), mul(h, sy * hh))
                       for sx, sy in ((+1, +1), (-1, +1), (-1, -1), (+1, -1))]
            rings.append((center, corners, t))

        idx_rings = []
        for center, corners, t in rings:
            row = []
            for i, p in enumerate(corners):
                nrm = normalize(sub(p, center))
                row.append(self.vertex(p, nrm, uv_in(uv_rect, i / 4.0, t), bone))
            idx_rings.append(row)
        for a, b in zip(idx_rings, idx_rings[1:]):
            self.add_polygon_strip(a, b)
        # base cerrada
        d = normalize(sub(base_center, tip))
        ring = [self.vertex(self.pos[i], d, uv_in(uv_rect, 0.5, 0.0), bone)
                for i in idx_rings[0]]
        self.add_fan(ring, base_center, d, uv_in(uv_rect, 0.5, 0.0), flip=True)
        return idx_rings

    def add_frustum(self, base_center, tip_center, width_axis,
                    base_half, tip_half, uv_rect=(0, 0, 1, 1), bone=0,
                    segments=2, bend=(0.0, 0.0, 0.0), cap_base=True,
                    cap_tip=True):
        """Tronco de piramide de base rectangular (cunas, filos, biseles).

        `base_half`/`tip_half` son (semiancho en width_axis, semialto).
        """
        axis = sub(tip_center, base_center)
        w = normalize(width_axis)
        h = normalize(cross(axis, w))
        w = normalize(cross(h, axis))

        idx_rings = []
        centers = []
        for s in range(segments + 1):
            t = s / segments
            center = add(lerp(base_center, tip_center, t),
                         mul(bend, 4.0 * t * (1.0 - t)))
            hw = base_half[0] + (tip_half[0] - base_half[0]) * t
            hh = base_half[1] + (tip_half[1] - base_half[1]) * t
            corners = [add(add(center, mul(w, sx * hw)), mul(h, sy * hh))
                       for sx, sy in ((+1, +1), (-1, +1), (-1, -1), (+1, -1))]
            row = [self.vertex(p, normalize(sub(p, center)),
                               uv_in(uv_rect, i / 4.0, t), bone)
                   for i, p in enumerate(corners)]
            idx_rings.append(row)
            centers.append(center)
        for a, b in zip(idx_rings, idx_rings[1:]):
            self.add_polygon_strip(a, b)
        if cap_base:
            d = normalize(sub(base_center, tip_center))
            ring = [self.vertex(self.pos[i], d, uv_in(uv_rect, 0.5, 0.0), bone)
                    for i in idx_rings[0]]
            self.add_fan(ring, centers[0], d, uv_in(uv_rect, 0.5, 0.0), flip=True)
        if cap_tip:
            d = normalize(sub(tip_center, base_center))
            ring = [self.vertex(self.pos[i], d, uv_in(uv_rect, 0.5, 1.0), bone)
                    for i in idx_rings[-1]]
            self.add_fan(ring, centers[-1], d, uv_in(uv_rect, 0.5, 1.0))
        return idx_rings

    def add_disk(self, center, normal, radius, sides=8, uv_rect=(0, 0, 1, 1),
                 bone=0):
        """Tapa circular con UV radial (la cara de un tronco cortado).

        Las tapas de `add_tube` heredan la UV del lateral, que en una cara de
        corte queda estirada; aqui la UV se reparte como un disco, que es lo
        que necesitan los anillos de crecimiento.
        """
        d = normalize(normal)
        w = normalize(_perp(d))
        h = normalize(cross(d, w))
        ring = []
        for s in range(sides):
            ang = 2.0 * math.pi * s / sides
            off = add(mul(w, math.cos(ang) * radius),
                      mul(h, math.sin(ang) * radius))
            uv = uv_in(uv_rect, 0.5 + 0.5 * math.cos(ang),
                       0.5 + 0.5 * math.sin(ang))
            ring.append(self.vertex(add(center, off), d, uv, bone))
        self.add_fan(ring, center, d, uv_in(uv_rect, 0.5, 0.5))
        return ring

    def add_profile_prism(self, profile, plane, thickness, uv_rect=(0, 0, 1, 1),
                          bone=0, origin=(0.0, 0.0, 0.0), uv_swap=False):
        """Extruye un perfil 2D: hojas de hacha, filos, placas.

        `profile` son puntos (a, b), `plane` es el par de ejes en que se dibujan
        y `thickness(a, b)` devuelve el semiespesor en la direccion normal, lo
        que permite que una hoja sea gruesa junto al ojo y fina en el filo. El
        sentido de recorrido del perfil da igual: se mide su area con signo y se
        endereza, que si no la mitad de las caras salen del reves.
        """
        ax, bx = normalize(plane[0]), normalize(plane[1])
        nrm = normalize(cross(ax, bx))
        area = sum(profile[i][0] * profile[(i + 1) % len(profile)][1] -
                   profile[(i + 1) % len(profile)][0] * profile[i][1]
                   for i in range(len(profile)))
        if area < 0.0:
            profile = list(reversed(profile))

        def point(a, b, side):
            t = thickness(a, b) * side
            return add(add(add(origin, mul(ax, a)), mul(bx, b)), mul(nrm, t))

        n = len(profile)
        lo_a = min(p[0] for p in profile)
        hi_a = max(p[0] for p in profile)
        lo_b = min(p[1] for p in profile)
        hi_b = max(p[1] for p in profile)

        def uv_of(a, b):
            ua = (a - lo_a) / max(hi_a - lo_a, 1e-6)
            vb = (b - lo_b) / max(hi_b - lo_b, 1e-6)
            # con uv_swap la V recorre el primer eje del perfil: en una hoja de
            # hacha eso pone el filo en V=1, que es donde las texturas de metal
            # ponen el brillo de desgaste
            return uv_in(uv_rect, vb, ua) if uv_swap else uv_in(uv_rect, ua, vb)

        centroid = (sum(p[0] for p in profile) / n,
                    sum(p[1] for p in profile) / n)

        # las dos caras planas, en abanico desde el centro
        for side in (+1, -1):
            face_n = mul(nrm, side)
            c = self.vertex(point(*centroid, side), face_n, uv_of(*centroid),
                            bone)
            ring = [self.vertex(point(a, b, side), face_n, uv_of(a, b), bone)
                    for a, b in profile]
            for i in range(n):
                j = (i + 1) % n
                if side > 0:
                    self.tri(c, ring[i], ring[j])
                else:
                    self.tri(c, ring[j], ring[i])

        # el canto que une las dos caras
        for i in range(n):
            j = (i + 1) % n
            a0, b0 = profile[i]
            a1, b1 = profile[j]
            edge = normalize(sub((a1, b1, 0.0), (a0, b0, 0.0)))
            out = normalize(add(mul(ax, edge[1]), mul(bx, -edge[0])))
            self.quad(self.vertex(point(a0, b0, -1), out, uv_of(a0, b0), bone),
                      self.vertex(point(a1, b1, -1), out, uv_of(a1, b1), bone),
                      self.vertex(point(a1, b1, +1), out, uv_of(a1, b1), bone),
                      self.vertex(point(a0, b0, +1), out, uv_of(a0, b0), bone))

    def add_icosphere(self, center, radius, subdiv=2, deform=None,
                      uv_rect=(0, 0, 1, 1), bone=0, uv_scale=1.0):
        """Icosfera. `deform(dir_unitaria)` devuelve un radio escalar o
        directamente el vector de desplazamiento desde el centro."""
        t = (1.0 + 5.0 ** 0.5) / 2.0
        verts = [normalize(v) for v in (
            (-1, t, 0), (1, t, 0), (-1, -t, 0), (1, -t, 0),
            (0, -1, t), (0, 1, t), (0, -1, -t), (0, 1, -t),
            (t, 0, -1), (t, 0, 1), (-t, 0, -1), (-t, 0, 1))]
        faces = [(0, 11, 5), (0, 5, 1), (0, 1, 7), (0, 7, 10), (0, 10, 11),
                 (1, 5, 9), (5, 11, 4), (11, 10, 2), (10, 7, 6), (7, 1, 8),
                 (3, 9, 4), (3, 4, 2), (3, 2, 6), (3, 6, 8), (3, 8, 9),
                 (4, 9, 5), (2, 4, 11), (6, 2, 10), (8, 6, 7), (9, 8, 1)]

        cache = {}

        def midpoint(a, b):
            key = (min(a, b), max(a, b))
            if key not in cache:
                verts.append(normalize(mul(add(verts[a], verts[b]), 0.5)))
                cache[key] = len(verts) - 1
            return cache[key]

        for _ in range(subdiv):
            nf = []
            for a, b, c in faces:
                ab, bc, ca = midpoint(a, b), midpoint(b, c), midpoint(c, a)
                nf += [(a, ab, ca), (b, bc, ab), (c, ca, bc), (ab, bc, ca)]
            faces = nf

        # posiciones deformadas
        world = []
        for d in verts:
            r = radius if deform is None else deform(d)
            world.append(add(center, r if isinstance(r, tuple) else mul(d, r)))

        base = len(self.pos)
        for d, p in zip(verts, world):
            # Proyeccion plana en vez de esferica: la esferica da una costura
            # (una fila de caras con U de 0.99 a 0.01 que muestrea la textura
            # entera al reves) y en una roca de ruido el estiramiento de los
            # lados no se ve, pero la costura si. La V sigue siendo la altura,
            # que es lo que aprovecha la luz cenital horneada en la textura.
            u = 0.5 + 0.45 * d[0] * uv_scale
            v = 0.5 - 0.45 * d[1] * uv_scale
            self.vertex(p, d, uv_in(uv_rect, min(max(u, 0.0), 1.0),
                                    min(max(v, 0.0), 1.0)), bone)
        for a, b, c in faces:
            self.tri(base + a, base + b, base + c)
        return (base, len(self.pos))

    def add_crystal(self, base, direction, length, radius, sides=6,
                    tip_ratio=0.32, uv_rect=(0, 0, 1, 1), bone=0, twist=0.0):
        """Prisma de N lados rematado en punta piramidal (cristal/veta)."""
        d = normalize(direction)
        w = normalize(_perp(d))
        h = normalize(cross(d, w))

        shoulder = add(base, mul(d, length * (1.0 - tip_ratio)))
        tip = add(base, mul(d, length))

        def ring(center, r, v, ang0):
            # igual que en add_tube: un vertice de mas para cerrar la costura
            row = []
            for s in range(sides + 1):
                ang = ang0 + 2.0 * math.pi * (s % sides) / sides
                nrm = normalize(add(mul(w, math.cos(ang)), mul(h, math.sin(ang))))
                row.append(self.vertex(add(center, mul(nrm, r)), nrm,
                                       uv_in(uv_rect, s / sides, v), bone))
            return row

        r0 = ring(base, radius, 0.0, 0.0)
        r1 = ring(shoulder, radius * 0.92, 0.7, twist)
        self.add_polygon_strip(r0, r1, closed=False)
        # punta: un apice por cara, para que cada una tenga su U
        for i in range(sides):
            mid = 0.5 * (self.uv[r1[i]][0] + self.uv[r1[i + 1]][0])
            apex = self.vertex(tip, d, (mid, uv_in(uv_rect, 0.0, 1.0)[1]), bone)
            self.tri(r1[i], r1[i + 1], apex)
        # base cerrada
        nd = mul(d, -1.0)
        ringb = [self.vertex(self.pos[i], nd, uv_in(uv_rect, 0.5, 0.0), bone)
                 for i in r0[:sides]]
        self.add_fan(ringb, base, nd, uv_in(uv_rect, 0.5, 0.0), flip=True)

    # ---------------------------------------------------------------- salida

    def smooth_normals(self, index_range):
        """Recalcula normales promediadas por area en un rango de vertices."""
        lo, hi = index_range
        acc = {i: (0.0, 0.0, 0.0) for i in range(lo, hi)}
        for a, b, c in self.faces:
            if not (lo <= a < hi and lo <= b < hi and lo <= c < hi):
                continue
            gn = cross(sub(self.pos[b], self.pos[a]), sub(self.pos[c], self.pos[a]))
            for i in (a, b, c):
                acc[i] = add(acc[i], gn)
        for i, n in acc.items():
            self.nrm[i] = normalize(n, self.nrm[i])

    def transform(self, index_range, quat=None, offset=None):
        lo, hi = index_range
        for i in range(lo, hi):
            p = self.pos[i]
            n = self.nrm[i]
            if quat:
                p = qrotate(quat, p)
                n = qrotate(quat, n)
            if offset:
                p = add(p, offset)
            self.pos[i] = p
            self.nrm[i] = n

    def bounds(self):
        xs = [p[0] for p in self.pos]
        ys = [p[1] for p in self.pos]
        zs = [p[2] for p in self.pos]
        return (min(xs), min(ys), min(zs)), (max(xs), max(ys), max(zs))

    def check(self, center=None, index_range=None):
        """Valida el winding y el limite de 65535 vertices (indices de 16 bit).

        Por defecto compara con las normales de vertice. En superficies con
        sombreado suave y bultos (una roca) eso da falsos positivos en las
        zonas concavas, asi que ahi se pasa un `center` y se comprueba que
        cada cara mire hacia fuera respecto de el.
        """
        assert len(self.pos) < 65536, f"{self.name}: {len(self.pos)} vertices > 65535"
        lo, hi = index_range or (0, len(self.pos))
        bad = 0
        for a, b, c in self.faces:
            if not (lo <= a < hi and lo <= b < hi and lo <= c < hi):
                continue
            gn = cross(sub(self.pos[b], self.pos[a]), sub(self.pos[c], self.pos[a]))
            if center is None:
                ref = mul(add(add(self.nrm[a], self.nrm[b]), self.nrm[c]), 1 / 3.0)
            else:
                mid = mul(add(add(self.pos[a], self.pos[b]), self.pos[c]), 1 / 3.0)
                ref = sub(mid, center)
            if dot(gn, ref) <= 0.0:
                bad += 1
        return bad

    def to_bms(self, bone_names):
        from formats import bms as bms_fmt

        m = bms_fmt.BMS()
        m.name = self.name
        m.material = self.material
        m.unk0 = 0
        m.nav_flag = 0
        m.sub_prim_count = 1
        m.vertex_flag = 0
        m.unk2 = 0
        m.unk3 = 0
        for p, n, uv, b in zip(self.pos, self.nrm, self.uv, self.bone):
            v = bms_fmt.Vertex(position=p, normal=n, uv=uv,
                               float0=VERTEX_FLOAT0,
                               int0=VERTEX_INT0, int1=VERTEX_INT1)
            m.vertices.append(v)
            m.skin.append((b, FULL_WEIGHT, NO_BONE, 0))
        m.bone_names = list(bone_names)
        m.faces = list(self.faces)

        lo, hi = self.bounds()
        m.raw_sections = {
            "cloth_vertex": struct.pack("<I", 0),
            "cloth_edge": struct.pack("<I", 0),
            "bounding_box": struct.pack("<6f", *lo, *hi),
            "occlusion_portals": struct.pack("<I", 0),
            "unk9": struct.pack("<I", 0),
        }
        return m


def _perp(v):
    ref = (0.0, 1.0, 0.0) if abs(v[1]) < 0.9 else (1.0, 0.0, 0.0)
    return normalize(cross(v, ref))
