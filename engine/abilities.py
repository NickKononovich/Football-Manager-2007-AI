"""Что игрок умеет относительно движка игры (21.12.2026, пользователь).

Каждое действие — смесь навыков, которые на него влияют. Где состав навыков подтверждён кодом игры, это указано (MEMORY_MAP,
«Навыки в движке матча»): ведение — 0xA509F0 (скорость, ускорение, дриблинг, фантазия, работоспособность), навес — 0xA4F8C0
(навес, выбор позиции), выбор исполнителя удара — 0xA68A40 (дальние / завершение / штрафные). Остальные веса — по нашим матчам
(match_live) и уточняются по мере разбора кода.

Оценка — в шкале навыка 1..20. Порог: от CAN — умеет, от SO — средне, ниже — не умеет.
Запуск: python abilities.py — профиль основы и дубля в data/abilities.json и на экран."""
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "fmhook"))
OUT = HERE.parent / "data" / "abilities.json"

CAN, SO = 14.0, 11.0

# действие: ({навык: вес}, где проверено)
ACTIONS = {
    "ведение":       ({"Dribbling": 1.0, "Flair": 0.5, "Acceleration": "±2", "Pace": "−2 если < 10"}, "код 0xA509F0 — формула dribble_engine"),
    "навес":         ({"Crossing": 1.0, "Positioning": "+ (п − 15), если > 15"}, "код 0xA4F8C0 — формула cross_engine"),
    # 21.12.2026 (полный движок 0xADF410/0xA933F0, агент): точность паса — бросок от паса (спокойному — к полному значению), потолок ошибки
    # от давления и хладнокровия, концентрация вдвое режет ошибку; приём — техника (контроль) и первое касание; выбор адресата — креативность
    # (поле зрения), решения (штраф за опекаемого адресата)
    "пас":           ({"Passing": 0.45, "Composure": 0.2, "Technique": 0.15, "Concentration": 0.1, "FirstTouch": 0.1}, "полный движок 0xADF410 (точность), 0xA933F0 (приём)"),
    "пас вразрез":   ({"Creativity": 0.4, "Passing": 0.35, "Decisions": 0.15, "Composure": 0.1}, "полный движок 0xAB4F30 (выбор адресата, частично)"),
    "удар издали":   ({"LongShots": 0.4, "Composure": 0.25, "Technique": 0.2, "Finishing": 0.15}, "полный движок 0xA41040: > 22 ярдов — дальние, 18–22 — смесь с завершением; хладнокровие: бросок 0 — срыв, > 15 — точнее; техника — удар с ходу"),
    "завершение":    ({"Finishing": 0.55, "Composure": 0.25, "Technique": 0.1, "OffTheBall": 0.1}, "полный движок 0xA41040: < 18 ярдов — завершение; хладнокровие: срыв при броске 0, бонус > 15; открывания — выход на удар"),
    "игра головой":  ({"Heading": 0.5, "Jumping": 0.35, "Strength": 0.15}, "по матчам (верховые, aerial.py)"),
    "отбор":         ({"Tackling": 1.0, "Positioning": "+ (п − 15), если > 15", "WorkRate": "+1 к числу при ≥ 15"}, "код 0xA4F200 — формула tackle_engine"),
}

# главное для позиции: без этого игрок на позицию не годится (рынок не рассматривает)
KEY = {
    "FC": ("завершение",), "AMC": ("пас", "завершение"), "MC": ("пас",), "DMC": ("пас", "отбор"),
    "ML": ("навес", "ведение"), "MR": ("навес", "ведение"), "AML": ("ведение",), "AMR": ("ведение",),
    "DL": ("отбор",), "DR": ("отбор",), "DC": ("отбор", "игра головой"),
}


def dribble_engine(a):
    """Ведение — по коду игры 0xA509F0 (разобрано 21.12.2026): база = дриблинг + фантазия/2; у нападающего: дриблинг > 15 — +1,
    иначе −1; ускорение ≥ 16 — +2, < 10 — −2; скорость < 10 — −2 (у полузащитника: атакующий +2, остальные −4; защитник — только
    1 раз из 8 и −6). Итог — сколько проходов с мячом сделает игрок (частота, не успех). В шкалу 1..20: делим на 1,5."""
    g = lambda k: a.get(k) or 10
    v = g("Dribbling") + g("Flair") / 2 + (1 if g("Dribbling") > 15 else -1)
    v += 2 if g("Acceleration") >= 16 else -2 if g("Acceleration") < 10 else 0
    v -= 2 if g("Pace") < 10 else 0
    return v / 1.5


def cross_engine(a):
    """Навес — по коду игры 0xA4F8C0 (разобрано 21.12.2026): доля удачных = 30 + навес, а при выборе позиции > 15 — выбор позиции + 15
    + навес (±10 случайно). В шкалу навыка: навес + (выбор позиции − 15, если больше 15)."""
    g = lambda k: a.get(k) or 10
    return g("Crossing") + max(0, g("Positioning") - 15)


def tackle_engine(a):
    """Отбор — по коду игры 0xA4F200 (агент, 21.12.2026): число отборов ~ отбор·1,5 (защитнику ×0,75), выбор позиции 13–15/16–18/19+ —
    +1/+2/+3, трудолюбие ≥ 15 — +1; доля удачных = база позиции + (отбор − 10) + (выбор позиции − 15, если больше 15). В шкалу навыка:
    отбор + (позиция − 15, если > 15)."""
    g = lambda k: a.get(k) or 10
    return g("Tackling") + max(0, g("Positioning") - 15)


ENGINE = {"ведение": dribble_engine, "навес": cross_engine, "отбор": tackle_engine}


def score(attrs, action):
    if action in ENGINE:
        return round(ENGINE[action](attrs), 1)
    w, _ = ACTIONS[action]
    return round(sum(k * (attrs.get(a) or 10) for a, k in w.items()), 1)


def grade(v):
    return "умеет" if v >= CAN else "средне" if v >= SO else "не умеет"


def profile(attrs):
    """{действие: (оценка, умеет/средне/не умеет)}"""
    return {a: (score(attrs, a), grade(score(attrs, a))) for a in ACTIONS}


def level(attrs, action, often=CAN, sometimes=SO):
    """Для указаний на матч: часто / иногда / редко."""
    v = score(attrs, action)
    return "часто" if v >= often else "иногда" if v >= sometimes else "редко"


def fit(attrs, role):
    """Годится ли на позицию: все главные действия не ниже «средне». → (да/нет, чего не умеет)."""
    bad = [a for a in KEY.get(role, ()) if score(attrs, a) < SO]
    return not bad, bad


def squad_report():
    import fmmem as M
    import rating as R
    M.attach()
    gd, pl = R.squad(mode="fast", reserves=True)
    out = []
    for p in sorted(pl, key=lambda p: -max((p.get("scores_ca") or p["scores"]).values())):
        if (p.get("age") or 0) < 17:
            continue
        pr = profile(p["attrs"])
        role = p.get("best_role") or max(p["scores"], key=p["scores"].get)
        ok, bad = fit(p["attrs"], role)
        out.append({"name": p["name"], "role": role, "team": p.get("team"), "can": [a for a, (_, g) in pr.items() if g == "умеет"],
                    "cannot": [a for a, (_, g) in pr.items() if g == "не умеет"], "scores": {a: v for a, (v, _) in pr.items()},
                    "fits_role": ok, "missing_for_role": bad})
    res = {"date": gd, "thresholds": {"умеет": CAN, "средне": SO}, "actions": {a: {"weights": w, "source": s} for a, (w, s) in ACTIONS.items()},
           "players": out}
    __import__("safe_json").dump(res, OUT)
    return res


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    r = squad_report()
    for p in r["players"]:
        print(f"{p['name'][:20]:20} {p['role']:4} {'' if p['fits_role'] else 'НЕ ГОДИТСЯ: ' + ', '.join(p['missing_for_role'])}")
        print("    умеет:", ", ".join(p["can"]) or "—", "| не умеет:", ", ".join(p["cannot"]) or "—")
