"""Как меняется мораль команды после наших слов: снимок до матча и первый после, по фразам и результату.  python talk_effect.py
Снимки — data/morale_track.json (почти каждый день), слова — лента событий."""
import datetime
import json
import re
import sys
from collections import defaultdict
from pathlib import Path

DATA = Path(__file__).resolve().parent.parent / "data"


def run():
    track = json.load(open(DATA / "morale_track.json", encoding="utf-8"))
    days = sorted((k, v) for k, v in track.items() if isinstance(v, dict))
    out, res = [], {}
    for line in open(DATA / "events.jsonl", encoding="utf-8", errors="replace"):
        try:
            e = json.loads(line)
        except ValueError:
            continue
        t, d = str(e.get("text") or ""), e.get("game_date")
        m = re.match(r"Матч окончен: (.+?) (\d+):(\d+) (.+)", t)
        if m:
            us = m[1].startswith("Baranovichi")
            res[d] = int(m[2]) - int(m[3]) if us else int(m[3]) - int(m[2])
        m = re.match(r"Разговор после матча \(\d+:\d+\): (.+)", t)
        if m and d in res:
            say = m[1][:48]
            day = datetime.date.fromisoformat(d)
            near = [(k, v) for k, v in days if abs((datetime.date.fromisoformat(k[:10]) - day).days) <= 6]
            # снимок в день матча сделан уже после него, поэтому «до» — строго раньше
            old = next((v for k, v in reversed(near) if k[:10] < d), None)
            new = next((v for k, v in near if k[:10] >= d), None)
            if not old or not new:
                continue
            both = [n for n in old if n in new and isinstance(old[n], (int, float)) and isinstance(new[n], (int, float))]
            if len(both) >= 8:
                out.append({"date": d, "goals": res[d], "say": say, "before": sum(old[n] for n in both) / len(both), "after": sum(new[n] for n in both) / len(both)})
    return out


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    rows = run()
    print("матчей", len(rows))
    for name, ok in (("победа", lambda g: g > 0), ("ничья", lambda g: g == 0), ("поражение", lambda g: g < 0)):
        by = defaultdict(list)
        for r in rows:
            if ok(r["goals"]):
                by[r["say"]].append(r)
        for say, v in sorted(by.items(), key=lambda t: -len(t[1])):
            d = [r["after"] - r["before"] for r in v]
            m = sum(d) / len(d)
            sd = (sum((x - m) ** 2 for x in d) / max(1, len(d) - 1)) ** 0.5 / len(d) ** 0.5
            print(f"{name:10} {say:50} n={len(v):2} мораль {sum(r['before'] for r in v) / len(v):4.1f} → {sum(r['after'] for r in v) / len(v):4.1f}  ({m:+.1f} ± {sd:.1f})")
