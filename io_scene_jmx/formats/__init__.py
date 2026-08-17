"""Parsers de formatos JMX (Joymax / Silkroad Online).

Capa 100% Python puro, sin dependencia de bpy: se puede usar desde scripts
de línea de comandos o tests fuera de Blender.
"""

from . import binary, bms, bmt, bsk, ban, bsr, ddj, eff

# Firma (primeros 8 chars) -> módulo
_DISPATCH = {
    "JMXVBMS": bms,
    "JMXVBMT": bmt,
    "JMXVBSK": bsk,
    "JMXVBAN": ban,
    "JMXVRES": bsr,
    "JMXVDDJ": ddj,
    "JMXVEFF": eff,
}


def detect(data: bytes):
    """Devuelve el módulo de formato según la firma del archivo, o None."""
    sig = data[:12].decode("ascii", errors="replace").rstrip()
    for prefix, module in _DISPATCH.items():
        if sig.startswith(prefix):
            return module
    return None


def load(path: str):
    """Abre cualquier archivo JMX soportado y devuelve (módulo, objeto)."""
    with open(path, "rb") as f:
        data = f.read()
    module = detect(data)
    if module is None:
        raise ValueError(f"Formato JMX no reconocido: {data[:12]!r}")
    return module, module.read(data)


def save(path: str, module, obj):
    with open(path, "wb") as f:
        f.write(module.write(obj))
