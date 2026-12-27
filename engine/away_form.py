"""Работает ли сейчас атака на выезде. 18.07.2012: правило «сильнее на 15 % и больше → HOME Attack» опиралось на вписанное число
(1,77 очка за матч, выезды 2009–2015), а с мая 2012-го шесть таких выездов в стране дали 1,0 очка и −5,7 удара за матч вместо +3,7 (32 прежних).
Правило: последние LAST выездов с атакой проиграны по ударам в среднем на BAD и больше → пробуем AWAY Balanced; набралось TRY проб —
играем тем, у чего разница ударов лучше. Старше DAYS дней матчи не в счёт, поэтому атака позже проверяется снова.
  python away_form.py [дата]   — что решает сейчас (только файлы)"""
import datetime
import json
import sys
from pathlib import Path

DATA = Path(__file__).resolve().parent.parent / "data"
LAST, MIN, TRY, BAD, DAYS = 6, 5, 4, -3.0, 150


def rows(day, edge):
    """Наши выезды внутри страны за DAYS дней при перевесе состава от edge %: [(дата, тактика, разница ударов)]."""
    day = str(day)[:10]
    frm = str(datetime.date.fromisoformat(day) - datetime.timedelta(days=DAYS))
    out = []
    for f in sorted((DATA / "match_live").glob("20*.json")):
        if not frm <= f.stem[:10] < day:
            continue
        try:
            d = json.load(open(f, encoding="utf-8"))
        except (OSError, ValueError):
            continue
        comp = str(d.get("comp"))
        fr = [x for x in d.get("frames") or [] if x.get("rows")]
        if d.get("us") != 1 or "FRIEND" in comp or "EUR" in comp or (d.get("strength") or 0) < edge or not fr or fr[-1]["min"] < 85 or "shots" not in d["fields"]:
            continue
        i = d["fields"].index("shots")
        us, them = (sum(r[i] or 0 for r in fr[-1]["rows"][s]) for s in (1, 0))
        out.append((d["date"], str(d.get("tactic") or ""), us - them))
    return out


def verdict(day, edge):
    """→ (тактика или None — по обычному правилу, почему)."""
    r = rows(day, edge)
    att = [x[2] for x in r if x[1].startswith("HOME Attack")][-LAST:]
    bal = [x[2] for x in r if x[1].startswith("AWAY Balanced")][-LAST:]
    if len(att) < MIN:
        return None, ""
    a = sum(att) / len(att)
    if a > BAD:
        return None, ""
    if len(bal) < TRY:
        return "AWAY Balanced", f"атака на выезде сейчас не идёт: удары {a:+.1f} за матч в последних {len(att)} → пробуем AWAY Balanced ({len(bal) + 1}-й раз из {TRY})"
    b = sum(bal) / len(bal)
    return ("AWAY Balanced" if b > a else None), f"выезды по ударам: атака {a:+.1f} ({len(att)}), AWAY Balanced {b:+.1f} ({len(bal)})"


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    d = sys.argv[1] if len(sys.argv) > 1 else "2012-07-29"
    for x in rows(d, 15):
        print(*x)
    print(d, verdict(d, 15))
