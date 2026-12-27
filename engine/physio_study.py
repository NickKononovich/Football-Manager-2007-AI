"""Что даёт физиотерапевт (пользователь 27.09): срок травмы против навыка физио клуба — по всем травмам в памяти игры.
PLAYER_INJURY: +0x08 INJURY* (тип), +0x0C ACTUAL_PLAYER*, +0x10 / +0x12 сроки в днях, +0x28 день/год начала."""
import json
import struct
import sys
from collections import defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "fmhook")]
import fmmem as M  # noqa: E402


def collect():
    import export_state as E
    import staff_scout as S
    v = M.u32(E.CURRENT_DATE)
    day, year = v & 0xFFFF, v >> 16
    phys = defaultdict(list)
    for o in S.free_staff(contracted=True):
        t, npd = M.u32(o + 0xA8), M.u32(o + 0x2C)
        if t and npd and M.rtti(t) == ".?AVTEAM@@":
            sk = M.mem(npd + 0x3C, 1)[0]
            if sk <= 100:
                phys[M.u32(t + 0x38)].append(sk / 5)
    rows = []
    for a in M.objects("PLAYER_INJURY")[0]:
        m = M.try_mem(a, 0x48)
        if not m:
            continue
        typ, pl = struct.unpack_from("<2I", m, 8)
        d1, d2 = struct.unpack_from("<2H", m, 0x10)
        sd, sy = struct.unpack_from("<2H", m, 0x28)
        if not pl or sy not in (year, year - 1) or sd > 366:
            continue
        p = pl if M.rtti(pl) == ".?AVACTUAL_PLAYER@@" else 0
        if not p:
            continue
        rows.append({"a": a, "type": typ, "player": pl, "d1": d1, "d2": d2, "ago": (year - sy) * 365 + day - sd, "flags": m[0x14:0x18].hex()})
    return rows, phys


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    rows, phys = collect()
    print("травм с игроком и датой:", len(rows), "| клубов с персоналом:", len(phys))
    for r in rows[:12]:
        print({k: (hex(x) if k in ("a", "type", "player") else x) for k, x in r.items()})
