"""Generadores de assets JMX desde cero (sin Blender, sin archivos de origen).

Cada submodulo construye un objeto del juego completo escribiendo directamente
los binarios con los writers de `io_scene_jmx/formats`:

    pickaxe   pico:    .bms + .bsk + .bmt + .ddj + .bsr
    ore       mineral: 2x .bms + .bsk + 3x .ban + .bmt + 2x .ddj + .bsr
    charanim  animacion de picar (.ban) para el esqueleto de personaje

Las convenciones (escala, ejes, winding, campos no documentados) estan sacadas
de medir los archivos originales del cliente, no inventadas: ver los docstrings
de cada modulo.
"""

import os
import sys

_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
_ADDON = os.path.join(_ROOT, "io_scene_jmx")
if _ADDON not in sys.path:
    sys.path.insert(0, _ADDON)

__all__ = ["mathutil", "meshbuild", "texbuild", "pickaxe", "ore", "charanim"]
