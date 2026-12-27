"""Тренировочные и молодёжные базы клубов мира: сколько клубов на каждом уровне и какая у них репутация (только чтение).
  python bases_world.py"""
import collections, struct, sys, statistics as S
from pathlib import Path
H = Path(__file__).resolve().parent
sys.path[:0] = [str(H), str(H.parent / "fmhook"), str(H.parent / "auto")]
import fmmem as M, export_state as E

def clubs():
    out, seen = [], set()
    for c in M.fixed("CLUB")[0]:
        b = M.try_mem(c, 0xF0)
        if not b or c in seen: continue
        seen.add(c)
        youth, main = struct.unpack_from("b", b, 0xE1)[0], struct.unpack_from("b", b, 0xEB)[0]
        nat, rep = M.try_mem(struct.unpack_from("<I", b, 0xDC)[0] + 0x14, 4), None
        team = M.try_mem(struct.unpack_from("<I", b, 0x68)[0], 4)
        t = M.try_mem(struct.unpack("<I", team)[0] + 0x6C, 2) if team else None
        if t and nat: rep = struct.unpack("<h", t)[0]
        if rep and 0 < main <= 20: out.append((c, main, youth, rep, struct.unpack("<I", nat)[0]))
    return out

if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8"); M.attach()
    L = clubs(); print("клубов", len(L))
    for k, n in ((1, "основная"), (2, "молодёжная")):
        g = collections.defaultdict(list)
        for x in L: g[x[k]].append(x[3])
        print(n, "; ".join(f"{v}: {len(r)} кл., реп. {min(r)}–{round(S.median(r))}–{max(r)}" for v, r in sorted(g.items())[::-1]))
    near = [x for x in L if 2400 <= x[3] <= 3300]
    print("репутация 2400–3300:", len(near), "основная средняя", round(S.mean(x[1] for x in near), 1), "макс", sorted((x[1] for x in near))[-6:], "молодёжная", round(S.mean(x[2] for x in near), 1), sorted((x[2] for x in near))[-6:])
