"""Conversión de coordenadas Silkroad (DirectX 9) <-> Blender.

Silkroad usa el convenio de D3D9: mano IZQUIERDA con Y hacia arriba.
Blender usa mano DERECHA con Z hacia arriba.

El cambio de base es intercambiar los ejes Y y Z. Ese intercambio tiene
determinante -1 (cambia la mano), por lo que además hay que invertir el
orden de los vértices de cada triángulo (winding) para que las normales
sigan apuntando hacia afuera.

Para rotaciones se conjuga la matriz: R' = S · R · S (S es su propia
inversa), lo que produce siempre una rotación propia (det +1) válida.
"""

from mathutils import Matrix, Quaternion, Vector

# Intercambio Y <-> Z (involutiva: S == S⁻¹)
SWAP = Matrix(((1, 0, 0),
               (0, 0, 1),
               (0, 1, 0)))


def pos_to_blender(v) -> Vector:
    return Vector((v[0], v[2], v[1]))


def pos_to_sro(v) -> tuple:
    return (v[0], v[2], v[1])


def quat_to_blender(q) -> Quaternion:
    """q es cuaternión DX en orden (x, y, z, w)."""
    m = Quaternion((q[3], q[0], q[1], q[2])).to_matrix()
    return (SWAP @ m @ SWAP).to_quaternion()


def quat_to_sro(q: Quaternion) -> tuple:
    """Devuelve (x, y, z, w) en el espacio de Silkroad."""
    m = SWAP @ q.to_matrix() @ SWAP
    out = m.to_quaternion()
    return (out.x, out.y, out.z, out.w)


def matrix_to_blender(rot_q, trans) -> Matrix:
    """Compone una Matrix 4x4 de Blender desde (quat DX, vec3 DX)."""
    m = quat_to_blender(rot_q).to_matrix().to_4x4()
    m.translation = pos_to_blender(trans)
    return m


def flip_face(face):
    """Invierte el winding de un triángulo (a, b, c) -> (a, c, b)."""
    return (face[0], face[2], face[1])
