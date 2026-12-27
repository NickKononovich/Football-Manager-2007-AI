"""Телеправа высших лиг из кода: метод +0x11C класса лиги. Константа вида mov eax, imm; ret 4 читается сразу, остальные — «формула»."""
import struct
import class_vt as C

b, B = C.b, C.B
if __name__ == "__main__":
    for n, vt in sorted(C.vtables(r"^[A-Z]{3}_").items()):
        if any(k in n for k in ("CUP", "TRANSFER", "SUPER", "TROPHY", "REGION", "GROUP", "DIVISION", "PLAYOFF", "SHIELD", "CHARITY")):
            continue
        f = struct.unpack("<I", b[vt - B + 0x11C:vt - B + 0x120])[0]
        c = b[f - B:f - B + 40] if 0x401000 <= f < 0x1008000 else b""
        if len(c) < 40:
            continue
        if c[0] == 0xB8 and c[5:8] == b"\xc2\x04\x00":
            print(n, struct.unpack("<I", c[1:5])[0])
        elif c[:5] == b"\x33\xc0\xc2\x04\x00":
            print(n, 0)
        else:
            print(n, "формула", hex(f), c[:24].hex(" "))
