"""Сбавляем ли после перерыва: удары и голы по таймам во всех записанных матчах (04.05.2007: два матча подряд 6 ударов против 3).
  python halves.py"""
import glob
import json
import sys
from pathlib import Path

DATA = Path(__file__).resolve().parent.parent / "data"


def rows():
    out = []
    for f in sorted(glob.glob(str(DATA / "match_live" / "????-??-??.json"))):
        d = json.load(open(f, encoding="utf-8"))
        F = d["frames"]
        if len(F) < 15:
            continue
        us, i = d["us"], {k: n for n, k in enumerate(d["fields"])}
        sh = lambda fr, t: sum((r[i["shots"]] or 0) for r in fr["rows"][t])
        half = next((x for x in F if x["min"] >= 45), F[-1])
        con = lambda fr: round(sum(r[i["condition"]] or 0 for r in fr["rows"][us][1:11]) / 10)
        last = F[-1]
        talk = [a["text"] for a in d["actions"] if a["kind"] == "talk"]
        care = sum(1 for a in d["actions"] if a["kind"] == "tactic" and 45 <= a["min"] and ("осторожнее" in a["text"] or "держим" in a["text"]))
        out.append({"date": d["date"], "match": f"{d['home']}–{d['away']}", "half": half["score"][us] - half["score"][1 - us], "our": (sh(half, us), sh(last, us) - sh(half, us)),
                    "their": (sh(half, 1 - us), sh(last, 1 - us) - sh(half, 1 - us)), "goals": (half["score"][us], last["score"][us] - half["score"][us]),
                    "lost": (half["score"][1 - us], last["score"][1 - us] - half["score"][1 - us]), "condition": (con(F[0]), con(half), con(last)), "careful": care, "talk": talk[:1]})
    return out


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    R = rows()
    for r in R:
        print(r["date"], f"{r['match']:34} перерыв {r['half']:+d} удары {r['our'][0]}→{r['our'][1]} соперник {r['their'][0]}→{r['their'][1]} голы {r['goals']} пропущено {r['lost']} силы {r['condition']} осторожно {r['careful']}")
    for title, sel in (("все", lambda r: True), ("ведём к перерыву", lambda r: r["half"] > 0), ("не ведём", lambda r: r["half"] <= 0)):
        S = [r for r in R if sel(r)]
        if S:
            a = lambda k, j: sum(r[k][j] for r in S) / len(S)
            print(f"{title}: матчей {len(S)}, удары {a('our', 0):.1f} → {a('our', 1):.1f}, соперника {a('their', 0):.1f} → {a('their', 1):.1f}, голы {a('goals', 0):.2f} → {a('goals', 1):.2f}, пропущено {a('lost', 0):.2f} → {a('lost', 1):.2f}")
