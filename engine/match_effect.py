"""Помогают ли решения скрипта в матче (BACKLOG, 27.09 п. «г»): удары и голы за 90 минут на каждой ступени риска и после замен.
  python match_effect.py — по архиву data/match_live/*.json → data/match_effect.json
Осторожно: ступень выбирается по ходу игры (проигрываем → вперёд), поэтому это описание, а не доказательство пользы."""
import json
import sys
from collections import defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE)]
DATA = HERE.parent / "data"
NAMES = ["ва-банк", "сильно вперёд", "вперёд", "своя тактика", "осторожнее", "держим счёт"]


def load():
    out = []
    for p in sorted((DATA / "match_live").glob("*.json")):
        d = json.load(open(p, encoding="utf-8"))
        if len(d.get("frames", [])) >= 10:                    # один кадр в конце матча ничего не покажет
            out.append((p.stem, d))
    return out


def run():
    lv = defaultdict(lambda: defaultdict(float))
    subs = []
    for name, d in load():
        i, us = {k: n for n, k in enumerate(d["fields"])}, d["us"]
        tot = lambda f, t, k: sum((r[i[k]] or 0) for r in f["rows"][t])
        # действия ложатся на минуту; второй тайм начинается с 45 → время кадра считаем неубывающим
        acts = sorted(((a["min"], a["text"].replace("Тактика: ", "")) for a in d["actions"] if a["kind"] == "tactic"), key=lambda x: x[0])
        fr, cur, k = d["frames"], "своя тактика", 0
        for a, b in zip(fr, fr[1:]):
            while k < len(acts) and acts[k][0] <= a["min"]:
                cur, k = acts[k][1], k + 1
            dt = max(0, b["min"] - a["min"])
            s = lv[cur]
            s["min"] += dt
            s["gf"] += b["score"][us] - a["score"][us]
            s["ga"] += b["score"][1 - us] - a["score"][1 - us]
            for key, t in (("sf", us), ("sa", 1 - us)):
                s[key] += max(0, tot(b, t, "shots") - tot(a, t, "shots"))
        last = fr[-1]
        for n, r in enumerate(last["rows"][us]):
            if n >= 11 and r[i["on_min"]]:
                subs.append({"match": name, "who": d["people"][str(r[0])][0], "on": r[i["on_min"]], "played": max(1, 90 - r[i["on_min"]]),
                             "rating": r[i["rating"]], "goals": r[i["goals"]], "shots": r[i["shots"]]})
    levels = {n: {"минут": round(s["min"]), "голы": f"{s['gf']:.0f}:{s['ga']:.0f}",
                  "удары за 90": f"{s['sf'] / s['min'] * 90:.1f}:{s['sa'] / s['min'] * 90:.1f}" if s["min"] >= 15 else "мало минут"}
              for n, s in lv.items()}
    res = {"matches": [n for n, _ in load()], "levels": levels, "subs": subs}
    __import__("safe_json").dump(res, DATA / "match_effect.json")
    return res


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    r = run()
    print("матчи:", r["matches"])
    for n in NAMES:
        if n in r["levels"]:
            print(f"{n:16}", r["levels"][n])
    for s in r["subs"]:
        print("замена", s)
