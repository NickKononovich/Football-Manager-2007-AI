"""Виртуальные методы классов по имени без запуска игры: python class_vt.py "ENG_|RUS_|BLR_" 0x120 0x154 → адрес метода у каждого класса."""
import re
import struct
import sys
import who_creates as W

b, B = W.b, W.B


def vtables(pattern):
    out = {}
    for m in re.finditer(rb"\.\?AV([A-Z0-9_]+)@@\0", b):
        name = m.group(1).decode()
        if not re.search(pattern, name):
            continue
        td = struct.pack("<I", m.start() - 8 + B)
        q = b.find(td)
        while q >= 0:
            col = q - 12
            if b[col:col + 8] == b"\0" * 8:             # главный подобъект: сигнатура 0, смещение 0
                r = b.find(struct.pack("<I", col + B))
                while r >= 0:
                    f = struct.unpack("<I", b[r + 4:r + 8])[0]
                    if 0x401000 <= f < 0x1008000:
                        out.setdefault(name, r + 4 + B)
                    r = b.find(struct.pack("<I", col + B), r + 1)
            q = b.find(td, q + 1)
    return out


if __name__ == "__main__":
    offs = [int(x, 0) for x in sys.argv[2:]]
    for n, vt in sorted(vtables(sys.argv[1]).items()):
        print(n, hex(vt), *[f"{hex(o)}={hex(struct.unpack('<I', b[vt - B + o:vt - B + o + 4])[0])}" for o in offs])
