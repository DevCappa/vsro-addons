"""Lectura/escritura binaria de bajo nivel para formatos JMX (Joymax).

Todos los formatos JMX son little-endian. Los strings van precedidos por
un uint32 de longitud y se codifican normalmente en EUC-KR (cp949); se usa
latin-1 como fallback para rutas con bytes fuera de rango.

Este modulo NO depende de bpy: puede usarse y testearse fuera de Blender.
"""

import struct


ENCODINGS = ("cp949", "latin-1")


class Reader:
    def __init__(self, data: bytes):
        self.data = data
        self.pos = 0

    def tell(self) -> int:
        return self.pos

    def seek(self, offset: int):
        self.pos = offset

    def eof(self) -> bool:
        return self.pos >= len(self.data)

    def read(self, size: int) -> bytes:
        end = self.pos + size
        if end > len(self.data):
            raise EOFError(f"Se intentó leer {size} bytes en offset {self.pos}, "
                           f"pero el archivo mide {len(self.data)}")
        chunk = self.data[self.pos:end]
        self.pos = end
        return chunk

    def _unpack(self, fmt: str):
        size = struct.calcsize(fmt)
        return struct.unpack_from("<" + fmt, self.data, self.pos), size

    def u8(self) -> int:
        v = self.data[self.pos]
        self.pos += 1
        return v

    def u16(self) -> int:
        (v,), s = self._unpack("H")
        self.pos += s
        return v

    def u32(self) -> int:
        (v,), s = self._unpack("I")
        self.pos += s
        return v

    def i32(self) -> int:
        (v,), s = self._unpack("i")
        self.pos += s
        return v

    def f32(self) -> float:
        (v,), s = self._unpack("f")
        self.pos += s
        return v

    def vec2(self):
        v, s = self._unpack("2f")
        self.pos += s
        return v

    def vec3(self):
        v, s = self._unpack("3f")
        self.pos += s
        return v

    def quat(self):
        """Cuaternión DX: (x, y, z, w)."""
        v, s = self._unpack("4f")
        self.pos += s
        return v

    def color4(self):
        """Color RGBA como 4 floats."""
        v, s = self._unpack("4f")
        self.pos += s
        return v

    def string(self) -> str:
        length = self.u32()
        raw = self.read(length)
        for enc in ENCODINGS:
            try:
                return raw.decode(enc)
            except UnicodeDecodeError:
                continue
        return raw.decode("latin-1", errors="replace")

    def signature(self, expected: str) -> str:
        """Lee la firma de 12 bytes y valida el prefijo (sin versión)."""
        sig = self.read(12).decode("ascii", errors="replace")
        prefix = expected.rstrip("0123456789 ")
        if not sig.startswith(prefix):
            raise ValueError(f"Firma inválida: {sig!r}, se esperaba {expected!r}")
        return sig


class Writer:
    def __init__(self):
        self.buf = bytearray()

    def tell(self) -> int:
        return len(self.buf)

    def data(self) -> bytes:
        return bytes(self.buf)

    def raw(self, b: bytes):
        self.buf += b

    def u8(self, v: int):
        self.buf.append(v & 0xFF)

    def u16(self, v: int):
        self.buf += struct.pack("<H", v)

    def u32(self, v: int):
        self.buf += struct.pack("<I", v)

    def i32(self, v: int):
        self.buf += struct.pack("<i", v)

    def f32(self, v: float):
        self.buf += struct.pack("<f", v)

    def vec2(self, v):
        self.buf += struct.pack("<2f", *v)

    def vec3(self, v):
        self.buf += struct.pack("<3f", *v)

    def quat(self, v):
        self.buf += struct.pack("<4f", *v)

    def color4(self, v):
        self.buf += struct.pack("<4f", *v)

    def string(self, s: str):
        for enc in ENCODINGS:
            try:
                raw = s.encode(enc)
                break
            except UnicodeEncodeError:
                continue
        else:
            raw = s.encode("latin-1", errors="replace")
        self.u32(len(raw))
        self.buf += raw

    def signature(self, sig: str):
        raw = sig.encode("ascii")
        if len(raw) != 12:
            raise ValueError(f"La firma debe medir 12 bytes: {sig!r}")
        self.buf += raw

    def patch_u32(self, offset: int, v: int):
        """Sobrescribe un uint32 ya emitido (para offsets de cabecera)."""
        struct.pack_into("<I", self.buf, offset, v)
