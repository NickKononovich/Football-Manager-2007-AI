"""Индивидуальный план по каждому игроку — детерминированно, без ИИ (запрос пользователя 14.12).

  python -I player_plan.py      → data/player_plan.json (для пульта) + таблица в консоль

Сводит правила, которые уже работают: роль и сила (rating), линия тренировок (training v2), вердикт (rating.verdicts
через manager), контракт и отправленное предложение (contracts / contracts_sent.json), доступность (unavailable.json).
Следующее действие по игроку — по правилам ниже (первое подходящее).
"""
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "fmhook"))
import rating as R  # noqa: E402
import training as T  # noqa: E402

DATA = HERE.parent / "data"


def _load(name, default):
    try:
        return json.load(open(DATA / name, encoding="utf-8"))
    except Exception:
        return default


def build():
    gd, pl = R.squad()
    sent = _load("contracts_sent.json", {})
    cons = {c["name"]: c for c in _load("contracts.json", {}).get("players", [])}
    unav = R.unavailable()
    xi_names = {s.get("name") for s in _load("pitch.json", {}).get("slots", [])}
    rows = []
    for p in pl:
        role = T.line_role(R, p)
        line = T.ROLE_LINE.get(role, "MID")
        age, ca, pa = p.get("age") or 0, p.get("ca") or 0, p.get("pa") or 0
        growth = (pa - ca) if pa > 0 and age <= 23 else None   # 14.12: у возрастных PA−CA не рост (Свирков 34 — «+32»)
        c = cons.get(p["name"], {})
        actions = []
        u = unav.get(p["name"])
        if isinstance(u, list) and len(u) >= 2 and str(u[1]) <= gd:   # 14.12: записи «из будущего» — из ветки до отката
            actions.append(f"недоступен: {u[0]} (с {u[1]})")
        if p["name"] in sent:
            actions.append(f"ждёт ответа на предложение контракта ({sent[p['name']].get('date')})")
        elif c.get("renew"):
            actions.append(f"полный контракт 3.5 г. — {c.get('why')} (contracts.auto, раз в месяц)")
        if age <= 15:
            actions.append("15 лет — в лиге не заявляется (мин. 16): практика в резерве/товарищеских")
        if growth is not None and growth >= 25 and age <= 21:
            actions.append(f"перспективный (рост +{growth}): игровое время, тренировки линии {line}")
        if p["name"] not in xi_names and p["best"] >= 9 and age <= 30:
            actions.append("сильнее части основы — кандидат в XI")
        if age >= 29 and p["best"] < 8:
            actions.append("возраст ≥29 и слабый — кандидат на замену при усилении")
        rows.append({"name": p["name"], "age": age, "positions": p.get("positions"), "role": role, "best": p["best"],
                     "line": line, "schedule": {"DEF": 0, "MID": 2, "ATT": 4, "GK": 1}[line], "ca": ca, "pa": pa,
                     "growth": growth, "in_xi": p["name"] in xi_names, "actions": actions or ["по плану: тренировки линии"]})
    rows.sort(key=lambda r: -r["best"])
    out = {"date": gd, "players": rows}
    __import__("safe_json").dump(out, DATA / "player_plan.json")
    return out


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    o = build()
    for r in o["players"]:
        print(f"{r['name'][:20]:20} {r['age']:2} {r['role']:3} {r['best']:5} {r['line']}  {'XI ' if r['in_xi'] else '   '}"
              + " | ".join(r["actions"]))
