"""Не застревают ли сильные игроки без клуба (пользователь 21.12.2026) — раз в 28 дней: сколько свободных по уровням, их ожидания, и что стало с прошлым списком.
Ожидание игрока — та же величина, что в согласии игры 0x9960F0: (уровень·50 + его репутации +0x12 и +0x0E) / 3.
  python free_watch.py — только чтение памяти → data/free_watch.json {"snaps": [{date, levels, moved}], "strong": {uid: [уровень, ожидание]}}"""
import json
import struct
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "fmhook")]
import export_state as E     # noqa: E402
import fmmem as M            # noqa: E402
import scout as SC           # noqa: E402

OUT = HERE.parent / "data" / "free_watch.json"
STRONG = 100


def wish(b):
    ca = struct.unpack_from("<h", b, 0x14)[0]
    return ca, (ca * 50 + struct.unpack_from("<h", b, 0x12)[0] + struct.unpack_from("<h", b, 0x0E)[0]) // 3


def run():
    gd = E.fm_date_to_iso(M.u32(E.CURRENT_DATE))
    old = json.load(open(OUT, encoding="utf-8")) if OUT.exists() else {"snaps": [], "strong": {}}
    old["snaps"] = [s for s in old["snaps"] if s["date"] < gd]      # откат на старый сейв
    levels, now = {}, {}
    for p in SC.free_agents():
        b = M.try_mem(p, 0xF0)
        if not b:
            continue
        ca, w = wish(b)
        if not 0 < ca <= 200:
            continue
        x = levels.setdefault(str(min(ca // 20 * 20, 120)), [0, 0])
        x[0] += 1
        x[1] += w
        if ca >= STRONG:
            now[str(struct.unpack_from("<i", b, 0xEC)[0])] = [ca, w]
    was = old["strong"]
    both = [u for u in was if u in now]
    moved = {"было": len(was), "ещё без клуба": len(both), "нашли клуб или ушли": len(was) - len(both), "новые": len(now) - len(both),
             "ожидания изменились в среднем на": round(sum(now[u][1] - was[u][1] for u in both) / len(both)) if both else None} if was else None
    snap = {"date": gd, "levels": {k: {"людей": n, "ожидание": round(s / n)} for k, (n, s) in sorted(levels.items(), key=lambda z: int(z[0]))}, "moved": moved}
    __import__("safe_json").dump({"snaps": (old["snaps"] + [snap])[-60:], "strong": now}, OUT)
    return snap


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    M.attach()
    print(json.dumps(run(), ensure_ascii=False))
