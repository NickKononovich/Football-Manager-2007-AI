"""Что будет с клубами, если содержание баз станет одинаковым для всех: уровень / цены страны, без скидок за репутацию и лигу (только чтение).
  python upkeep_world.py"""
import struct, sys, statistics as S
from pathlib import Path
H = Path(__file__).resolve().parent
sys.path[:0] = [str(H), str(H.parent / "fmhook"), str(H.parent / "auto")]
import fmmem as M, bases_world as B, honest as N
def up(l): return N.upkeep(l) / N.USD
def game(m, y, rep, nat):
    k = 1 if rep >= 4750 else .85 if rep >= 3250 else .5 if rep >= 1500 else .35
    x = up(m) * k + up(y)
    if nat == 758 and x > 750: x = 750 + .1 * (x - 750)       # список стран со скидкой 90 % шире (0xB95A80), здесь только Беларусь
    return x * (.75 if rep < 3250 else 1)
if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8"); M.attach()
    rows = []
    for c, m, y, rep, nat in B.clubs():
        try:
            bal = struct.unpack("<i", M.mem(M.u32(c + 0x118) + 4, 4))[0]
            k = max(1, M.mem(M.u32(c + 0xDC) + 0xE4, 1)[0])
        except Exception: continue
        rows.append((nat, rep, m, y, k, bal, game(m, y, rep, nat) * 12, (up(m) + up(y)) / k * 12, c))
    print("клубов", len(rows), "делитель цен страны:", {k: sum(r[4] == k for r in rows) for k in sorted({r[4] for r in rows})})
    for t, f in (("мир", lambda r: True), ("Беларусь", lambda r: r[0] == 758)):
        R = [r for r in rows if f(r)]; more = [r for r in R if r[7] - r[6] > 1000]
        print(t, "| платить больше станут", len(more), "из", len(R), "| доплаты за год хватит меньше чем на 3 года у", sum(r[5] < 3 * (r[7] - r[6]) for r in more), "| станут платить меньше", sum(r[7] < r[6] - 1000 for r in R))
    for r in sorted((r for r in rows if r[0] == 758), key=lambda r: -(r[7] - r[6]))[:16]:
        print(f"  {M.name(r[8]) if hasattr(M,'name') else hex(r[8])} {r[2]}/{r[3]} реп {r[1]} счёт ${r[5]*1.9:,.0f} доплата в год ${(r[7]-r[6])*1.9:,.0f}")
