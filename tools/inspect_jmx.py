"""Inspector de archivos JMX desde línea de comandos (no requiere Blender).

Uso:
    python tools/inspect_jmx.py <archivo.bsr|bms|bmt|bsk|ban|ddj> [...]
    python tools/inspect_jmx.py --roundtrip <archivo>   # test read->write->read

Sirve para verificar los parsers contra archivos reales del juego antes de
tocar Blender: si el round-trip no es byte-idéntico, el parser tiene un
campo mal leído o una sección sin preservar.
"""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "io_scene_jmx"))

from formats import detect  # noqa: E402


def summarize(path: str):
    with open(path, "rb") as f:
        data = f.read()
    module = detect(data)
    if module is None:
        print(f"{path}: firma desconocida {data[:12]!r}")
        return

    obj = module.read(data)
    name = module.__name__.rsplit(".", 1)[-1]
    print(f"=== {path} [{name.upper()}] ({len(data)} bytes) ===")

    if name == "bms":
        print(f"  nombre:    {obj.name}")
        print(f"  material:  {obj.material}")
        print(f"  vértices:  {len(obj.vertices)}  caras: {len(obj.faces)}")
        print(f"  huesos:    {len(obj.bone_names)} {obj.bone_names[:6]}")
        print(f"  flags:     vertex=0x{obj.vertex_flag:X} nav=0x{obj.nav_flag:X}")
        print(f"  secciones crudas: {list(obj.raw_sections)}")
    elif name == "bsk":
        print(f"  huesos: {len(obj.bones)}")
        for b in obj.bones[:10]:
            kind = "dummy" if b.type else "bone "
            print(f"    [{kind}] {b.name}  padre={b.parent or '-'}")
    elif name == "ban":
        print(f"  nombre: {obj.name}  dur={obj.duration_ms}ms fps={obj.fps} "
              f"tipo={'cíclica' if obj.type else 'una vez'}")
        print(f"  keyframes: {len(obj.key_times)}  pistas: {len(obj.tracks)}")
    elif name == "bmt":
        print(f"  materiales: {len(obj.materials)}")
        for m in obj.materials:
            print(f"    {m.name}: difusa={m.diffuse_map} flag=0x{m.flag:X}")
    elif name == "bsr":
        print(f"  nombre: {obj.name}  tipo={obj.type} cat={obj.category}")
        print(f"  materiales: {[p for _, p in obj.material_sets]}")
        print(f"  mallas:     {[p for p, _ in obj.mesh_paths]}")
        print(f"  esqueleto:  {obj.skeleton_path or '-'}")
        print(f"  animaciones: {len(obj.anim_paths)}")
        for g in obj.ani_groups:
            print(f"    grupo '{g.name}': {len(g.entries)} entradas")
    elif name == "ddj":
        magic = obj.dds_data[:4]
        print(f"  tipo D3D: {obj.texture_type}  payload: {len(obj.dds_data)} "
              f"bytes  magic={magic!r}")


def roundtrip(path: str):
    with open(path, "rb") as f:
        data = f.read()
    module = detect(data)
    if module is None:
        print(f"{path}: firma desconocida")
        return False
    obj = module.read(data)
    out = module.write(obj)
    if out == data:
        print(f"OK  {path}: round-trip byte-idéntico ({len(data)} bytes)")
        return True
    # localizar la primera diferencia
    diff = next((i for i, (a, b) in enumerate(zip(data, out)) if a != b),
                min(len(data), len(out)))
    print(f"DIFF {path}: original={len(data)}B reescrito={len(out)}B, "
          f"primera diferencia en offset 0x{diff:X}")
    return False


if __name__ == "__main__":
    args = sys.argv[1:]
    if not args:
        print(__doc__)
        sys.exit(1)
    if args[0] == "--roundtrip":
        ok = all(roundtrip(p) for p in args[1:])
        sys.exit(0 if ok else 1)
    for p in args:
        summarize(p)
