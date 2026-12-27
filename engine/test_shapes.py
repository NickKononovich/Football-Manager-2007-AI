"""Схемы по ходу матча: у одиннадцати игроков разные клетки, точки в пределах поля, крайние на своих местах. Без игры: python test_shapes.py"""
import itertools
import struct
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "fmhook"), str(HERE.parent / "auto")]
import late_shape as LS      # noqa: E402
import tac_file as F         # noqa: E402

sys.stdout.reconfigure(encoding="utf-8")


def man(k, **p):
    return {"k": k, "starter": k < 11, "name": str(k), "speed": 25, "best": "MC", "power": lambda r, p=p: p.get(r, 3)}


def base(path):
    b, out = path.read_bytes(), {}
    for s in range(11):
        o = F.player_off(b, s)
        out[s] = (b[o:o + 48], struct.unpack_from("<I", b, o + 48)[0])
    return out


bad = n = 0
seen = set()
for path in sorted(F.TACTICS.glob("*.tac")):
    b = base(path)
    if b[0][1] & 0xFF != 1:
        continue
    for dc7, dc8, mc9, mc10, fc7, fc8 in itertools.product((4, 13), (4, 13), (3, 9), (3, 9), (3, 9), (3, 9)):
        field = {0: man(0, GK=12), 1: man(1, DR=11), 2: man(2, DL=11), 3: man(3, DC=13), 4: man(4, DC=13), 5: man(5, MR=11), 6: man(6, ML=11),
                 7: man(7, MC=11, DC=dc7, FC=fc7), 8: man(8, MC=11, DC=dc8, FC=fc8), 9: man(9, FC=12, MC=mc9), 10: man(10, FC=12, MC=mc10)}
        for want in ("5-4-1", "4-3-3"):
            ch = LS.inner(want, field)
            if not ch:
                continue
            n += 1
            seen.add(ch["name"])
            now = {**b, **LS.layout(ch, b)}
            masks = [v[1] for v in now.values()]
            pts = [tuple(v[0]) for v in now.values()]
            rows = [sum(bool(m & 0xFFFF & w) for m in masks) for w in (0x0C, 0xF0)]
            if len(set(masks)) != 11 or len(set(pts)) != 11 or any(max(p) > 130 for p in pts) or set(LS.like(ch)) - set(range(1, 11)):
                bad += 1
                print("ПЛОХО", path.name, ch, [hex(m) for m in masks])
print(f"проверок {n}, схемы {sorted(seen)}, сбоев {bad}")
