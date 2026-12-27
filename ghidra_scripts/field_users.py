"""Кто в коде читает/пишет байтовое поле по смещению: python field_users.py 0xE7 → адреса инструкций [reg+disp32] (и вид доступа)."""
import re
import sys
import who_creates as W

b, B = W.b, W.B
READ = {b"\x0f\xbe": "movsx8", b"\x0f\xb6": "movzx8", b"\x8a": "mov r8", b"\x80": "cmp/op imm8", b"\x3a": "cmp r8", b"\x38": "cmp m8"}
WRITE = {b"\x88": "ЗАПИСЬ r8", b"\xc6": "ЗАПИСЬ imm8", b"\xfe": "inc/dec"}


def users(off):
    disp = off.to_bytes(4, "little")
    out = []
    for m in re.finditer(re.escape(disp), b[:0xC07000]):
        p = m.start()
        for ops, kind in ((READ, "чтение"), (WRITE, "запись")):
            for op, name in ops.items():
                k = p - 1 - len(op)
                if b[k:k + len(op)] == op and 0x80 <= b[p - 1] <= 0xBF and (b[p - 1] & 7) != 4:
                    out.append((k + B, kind, name))
    return sorted(set(out))


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    for a, k, n in users(int(sys.argv[1], 0)):
        print(hex(a), k, n)
