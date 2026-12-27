"""Беседы и наставничество — список игры 0x016298B8 (+0x1C записи, +0x20 счёт), только чтение памяти, экраны не нужны (08.05.2007).
Запись: +4 кто (наставник / менеджер), +8 о ком (ученик), +0x22 вид: 0x1F — наставник учит ученика, 0x24 — перенимает подход…"""
import struct
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "fmhook")]
import fmmem as M            # noqa: E402

BOX = 0x016298B8


def rows():
    arr, n = M.u32(BOX + 0x1C), struct.unpack("<h", M.mem(BOX + 0x20, 2))[0]
    return [M.mem(M.u32(arr + 4 * i), 0x40) for i in range(max(0, min(n, 5000)))]


if __name__ == "__main__":
    import collections
    import rating as R
    sys.stdout.reconfigure(encoding="utf-8")
    M.attach()
    nm = {p["ptr"] + 0xD4: p["name"] for p in R.squad(reserves=True)[1]}
    rs = rows()
    print("записей", len(rs), "виды", collections.Counter(hex(r[0x22]) for r in rs))
    for r in rs:
        a, b = struct.unpack_from("<2I", r, 4)
        if a in nm or b in nm:
            print(nm.get(a) or M.rtti(a), "→", nm.get(b) or M.rtti(b), "вид", hex(r[0x22]), r[0xC:].hex())
