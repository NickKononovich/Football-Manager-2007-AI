"""Какая установка по ходу матча что даёт: удары и голы на 90 минут по отрезкам между сменами тактики (data/match_live/*.json).
Отрезки не равны по счёту (сильнее вперёд идём, когда проигрываем), поэтому сравнивать только похожие: «вперёд» и «сильно вперёд».
  python tactic_effect.py → data/tactic_effect.json"""
import collections
import json
import math
import sys
from pathlib import Path

DATA = Path(__file__).resolve().parent.parent / "data"


def collect():
    out = collections.defaultdict(lambda: [0, 0, 0, 0, 0])            # минуты, удары наши/их, голы наши/их
    for p in sorted((DATA / "match_live").glob("*.json")):
        try:
            m = json.load(open(p, encoding="utf-8"))
            us, F = m["us"], {n: i for i, n in enumerate(m["fields"])}
            sh = lambda f, s: sum((r[F["shots"]] or 0) for r in f["rows"][s])
            acts = sorted((a for a in m["actions"] if a["kind"] == "tactic"), key=lambda a: a["min"])
            for a, b in zip(m["frames"], m["frames"][1:]):
                cur = "старт"
                for x in acts:
                    if x["min"] <= a["min"]:
                        cur = x["text"].split(":")[-1].strip()
                o = out[cur]
                for i, v in enumerate((b["min"] - a["min"], sh(b, us) - sh(a, us), sh(b, 1 - us) - sh(a, 1 - us),
                                       b["score"][us] - a["score"][us], b["score"][1 - us] - a["score"][1 - us])):
                    o[i] += v
        except (KeyError, ValueError, IndexError):
            continue
    return out


def sigma(a, b, i):
    """Во сколько ошибок различаются частоты события i у двух отрезков."""
    na, nb = a[0], b[0]
    r = (a[i] + b[i]) / max(1, na + nb)
    return (a[i] / na - b[i] / nb) / math.sqrt(r / na + r / nb) if na and nb and r else 0.0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    d = collect()
    __import__("safe_json").dump(d, DATA / "tactic_effect.json")
    for k, v in sorted(d.items(), key=lambda x: -x[1][0]):
        if v[0] >= 25:
            print(f"{k:20} мин {v[0]:4} на 90′: удары {90*v[1]/v[0]:.1f}:{90*v[2]/v[0]:.1f}, голы {90*v[3]/v[0]:.2f}:{90*v[4]/v[0]:.2f}")
    a, b = d.get("вперёд"), d.get("сильно вперёд")
    if a and b:
        print("«вперёд» минус «сильно вперёд», ошибок:", {n: round(sigma(a, b, i), 1) for i, n in enumerate(("", "удары наши", "удары их", "голы наши", "голы их")) if i})
