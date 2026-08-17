"""Extrae archivos JMX de un .pk2 SIN descifrar el directorio.

Dentro de un pk2 solo van cifrados (Blowfish ECB) los bloques de directorio de
2560 bytes; el contenido de los archivos esta tal cual. Asi que se pueden
recuperar buscando su firma de 12 bytes y midiendo cada uno con el propio
parser: como los formatos hacen round-trip byte-exacto, re-serializar lo leido
da el tamano real del archivo.

Lo que NO se recupera asi es la RUTA de cada archivo (esa vive en el directorio
cifrado), solo su nombre interno. Para restaurar el arbol completo lo suyo es
extraer con Pk2Extractor Lite; esto sirve para rescatar archivos sueltos o
cuando la extraccion se ha perdido.

    python tools/pk2_carve.py <Data.pk2> <carpeta_salida> [--sig JMXVBAN]
                              [--match texto | --regex patron] [--limit N]
"""

import os
import re
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                "..", "io_scene_jmx"))

from formats import ban, bmt, bms, bsk           # noqa: E402

CHUNK = 64 << 20

# firma -> (modulo, extension, tamano maximo razonable)
KINDS = {
    "JMXVBAN": (ban, ".ban", 4 << 20),
    "JMXVBMS": (bms, ".bms", 8 << 20),
    "JMXVBSK": (bsk, ".bsk", 1 << 20),
    "JMXVBMT": (bmt, ".bmt", 1 << 20),
}


def _name_of(module, obj):
    for attr in ("name",):
        value = getattr(obj, attr, None)
        if value:
            return value
    return ""


def carve(pk2_path, out_dir, sig="JMXVBAN", match=None, limit=0, regex=None):
    module, ext, max_size = KINDS[sig]
    needle = sig.encode("ascii")
    if regex:
        pattern = re.compile(regex.encode("ascii"), re.I)
    elif match:
        pattern = re.compile(re.escape(match).encode("ascii"), re.I)
    else:
        pattern = None
    probe = 256 << 10          # casi todos los .ban caben aqui

    os.makedirs(out_dir, exist_ok=True)
    size = os.path.getsize(pk2_path)
    found = written = 0
    seen = set()

    with open(pk2_path, "rb") as f:
        base = 0
        tail = b""
        while True:
            buf = f.read(CHUNK)
            if not buf:
                break
            window = tail + buf
            wbase = base - len(tail)
            i = 0
            while True:
                i = window.find(needle, i)
                if i < 0:
                    break
                offset = wbase + i
                i += 1
                if offset in seen:
                    continue
                seen.add(offset)
                found += 1
                # se relee desde el archivo para no depender del corte del
                # bloque; primero una ventana pequena y solo si no basta se
                # vuelve a leer entero (leer 4 MB por firma es carisimo)
                with open(pk2_path, "rb") as f2:
                    f2.seek(offset)
                    blob = f2.read(probe)
                    if pattern and not pattern.search(blob[:512]):
                        continue
                    try:
                        obj = module.read(blob)
                        exact = module.write(obj)
                    except EOFError:
                        f2.seek(offset)
                        blob = f2.read(max_size)
                        try:
                            obj = module.read(blob)
                            exact = module.write(obj)
                        except Exception:                    # noqa: BLE001
                            continue
                    except Exception:                        # noqa: BLE001
                        continue
                if blob[:len(exact)] != exact:
                    continue                                 # no cuadra: descarta
                name = _name_of(module, obj) or f"unnamed_{offset:012X}"
                safe = re.sub(r"[^A-Za-z0-9_.-]", "_", name)
                path = os.path.join(out_dir, safe + ext)
                if os.path.exists(path):
                    path = os.path.join(out_dir, f"{safe}_{offset:012X}{ext}")
                with open(path, "wb") as out:
                    out.write(exact)
                written += 1
                if limit and written >= limit:
                    print(f"  limite alcanzado: {written} archivos")
                    return written
            base += len(buf)
            tail = window[-32:]
            print(f"  ... {100.0 * base / size:5.1f}%  "
                  f"({found} firmas, {written} extraidos)", flush=True)
    print(f"{written} archivos extraidos de {found} firmas encontradas")
    return written


if __name__ == "__main__":
    if len(sys.argv) < 3:
        print(__doc__)
        sys.exit(1)
    args = sys.argv[1:]
    pk2, out = args[0], args[1]
    sig = args[args.index("--sig") + 1] if "--sig" in args else "JMXVBAN"
    match = args[args.index("--match") + 1] if "--match" in args else None
    limit = int(args[args.index("--limit") + 1]) if "--limit" in args else 0
    regex = args[args.index("--regex") + 1] if "--regex" in args else None
    carve(pk2, out, sig=sig, match=match, limit=limit, regex=regex)
