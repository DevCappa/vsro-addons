"""Matematica minima (vectores, cuaterniones, frames) sin dependencias.

Convenio de Silkroad (D3D9): mano izquierda, +Y arriba. En el esqueleto de
personaje: +X = izquierda del personaje, -X = su derecha, -Z = hacia delante.
Los cuaterniones se almacenan en los archivos como (x, y, z, w).
"""

import math

# ------------------------------------------------------------------ vectores


def add(a, b):
    return (a[0] + b[0], a[1] + b[1], a[2] + b[2])


def sub(a, b):
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def mul(a, s):
    return (a[0] * s, a[1] * s, a[2] * s)


def dot(a, b):
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def cross(a, b):
    return (a[1] * b[2] - a[2] * b[1],
            a[2] * b[0] - a[0] * b[2],
            a[0] * b[1] - a[1] * b[0])


def length(a):
    return math.sqrt(dot(a, a))


def normalize(a, fallback=(0.0, 1.0, 0.0)):
    n = length(a)
    if n < 1e-9:
        return fallback
    return (a[0] / n, a[1] / n, a[2] / n)


def lerp(a, b, t):
    return (a[0] + (b[0] - a[0]) * t,
            a[1] + (b[1] - a[1]) * t,
            a[2] + (b[2] - a[2]) * t)


def any_perpendicular(v):
    """Devuelve un vector unitario perpendicular a v."""
    ref = (0.0, 1.0, 0.0) if abs(v[1]) < 0.9 else (1.0, 0.0, 0.0)
    return normalize(cross(v, ref))


# -------------------------------------------------------------- cuaterniones
# Formato (x, y, z, w). qmul(a, b) equivale a aplicar primero b y luego a
# (R(a*b) == R(a) @ R(b)), igual que la multiplicacion de matrices.

IDENTITY = (0.0, 0.0, 0.0, 1.0)


def qmul(a, b):
    ax, ay, az, aw = a
    bx, by, bz, bw = b
    return (aw * bx + ax * bw + ay * bz - az * by,
            aw * by - ax * bz + ay * bw + az * bx,
            aw * bz + ax * by - ay * bx + az * bw,
            aw * bw - ax * bx - ay * by - az * bz)


def qconj(q):
    return (-q[0], -q[1], -q[2], q[3])


def qnorm(q):
    n = math.sqrt(sum(c * c for c in q))
    if n < 1e-12:
        return IDENTITY
    return tuple(c / n for c in q)


def qaxis(axis, degrees):
    """Cuaternion de rotacion `degrees` grados alrededor de `axis`."""
    ax, ay, az = normalize(axis)
    h = math.radians(degrees) * 0.5
    s = math.sin(h)
    return (ax * s, ay * s, az * s, math.cos(h))


def qrotate(q, v):
    """Aplica la rotacion q al vector v."""
    x, y, z, w = q
    vx, vy, vz = v
    tx = 2.0 * (y * vz - z * vy)
    ty = 2.0 * (z * vx - x * vz)
    tz = 2.0 * (x * vy - y * vx)
    return (vx + w * tx + (y * tz - z * ty),
            vy + w * ty + (z * tx - x * tz),
            vz + w * tz + (x * ty - y * tx))


def qslerp(a, b, t):
    d = sum(x * y for x, y in zip(a, b))
    if d < 0.0:                      # camino corto
        b = tuple(-x for x in b)
        d = -d
    if d > 0.9995:                   # casi paralelos -> lineal
        return qnorm(tuple(x + (y - x) * t for x, y in zip(a, b)))
    theta = math.acos(max(-1.0, min(1.0, d)))
    st = math.sin(theta)
    wa = math.sin((1.0 - t) * theta) / st
    wb = math.sin(t * theta) / st
    return qnorm(tuple(x * wa + y * wb for x, y in zip(a, b)))


def qbetween(u, v):
    """Rotacion minima que lleva el vector u al vector v."""
    u = normalize(u)
    v = normalize(v)
    d = dot(u, v)
    if d > 0.999999:
        return IDENTITY
    if d < -0.999999:
        return qaxis(any_perpendicular(u), 180.0)
    c = cross(u, v)
    return qnorm((c[0], c[1], c[2], 1.0 + d))


# -------------------------------------------------------------------- frames
# Un "frame" es una transformacion rigida (rotacion + traslacion), igual que
# las ternas rot_to_parent / trans_to_parent de los .bsk.


class Frame:
    __slots__ = ("q", "t")

    def __init__(self, q=IDENTITY, t=(0.0, 0.0, 0.0)):
        self.q = tuple(q)
        self.t = tuple(t)

    def __matmul__(self, other):
        """self @ other = aplicar other y despues self (composicion)."""
        return Frame(qmul(self.q, other.q), add(self.t, qrotate(self.q, other.t)))

    def apply(self, v):
        return add(qrotate(self.q, v), self.t)

    def inverse(self):
        qi = qconj(self.q)
        return Frame(qi, mul(qrotate(qi, self.t), -1.0))

    def __repr__(self):
        return (f"Frame(q=({self.q[0]:.4f},{self.q[1]:.4f},{self.q[2]:.4f},"
                f"{self.q[3]:.4f}), t=({self.t[0]:.3f},{self.t[1]:.3f},{self.t[2]:.3f}))")
