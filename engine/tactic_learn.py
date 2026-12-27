"""Какая из тактик пользователя играет лучше прогноза: по всем своим матчам (и прошлой карьеры). Без ИИ.
06.10.2006 — 8 уд. против 11 и 1,3 очка за матч, «AWAY Balanced» — 9:8 и 2,2; дома «Balanced» при нашем перевесе хуже «Attack» — но с поправкой на силу соперника разница мала (clear).
Мерка матча — голы и удары вместе (голы редкие, один матч мало что говорит), минус то, чего ждали по силе соперника (eff / 20 голов).
  python tactic_learn.py — таблица"""
import collections
import glob
import json
import math
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "fmhook")]
DATA = HERE.parent / "data"
OLD = DATA.parent.parent / "archive" / "career_api_2006_2018" / "data"
SINCE = "2015-12"      # с этого месяца той карьеры сила в записи матча — перевес состава в %, как сейчас; раньше — прогноз × 20 (другая мера, не смешиваем)
STEPS = {True: ("HOME Defence", "HOME Balanced", "HOME Attack"), False: ("AWAY Counter", "AWAY Balanced", "HOME Attack")}
# 10.10.2009: PRIOR был 4 — пять удачных матчей перевешивали 91. Разброс одного матча 1,05 гола, а тактики между собой отличаются примерно на 0,1–0,2
# (по 137, 68, 41 и 30 матчам) → среднему доверяем как (1,05 / 0,2)² ≈ 25 матчам
NEAR, PRIOR, MIN_N, SURE = 14, 25, 5, 0.3      # похожие по прогнозу матчи (eff ±); вес среднего; меньше матчей — не судим; выигрыш, с которого меняем
_MEMO = {"key": None, "rows": []}


def worth(goals, shots, on):
    """Насколько матч наш, в голах: половина — голы, половина — то, что дали бы удары."""
    return 0.5 * max(-3, min(3, goals)) + 0.5 * (0.05 * shots + 0.2 * on)


def _one(r):
    """Запись матча → строка для rows() или None (не годится)."""
    import match_brain as MB
    fr, us = r.get("frames") or [], r.get("us")
    if len(fr) < 15 or us is None or fr[-1]["min"] < 80 or not r.get("tactic") or "FRIENDLY" in str(r.get("comp") or ""):      # 05.12.2009: в товарищеских играют запасные — о тактике не судим
        return None
    if __import__("ten_men").uneven(r):                # вдесятером (или против десяти) — не про тактику
        return None
    s = fr[-1]["score"] if us == 0 else fr[-1]["score"][::-1]
    a, b = MB.totals(fr[-1]["rows"][us]), MB.totals(fr[-1]["rows"][1 - us])
    eff = max(-40, min(40, r.get("strength") or 0))
    return (us == 0, re.sub(r"( v\d| L| R)+$", "", r["tactic"]), eff, worth(s[0] - s[1], a["shots"] - b["shots"], a["shots_on"] - b["shots_on"]), r.get("date"))


def rows():
    """[(дома, тактика, прогноз eff, мерка минус прогноз, дата)]"""
    import match_brain as MB
    fs = sorted(glob.glob(str(OLD / "match_live" / "*.json")) + glob.glob(str(DATA / "match_live" / "*.json")))
    if _MEMO["key"] == len(fs):
        return _MEMO["rows"]
    out = []
    # 12.11.2006: учились на 77 матчах — 516 записей прошлой карьеры не видели, а силу сравнивали в разных единицах
    for f in fs:
        if str(OLD) in f and Path(f).stem < SINCE:
            continue
        r = __import__("match_digest").get(f, "tactic_learn", _one)
        if r:
            out.append(r)
    # чего ждать при такой силе — прямая по самим матчам, отдельно дома и в гостях
    for h in (True, False):
        v = [(e, x) for hh, _, e, x, _ in out if hh == h]
        if len(v) > 2:
            me, mx = sum(e for e, _ in v) / len(v), sum(x for _, x in v) / len(v)
            k = sum((e - me) * (x - mx) for e, x in v) / max(1e-6, sum((e - me) ** 2 for e, _ in v))
            out = [(hh, n, e, x - mx - k * (e - me), d) if hh == h else (hh, n, e, x, d) for hh, n, e, x, d in out]
    _MEMO.update(key=len(fs), rows=out)
    return out


def gain(home, name, eff):
    """(насколько лучше прогноза играет тактика в похожих матчах, сколько их)."""
    v = [x for h, n, e, x, _ in rows() if h == bool(home) and n == name and abs(e - eff) <= NEAR]
    base = [x for h, _, e, x, _ in rows() if h == bool(home) and abs(e - eff) <= NEAR]
    mean = sum(base) / len(base) if base else 0.0
    return (sum(v) + PRIOR * mean) / (len(v) + PRIOR), len(v)


def clear(home, a, b, eff, t=2.0):
    """Разница не случайна: больше t своих ошибок. На 77 матчах ни одна пара тактик этого не проходит — менять план рано."""
    xs = [[x for h, n, e, x, _ in rows() if h == bool(home) and n == q and abs(e - eff) <= NEAR] for q in (a, b)]
    if min(map(len, xs)) < MIN_N:
        return False
    m = [sum(v) / len(v) for v in xs]
    # 13.09.2009, Ведрич дома (+31 %): HOME Balanced вместо HOME Attack по шести матчам против 83 — разброс шести матчей случайно мал, и разница
    # «проходила». Разброс — общий для обеих тактик; порог 2 ошибки: пар и уровней силы сравниваем много, 1,5 проходит случайно
    sd = math.sqrt(sum(sum((x - k) ** 2 for x in v) for v, k in zip(xs, m)) / (sum(map(len, xs)) - 2))
    se = sd * math.sqrt(sum(1 / len(v) for v in xs))
    return m[1] - m[0] > t * max(se, 1e-6)


def improve(plan, home, eff):
    """План по прогнозу → он же или соседняя тактика, если она в похожих матчах заметно лучше. → (тактика, почему)."""
    steps = STEPS[bool(home)]
    if plan not in steps:
        return plan, ""
    k = steps.index(plan)
    now, n0 = gain(home, plan, eff)
    best = (now, plan, n0)
    for j in (k - 1, k + 1):
        if 0 <= j < len(steps):
            g, n = gain(home, steps[j], eff)
            if n >= MIN_N and g > best[0]:
                best = (g, steps[j], n)
    if best[1] != plan and best[0] - now >= SURE and clear(home, plan, best[1], eff):
        return best[1], f"по опыту {best[1]} вместо {plan}: {best[0]:+.2f} против {now:+.2f} гола к прогнозу ({best[2]} и {n0} матчей)"
    return plan, f"по опыту {now:+.2f} гола к прогнозу ({n0} матчей)" if n0 else ""


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    T = collections.defaultdict(list)
    for h, n, e, x, _ in rows():
        T[h, n].append((e, x))
    for (h, n), v in sorted(T.items(), reverse=True):
        m = sum(x for _, x in v) / len(v)
        sd = math.sqrt(sum((x - m) ** 2 for _, x in v) / max(1, len(v) - 1))
        print(f"{'дома  ' if h else 'гости '} {n:14} ×{len(v):<3} к прогнозу {m:+.2f} ± {sd / math.sqrt(len(v)):.2f}, прогноз в среднем {sum(e for e, _ in v) / len(v):+.0f}")
    for home in (True, False):
        for eff in (-20, -12, -6, 0, 6, 12, 20):
            p = ("HOME Attack" if eff >= -5 else "HOME Balanced") if home else ("HOME Attack" if eff >= 16 else "AWAY Balanced" if eff >= -8 else "AWAY Counter")
            print("дома " if home else "гости", f"{eff:+4d}", p, "→", *improve(p, home, eff))
