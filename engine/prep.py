"""Подготовка к сопернику (пользователь 12.11.2006).
  python prep.py "Kommunalnik Slonim" away   → прогноз голов, сила на этот матч и тактика

Почему не один уровень состава: по Первой лиге 2006 (25 туров) он объясняет разницу мячей слабо (корреляция 0,46; наклон 0,41 гола за матч на
1 пункт CA/10), а дома забивают 1,75 против 0,99 в гостях. Слоним: состав 12-й из 14, а дома 24:15 за 12 матчей — при «мы сильнее на 32 %»
скрипт вышел открыто и к 50′ горел 0:2.
Прогноз = смесь двух оценок разницы мячей: по таблице (атака × оборона с учётом поля, притянуты к среднему) и по уровню состава + поле.
Вес таблицы n/(n+8): в начале сезона верим уровню, к концу — результатам.
С 16.12 основной путь — by_results: все сыгранные матчи лиги (results.py) и числа, проверенные forecast_fit.py на 364 матчах; расчёт по
таблице остался запасным (кубок, клуб из другой лиги)."""
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "fmhook"), str(HERE.parent / "auto")]
DATA = HERE.parent / "data"
SLOPE, HOME_ADV, SHRINK = 0.30, 0.37, 16          # гол на 1 CA/10; преимущество поля, гола; матчей «среднего» клуба в оценке
EARLY, GOALS = 8, 2.6                             # туров, после которых таблице верим наполовину; голов за матч в среднем по лиге
US = "Baranovichi"


def rates(row, venue, avg_for, avg_against):
    """(атака, оборона) клуба на этом поле относительно средних лиги; мало матчей → ближе к 1."""
    b = row[venue]
    n = b["p"] + SHRINK
    return (b["gf"] + SHRINK * avg_for) / n / avg_for, (b["ga"] + SHRINK * avg_against) / n / avg_against


def forecast(rows, opp, home, ca_us=0.0, ca_them=0.0):
    """→ {"us": голы наши, "them": голы их, "diff": разница, "eff": сила на матч в % (10 = полгола)}."""
    by = {r["club"]: r for r in rows}
    games = sum(r["home"]["p"] for r in rows) or 1
    h = sum(r["home"]["gf"] for r in rows) / games or 1.5
    a = sum(r["away"]["gf"] for r in rows) / (sum(r["away"]["p"] for r in rows) or 1) or 1.0
    level = (SLOPE * (ca_us - ca_them) / 10 if ca_us and ca_them else 0.0) + (HOME_ADV if home else -HOME_ADV)
    me, he = by.get(US), by.get(opp)
    if not me or not he:                             # кубок, другой дивизион: только уровень и поле
        return {"us": None, "them": None, "table": None, "level": round(level, 2), "diff": round(level, 2), "eff": round(20 * level)}
    if home:
        (ua, ud), (ta, td) = rates(me, "home", h, a), rates(he, "away", a, h)
        us, them = h * ua * td, a * ta * ud
    else:
        (ua, ud), (ta, td) = rates(me, "away", a, h), rates(he, "home", h, a)
        us, them = a * ua * td, h * ta * ud
    n = min(me["p"], he["p"])
    w = n / (n + 8)
    d = w * (us - them) + (1 - w) * level
    return {"us": round(us, 2), "them": round(them, 2), "table": round(us - them, 2), "level": round(level, 2), "diff": round(d, 2), "eff": round(20 * d)}


# 21.12.2026: перевес состава в %, см. prepare. 12.11.2006 (разбор сезона, 593 матча, data/probe/tactic_all.py): в гостях при перевесе 15–30 %
# HOME Attack 2,10 очка за матч (52), AWAY Balanced 1,00 (6); около 12 % по tactic_learn лучше AWAY Balanced (+0,08 против −0,41 гола) → порог 20 → 16.
# Дома при равных (−5…5 %) HOME Attack 2,60 (10), удары +3,5; HOME Balanced 2,09 (23), +1,6 → дома от −5 % атакуем
AWAY_ATTACK_DCA, AWAY_NO_COUNTER, HOME_ATTACK_DCA = 16, 10, -5


def choose(home, f):
    """Тактика по прогнозу: атака — только когда ждём явного перевеса, а не просто «состав сильнее»."""
    d = f["diff"]
    if home:
        return "HOME Attack" if d >= 0.5 else "HOME Balanced" if d >= -0.6 else "HOME Defence"
    return "HOME Attack" if d >= 0.7 else "AWAY Balanced" if d >= -0.4 else "AWAY Counter"


def why(opp, home, f, rows, dca):
    r = next((x for x in rows if x["club"] == opp), None)
    v = r and r["away" if home else "home"]
    txt = f"{'дома' if home else 'в гостях'} против {opp}: "
    if f["us"] is not None:
        txt += f"ждём {f['us']:.1f}:{f['them']:.1f}, "
    txt += f"состав {dca:+.0f}%, разница {f['diff']:+.1f} гола"
    return txt + (f"; соперник {'в гостях' if home else 'дома'} {v['gf']}:{v['ga']} за {v['p']}" if v else "")


def by_results(opp, home, lv):
    """Прогноз по всем результатам сезона (RESULT) с числами, проверенными forecast_fit. None — клубы не из одной лиги."""
    import forecast_fit as X
    import results
    L = results.results()
    year = max((x["date"] for x in L), default="")[:4]
    mine = [x for x in L if x["date"][:4] == year and US in (x["home"], x["away"])]
    if not mine:
        return None
    L = [x for x in L if x["date"][:4] == year and x["comp"] == mine[-1]["comp"]]
    if not any(opp in (x["home"], x["away"]) for x in L):
        return None
    p = DATA / "forecast_fit.json"
    fit = json.load(open(p, encoding="utf-8")) if p.exists() else None
    if not fit or abs(len(results.results()) - fit["matches"]) >= 56:       # четыре тура двух лиг — подобрать числа заново
        fit = X.run()[0]
    h, a = (US, opp) if home else (opp, US)
    u, t = X.expect(X.table(L, fit["par"]), lv, h, a, fit["par"])
    w, d, l = X.poisson_out(u, t)
    us, them, win, lose = (u, t, w, l) if home else (t, u, l, w)
    # 08.05.2007 (Гомель 3:4): после четырёх туров таблица давала «+1,9 гола», а состав соперника был сильнее на 15 % → таблице верим постепенно
    n = min(sum(c in (x["home"], x["away"]) for x in L) for c in (US, opp))
    w_t = n / (n + EARLY)
    level = (SLOPE * (lv[US] - lv[opp]) if lv.get(US) and lv.get(opp) else 0.0) + (HOME_ADV if home else -HOME_ADV)
    diff = w_t * (us - them) + (1 - w_t) * level
    mid = (us + them) / 2 if n >= 6 else (w_t * (us + them) + (1 - w_t) * GOALS) / 2
    us, them = max(0.3, mid + diff / 2), max(0.3, mid - diff / 2)
    win, d, lose = X.poisson_out(us, them)
    return {"us": round(us, 2), "them": round(them, 2), "table": round(u - t if home else t - u, 2), "level": round(level, 2), "diff": round(us - them, 2), "games": n,
            "eff": round(20 * (us - them)), "win": round(win, 2), "draw": round(d, 2), "lose": round(lose, 2)}


STEPS = {True: ("HOME Defence", "HOME Balanced", "HOME Attack"), False: ("AWAY Counter", "AWAY Balanced", "AWAY Attack")}
TIES = DATA / "cup_ties.json"


_GROUP = {}


def same_group(day, team):
    """Соперник — из нашей группы еврокубка? 18.07.2010: в группе ЛЧ с одним клубом играют дважды за две недели, и второй матч считался бы
    ответным матчем пары (счёт по сумме, другая тактика)."""
    if _GROUP.get("d") != day:
        import stakes
        g = stakes.group()
        _GROUP.update(d=day, teams=set(g[2]) if g else set())
    return bool(team) and int(team, 16) in _GROUP["teams"]


def first_leg(opp, home):
    """Ответный кубковый матч (пользователь 04.10.2007): с чем мы в него идём.
    Запоминаем каждую кубковую игру; есть игра с тем же клубом на другом поле не старше 45 дней → (наши голы, их голы, дата)."""
    import datetime
    import export_state as E
    import fixtures as FX
    import fmmem as M
    day = E.fm_date_to_iso(M.u32(E.CURRENT_DATE))
    f = next((x for x in FX.fixtures() if x["date"] == day), None)
    # 19.12.2026 (пользователь): еврокубки (EUR_CHAMPIONS_LEAGUE…) в не попадали —
    # ответный матч ЛЧ шёл без учёта первого (Викинг, Спортинг)
    if not f or not ("CUP" in f["comp"] or f["comp"].startswith("EUR_")):
        return None
    if f["comp"].startswith("EUR_") and same_group(day, f.get("opp_team")):
        return None
    ties = json.load(open(TIES, encoding="utf-8")) if TIES.exists() else []
    ago = lambda d: (datetime.date.fromisoformat(day) - datetime.date.fromisoformat(d)).days
    was = next((t for t in reversed(ties) if t["opp"] == opp and t["home"] != bool(home) and 0 < ago(t["date"]) <= 45), None)
    if not any(t["date"] == day for t in ties):
        json.dump(ties + [{"date": day, "opp": opp, "home": bool(home), "comp": f["comp"]}], open(TIES, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    if not was:                                       # первый матч не записан в ties (так было с еврокубками) — ищем запись матча
        for k in range(1, 46):
            d0 = (datetime.date.fromisoformat(day) - datetime.timedelta(days=k)).isoformat()
            r = DATA / "match_live" / f"{d0}.json"
            if r.exists():
                m = json.load(open(r, encoding="utf-8"))
                # 18.04.2012, Кубок, «Локомотив» Витебск: первым матчем пары посчитали товарищеский 31.03 (1:1 дома) → настоящий первый матч в гостях
                # шёл как ответный: при 1:1 «сильно вперёд», на 85′ ва-банк вместо осторожности. Только тот же турнир и другое поле
                if m.get("comp") != f["comp"] or (m.get("us") == 0) == bool(home):
                    continue
                if opp in (m.get("home"), m.get("away")) or any(opp.startswith(x) or x.startswith(opp) for x in (m.get("home") or "", m.get("away") or "") if x and x != "Baranovichi"):
                    was = {"date": d0}
                    break
    rec = DATA / "match_live" / f"{was['date']}.json" if was else None
    if not rec or not rec.exists():
        return None
    m = json.load(open(rec, encoding="utf-8"))
    sc = m["frames"][-1]["score"]
    return sc[m["us"]], sc[1 - m["us"]], was["date"]


def is_first_leg(fx, fixtures):
    """Матч fx — первый в двухматчевой паре (любой кубок): тот же соперник в том же турнире ждёт нас позже на другом поле, а первого матча ещё не было.
    18.04.2012: признак ставили только еврокубкам — в Кубке страны при 1:2 в гостях на 85′ пошли ва-банк. Группа (там тоже дважды) — не пара."""
    if not fx or not ("CUP" in fx["comp"] or fx["comp"].startswith("EUR_")):
        return False
    if fx["comp"].startswith("EUR_") and same_group(str(fx["date"])[:10], fx.get("opp_team")):
        return False
    later = any(y["opponent"] == fx["opponent"] and y["comp"] == fx["comp"] and bool(y["home"]) != bool(fx["home"]) and str(y["date"]) > str(fx["date"]) for y in fixtures)
    return later and first_leg(fx["opponent"], bool(fx["home"])) is None


def _leg_res(leg, home, s, c):
    """Сегодня мы s, они c → 1 проходим, −1 они, 0 доп. время (голы на выезде решают при равной сумме)."""
    g, t = leg[0], leg[1]
    us, them = g + s, t + c
    if us != them:
        return 1 if us > them else -1
    ours_away, their_away = (g, c) if home else (s, t)
    return (ours_away > their_away) - (ours_away < their_away)


def leg_need(leg, home):
    """18.12.2026 (пользователь): что нужно сегодня по сумме двух матчей — явно,
    словами. Голы на выезде решают при равной сумме (так же считает match.goals_for_plan). Перебор счёта сегодня."""
    g, t = leg[0], leg[1]

    def res(s, c):                                    # сегодня мы s, они c → 1 проходим, −1 они, 0 доп. время
        us, them = g + s, t + c
        if us != them:
            return 1 if us > them else -1
        ours_away, their_away = (g, c) if home else (s, t)
        return (ours_away > their_away) - (ours_away < their_away)
    word = {1: "проходим", 0: "доп. время", -1: "вылетаем"}
    win = next((d for d in range(1, 6) if all(res(c + d, c) == 1 for c in range(4))), None)
    draws = ", ".join(f"{c}:{c} — {word[res(c, c)]}" for c in range(3))
    loss = ", ".join(f"{c}:{c + 1} — {word[res(c, c + 1)]}" for c in range(2))
    near = "" if win == 1 else "; " + ", ".join(f"{c + 1}:{c} — {word[res(c + 1, c)]}" for c in range(2))
    return f"по сумме {g}:{t}; сегодня: победа " + (f"в {win} мяч{'а' if 1 < win < 5 else '' if win == 1 else 'ей'} и больше — проходим" if win else "мало") + f"{near}; {draws}; {loss}"


def with_leg(plan, home, leg, dca=None):
    """Тактика на ответный матч: везём запас в 2+ мяча — на ступень осторожнее, уступаем — на ступень смелее."""
    d, steps = leg[0] - leg[1], STEPS[bool(home)]
    k = next((i for i, n in enumerate(steps) if plan.startswith(n)), None)
    # 19.12.2026: 2:2 дома — по сумме ничья, но по голам на выезде при 0:0 и 1:1 вылетаем → это как «уступаем»: на ступень смелее
    behind = d < 0 or _leg_res(leg, home, 0, 0) < 0
    if k is None or not behind and d < 2:
        return plan
    new = steps[max(0, min(2, k + (1 if behind else -1)))]
    # 21.09.2011 (перед «Вислой» в гостях после 1:2; probe/chase_away.py): AWAY Attack — 3 матча за все карьеры, HOME Attack в гостях при перевесе
    # 0…+13 % — 22 матча, голы 1,95:0,95, счёт, нужный после 1:2, был в 39 % (AWAY Balanced — 75 матчей, 1,49:1,23, 32 %)
    if behind and new == "AWAY Attack" and dca is not None and dca >= 0:
        new = "HOME Attack"
    # 16.09.2009: запас 2:0 над Boavista — правило ставило дома HOME Defence, а ею не сыграно почти ни одного матча; HOME Balanced против более
    # сильных — 18 матчей, голы 1,33:0,83 и ни одного поражения в два мяча (probe/second_leg.py). На неопробованную осторожную не меняем
    if not behind:
        import tactic_learn as TL
        if sum(1 for h, n, *_ in TL.rows() if h == bool(home) and n == new) < TL.MIN_N:
            return plan
    return new


EDGE_LAST, EDGE_PRIOR = 40, 15


def euro_edge():
    """На сколько голов мы в еврокубках лучше прогноза по уровню и полю: последние EDGE_LAST матчей, осторожно (вес нуля — EDGE_PRIOR матчей).
    03.10.2013: 59 матчей 2009–2013, вышло минус ждали +1,1 ± 0,2; предсказание только по прошлым матчам — ошибка 1,73 → 1,60 гола (probe/late_eur.py).
    Считаем от level (без самой поправки), крупный счёт — не больше трёх мячей."""
    p = DATA / "forecasts.jsonl"
    L = [json.loads(x) for x in p.read_text(encoding="utf-8").splitlines()] if p.exists() else []
    z = [max(-3, min(3, x["gf"] - x["ga"])) - x["level"] for x in L if x.get("euro") and "gf" in x and not x.get("uneven") and x.get("level") is not None][-EDGE_LAST:]
    return round(sum(z) / (len(z) + EDGE_PRIOR), 2)


def _euro_today():
    """Сегодня матч еврокубка?"""
    import export_state as E
    import fixtures as FX
    import fmmem as M
    today = E.fm_date_to_iso(M.u32(E.CURRENT_DATE))
    return any(str(x["date"]) == today and "EUR" in x["comp"] for x in FX.fixtures())


def prepare(opp, home, ca_us, ca_them):
    rows = json.load(open(DATA / "state.json", encoding="utf-8"))["table"]["rows"]
    f = None
    try:
        f = by_results(opp, home, {US: ca_us / 10 if ca_us else None, opp: ca_them / 10 if ca_them else None})
    except Exception as e:
        import fmapi
        fmapi.log({"type": "alert", "text": "Прогноз по результатам лиги не посчитан", "detail": repr(e)[:200]})
    f = f or forecast(rows, opp, home, ca_us, ca_them)
    edge = 0.0
    try:
        if _euro_today():
            edge = euro_edge()
            f = {**f, "diff": round(f["diff"] + edge, 2), "eff": round(20 * (f["diff"] + edge)), "euro": True, "edge": edge}
    except Exception as e:
        __import__("fmapi").log({"type": "alert", "text": "Поправка прогноза для еврокубков не посчитана", "detail": repr(e)[:200]})
    dca = 100 * (ca_us - ca_them) / ca_them if ca_us and ca_them else 0
    txt = why(opp, home, f, rows, dca) + (f" (с опытом еврокубков {edge:+.1f})" if edge else "")
    if f.get("win") is not None:
        txt += f"; победа {f['win']:.0%}, ничья {f['draw']:.0%}, поражение {f['lose']:.0%}"
    plan = choose(home, f)
    try:                                              # 06.10.2006: своя статистика тактик; меняет план, только когда разница не случайна
        import tactic_learn
        if home and ca_us and ca_them and dca >= HOME_ATTACK_DCA and plan == "HOME Balanced":
            plan = "HOME Attack"
            txt += f"; дома при {dca:+.0f}% атакуем (2,6 очка за матч против 2,1 у Balanced)"
        plan, note = tactic_learn.improve(plan, home, dca)
        txt += f"; {note}" if note else ""
    except Exception as e:
        __import__("fmapi").log({"type": "alert", "text": "Опыт тактик не посчитан", "detail": repr(e)[:200]})
    # 21.12.2026 (разбор сезона 2015: в гостях 7 очков из 27 при составе сильнее на 14–52 %): прогноз на выезде включает −0,37 за поле
    # и нашу же плохую гостевую таблицу — до порога HOME Attack (+0,7) не доходил ни разу, замкнутый круг. По нашим выездам с 2009 при
    # перевесе 25–35 %: HOME Attack 1,77 очка за матч и 0,54 пропущенных против 1,38 и 1,56 у осторожной (13 и 16 матчей).
    # Явный перевес по составу решает сам: ≥ AWAY_ATTACK_DCA % → HOME Attack; ≥ AWAY_NO_COUNTER % — не ниже AWAY Balanced
    # (AWAY Counter с 2012: 0,33 очка за матч, Нафтан 1:5)
    if not home and dca >= AWAY_ATTACK_DCA and plan != "HOME Attack":
        txt += f"; состав сильнее на {dca:.0f}% → HOME Attack вместо {plan} (наши выезды: атака 1,77 очка против 1,38)"
        plan = "HOME Attack"
    elif not home and dca >= AWAY_NO_COUNTER and plan == "AWAY Counter":
        txt += f"; состав сильнее на {dca:.0f}% → AWAY Balanced вместо AWAY Counter"
        plan = "AWAY Balanced"
    try:                                              # 21.07.2012: число выше вписано по старым матчам; с мая 2012-го такая атака на выезде не идёт
        if not home and plan == "HOME Attack" and dca >= AWAY_ATTACK_DCA and not _euro_today():
            import away_form
            import export_state as E
            import fmmem as M
            new, note = away_form.verdict(E.fm_date_to_iso(M.u32(E.CURRENT_DATE)), AWAY_ATTACK_DCA)
            txt += f"; {note}" if note else ""
            plan = new or plan
    except Exception as e:
        __import__("fmapi").log({"type": "alert", "text": "Выезды: свежий опыт не посчитан", "detail": repr(e)[:200]})
    try:                                              # 12.11.2006: в последнем туре спасала только победа — а вышли осторожно
        import stakes
        x = stakes.need()
        if x and x["must_win"]:
            steps = ("HOME Defence", "HOME Balanced", "HOME Attack") if home else ("AWAY Counter", "AWAY Balanced", "HOME Attack")
            if plan in steps[:2] and (plan != "AWAY Balanced" or f["eff"] >= -12):
                new = steps[steps.index(plan) + 1]
                txt += f"; нужна только победа ({x['why']}) → {new} вместо {plan}"
                plan = new
        elif x:
            txt += f"; {x['why']}"
    except Exception as e:
        __import__("fmapi").log({"type": "alert", "text": "Что на кону, не посчитано", "detail": repr(e)[:200]})
    try:
        leg = first_leg(opp, home)
    except Exception as e:
        leg = None
        __import__("fmapi").log({"type": "alert", "text": "Первый кубковый матч не найден", "detail": repr(e)[:200]})
    if leg:
        new = with_leg(plan, home, leg, dca)
        txt += f"; первый матч {leg[0]}:{leg[1]} → " + (f"{new} вместо {plan}" if new != plan else "план тот же") + "; " + leg_need(leg, home)
        plan = new
    elif home and plan == "HOME Attack" and dca < LEG1_ATTACK:
        # 20.12.2026 (разбор: Спортинг 10.08.2011, дома 2:2 при силе слабее на 9 % — два гола на выезде решили пару): первый матч
        # еврокубковой пары дома — атакуем, только если явно сильнее; иначе HOME Balanced (ничья не беда, гол на выезде — беда)
        try:
            import fixtures as FX
            import export_state as E
            import fmmem as M
            today = E.fm_date_to_iso(M.u32(E.CURRENT_DATE))
            fx = next((x for x in FX.fixtures() if str(x["date"]) == today), None)
            if fx and "EUR" in fx["comp"] and is_first_leg(fx, FX.fixtures()):
                txt += f"; первый матч пары дома, мы сильнее лишь на {dca:.0f}% → HOME Balanced вместо HOME Attack (голы на выезде не отдаём)"
                plan = "HOME Balanced"
        except Exception:
            pass
    return plan, f, txt


LEG1_ATTACK = -3            # % перевеса по силе, с которого в первом матче пары дома атакуем. 09.07.2010: было 15 по одному матчу (Спортинг, 2:2).
                            # Наши 30 домашних атак при −3…+15 %: 1,87:0,53, на ноль 18; осторожно — 4 матча, 1,00:1,00 (probe/leg1.py)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    rows = json.load(open(DATA / "state.json", encoding="utf-8"))["table"]["rows"]
    xi = {r["club"]: None for r in rows}
    try:
        import diagnose
        xi = {r["club"]: 10 * (r.get("xi") or 0) for r in diagnose.league()[1]}
    except Exception as e:
        print("уровень не прочитан:", e)
    todo = [(sys.argv[1], sys.argv[2] == "home")] if len(sys.argv) > 2 else [(r["club"], h) for r in rows if r["club"] != US for h in (True, False)]
    for opp, home in todo:
        f = forecast(rows, opp, home, xi.get(US) or 0, xi.get(opp) or 0)
        print(f"{'дома    ' if home else 'в гостях'} {opp:20} {choose(home, f):14} {f}")
