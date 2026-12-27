"""Какие слова команде помогают: скрипт сам считает по своим матчам (мораль до и после) и выбирает лучшие. Без ИИ.
30.09.2006: за сентябрь мораль упала с 15,8 до 9,6; после ничьих и поражений скрипт «сочувствовал» — в среднем −3,2 и −2,1 пункта из 20,
а «доволен» после ничьей давал +2,1.  python talk_learn.py — таблица."""
import collections
import datetime
import json
import math
import re
import sys
from pathlib import Path

DATA = Path(__file__).resolve().parent.parent / "data"
OLD = DATA.parent.parent / "archive" / "old_career_2008" / "data"       # опыт прошлой карьеры тоже годится
PHASE = {"перед матчем": "pre", "в перерыве": "half", "после матча": "full"}
PRIOR, EXPLORE = 2, 0.8                # сколько «средних» матчей подмешиваем к малой выборке; надбавка за неиспробованное
_MEMO = {"key": None, "s": None}


def _side(diff):
    return "win" if diff > 0 else "draw" if diff == 0 else "lose"


def collect():
    """{(фаза, счёт в тот момент): {фраза: [сдвиг морали игравших]}}."""
    key = tuple((b / f).stat().st_mtime if (b / f).exists() else 0 for b in (OLD, DATA) for f in ("matches.jsonl", "morale_track.json"))
    if _MEMO["key"] == key:
        return _MEMO["s"]
    day, out = datetime.date.fromisoformat, collections.defaultdict(lambda: collections.defaultdict(list))
    for base in (OLD, DATA):
        try:
            track = json.load(open(base / "morale_track.json", encoding="utf-8"))
            games = {m["date"]: m for m in map(json.loads, filter(str.strip, open(base / "matches.jsonl", encoding="utf-8")))}
            said = collections.defaultdict(list)
            for line in open(base / "events.jsonl", encoding="utf-8"):
                if '"Разговор ' in line:
                    e = json.loads(line)
                    m = re.match(r"Разговор (перед матчем|в перерыве|после матча) \((\d+):(\d+)\): (.+)", e["text"])
                    if m and e.get("game_date"):
                        said[e["game_date"]].append((PHASE[m[1]], int(m[2]) - int(m[3]), m[4]))
        except (OSError, ValueError):
            continue
        days = sorted(track)
        for g, r in games.items():
            before, after = [k for k in days if k < g][-1:], [k for k in days if k >= g][:1]
            if not before or not after or (day(g) - day(before[0])).days > 7 or (day(after[0]) - day(g)).days > 3:
                continue
            x, y = track[before[0]], track[after[0]]
            ds = [y[p["name"]] - x[p["name"]] for p in r["players"] if isinstance(x.get(p["name"]), (int, float)) and isinstance(y.get(p["name"]), (int, float))]
            if len(ds) >= 6:
                for phase, diff, text in said.get(g, []):
                    out[phase, _side(diff)][text].append(sum(ds) / len(ds))
    _MEMO.update(key=key, s=out)
    return out


def score(phase, diff):
    """{фраза: (ожидаемый сдвиг, матчей)} и среднее по этому случаю."""
    g = collect().get((phase, _side(diff)), {})
    everything = [v for vs in g.values() for v in vs]
    mean = sum(everything) / len(everything) if everything else 0.0
    return {t: ((sum(v) + PRIOR * mean) / (len(v) + PRIOR), len(v)) for t, v in g.items()}, mean


def choose(phase, diff, options):
    """Лучшая из допустимых фраз (options — в порядке прежних правил) → (фраза, почему)."""
    if not options:
        return None, ""
    s, mean = score(phase, diff)
    rank = {}
    for k, t in enumerate(options):
        exp, n = s.get(t, (mean, 0))
        rank[t] = exp + EXPLORE / math.sqrt(n + 1) - 0.15 * k      # неиспробованному — шанс, при равенстве — порядок правил
    best = max(options, key=lambda t: rank[t])
    exp, n = s.get(best, (mean, 0))
    return best, f"по опыту {exp:+.1f} к морали за {n} матчей" if n else "ещё не пробовали"


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    for (phase, side), g in sorted(collect().items()):
        print(phase, side)
        s, _ = score(phase, {"win": 1, "draw": 0, "lose": -1}[side])
        for t, (e, n) in sorted(s.items(), key=lambda kv: -kv[1][0]):
            print(f"   {e:+.2f}  ×{n:<3} {t}")
