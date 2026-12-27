"""Мозг матча: запись по ходу игры и разбор — работает ли тактика, кто опасен, что менять (пользователь 27.09).

  data/match_live.json       — последний матч целиком (кадры), его показывает пульт (/api/match)
  data/match_live/<дата>.json — архив

Только память и правила, без ИИ. Кадр: минута, счёт, строки игроков обеих команд, мысли. Действия скрипта — отдельной лентой с минутой."""
import json
import struct
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "fmhook")]
import fmmem as M  # noqa: E402

DATA = HERE.parent / "data"
LIVE, ARCHIVE = DATA / "match_live.json", DATA / "match_live"
OUR = "Baranovichi"
SLOTS = ["GK", "DR", "DL", "DC", "DC", "MR", "ML", "MC", "MC", "FC", "FC"]
LINES = {"GK": "оборона", "DR": "оборона", "DL": "оборона", "DC": "оборона", "MR": "середина", "ML": "середина", "MC": "середина", "FC": "атака"}
# поля строки игрока в кадре (порядок = индексы в JSON)
F = ["id", "rating", "condition", "shots", "shots_on", "goals", "pass_ok", "pass_att", "key_passes", "tackles_won", "tackles_att",
     "headers_won", "headers_att", "interceptions", "runs_past", "fouls", "on_min", "off_min", "cross", "sent_off",
     "yellow"]     # 25.11.2010: жёлтая — чтобы измерить, как часто за ней приходит вторая (data/probe/second_yellow.py)
WEAK_FOOT = 8                # нога ≤ 8 из 20 — неудобная
REC = {}                     # запись идущего матча


def cast(stats):
    """Кто есть кто: {id: [имя, уровень, левая, правая, номер]} — один раз на матч."""
    import export_state as E
    import scout as SC
    need = {r["id"]: r["shirt"] for t in stats for r in t}
    gd = E.fm_date_to_iso(M.u32(E.CURRENT_DATE))
    out = {}
    for pv in SC.all_players():
        u = M.u32(pv + 0xEC)
        for k in range(3 if u in need else 0):                # 04.04.2007: в момент старта чтение сбоило → в пульте «№4» вместо имени
            try:
                q = E.read_player(pv, gd)
                h = q.get("hidden") or {}
                out[str(u)] = [q["name"], struct.unpack("<h", M.mem(pv + 0x14, 2))[0], h.get("LeftFoot"), h.get("RightFoot"), need[u]]
                break
            except Exception:
                time.sleep(0.2)
                try:
                    out[str(u)] = [M.person_name(pv), None, None, None, need[u]]
                except Exception:
                    pass
    lost = [u for u in need if str(u) not in out]
    if lost:                                          # 18.12.2026: Мерлина Тека нет в общей базе (scout.all_players) — в записях матчей «№16»;
        try:                                          # своих ищем в составе клуба (основа и дубль)
            import rating as R
            for q in R.squad(mode="fast", reserves=True)[1]:
                u = M.u32(q["ptr"] + 0xEC)
                if u in lost and q.get("name"):
                    out[str(u)] = [q["name"], struct.unpack("<h", M.mem(q["ptr"] + 0x14, 2))[0], None, None, need[u]]
        except Exception:
            pass
    for u, n in need.items():
        out.setdefault(str(u), [f"№{n}", None, None, None, n])
    return out


def rows_of(stats):
    return [[[r.get(k) for k in F] for r in t] for t in stats]


def totals(rows):
    i = {k: n for n, k in enumerate(F)}
    s = lambda k: sum((r[i[k]] or 0) for r in rows)
    on = [r for n, r in enumerate(rows) if (n < 11 or r[i["on_min"]]) and not r[i["off_min"]]]
    field = on[1:] or on
    avg = lambda k, rr: sum(r[i[k]] or 0 for r in rr) / max(1, len(rr))
    pct = lambda a, b: round(100 * s(a) / s(b)) if s(b) else 0
    return {"shots": s("shots"), "shots_on": s("shots_on"), "pass": pct("pass_ok", "pass_att"), "passes": s("pass_att"),
            "tackles": pct("tackles_won", "tackles_att"), "headers": pct("headers_won", "headers_att"), "key": s("key_passes"),
            "runs": s("runs_past"), "condition": round(avg("condition", field)), "rating": round(avg("rating", on), 2)}


def control(a, b):
    """Насколько мы лучше, −100…+100: доля ударов в створ, ударов, точность паса, отборы, оценки. Наша оценка, не число игры."""
    share = lambda x, y: (x - y) / (x + y) if x + y else 0
    # 19.12.2026 (пользователь — удары 5:9, в створ 1:5, а вывод): оценки игроков
    # растут от забитого гола и перевешивали удары (25 за балл оценки). Оценки и отборы — не больше ±10 каждый, решают удары
    clip = lambda x: max(-10.0, min(10.0, x))
    v = 30 * share(a["shots_on"], b["shots_on"]) + 20 * share(a["shots"], b["shots"]) + 1.0 * (a["pass"] - b["pass"]) \
        + clip(0.3 * (a["tackles"] - b["tackles"])) + clip(25 * (a["rating"] - b["rating"]))
    return int(max(-100, min(100, round(v))))


RECENT = 10          # минут для вывода «что сейчас» (пользователь 19.12.2026)


def think(frame, people, us):
    """Мысли скрипта в этом кадре: [{kind: verdict|tactic|threat|weak|next|sub, text, why, status}]."""
    i = {k: n for n, k in enumerate(F)}
    mine, their = frame["rows"][us], frame["rows"][1 - us]
    gf, ga = frame["score"][us], frame["score"][1 - us]
    m, a, b, c = frame["min"], totals(mine), totals(their), frame["control"]
    nm = lambda r: people[str(r[0])][0].split()[-1]
    out = []
    lead = "ведём" if gf > ga else "проигрываем" if gf < ga else "ничья"
    # 19.12.2026 (пользователь):
    # вывод — по последним RECENT минутам и что изменилось против предыдущих RECENT; весь матч — в пояснении
    span = lambda f0, f1: (totals(f1["rows"][us]), totals(f1["rows"][1 - us]), totals(f0["rows"][us]), totals(f0["rows"][1 - us]))
    fr = REC.get("frames") or [frame]
    at = lambda mm: next((f for f in fr if f["min"] >= mm), fr[0])
    if m > RECENT and len(fr) > 1:
        x1, y1, x0, y0 = span(at(m - RECENT), frame)
        us_sh, th_sh, us_on, th_on = x1["shots"] - x0["shots"], y1["shots"] - y0["shots"], x1["shots_on"] - x0["shots_on"], y1["shots_on"] - y0["shots_on"]
        now = 30 * ((us_on - th_on) / (us_on + th_on) if us_on + th_on else 0) + 25 * ((us_sh - th_sh) / (us_sh + th_sh) if us_sh + th_sh else 0)
        side = "мы лучше" if now >= 12 else "соперник лучше" if now <= -12 else "равно"
        trend = ""
        if m > 2 * RECENT:
            p1, q1, p0, q0 = span(at(m - 2 * RECENT), at(m - RECENT))
            was = (p1["shots"] - p0["shots"]) - (q1["shots"] - q0["shots"])
            diff = (us_sh - th_sh) - was
            trend = " — стало лучше" if diff >= 2 else " — стало хуже" if diff <= -2 else ""
        out.append({"kind": "verdict", "text": f"Последние {RECENT}′: {side}{trend}, {lead}",
                    "why": f"за {RECENT}′ удары {us_sh}:{th_sh}, в створ {us_on}:{th_on}; весь матч — удары {a['shots']}:{b['shots']}, в створ {a['shots_on']}:{b['shots_on']}, пас {a['pass']}% против {b['pass']}%"})
    else:
        side = "мы лучше" if c >= 12 else "соперник лучше" if c <= -12 else "игра равная"
        out.append({"kind": "verdict", "text": f"{side.capitalize()}, {lead}",
                    "why": f"удары {a['shots']}:{b['shots']}, в створ {a['shots_on']}:{b['shots_on']}, точность паса {a['pass']}% против {b['pass']}%"})
    if m >= 15:
        rate, theirs = a["shots_on"] / m * 90, b["shots_on"] / m * 90
        if rate < 3:
            out.append({"kind": "tactic", "text": "Атака работает слабо", "why": f"в створ {a['shots_on']} за {m}′, это {rate:.1f} за матч"})
        elif rate >= 5:
            out.append({"kind": "tactic", "text": "Атака работает", "why": f"в створ {a['shots_on']} за {m}′"})
        if theirs >= 5:
            out.append({"kind": "tactic", "text": "Оборона пропускает удары", "why": f"соперник пробил в створ {b['shots_on']} раз за {m}′"})
        elif theirs < 2:
            out.append({"kind": "tactic", "text": "Оборона держит", "why": f"соперник пробил в створ {b['shots_on']}"})
    on = lambda rows: [(n, r) for n, r in enumerate(rows) if (n < 11 or r[i["on_min"]]) and not r[i["off_min"]]]
    role = lambda n: SLOTS[n] if n < 11 else "замена"
    if m >= 10:
        danger = lambda r: 2 * r[i["shots_on"]] + r[i["shots"]] + r[i["key_passes"]] + 0.7 * r[i["runs_past"]]
        n, r = max(on(their), key=lambda x: danger(x[1]))
        if danger(r) >= 2:
            p = people[str(r[0])]
            foot = None
            if p[2] is not None and p[3] is not None and min(p[2], p[3]) <= WEAK_FOOT:
                foot = "левую" if p[2] < p[3] else "правую"
            out.append({"kind": "threat", "text": f"Опасен {p[0]} ({role(n)})" + (f": выводить на {foot} ногу" if foot else ""),
                        "why": f"ударов {r[i['shots']]}, ключевых передач {r[i['key_passes']]}, обводок {r[i['runs_past']]}"
                               + (f"; нога Л {p[2]}, П {p[3]} из 20" if p[2] is not None else ""), "status": "накрываем" if n in (REC.get("orders") or []) else "совет"})
        duel = [(r[i["tackles_won"]] / r[i["tackles_att"]], n, r) for n, r in on(their) if r[i["tackles_att"]] >= 4 and n < 11]
        if duel:
            q, n, r = min(duel, key=lambda x: x[0])
            if q <= 0.35:
                out.append({"kind": "weak", "text": f"Слабое место соперника: {people[str(r[0])][0]} ({role(n)})",
                            "why": f"выиграл {r[i['tackles_won']]} отборов из {r[i['tackles_att']]}", "status": "совет"})
    if m >= 20:
        n, r = min(((n, r) for n, r in on(mine) if n != 0), key=lambda x: (x[1][i["rating"]], x[1][i["condition"]]))
        if r[i["rating"]] <= 6:
            out.append({"kind": "weak", "text": f"У нас слабее всех {people[str(r[0])][0]} ({role(n)})", "why": f"оценка {r[i['rating']]}, сил {r[i['condition']]}%"})
        tired = [(r[i["condition"]], nm(r)) for n, r in on(mine) if n != 0 and r[i["condition"]] < 72]
        if tired:
            out.append({"kind": "sub", "text": "Устали: " + ", ".join(f"{x} {k}%" for k, x in sorted(tired)[:4]),
                        "why": "меняем, когда силы ниже 65%; с 60′ в атаке — ниже 75%, если не ведём"})
    out.append({"kind": "next", "text": plan_text(gf, ga, m, REC.get("strength") or 0.0), "why": "если игра не изменится"})
    return out


# Ступени риска: поправки к ползункам СВОЕЙ тактики (а не абсолютные числа). defensive_line: меньше — выше линия.
# 30.09: у «Attack v3» настрой уже 19 из 20 — прибавка к нему ничего не меняла (19→20), рычаги теперь ещё темп, прессинг и ширина.
# 22.12.2026 (аудит 2016): в створ по режимам — своя 49 %, «вперёд» 52 %, «сильно вперёд» 34 %, ва-банк 25 % (2015: 20 %). Темп торопит удары →
# темп мягче: «сильно вперёд» +5 → +3, ва-банк +7 → +4. Проверка в 2017 — доля в створ в этих режимах
LEVELS = {3: ("ва-банк", {"mentality": 6, "tempo": 4, "closing_down": 5, "width": 3, "defensive_line": -5}),
          2: ("сильно вперёд", {"mentality": 4, "tempo": 3, "closing_down": 3, "width": 2, "defensive_line": -2}),
          1: ("вперёд", {"mentality": 2, "tempo": 3, "closing_down": 1}),
          0: ("своя тактика", {}),
          -1: ("осторожнее", {"mentality": -2, "defensive_line": 3, "closing_down": -1}),
          -2: ("держим счёт", {"mentality": -4, "tempo": -3, "defensive_line": 5, "time_wasting": 10}),
          # 12.11 (Слоним 0:3): нас переигрывали в центре, а скрипт трижды добавлял атаку (настрой 17 → 19 → 20, линия выше) и получил ещё два.
          # «to» — не поправка, а предел: настрой не выше, линия не выше (число меньше = выше), чтобы за мячом оставались люди.
          -3: ("закрываем центр", {"to": {"mentality": (min, 11), "defensive_line": (max, 12), "width": (min, 12), "tempo": (min, 10)}})}


def sliders(base, level):
    """Ползунки ступени от тактики, с которой вышли."""
    delta = LEVELS[level][1]
    keys = {k for _, d in LEVELS.values() for k in d if k != "to"} | {k for _, d in LEVELS.values() for k in d.get("to", {})}
    out = {k: base[k] + delta.get(k, 0) for k in keys if k in base}
    for k, (f, v) in delta.get("to", {}).items():
        if k in out:
            out[k] = f(out[k], v)
    if 0 < level < 3 and "mentality" in out:         # 08.07.2007: при настрое 19–20 ударов 8,0 за 90′, при 10–12 и 16–18 — 11,2 (25 матчей) → выше TOP не лезем
        out["mentality"] = max(base["mentality"], min(out["mentality"], TOP_MENTALITY))
    try:                                              # 18.12.2026: режим дисциплины (auto/match.DISCIPLINE) — прессинг не выше своей тактики
        import match as MA
        if (MA.DISCIPLINE["on"] or MA.BRAIN.get("booked_def")) and "closing_down" in out and "closing_down" in base:
            out["closing_down"] = min(out["closing_down"], base["closing_down"])
    except Exception:
        pass
    return {k: max(1, min(20, v)) for k, v in out.items()}


TOP_MENTALITY = 17          # предел настроя для «вперёд» и «сильно вперёд»; ва-банк — только когда проигрываем в концовке
HOLD_OUT, WEAKER = 10, -5       # перевес, с которого перестаём отсиживаться; разница составов, при которой мы слабее
SURE = 15               # в стране при ничьей с 60′ мы сильнее на столько % → очко не бережём
FAVOURITE = 10          # наш состав сильнее на столько % → не отступаем, пока не 80′
FIRST_LOOK, EVERY, SETTLE = 10, 5, 10       # с какой минуты судим; как часто; сколько минут даём новой тактике сработать


def window(frames, us, back=20):
    """Как играли последние back минут: разница накопленных показателей → (контроль, наши удары, их удары)."""
    cur = frames[-1]
    old = next((f for f in frames if f["min"] >= cur["min"] - back), frames[0])
    a, b = totals(cur["rows"][us]), totals(cur["rows"][1 - us])
    if old is cur or cur["min"] <= back:
        return cur["control"], a["shots"], b["shots"]
    a0, b0 = totals(old["rows"][us]), totals(old["rows"][1 - us])
    share = lambda x, y: (x - y) / (x + y) if x + y else 0
    c = 30 * share(a["shots_on"] - a0["shots_on"], b["shots_on"] - b0["shots_on"]) + 25 * share(a["shots"] - a0["shots"], b["shots"] - b0["shots"]) \
        + 15 * share(a["key"] - a0["key"], b["key"] - b0["key"]) + 1.0 * (a["pass"] - b["pass"])
    return int(max(-100, min(100, round(c)))), a["shots"] - a0["shots"], b["shots"] - b0["shots"]


def early_test():
    """Группа проверки раннего «вперёд»: матчи лиги в нечётный день (ординал даты). Пишет REC["exp_early"].
    05.11.2008: проверка закрыта — за сезон в группе 9 матчей, 1,56 очка за матч против 2,12 у обычных; отличие касалось только
    фаворита при 0:0 до 30′, данных мало и перевеса у задержки нет → правило как было"""
    return False
    import datetime
    if "exp_early" not in REC:
        try:
            on = "HIGHEST" in str(REC.get("comp")) or "FIRST" in str(REC.get("comp"))
            REC["exp_early"] = bool(on and datetime.date.fromisoformat(str(REC.get("date"))[:10]).toordinal() % 2)
        except Exception:
            REC["exp_early"] = False
    return REC["exp_early"]


LATE = 70


def late_test():
    """Проверка с 31.10.2010: «сильно вперёд» с 45 по 70′ при −1 — в створ 3,8 : 2,2 за 90′ против 4,9 : 1,9 у «вперёд» (884 и 870 мин, перевес
    состава одинаковый, разница в пределах погрешности; data/probe/modes.py). В лиге через матч (по порядку дня: два дня так, два — так) до LATE′
    не выше «вперёд». Группа — в записи матча (exp_late); сравнение — data/probe/late_test.py."""
    import datetime
    if "exp_late" not in REC:
        try:
            on = "HIGHEST" in str(REC.get("comp"))
            stake = (getattr(sys.modules.get("match"), "STAKE", None) or {}).get("x") or {}      # 07.11.2010: нужна только победа — не опыты
            on = on and not stake.get("must_win")
            REC["exp_late"] = datetime.date.fromisoformat(str(REC.get("date"))[:10]).toordinal() // 2 % 2 if on else None
        except Exception:
            REC["exp_late"] = None
    return bool(REC["exp_late"])


def decide(m, gf, ga, level, changed_at, new_score=False, strength=0.0):
    """Пользователь 27.09
    → (ступень, почему). Ступень прежняя — значит, и причина тоже пишется."""
    fr, us, d = REC["frames"], REC["us"], gf - ga
    a, b = totals(fr[-1]["rows"][us]), totals(fr[-1]["rows"][1 - us])
    if m < FIRST_LOOK and not new_score:
        return level, f"рано судить: {m}′, удары {a['shots']}:{b['shots']}; первое решение с {FIRST_LOOK}′"
    if changed_at is not None and m - changed_at < SETTLE and not new_score:
        return level, f"меняли на {changed_at}′, даём сработать до {changed_at + SETTLE}′"
    c, ours, theirs = window(fr, us)
    how, fav = f"последние 20′: удары {ours}:{theirs}, перевес {c:+d}", strength >= FAVOURITE
    if fav and m >= 60 and (c <= -10 or theirs > ours):        # 08.05.2007: «мы сильнее на 37 %», а нас прижимали — верим полю, а не прогнозу
        fav = False
    # 04.11.2006 (597 матчей, data/probe/careful_study3.py, прижали, мы не сильнее, следующие 15′): «закрываем центр» — 40 случаев, удары 0,9:2,0,
    # в створ 0,47:0,78; «осторожнее» при ничьей — 51, 1,10:1,49, 0,45:0,45, голы 3:2; «вперёд» при отставании — 34, 1,44:1,53, 5:5.
    # Узкий строй с низкой линией мяч не возвращает → ступень −3 больше не ставим: ничья — «осторожнее» ниже, отставание — по времени
    if d < 0 and REC.get("leg1_away"):                # первый матч пары в гостях, уступаем: своя до 60′, потом «вперёд», без ва-банка
        want = 1 if m >= 60 and d >= -2 else 0
        return want, f"первый матч пары в гостях, проигрываем {gf}:{ga}: ответный дома — лишние не пропускаем; {how}"
    if d < 0 and REC.get("leg1_home"):                # первый матч пары дома, уступаем: отыгрываться «вперёд», но без ва-банка — второй их гол хуже
        want = 2 if m >= 70 else 1
        return want, f"первый матч пары дома, проигрываем {gf}:{ga}: отыгрываемся без ва-банка; {how}"
    if d < 0:
        # 20.12.2026 (разбор 2008–2013): при −1 до 45′ «вперёд» — 40 случаев, забили 49 / пропустили 25; «сильно вперёд» — 7, 2/4;
        # ва-банк при отставании 0,92:0,92 за 90′ (без чистого прироста), «сильно вперёд» 1,51:0,70. Корона 31.07.2013: «сильно» с 39′.
        # Ступени по времени: «вперёд» до 60′, «сильно вперёд» с 60′, ва-банк — только с 80′ (или −2 и хуже с 70′)
        # 23.12.2026 (аудит 2017): ва-банк при −2 и хуже с 80′ — за все сезоны 0:4 за 152 мин (Интер 0:3, «Рейнджерс» 0:3); при −1 с 80′ — 6:3.
        # Ва-банк только при −1 с 80′; при −2 — «сильно вперёд» уже с 45′
        want = 3 if d == -1 and m >= 80 else 2 if m >= 60 or (d <= -2 and m >= 45) else 1
        if want == 2 and d == -1 and m < LATE and late_test():
            return 1, f"проигрываем {gf}:{ga}: проверка — «сильно вперёд» не раньше {LATE}′; {how}"
        return want, f"проигрываем {gf}:{ga}; {how}"
    if d == 0 and REC.get("leg1_home"):               # 20.12.2026: первый матч пары дома — ничья не беда, гол на выезде беда: не выше «вперёд»
        want = 1 if (fav and m >= 20) or c >= 15 or m >= 60 else 0
        return want, f"первый матч пары дома, ничья: голы на выезде не отдаём; {how}"
    if d == 0 and fav:                                # 30.09 (Берёза, слабее на 30 %): при 1:0 отступили и пропустили, при 1:1 играли осторожно
        # 22.12.2026 (аудит 2016): ва-банк при ничьей — 4 раза, забили 0, пропустили 2 (МТЗ 1:2 на 86′, Локо Пловдив 0:1 на 90+′);
        # в ва-банке в створ 25 % ударов. При ничьей — не выше «сильно вперёд»; в гостях в еврокубке — не выше «вперёд» (очко на выезде ценно)
        want = 2 if m >= 50 else 1 if m >= 20 or c >= 15 else 0
        if REC.get("us") == 1 and "EUR" in str(REC.get("comp")) or REC.get("leg1_away"):
            want = min(want, 1)
        if want == 2 and m < LATE and late_test():
            return 1, f"ничья, мы сильнее на {strength:.0f}%: проверка — «сильно вперёд» не раньше {LATE}′; {how}"
        # 09.04.2008 (аудит 2007: 5 из 7 неудач начались с гола до 25′, трижды сразу после раннего «вперёд»; по 358 матчам ранний
        # «вперёд» при 0:0 — разница хуже, но причинность не доказана): проверка по очереди в лиге — в матчах с нечётным днём от
        # 01.01.0001 «вперёд» при 0:0 не раньше 30′. Группа пишется в запись матча (exp_early), сравнение — через полсезона
        if early_test() and want == 1 and m < 30:
            return level, f"ничья, мы сильнее на {strength:.0f}%: проверка — «вперёд» не раньше 30′; {how}"
        return want, f"ничья, а мы сильнее на {strength:.0f}%: давим; {how}"
    if d == 0 and m >= 60 and strength >= SURE and "EUR" not in str(REC.get("comp")):
        # 22.06.2011 (Динамо Брест 0:0 дома, мы сильнее на 30 %): из-за одного удара за 20 минут (0:1) с 80′ «берегли очко». Все записи матчей, ничья
        # с 75′, мы сильнее на 15 % и больше (probe/late_draw.py): «вперёд» — голы 6:0 за 51 пятиминутку, «осторожнее» — 1:1 за 20; за карьеру такая
        # осторожность при ничьей — 23 матча, 1 победа, 4 поражения. Гол нам приносит 2 очка, гол нам в ворота отнимает 1
        real = c <= -25 and theirs >= 3 and theirs > ours
        return (0, f"ничья, прижали всерьёз, но мы сильнее на {strength:.0f}%: играем своё; {how}") if real else \
               (1, f"ничья, мы сильнее на {strength:.0f}%: очка мало, идём вперёд; {how}")
    if d == 0 and m >= 75 and (c <= -10 or theirs > ours):   # 3:3 на 84′, ва-банк → 3:4 на 90′: когда прижали, очко дороже риска
        return -1, f"ничья, концовка, нас прижали: бережём очко; {how}"
    if d == 0:
        want, why = (2, "ничья, времени мало") if m >= 75 else (1, "ничья, пора забивать") if m >= 60 else (0, "ничья")
        # 24.06.2007, БАТЭ 0:0: осторожнее → вперёд → осторожнее → своя → осторожнее за один матч. По 25 матчам смена настроя
        # ударов не прибавляет (вперёд: 11,4 → 9,8 за 90′; осторожнее: 8,9 → 10,2). Отступили — стоим, пока игра не станет нашей
        ours_now = c >= HOLD_OUT and ours >= 3 and ours > theirs
        # 20.12.2026: «нас прижали — отвечаем атакой» — 5 побед, 8 ничьих, 8 поражений (38 %; без него 17 %) → убрано: держим свою
        if level == -1 and not new_score and not ours_now and (m < 60 or c <= -25):
            return -1, f"держимся осторожно: игра ещё не наша; {how}"
        if c <= -25:
            return (min(want, -1) if m < 60 else min(want, 0)), f"нас прижали; {how}"
        if c >= 25 and m >= 15:
            return max(want, 1), f"мы лучше, дожимаем; {how}"
        if m >= 25 and ours <= 1 and (strength > WEAKER or m >= 60):      # слабее соперника — сами не раскрываемся раньше 60′
            return max(want, 1), f"почти не бьём; {how}"
        return want, f"{why}; {how}"
    if d == 1 and fav:
        return (-1 if m >= 82 else 0), f"ведём, мы сильнее на {strength:.0f}%: {'удерживаем концовку' if m >= 82 else 'не отступаем, нужен второй'}; {how}"
    if d == 1:
        # 20.12.2026 (разбор 2011–2013): «держим счёт» при +1 — 19 раз, улучшили 0, упустили 4; «осторожнее» — 23, упустили 8; своя
        # («не отступаем, нужен второй») — 27 побед, 5 ничьих, 0 поражений → отступаем, только если нас реально прижали
        pressed_now = c <= -25 or theirs > ours + 1
        # 02.09.2006 (разбор всех записанных матчей, data/probe/lead_study2.py, с 65′, строгий порядок событий): «держим счёт» пропускает больше,
        # чем «осторожнее»: при +1 — 5 за 354 мин против 16 за 1 081, при +2 — 7 за 319 против 14 за 1 893; когда прижали — 5 за 237 против
        # 2 за 378. Замедление и низкая линия отдают мяч → ступень −2 при ведении больше не ставим
        if m >= 65 and pressed_now:
            return -1, f"ведём в один мяч, нас прижали; {how}"
        return 0, f"ведём, своя тактика: не отступаем; {how}"
    if d == 2 and m >= 75 and (c <= -10 or theirs > ours):   # 3:1 на 75′, удары 4:4, перевес −20 → 3:4
        return -1, f"ведём {gf}:{ga}, концовка, нас прижали; {how}"
    # 23.12.2026 (аудит 2017): при +2 «своя» за все сезоны 2,38:0,79 против «осторожнее» 1,62:0,46 (БАТЭ дома 3:1 → 3:3 после отступления
    # без давления) → при +2 отступаем с 65′ только под давлением
    if d == 2:
        pressed2 = c <= -10 or theirs > ours
        return (-1 if m >= 65 and pressed2 else 0), f"ведём {gf}:{ga}" + (", нас прижали" if m >= 65 and pressed2 else ", своя тактика") + f"; {how}"
    return (-1 if m >= 65 else 0), f"ведём {gf}:{ga}; {how}"


def sub_reason(row, role, m, lead, team_avg, used, fresh=False):
    """Менять ли игрока и почему. Пользователь 27.09."""
    rt, cond = row["rating"], row["condition"]
    limit = 1 if m < 45 else 2 if m < 70 else 3               # замену на травму бережём до 70′
    if role == "GK" or used >= limit or fresh:        # 30.09: вышедшего на 75′ Корчагина сменили на 80′ — новичку дают 15 минут
        return None
    if cond < 65:
        return f"сил {cond}%"
    if m >= 58 and lead < 0 and role in ("DR", "DL", "DC") and rt > 5:      # 20.06.2007, Витебск 0:1: третью замену отдали защитнику с оценкой 6 — бережём её для атаки
        return None
    # 01.10.2009: Хорнби (сильнейший после Токалы) снят на 15′ за «5» — оценка за четверть часа ещё шум: кто с «5» на 10–20′ доигрывал, кончал
    # на 5,9 (38 % — на 7+), с «5» на 21–34′ — 5,7 (22 %), на 35–48′ — 5,2 (3 %) (probe/early_rating.py) → раньше 25′ не меняем
    if m >= 25 and 0 < rt <= 5:
        return f"играет на {rt}"
    # 27.08.2007: за «6» на 38–47′ сняли Сечака (сила 13,4) и Кокшарова. По 36 матчам оставшиеся с «6» доигрывают на 6,8
    # (31 из 49 прибавили), сменщики — на 6,7, перевес по ударам не растёт → раньше 60′ за «6» не меняем
    # 11.08.2013 (probe/six.py, 347 матчей, 4 484 игрока): «6» против «7» на 60′ дальше ничего не значит — действий −0,01 ± 0,12 из 3,35; 51 замена
    # «за шестёрку» с 2011 года стоила в среднем 6 пунктов уровня (Атуи 172 → Хачаторян). Повод теперь — не оценка, а сменщик не слабее (match.FRESH)
    if lead < 0 and (row.get("shots") or 0) >= 3 and cond >= 70:        # 20.12.2026: Перич (5 ударов, 3 в створ) снят на 75′ при 0:1 — бьющих не снимаем
        return None
    if m >= 45 and lead < 0 and role in ("MR", "ML", "FC") and 0 < rt <= 6 and not (row["shots"] or row["key_passes"] or row["goals"]):
        return f"проигрываем, а он за {m}′ без ударов и ключевых передач"          # 12.11: первая замена — только на 68′ при 0:3
    # холостой прогон Слонима (16.12): все на «6», и первая замена опять вышла бы на 68′ → при отставании хотя бы одна к 55′, при −2 две
    if m >= 55 and lead < 0 and used < min(2, -lead) and role in ("MR", "ML", "MC", "FC") and rt <= team_avg + 0.5 and not row["goals"]:
        return f"проигрываем, к {m}′ замен {used}: нужны свежие силы, оценка {rt}"
    if m >= 62 and lead < 0 and role in ("MR", "ML", "MC", "FC") and not row["goals"] and cond < 90:          # 17.06.2007: проиграли 1:2 и не использовали третью замену
        return f"проигрываем на {m}′: свежий в атаку, у него сил {cond}%"
    if m >= 60 and lead <= 0 and role in ("MR", "ML", "MC", "FC") and cond < 75:
        return f"нужны свежие силы в атаке, у него {cond}%"
    if m >= 60 and lead <= 0 and cond < 90 and not row["goals"]:
        return f"ничья на {m}′: свежий не слабее, у него сил {cond}%" if lead == 0 else f"проигрываем на {m}′: свежий не слабее, у него сил {cond}%"
    return None


def personal_talk(rows, lead, final, morale):
    """Кому что сказать лично (пользователь 17.12.2026).
    rows — [(id, оценка, минут на поле, возраст)], morale — {id: 1..20}. Остальным — общие слова команде. → {id: (слово, почему)}"""
    played = [r for r in rows if r[1] > 0 and r[2] >= 20]
    avg = sum(r[1] for r in played) / max(1, len(played))
    out = {}
    for u, rate, _, age in sorted(played, key=lambda r: -abs(r[1] - avg)):
        low = morale.get(u, 12) <= 7
        if rate >= 8 and rate >= avg + 0.5:                       # выделился: в перерыве хвалим спокойнее, чтобы не расслабился
            out[u] = ("в восторге" if final else "доволен", f"оценка {rate}")
        elif rate <= 5:
            if not final and (low or age <= 18):                  # упал духом или совсем юный — ругать хуже, чем поддержать
                out[u] = ("верю в тебя", f"оценка {rate}, но {'мораль низкая' if low else 'всего ' + str(age)}")
            elif not low and not final:
                out[u] = ("разочарован", f"оценка {rate}")
        elif rate >= 7 and lead < 0 and not final:                # команда провалилась, он — нет
            # 17.06.2009, замер по morale_track: после поражения сыгравшие без разговора −1,8 за матч; «доволен» −2,5 (71),
            # «разочарован» −6,4 (5; Ботвиньев 11 → 1 после 0:1 с Даридой). После матча — только «в восторге»
            out[u] = ("доволен", f"оценка {rate} при счёте не в нашу пользу")
        elif not final and lead <= 0 and low:
            out[u] = ("верю в тебя", "мораль низкая")
    return dict(list(out.items())[:5])                            # отдельные слова ценны, пока их не получают все


def card_risk(row, role, m, hot, booked):
    """Риск второй жёлтой за остаток матча, 0..10: фолы, место (защита и центр фолят чаще), грубость, сколько ещё играть, сколько наших уже с карточками."""
    return (1.0 + 0.9 * row.get("fouls", 0) + (1.0 if role in ("DC", "DR", "DL", "MC") else 0) + max(0, hot - 11) * 0.25 + 0.4 * (booked - 1)) * (0.5 + max(0, 90 - m) / 90)


def card_reason(row, role, m, lead, used, hot, booked):
    """Менять ли игрока с жёлтой. Не всегда: одну замену до 65′ и последнюю до 75′ бережём на травму; при отставании — только при явной опасности."""
    risk = card_risk(row, role, m, hot, booked)
    # 16.04.2013 (Туна сняли на 40′ за одну жёлтую; probe/second_yellow.py): из 195 получивших жёлтую вторую получили 2 — 1,5 % за 45 минут, а в
    # меньшинстве теряем 0,46 гола → риск стоит ≈0,01 гола, замена дороже: 7 из 11 таких замен с 2012 года были на 40-х минутах. До 60′ не меняем
    limit = 0 if m < 60 else 1 if m < 65 else 2 if m < 75 else 3
    if used >= limit or m >= 84:
        return None
    if risk >= (3.2 if lead >= 0 else 4.2):
        return f"жёлтая и фолов {row.get('fouls', 0)}: рискует удалением ({risk:.1f})"
    return None


FOOT_WEAK, CLOSE, MARK = 0x200, 8, 2            # флаги игры (auto/tactics.OPP)
EASY_TACKLE = 0x20                               # tactics.OPP["tackle_easy"]: против него отбираем аккуратно
MAX_ORDERS = 3


def orders():
    """Кого из соперников накрывать (пользователь 27.09).
    → {место в заявке: (флаги, имя, что делаем, почему)}: до трёх опасных; слабая нога — если она ≤ 10 из 20."""
    fr, us, i = REC["frames"][-1], REC["us"], {k: n for n, k in enumerate(F)}
    rows, out = fr["rows"][1 - us], []
    m0 = fr["min"] < FIRST_LOOK
    lv = sorted((REC["people"][str(r[0])][1] or 0 for n, r in enumerate(rows) if 5 <= n < 11), reverse=True)
    best = lv[1] if len(lv) > 1 else 999
    for n, r in enumerate(rows):
        if n == 0 or r[i["off_min"]] or (n >= 11 and not r[i["on_min"]]):
            continue
        p, role = REC["people"][str(r[0])], SLOTS[n] if n < 11 else "замена"
        base = {"FC": 2, "MR": 1.5, "ML": 1.5, "MC": 1.5}.get(role, 0.5 if role == "замена" else 0)
        danger = base + 2 * r[i["shots_on"]] + r[i["shots"]] + r[i["key_passes"]] + 0.7 * r[i["runs_past"]] + 3 * r[i["goals"]]
        if not base or danger < 1.5:
            continue
        if m0 and p[1] and p[1] >= best:             # до первых ударов судим по уровню: два самых сильных в атаке
            danger += 1
        weak = p[2] is not None and p[3] is not None and min(p[2], p[3]) <= 10
        flags, what = (FOOT_WEAK if weak else 0), (["на слабую ногу"] if weak else [])
        if danger >= 3:
            flags, what = flags | CLOSE, what + ["прессинг"]
        if danger >= 4 and role == "FC":
            flags, what = flags | MARK, what + ["плотная опека"]
        if flags & (CLOSE | MARK):                    # 18.12.2026 (пользователь): 19.04, 26.04, 06.05.2011 — прямые
            flags, what = flags | EASY_TACKLE, what + ["мягкий отбор"]   # красные на 36–39′ через 5–20 минут после «прессинг, плотная опека»
        if flags:
            out.append((danger, n, flags, p[0], ", ".join(what), f"{role}: ударов {r[i['shots']]}, ключевых {r[i['key_passes']]}, обводок {r[i['runs_past']]}"
                        + (f"; нога Л {p[2]}, П {p[3]}" if weak else "")))
    out.sort(key=lambda x: -x[0])
    return {n: (f, name, what, why) for _, n, f, name, what, why in out[:MAX_ORDERS]}


KNOCK = 8
HIT_AT, HEAL = {}, 4      # {id: минута последнего удара} — заполняет knocked(); столько минут даём прийти в себя


def dazed(minute):
    """Кого ударили только что. 18.10.2009, Гродно: у Кольбика силы 100 → 52 % на 41′, вратаря сразу сняли, а к 44′ было уже 72 %; в концовке
    замен не осталось. По 697 матчам за 4 минуты возвращается четверть потерянного, в лучшей четверти случаев — почти половина
    (probe/knock_back.py) → без крестика решаем через HEAL минут, по силам, которые остались."""
    knocked()
    return {n for n, m in HIT_AT.items() if 0 <= minute - m < HEAL}


def knocked():
    """Подбитые: {id: (было, стало)}. 03.07.2007 Чудук: силы 77 → 60 % за пять минут, остальные теряли по 1–2; меняли только на следующей
    плановой проверке. Удар — потеря за один кадр на KNOCK больше, чем у команды в среднем; помним до конца матча, пока он на поле."""
    fr, us, i = REC.get("frames") or [], REC.get("us", 0), {k: n for n, k in enumerate(F)}
    out = {}
    HIT_AT.clear()
    for a, b in zip(fr, fr[1:]):
        old = {r[0]: r for r in a["rows"][us]}
        loss = {r[0]: old[r[0]][i["condition"]] - r[i["condition"]] for k, r in enumerate(b["rows"][us])
                if r[0] in old and not r[i["off_min"]] and (k < 11 or old[r[0]][i["on_min"]])}
        if len(loss) < 8:
            continue
        usual = sorted(loss.values())[len(loss) // 2]
        new = {n: (old[n][i["condition"]], old[n][i["condition"]] - v) for n, v in loss.items() if v - max(0, usual) >= KNOCK}
        out.update(new)
        HIT_AT.update({n: b["min"] for n in new})
    gone = {r[0] for r in fr[-1]["rows"][us] if r[i["off_min"]]} if fr else set()
    return {n: v for n, v in out.items() if n not in gone}


def newcomers():
    """Вышедшие у соперника на замену: [(uid, место в заявке, имя, роль ушедшего, кого сменил, указание или None)].
    Указание: слабая нога ≤ 10 — на неё; уровень не ниже второго в их атаке — прессинг; только для игроков атаки и центра."""
    if not REC.get("frames"):
        return []
    rows, i = REC["frames"][-1]["rows"][1 - REC["us"]], {k: n for n, k in enumerate(F)}
    lv = sorted((REC["people"][str(r[0])][1] or 0 for n, r in enumerate(rows) if 5 <= n < 11), reverse=True)
    best = lv[1] if len(lv) > 1 else 999
    out, gone = [], [(r[i["off_min"]], n, r) for n, r in enumerate(rows) if r[i["off_min"]]]
    for n, r in enumerate(rows):
        if n < 11 or not r[i["on_min"]] or r[i["off_min"]]:
            continue
        left = min(gone, key=lambda g: abs(g[0] - r[i["on_min"]]), default=None)      # кто ушёл в ту же минуту
        if left:
            gone.remove(left)
        role = SLOTS[left[1]] if left and left[1] < 11 else "замена"
        p = REC["people"][str(r[0])]
        weak = p[2] is not None and p[3] is not None and min(p[2], p[3]) <= 10
        order = None
        if role in ("FC", "MR", "ML", "MC", "замена"):
            flags, what = (FOOT_WEAK if weak else 0), (["на слабую ногу"] if weak else [])
            if (p[1] or 0) >= best:
                flags, what = flags | CLOSE | EASY_TACKLE, what + ["прессинг", "мягкий отбор"]      # 18.12.2026: без грубых подкатов
            if flags:
                order = (flags, p[0], ", ".join(what), f"вышел на замену ({role}), уровень {p[1]}" + (f"; нога Л {p[2]}, П {p[3]}" if weak else ""))
        out.append((r[0], n, p[0], role, REC["people"][str(left[2][0])][0] if left else "?", order))
    return out


def check(minute, text, why, changed):
    """Запись проверки: что решил и почему — в том числе «не меняем»."""
    if REC.get("live"):
        REC.setdefault("checks", []).append({"min": minute, "text": text, "why": why, "changed": bool(changed)})
        save()


def plan_text(gf, ga, m, strength=0.0):
    d = gf - ga
    if strength >= FAVOURITE and -1 <= d <= 1:         # те же пороги, что в decide() для фаворита
        if d < 0:
            return "Дальше: " + ("ва-банк до конца" if m >= 80 else "с 80′ ва-банк" if m >= 60 else "с 60′ сильно вперёд, с 80′ ва-банк")
        if d == 0:
            return "Дальше: " + ("идём вперёд до конца, очко не бережём" if m >= 50 else "с 50′ сильно вперёд, очко не бережём")
        return "Дальше: " + ("удерживаем концовку" if m >= 82 else "ищем второй гол, беречь счёт начнём с 82′")
    if d < 0:
        return "Дальше: " + ("ва-банк до конца" if m >= 75 else "с 75′ ва-банк" if m >= 55 else "с 55′ сильно вперёд, с 75′ ва-банк")
    if d == 0:
        return "Дальше: " + ("сильно вперёд до конца" if m >= 75 else "с 75′ сильно вперёд" if m >= 60 else "с 60′ идём вперёд, раньше — если мы лучше или не бьём")
    if d == 1:
        return "Дальше: " + ("держим счёт" if m >= 80 else "с 80′ только держим счёт" if m >= 65 else "с 65′ осторожнее, раньше — если нас прижмут")
    return "Дальше: " + ("бережём силы" if m >= 65 else "с 65′ бережём силы и даём время запасным")


def start(board, date, tactic=None):
    REC.clear()
    REC.update({"date": str(date), "home": board[0], "away": board[1], "us": 0 if board[0] == OUR else 1, "tactic": tactic, "live": True,
                "fields": F, "slots": SLOTS, "people": {}, "frames": [], "actions": [], "checks": [], "t0": time.time()})
    try:                                              # 19.12.2026: турнир в записи матча (пульт «Мы по сезонам»: еврокубки по годам)
        import fixtures as FX
        fx = next((x for x in FX.fixtures() if x["date"] == str(date)), None)
        REC["comp"] = fx["comp"] if fx else None
        # 20.12.2026 (разбор: Спортинг 10.08.2011, дома 2:2 — два гола на выезде решили пару): первый матч пары дома — отмечаем,
        # чтобы decide не отдавал голы на выезде (ва-банк при ничьей в концовке)
        import prep
        first = prep.is_first_leg(fx, FX.fixtures())
        if first and fx.get("home"):
            REC["leg1_home"] = True
        # 21.12.2026 (Рейнджерс 06.08.2014, в гостях 0:4): «вперёд» с 5′ при 0:1, ва-банк на 77′ при 0:4 — в первом матче пары на выезде
        # каждый лишний пропущенный хуже незабитого: ответный дома
        if first and not fx.get("home"):
            REC["leg1_away"] = True
    except Exception:
        pass


def record(board, stats, date, tactic=None, strength=None):
    """Один кадр. Вызывается из цикла матча; ошибка записи матч не трогает."""
    if not stats or not board:
        return
    if not REC and LIVE.exists():                     # прогон перезапустили посреди матча — продолжаем ту же запись
        try:
            old = json.loads(LIVE.read_text(encoding="utf-8"))
            if old.get("live") and (old["home"], old["away"], old["date"]) == (board[0], board[1], str(date)):
                REC.update(old)
        except (OSError, ValueError, KeyError):
            pass
    replay = REC.get("frames") and int(board[4].split(":")[0]) < 3 and REC["frames"][-1]["min"] > 3      # матч начат заново после зависания (11.08.2007)
    if replay or REC.get("home") != board[0] or REC.get("away") != board[1] or REC.get("date") != str(date) or not REC.get("live"):
        start(board, date, tactic)
    if not REC["people"]:
        REC["people"] = cast(stats)
    REC["tactic"] = tactic or REC["tactic"]
    REC["strength"] = strength if strength is not None else REC.get("strength")
    mm, ss = (int(x) for x in board[4].split(":"))
    if REC["frames"] and mm < REC["frames"][-1]["min"] <= 60 and mm >= 45:      # второй тайм начался с 45:00 после 45+3
        for f in REC["frames"]:
            f["min"] = min(f["min"], 45)
    fr = {"min": mm, "clock": board[4], "score": [board[2], board[3]], "rows": rows_of(stats)}
    us = REC["us"]
    fr["control"] = control(totals(fr["rows"][us]), totals(fr["rows"][1 - us]))
    fr["think"] = think(fr, REC["people"], us)
    if REC["frames"] and REC["frames"][-1]["clock"] == fr["clock"]:
        REC["frames"][-1] = fr
    else:
        REC["frames"].append(fr)
    save()


def action(text, why="", minute=None, kind="tactic"):
    """Что скрипт сделал: ляжет на ползунок отметкой."""
    if REC.get("live"):
        m = minute if minute is not None else (REC["frames"][-1]["min"] if REC["frames"] else 0)
        REC["actions"].append({"min": m, "kind": kind, "text": text, "why": why})
        save()


def finish(board=None):
    if not REC.get("live"):
        return
    if board and REC["frames"]:
        REC["frames"][-1]["score"] = [board[2], board[3]]
    REC["live"] = False
    save()
    ARCHIVE.mkdir(exist_ok=True)
    json.dump(REC, open(ARCHIVE / f"{REC['date']}.json", "w", encoding="utf-8"), ensure_ascii=False)


def final(home, away, hg, ag, date):
    """Итог из календаря игры (18.10, Сморгонь: запись кончилась на 88:57 при 2:2, третий гол — в добавленное время; пользователь). Счёт другой → добавляем последний кадр 90′+."""
    try:
        d = json.loads(LIVE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    if (d.get("home"), d.get("away"), d.get("date")) != (home, away, str(date)) or not d.get("frames"):
        return False
    last = d["frames"][-1]
    if last["score"] != [hg, ag] or last["min"] < 90:
        fr = json.loads(json.dumps(last))
        us = d["us"]
        gf, ga = (hg, ag) if us == 0 else (ag, hg)
        late = last["score"] != [hg, ag]
        fr.update(min=90, clock="90:00+", score=[hg, ag])
        word = "Победа" if gf > ga else "Поражение" if gf < ga else "Ничья"
        fr["think"] = [{"kind": "verdict", "text": f"{word} {gf}:{ga}", "why": "последний гол — в самом конце, статистика снята до него" if late else "финальный свисток"}] \
            + [t for t in fr["think"] if t["kind"] not in ("verdict", "next")]
        d["frames"].append(fr)
    d["live"] = False
    REC.clear()
    REC.update(d)
    save()
    ARCHIVE.mkdir(exist_ok=True)
    json.dump(d, open(ARCHIVE / f"{d['date']}.json", "w", encoding="utf-8"), ensure_ascii=False)
    return True


def save():
    tmp = LIVE.with_suffix(".tmp")
    tmp.write_text(json.dumps(REC, ensure_ascii=False), encoding="utf-8")
    for _ in range(5):                                # пульт может читать файл в этот миг
        try:
            tmp.replace(LIVE)
            return
        except PermissionError:
            time.sleep(0.05)


if __name__ == "__main__":
    # последний матч из снимка на 89′ (до 27.09 записи по ходу не было): один кадр
    sys.stdout.reconfigure(encoding="utf-8")
    d = json.load(open(DATA / "match_players_last.json", encoding="utf-8"))
    m = [json.loads(x) for x in open(DATA / "matches.jsonl", encoding="utf-8")][-1]
    b = m["board"]
    start(b, m["date"])
    record([b[0], b[1], b[2], b[3], d["clock"]], d["teams"], m["date"])
    REC["note"] = "В этом матче скрипт ничего не менял: тактика стояла весь матч, замен не было. С 28.09 он решает каждые 5 минут."
    finish()
    for t in REC["frames"][-1]["think"]:
        print(t["kind"], "|", t["text"], "|", t["why"], "|", t.get("status", ""))
    print("контроль", REC["frames"][-1]["control"], totals(REC["frames"][-1]["rows"][REC["us"]]))
