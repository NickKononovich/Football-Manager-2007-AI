"""Демо-данные для пульта: чтобы оценить интерфейс до подключения к игре.

Все данные ВЫДУМАНЫ (state.demo = true, пульт показывает плашку «ДЕМО»).
Пишет в fmmod/data-demo/. С --live крутит матч в реальном времени:
минута идёт раз в секунду, появляются события, решения и триггеры.

  python demo.py            # статичный снимок
  python demo.py --live     # живой матч (Ctrl+C — стоп)
"""
import argparse
import json
import random
import time
import uuid
from datetime import datetime
from pathlib import Path

OUT = Path(__file__).resolve().parent.parent / "data-demo"
rnd = random.Random(7)


def eid():
    return uuid.uuid4().hex[:12]


def now():
    return datetime.now().isoformat(timespec="seconds")


PLAYERS = [
    ("Свирков", "GK"), ("Страх", "DR"), ("Воронов", "DC"), ("Добриян", "DC"), ("Гицелев", "DL"),
    ("Богайчук", "DMC"), ("Беспанский", "MC"), ("Козеко", "AML"), ("Петручик", "AMR"),
    ("Чудук", "ST"), ("Кудаш", "ST"),
]
BENCH = [("Шалай", "GK"), ("Пьюзына", "MC"), ("Борисик", "ST"), ("Хлебосолов", "ML"), ("Остриков", "ST")]

TRIGGERS = [
    {"id": "t_fatigue", "module": "Матч", "name": "Усталость", "when": "физсостояние < 65% и минута ≥ 55",
     "then": "замена на свежего игрока той же роли", "enabled": True},
    {"id": "t_yellow", "module": "Матч", "name": "Риск удаления", "when": "жёлтая у опорника/центрального защитника и минута < 70",
     "then": "снизить агрессию в отборе или заменить", "enabled": True},
    {"id": "t_chase", "module": "Матч", "name": "Отыгрываемся", "when": "проигрываем и минута ≥ 60",
     "then": "менталитет +1, ширина +, третий нападающий", "enabled": True},
    {"id": "t_hold", "module": "Матч", "name": "Удержание без автобуса", "when": "ведём в 1 мяч и минута ≥ 80",
     "then": "темп −1, владение; стиль остаётся атакующим", "enabled": True},
    {"id": "t_aerial", "module": "Матч", "name": "Проигрываем верх", "when": "верховые < 40% после 30 мин",
     "then": "убрать навесы, передачи в ноги", "enabled": True},
    {"id": "t_rating", "module": "Матч", "name": "Провал игрока", "when": "оценка < 6.0 после 45 мин",
     "then": "кандидат на замену в перерыве", "enabled": True},
    {"id": "t_unhappy", "module": "Состав", "name": "Недовольный игрок", "when": "метка Unh у игрока основы",
     "then": "беседа или новый контракт до конца недели", "enabled": True},
    {"id": "t_contract", "module": "Контракты", "name": "Контракт истекает", "when": "< 9 месяцев и игрок основы/таланта",
     "then": "предложить продление", "enabled": True},
    {"id": "t_staffcap", "module": "Персонал", "name": "Сильный свободный тренер", "when": "свободный агент лучше худшего нашего по категории",
     "then": "предложить потолок совета", "enabled": False},
]


def base_state(match):
    return {
        "demo": True,
        "connections": {
            "game": {"ok": True, "detail": "fm.exe v7.2.1 (демо)"},
            "hook": {"ok": True, "detail": "fmhook 0.1 · 127.0.0.1:8706 (демо)"},
            "engine": {"ok": True, "detail": "движок 0.1.0 · параметры v7 (демо)"},
        },
        "modes": {"info": "fair", "decisions": "approve"},
        "game": {"date": "2007-04-21", "club": "Барановичи", "league": "Высшая лига Беларуси", "season": "2007"},
        "table": {
            "position": 2, "played": 5, "points": 11, "gd": 6,
            "rows": [
                {"pos": 1, "club": "БАТЭ", "p": 5, "pts": 12, "gd": 8},
                {"pos": 2, "club": "Барановичи", "p": 5, "pts": 11, "gd": 6, "me": True},
                {"pos": 3, "club": "Динамо Минск", "p": 5, "pts": 10, "gd": 4},
                {"pos": 4, "club": "Шахтёр", "p": 5, "pts": 9, "gd": 3},
                {"pos": 5, "club": "Нафтан", "p": 5, "pts": 8, "gd": 1},
            ],
        },
        "finance": {"balance": 512300, "wage_budget": 19000, "wages": 11240, "transfer_budget": 23950},
        "squad": {"morale": "хорошая", "injured": 2, "avg_condition": 93, "unhappy": 1},
        "style": {"goals_per_game": 2.2, "conceded_per_game": 1.0, "shots": 14.6, "on_target": 6.2,
                  "possession": 56, "wins_by_2plus": 0.4},
        "next_match": {"date": "2007-04-21", "opponent": "Нафтан", "venue": "дома", "comp": "Высшая лига, тур 6"},
        "match": match,
        "triggers": TRIGGERS,
        "plan": {
            "horizon": "неделя до 28.04.2007",
            "goal": "удержаться в двух очках от БАТЭ, закрыть левый фланг обороны",
            "items": [
                {"text": "Сыграть с Нафтаном: атакующая 4-2-3-1, Кудаш в старте", "status": "doing",
                 "why": "форма Кудаша 7.3 против 6.4 у Борисика"},
                {"text": "Просмотреть свободных агентов DL ≤ 24 лет", "status": "todo",
                 "why": "Гицелеву 32, контракт до ноября; замены на позиции нет"},
                {"text": "Поговорить с Кудашем о контракте", "status": "todo",
                 "why": "метка Unh, просит паритета со Страхом"},
                {"text": "Проверить прогресс молодёжи за месяц", "status": "todo",
                 "why": "раз в месяц: сверить рост атрибутов с ожиданием тренировок"},
                {"text": "Пересмотреть порог замен по усталости", "status": "blocked",
                 "why": "ждёт 10 матчей статистики (сейчас 6)"},
                {"text": "Утвердить расписание тренировок на май", "status": "done", "why": "выполнено 20.04"},
            ],
        },
    }


def new_match():
    players = [{"name": n, "pos": p, "rating": 6.5, "condition": 100, "card": None, "side": "home"} for n, p in PLAYERS]
    return {
        "minute": 0, "home": "Барановичи", "away": "Нафтан", "score": [0, 0], "phase": "идёт",
        "tactic": {"name": "Атака 4-2-3-1 (дом)", "mentality": "Attacking", "tempo": "Quick", "width": "Wide"},
        "stats": {"possession": [55, 45], "shots": [0, 0], "on_target": [0, 0], "chances": [0, 0],
                  "corners": [0, 0], "aerials_won_pct": [50, 50], "fouls": [0, 0]},
        "events": [], "players": players,
    }


def history():
    pos = [3, 2, 2, 1, 2]
    bal = [180, 210, 260, 245, 300, 340, 390, 410, 455, 470, 498, 512]
    months = ["2006-05", "2006-06", "2006-07", "2006-08", "2006-09", "2006-10", "2006-11",
              "2006-12", "2007-01", "2007-02", "2007-03", "2007-04"]
    goals = [1.0, 1.1, 1.4, 1.6, 1.8, 2.2]
    return {
        "position": [{"x": f"тур {i + 1}", "y": v} for i, v in enumerate(pos)],
        "position_max": 16,
        "balance_k": [{"x": m, "y": v} for m, v in zip(months, bal)],
        "goals_per_game": [{"x": s, "y": v} for s, v in zip(["2006 Q2", "2006 Q3", "2006 Q4", "2007 пр.", "2007 Q1", "2007 Q2"], goals)],
        "growth": [
            {"name": "Хлебосолов", "age": 17, "attr": "Dribbling", "from": 9, "to": 12},
            {"name": "Леончик", "age": 17, "attr": "Finishing", "from": 10, "to": 12},
            {"name": "Чудук", "age": 22, "attr": "Composure", "from": 11, "to": 13},
            {"name": "Козеко", "age": 24, "attr": "Crossing", "from": 12, "to": 13},
        ],
    }


def seed_events():
    evs = [
        {"type": "system", "level": "info", "text": "Движок 0.1.0 запущен, режим информации: честный (fair), решения: ждать одобрения."},
        {"type": "plan", "text": "План на неделю до 28.04: матч с Нафтаном, поиск левого защитника, разговор с Кудашем",
         "why": "отставание от БАТЭ 1 очко; Гицелеву 32 года"},
        {"type": "action", "module": "Скаутинг", "text": "Поиск: свободные агенты, позиция DL, возраст ≤ 24 — найдено 7",
         "detail": "фильтр по известным клубу игрокам (fair): 4 из 7 разведаны"},
        {"type": "action", "module": "Скаутинг", "text": "Открыт профиль: Д. Мелешко (DL, 21) — Tackling 13, Pace 14, Positioning 11",
         "detail": "оценка роли DL 68 против 64 у Гицелева; зарплата просит $900"},
        {"type": "action", "module": "Скаутинг", "text": "Скаут отправлен: А. Кошель (DL, 19) — атрибуты не известны клубу",
         "detail": "в честном режиме нельзя оценить без отчёта; срок отчёта ~7 дней"},
        {"type": "param_change", "param": "fatigue_sub_threshold", "from": 60, "to": 65, "version": 7,
         "reason": "за 14 матчей замены при 60% давали −0.3 к оценке на последних 20 минутах против 65%; разница устойчива 3 сезона-месяца"},
        {"type": "analysis", "match": "Слоним 1:0 Барановичи", "verdict": "невезение",
         "numbers": {"shots": [6, 17], "on_target": [2, 7], "chances": [1, 5], "possession": [38, 62]},
         "causes": ["доминировали: удары 17–6, моменты 5–1", "вратарь соперника 8.4"],
         "action": "ничего не меняем: одиночный результат при перевесе — шум"},
        {"type": "analysis", "match": "Барановичи 0:2 БАТЭ", "verdict": "проблема",
         "numbers": {"shots": [7, 13], "on_target": [2, 6], "chances": [1, 4], "possession": [44, 56]},
         "causes": ["проиграли верх: 38% верховых", "Богайчук 5.8 — провал в опорной зоне", "замена на 78-й при физсостоянии 58%"],
         "action": "+1 в счётчик «навесы против сильного верха»; порог замены — на пересмотр после 10 матчей"},
        {"type": "decision", "module": "Состав", "action": "Стартовый состав на Нафтан: 4-2-3-1, Кудаш вместо Борисика",
         "reason": "Кудаш: форма 7.3 за 3 матча против 6.4; роль ST в атакующей схеме — +0.6 к оценке роли",
         "alternatives": [{"option": "Кудаш ST", "score": 78.4, "chosen": True}, {"option": "Борисик ST", "score": 71.9},
                          {"option": "Остриков ST", "score": 69.2}],
         "inputs": {"соперник": "Нафтан, 5-е место", "дом/выезд": "дома", "режим": "fair"}, "status": "approved"},
        {"type": "decision", "module": "Разговор", "action": "Перед матчем: «Ожидаю победы» (уверенно)",
         "reason": "дома против слабейшего по рейтингу, мораль хорошая; прошлый раз эта фраза дала +мотивацию у 8 из 11",
         "alternatives": [{"option": "Ожидаю победы", "score": 0.71, "chosen": True}, {"option": "Без давления", "score": 0.52}],
         "inputs": {"мораль": "хорошая", "фаворит": "мы"}, "status": "executed"},
    ]
    for e in evs:
        e["id"] = eid()
        e["ts"] = now()
        e["game_date"] = "2007-04-21"
        e["demo"] = True
    return evs


def write(state, hist=None):
    OUT.mkdir(parents=True, exist_ok=True)
    tmp = OUT / "state.json.tmp"
    tmp.write_text(json.dumps(state, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(OUT / "state.json")
    if hist is not None:
        (OUT / "history.json").write_text(json.dumps(hist, ensure_ascii=False, indent=1), encoding="utf-8")


def append(ev):
    ev.setdefault("id", eid())
    ev.setdefault("ts", now())
    ev.setdefault("game_date", "2007-04-21")
    ev["demo"] = True
    with open(OUT / "events.jsonl", "a", encoding="utf-8") as f:
        f.write(json.dumps(ev, ensure_ascii=False) + "\n")


def live():
    m = new_match()
    st = base_state(m)
    script = {
        9: ("home", "chance", "Чудук бьёт головой — выше"),
        17: ("home", "goal", "ГОЛ! Петручик, передача Козеко — 1:0"),
        28: ("home", "yellow", "Жёлтая: Богайчук (фол в центре)"),
        34: ("away", "goal", "Гол соперника: Нафтан сравнивает — 1:1"),
        41: ("home", "chance", "Кудаш один на один — сейв"),
        58: ("home", "chance", "Беспанский с линии штрафной — штанга"),
        71: ("home", "goal", "ГОЛ! Кудаш добивает — 2:1"),
        84: ("home", "goal", "ГОЛ! Хлебосолов — 3:1"),
    }
    subs_done = set()
    for minute in range(0, 91):
        m["minute"] = minute
        s = m["stats"]
        if rnd.random() < 0.16:
            s["shots"][0] += 1
            if rnd.random() < 0.45:
                s["on_target"][0] += 1
        if rnd.random() < 0.08:
            s["shots"][1] += 1
            if rnd.random() < 0.4:
                s["on_target"][1] += 1
        if rnd.random() < 0.06:
            s["corners"][0] += 1
        s["possession"] = [55 + rnd.randint(-2, 4), 0]
        s["possession"][1] = 100 - s["possession"][0]
        for p in m["players"]:
            p["condition"] = max(40, 100 - int(minute * (0.42 + (0.1 if p["pos"] in ("AML", "AMR", "ST") else 0))))
        if minute in script:
            side, kind, text = script[minute]
            m["events"].append({"min": minute, "side": side, "type": kind, "text": text})
            if kind == "goal":
                m["score"][0 if side == "home" else 1] += 1
                s["shots"][0 if side == "home" else 1] += 1
                s["on_target"][0 if side == "home" else 1] += 1
                if side == "home":
                    s["chances"][0] += 1
            if kind == "chance":
                s["chances"][0] += 1
            if kind == "yellow":
                for p in m["players"]:
                    if p["name"] == "Богайчук":
                        p["card"] = "yellow"
                append({"type": "trigger", "trigger_id": "t_yellow", "name": "Риск удаления",
                        "detail": f"Богайчук (DMC) получил жёлтую на {minute}-й"})
                append({"type": "decision", "module": "Матч", "action": "Богайчук: отбор «аккуратно»",
                        "reason": "жёлтая у опорника на 28-й; риск второй ~18% при жёстком отборе, ~7% при аккуратном",
                        "alternatives": [{"option": "отбор аккуратно", "score": 0.82, "chosen": True},
                                         {"option": "замена сейчас", "score": 0.61}, {"option": "ничего", "score": 0.44}],
                        "inputs": {"минута": minute, "счёт": "1:0"}, "status": "executed",
                        "note": "мелкая установка — выполняется без одобрения"})
        for p in m["players"]:
            base = {"Петручик": 7.4, "Кудаш": 7.2, "Козеко": 7.1, "Богайчук": 6.3, "Хлебосолов": 7.5}.get(p["name"], 6.8)
            p["rating"] = round(base + rnd.uniform(-0.2, 0.2), 1) if minute > 10 else 6.5
        if minute == 45:
            m["phase"] = "перерыв"
            append({"type": "decision", "module": "Разговор", "action": "Перерыв (1:1): «Играем лучше, продолжайте»",
                    "reason": "удары 7–3 и моменты 3–1 в нашу пользу: счёт хуже игры, давление не нужно",
                    "alternatives": [{"option": "Продолжайте", "score": 0.74, "chosen": True},
                                     {"option": "Разочарован", "score": 0.38}],
                    "inputs": {"счёт": "1:1", "удары": "7–3"}, "status": "executed"})
        else:
            m["phase"] = "идёт"
        if minute == 62 and "sub1" not in subs_done:
            subs_done.add("sub1")
            append({"type": "trigger", "trigger_id": "t_fatigue", "name": "Усталость",
                    "detail": "Петручик (AMR) физсостояние 64% на 62-й"})
            did = eid()
            append({"id": did, "type": "decision", "module": "Матч",
                    "action": "Замена: Петручик → Хлебосолов (AMR)",
                    "reason": "физсостояние 64% < порога 65%; Хлебосолов свежий, Dribbling 12, оценка роли AMR 71 против 74 у уставшего Петручика с поправкой на усталость −9",
                    "alternatives": [{"option": "Хлебосолов", "score": 0.79, "chosen": True},
                                     {"option": "Пьюзына", "score": 0.62}, {"option": "без замены", "score": 0.55}],
                    "inputs": {"минута": 62, "счёт": "1:1", "физсостояние": "64%"}, "status": "pending"})
            for p in m["players"]:
                if p["name"] == "Петручик":
                    p.update(name="Хлебосолов", condition=100)
        if minute == 63:
            append({"type": "trigger", "trigger_id": "t_chase", "name": "Отыгрываемся",
                    "detail": "не проигрываем, триггер не сработал — ничья, условие «проигрываем» ложно", "fired": False})
        if minute == 90:
            m["phase"] = "завершён"
            append({"type": "analysis", "match": "Барановичи 3:1 Нафтан", "verdict": "по делу",
                    "numbers": {"shots": s["shots"], "on_target": s["on_target"], "chances": s["chances"],
                                "possession": s["possession"]},
                    "causes": ["перевес по ударам и моментам", "замена на 62-й дала гол (Хлебосолов)"],
                    "action": "+1 в счётчик «замена по порогу 65%»"})
        st["match"] = m
        write(st)
        time.sleep(1.0)


def main():
    import sys
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("--live", action="store_true")
    a = ap.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "events.jsonl").write_text("", encoding="utf-8")
    for e in seed_events():
        with open(OUT / "events.jsonl", "a", encoding="utf-8") as f:
            f.write(json.dumps(e, ensure_ascii=False) + "\n")
    m = None
    if a.live:
        m = new_match()
    write(base_state(m), history())
    print(f"Демо-данные: {OUT}")
    if a.live:
        live()


if __name__ == "__main__":
    main()
