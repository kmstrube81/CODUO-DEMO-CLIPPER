"""Huffman coding and the engine's mixed bit/byte message format.

Bit fields and whole bytes share one buffer: a bit field keeps filling the last
byte it opened, even when whole bytes have been written after it.
"""
import math
import struct

from .errors import DemoError
from .tables import HUFF_LEFT, HUFF_RIGHT, HUFF_SYMBOL

_INTERNAL = 257                 # symbol value of non-leaf tree nodes
_steps = {}                     # (tree node, input byte) -> (next node, output)


def _step(node, byte):
    out = bytearray()
    for i in range(8):
        node = HUFF_RIGHT[node] if byte >> i & 1 else HUFF_LEFT[node]
        if node < 0 or HUFF_SYMBOL[node] != _INTERNAL:
            symbol = HUFF_SYMBOL[node] if node >= 0 else 0
            if symbol > 255:
                raise DemoError("invalid compressed data")
            out.append(symbol)
            node = 0
    return node, bytes(out)


def inflate(data):
    node, out = 0, []
    for byte in data:
        key = node << 8 | byte
        step = _steps.get(key)
        if step is None:
            step = _steps[key] = _step(node, byte)
        node = step[0]
        out.append(step[1])
    return b"".join(out)


def _build_codes():
    codes, stack = {}, [(0, 0, 0)]
    while stack:
        node, code, length = stack.pop()
        if HUFF_SYMBOL[node] != _INTERNAL:
            codes[HUFF_SYMBOL[node]] = (code, length)
            continue
        if HUFF_LEFT[node] >= 0:
            stack.append((HUFF_LEFT[node], code, length + 1))
        if HUFF_RIGHT[node] >= 0:
            stack.append((HUFF_RIGHT[node], code | 1 << length, length + 1))
    return [codes[i] for i in range(256)]


_CODES = _build_codes()


def deflate(data):
    acc = used = 0
    out = bytearray()
    for byte in data:
        code, length = _CODES[byte]
        acc |= code << used
        used += length
        while used >= 8:
            out.append(acc & 255)
            acc >>= 8
            used -= 8
    if used:
        out.append(acc & 255)
    return bytes(out)


class Reader:
    """Bounds-checked reader. Running off the end raises DemoError."""
    __slots__ = ("buf", "pos", "bit", "cur")

    def __init__(self, buf):
        self.buf, self.pos, self.bit, self.cur = buf, 0, 8, 0

    def flag(self):
        bit = self.bit
        if bit == 8:
            pos = self.pos
            if pos >= len(self.buf):
                raise DemoError("message ends early")
            self.cur = cur = self.buf[pos]
            self.pos = pos + 1
            self.bit = 1
            return cur & 1
        self.bit = bit + 1
        return self.cur >> bit & 1

    def bits(self, n):
        bit = self.bit
        if bit + n <= 8:
            self.bit = bit + n
            return self.cur >> bit & (1 << n) - 1
        value = self.cur >> bit
        have = 8 - bit
        rest = n - have
        size = rest + 7 >> 3
        chunk = self.raw(size)
        self.cur = chunk[-1]
        self.bit = rest - 8 * (size - 1)
        return value | (int.from_bytes(chunk, "little") & (1 << rest) - 1) << have

    def raw(self, n):
        pos = self.pos
        end = pos + n
        if end > len(self.buf):
            raise DemoError("message ends early")
        self.pos = end
        return self.buf[pos:end]

    def byte(self):
        pos = self.pos
        if pos >= len(self.buf):
            raise DemoError("message ends early")
        self.pos = pos + 1
        return self.buf[pos]

    def short(self):
        return int.from_bytes(self.raw(2), "little", signed=True)

    def long(self):
        return int.from_bytes(self.raw(4), "little", signed=True)

    def string(self):
        end = self.buf.find(0, self.pos)
        if end < 0:
            raise DemoError("unterminated string")
        text = self.buf[self.pos:end].decode("latin1")
        self.pos = end + 1
        return text

    def packed(self, n):
        n = abs(n)
        low = n & 7
        value = self.bits(low) if low else 0
        if n > 7:
            value |= int.from_bytes(self.raw(n >> 3), "little") << low
        return value

    def float(self):
        if not self.flag():
            return float(self.packed(13) - 4096)
        return struct.unpack("<f", self.raw(4))[0]

    def value(self, bits, player=False):
        """One field. Player fields have no is-zero flag, except angles."""
        if bits == -100:
            return self.short() * 360 / 65536 if self.flag() else 0.0
        if bits == 0:
            return self.float() if player or self.flag() else 0.0
        return self.packed(bits) if player or self.flag() else 0


class Writer:
    __slots__ = ("out", "bit", "at")

    def __init__(self, prefix=b""):
        self.out, self.bit, self.at = bytearray(prefix), 8, 0

    def bits(self, value, n):
        value = int(value)
        for i in range(n):
            if self.bit == 8:
                self.at = len(self.out)
                self.out.append(0)
                self.bit = 0
            self.out[self.at] |= (value >> i & 1) << self.bit
            self.bit += 1

    def flag(self, value):
        self.bits(bool(value), 1)

    def byte(self, value):
        self.out.append(value & 255)

    def short(self, value):
        self.out += struct.pack("<H", value & 0xFFFF)

    def long(self, value):
        self.out += struct.pack("<I", value & 0xFFFFFFFF)

    def string(self, text):
        self.out += text.encode("latin1") + b"\0"

    def packed(self, value, n):
        n = abs(n)
        low = n & 7
        if low:
            self.bits(value, low)
        for shift in range(low, n, 8):
            self.byte(value >> shift)

    def float(self, value):
        if math.isfinite(value) and value == int(value) and -4096 <= value < 4096:
            self.flag(0)
            self.packed(int(value) + 4096, 13)
        else:
            self.flag(1)
            self.out += struct.pack("<f", value)

    def value(self, value, bits, player=False):
        if bits == -100 or not player:
            self.flag(value != 0)
            if value == 0:
                return
        if bits == -100:
            self.short(round(value * 65536 / 360))
        elif bits == 0:
            self.float(value)
        else:
            self.packed(value, bits)
