"""Convierte todos los .ddj de una carpeta (y subcarpetas) a .png.

Un .ddj es un DDS con una cabecera JMX de 20 bytes; se reutiliza el lector
del addon (io_scene_jmx/formats/ddj.py) y Pillow para decodificar el DDS.

Uso:
    python tools/ddj_to_png.py [carpeta_entrada] [-o carpeta_salida]

Por defecto lee ./icons y escribe ./icons_png respetando la estructura de
subcarpetas. Con --inplace guarda el .png junto al .ddj original.
"""

import argparse
import io
import sys
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from io_scene_jmx.formats import ddj  # noqa: E402


def convert(ddj_path: Path, png_path: Path):
    data = ddj_path.read_bytes()
    d = ddj.read(data)
    img = Image.open(io.BytesIO(d.dds_data))
    img.load()
    if img.mode != "RGBA":
        img = img.convert("RGBA")
    png_path.parent.mkdir(parents=True, exist_ok=True)
    img.save(png_path, "PNG")


def main():
    ap = argparse.ArgumentParser(description="Convierte .ddj a .png recursivamente.")
    ap.add_argument("input", nargs="?", default="icons",
                    help="Carpeta de entrada (por defecto: icons)")
    ap.add_argument("-o", "--output", default="icons_png",
                    help="Carpeta de salida (por defecto: icons_png)")
    ap.add_argument("--inplace", action="store_true",
                    help="Guardar el .png junto a cada .ddj en vez de usar -o")
    args = ap.parse_args()

    src = Path(args.input)
    if not src.is_dir():
        sys.exit(f"No existe la carpeta: {src}")

    files = sorted(src.rglob("*.ddj"))
    if not files:
        sys.exit(f"No se encontraron .ddj en {src}")

    ok, fail = 0, 0
    for f in files:
        out = f.with_suffix(".png") if args.inplace else Path(args.output) / f.relative_to(src).with_suffix(".png")
        try:
            convert(f, out)
            ok += 1
        except Exception as e:
            fail += 1
            print(f"[ERROR] {f}: {e}")

    print(f"Listo: {ok} convertidos, {fail} con error (de {len(files)}).")


if __name__ == "__main__":
    main()
