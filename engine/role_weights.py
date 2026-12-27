"""Веса навыков по амплуа — из кода игры, а не «на глаз» (пользователь 21.12.2026).

Вес навыка в роли = Σ по действиям (доля действия в игре роли) × (вес навыка в этом действии).
  * вес навыка в действии — data/probe/action_attr_table.json: разбор полного движка наших матчей (Монте-Карло по формулам
    0xADF410 / 0xA41040 / 0xA933F0 / 0xA969E0 / 0xA96CB0 …, навыки 13 против 13, шаг ±2);
  * доля действия в роли — сколько раз за 90 минут амплуа делает действие в НАШИХ матчах (data/probe/role_action_freq.json,
    177 официальных матчей) × сколько одно действие стоит в голах (VALUE), плюс постоянные обязанности без счётчика
    (позиция, открывание, прессинг, выбор решения, выносливость) — DUTY.
  python -I role_weights.py   — пересчитать data/role_weights.json и показать веса
"""
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
DATA = HERE.parent / "data"
OUT = DATA / "role_weights.json"

# Сколько стоит одно действие (в долях гола), для сравнения действий между собой. Удар ~0,1 гола (наша реализация 12 %), ключевая
# передача ~0,1, обычный пас — удержание мяча (~0,005), отбор/перехват — снятая атака (~0,03), верх — половина в атаке/обороне.
VALUE = {"shots": 0.10, "key_passes": 0.08, "pass_att": 0.006, "tackles_att": 0.03, "interceptions": 0.03,
         "headers_att": 0.025, "runs_past": 0.04, "cross": 0.03, "fouls": 0.02}
# 22.12.2026: у краёв обязанности урезаны вдвое — наши 152 матча краёв: обводки ~ оценка 0,34, голевые ~ оценка 0,37, навесы ~ оценка 0,0;
# прежние доли (сумма 1,2 от счётных действий) топили дриблинг до 2 %
# Обязанности без счётчика в матче — доля от суммы счётных действий роли (оценка по устройству движка: позиционная оборона
# решает у защитников, открывание — у нападающих, выбор решения и выносливость — у всех)
DUTY = {
    "GK": {"keeper_save": 1.0, "keeper_aerial_claim": 0.45, "keeper_one_on_one": 0.35, "keeper_distribution": 0.15,
           "keeper_wall_organisation": 0.05, "decisions_choice": 0.15},
    "DC": {"marking_positioning": 0.9, "decisions_choice": 0.25, "stamina_90min": 0.1, "discipline": 0.15, "sprint_pace_duel": 0.15},
    "DL": {"marking_positioning": 0.6, "sprint_pace_duel": 0.25, "stamina_90min": 0.25, "decisions_choice": 0.2, "pressing": 0.1, "discipline": 0.1},
    "DR": {"marking_positioning": 0.6, "sprint_pace_duel": 0.25, "stamina_90min": 0.25, "decisions_choice": 0.2, "pressing": 0.1, "discipline": 0.1},
    "MC": {"decisions_choice": 0.45, "off_ball_run": 0.2, "pressing": 0.2, "stamina_90min": 0.25, "marking_positioning": 0.2, "discipline": 0.1},
    "ML": {"off_ball_run": 0.15, "sprint_pace_duel": 0.15, "stamina_90min": 0.12, "pressing": 0.08, "decisions_choice": 0.1},
    "MR": {"off_ball_run": 0.15, "sprint_pace_duel": 0.15, "stamina_90min": 0.12, "pressing": 0.08, "decisions_choice": 0.1},
    "FC": {"off_ball_run": 0.6, "shielding_hold_up": 0.2, "sprint_pace_duel": 0.2, "decisions_choice": 0.2, "pressing": 0.05},
}
# Как счётчик матча делится на действия движка. Дистанция ударов не пишется: доля дальних — по нашим ударам (FC ~15 %, полузащита ~45 %)
SPLIT = {
    "shots": lambda r: {"shot_close": 0.85, "shot_long": 0.15} if r == "FC" else {"shot_close": 0.55, "shot_long": 0.45},
    "pass_att": lambda r: {"pass_short": 0.8, "pass_long_through": 0.2},
    "key_passes": lambda r: {"pass_long_through": 0.7, "pass_short": 0.3},
    "tackles_att": lambda r: {"tackle": 1.0},
    "interceptions": lambda r: {"interception": 1.0},
    "headers_att": lambda r: {"header_attack": 0.8, "header_defend": 0.2} if r == "FC" else
                             {"header_defend": 0.8, "header_attack": 0.2} if r in ("DC", "DL", "DR") else {"header_attack": 0.5, "header_defend": 0.5},
    "runs_past": lambda r: {"dribble_past": 1.0},
    "cross": lambda r: {"cross": 1.0},
    "fouls": lambda r: {"discipline": 1.0},
}
TOUCH = 0.12           # приём мяча — перед каждым пасом/ударом/обводкой: доля от владения мячом
KEEP = 47              # 22.12.2026: без среза — при 14 у краёв выпадали навес и дриблинг (вклад малый, но настоящий)


def action_mix(role, freq):
    f = freq.get(role) or {}
    mix = {}
    for k, n in f.items():
        if k in SPLIT and n:
            for a, s in SPLIT[k](role).items():
                mix[a] = mix.get(a, 0) + n * VALUE[k] * s
    base = sum(mix.values()) or 1.0
    on_ball = sum(v for a, v in mix.items() if a in ("pass_short", "pass_long_through", "shot_close", "shot_long", "dribble_past", "cross"))
    if on_ball and role != "GK":
        mix["first_touch_control"] = TOUCH * on_ball
    for a, s in DUTY.get(role, {}).items():
        mix[a] = mix.get(a, 0) + s * base
    t = sum(mix.values())
    return {a: v / t for a, v in mix.items()}


def build():
    table = json.load(open(DATA / "probe" / "action_attr_table.json", encoding="utf-8"))["actions"]
    freq = json.load(open(DATA / "probe" / "role_action_freq.json", encoding="utf-8"))
    out = {}
    for role in ("GK", "DC", "DL", "DR", "MC", "ML", "MR", "FC"):
        mix = action_mix(role, freq)
        w = {}
        for a, share in mix.items():
            for attr, x in (table.get(a) or {}).get("weights", {}).items():
                if role == "GK" and a == "discipline":
                    continue
                w[attr] = w.get(attr, 0) + share * x      # дисциплина: отрицательный вес у Aggression — так и оставляем
        top = dict(sorted(((k, v) for k, v in w.items() if v > 0), key=lambda t: -t[1])[:KEEP])
        s = sum(top.values())
        out[role] = {"weights": {k: round(v / s, 4) for k, v in top.items()},
                     "actions": {a: round(v, 3) for a, v in sorted(mix.items(), key=lambda t: -t[1])},
                     "negative": {k: round(v, 4) for k, v in w.items() if v < 0}}
    json.dump({"source": "action_attr_table.json × role_action_freq.json", "roles": out}, open(OUT, "w", encoding="utf-8"),
              ensure_ascii=False, indent=1)
    return out


def weights():
    """{роль: {навык: вес}} — для rating.role_skill (DL/DR, ML/MR раздельно; AMC/DMC — нет своих счётчиков, берём MC)."""
    try:
        r = json.load(open(OUT, encoding="utf-8"))["roles"]
    except (OSError, ValueError, KeyError):
        return {}
    w = {k: v["weights"] for k, v in r.items()}
    if "MC" in w:
        w.setdefault("AMC", w["MC"])
        w.setdefault("DMC", w["MC"])
    return w


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    for role, v in build().items():
        print(role, "| действия:", ", ".join(f"{a} {x:.2f}" for a, x in list(v["actions"].items())[:6]))
        print("   навыки:", ", ".join(f"{k} {x:.2f}" for k, x in v["weights"].items()))
