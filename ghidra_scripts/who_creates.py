"""Кто создаёт объект класса, чей виртуальный метод содержит адрес: python who_creates.py 0x5d5839
(функция → слот таблицы → класс → конструкторы → их вызовы). Только чтение fm.exe."""
import re
import struct
import sys

sys.stdout.reconfigure(encoding="utf-8")
b = open(__import__("os").environ.get("FM2007_DIR", r"C:\fm2007_mod") + r"\fm.exe", "rb").read()
B, T = 0x400000, 0xBFF000   # T — конец кода (дальше таблицы)


def start(va, back=0x4000):
    p = va - B
    lo = max(0, p - back)
    e = [m.end() for m in re.finditer(rb"\xcc{2,}", b[lo:p])]
    return (e[-1] + lo + B) if e else None


def refs(v):
    p, o, i = struct.pack("<I", v), [], -1
    while (i := b.find(p, i + 1)) != -1:
        o.append(i + B)
    return o


def calls(v):
    o = []
    for m in re.finditer(rb"[\xe8\xe9]", b[0x1000:T]):
        q = m.start() + 0x1000
        if (q + 5 + B + struct.unpack("<i", b[q + 1:q + 5])[0]) & 0xFFFFFFFF == v:
            o.append(q + B)
    return o


def cls(vt):
    try:
        col = struct.unpack("<I", b[vt - 4 - B:vt - B])[0]
        td = struct.unpack("<I", b[col + 12 - B:col + 16 - B])[0]
        s = b[td + 8 - B:td + 120 - B].split(b"\0")[0]
        return s.decode("latin1") if s.startswith(b".?A") else None
    except Exception:
        return None


if __name__ == "__main__":
    f = start(int(sys.argv[1], 16))
    print("функция", hex(f), "прямые вызовы", [hex(x) for x in calls(f)][:10])
    for r in refs(f):
        if r - B < T:
            continue
        for k in range(80):
            if n := cls(r - 4 * k):
                vt = r - 4 * k
                print("слот", k, n, "vt", hex(vt))
                for u in refs(vt):
                    if u - B < T:
                        c = start(u)
                        print("  vt в", hex(u), "функция", hex(c), "вызовы", [(hex(x), hex(start(x) or 0)) for x in calls(c)][:12])
                break
