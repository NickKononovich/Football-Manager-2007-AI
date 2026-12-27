"""Скрипт сам решает, куда вкладывать деньги клуба (пользователь 22.09).

  python develop.py        — показать решение и причины (ничего не делает)
  python develop.py run    — выполнить: если денег хватает, попросить совет и сразу начать стройку

Правило (без ИИ):
1. Одна стройка за раз; на счету после оплаты остаётся запас (порог совета = цена работ, мод M8; для стадиона — условие игры ниже).
2. Базы бесплатны, нужно лишь согласие совета → просим, как только на счету есть порог: основная (+2 уровня = +2 ко всем девяти оценкам
   тренировок), потом молодёжная. 3. Стадион — если зрителей больше, чем мест, и он окупается за PAYBACK_YEARS. Если на цель копить дольше WAIT_MONTHS, а на
   следующую по списку денег хватает, — берём следующую.
Сколько мест построит игра (0x765DD0, клуб не статуса 1): min(20 % счёта / (50/k) за место, вместимость/2), шагом 500; меньше 1000 —
отмена «нет денег». Выручка с места — по факту сезона: (ворота + доходы дня матча) / домашние матчи / вместимость."""
import datetime
import json
import struct
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "fmhook")]
import board_requests as B  # noqa: E402
import honest as H  # noqa: E402
import export_state as E  # noqa: E402
import fmmem as M  # noqa: E402

DATA = HERE.parent / "data"
PLAN = DATA / "develop.json"
PAYBACK_YEARS, WAIT_MONTHS, SEASON_HOME = 3, 6, 15


def home_played(club_name):
    """Домашние матчи лиги с начала сезона — из таблицы (data/state.json)."""
    try:
        rows = json.load(open(DATA / "state.json", encoding="utf-8"))["table"]["rows"]
        return next(r["home"]["p"] for r in rows if r["club"] in club_name or club_name in r["club"] or "Baranovichi" in r["club"])
    except Exception:
        return None


BIG_HOME = 4          # больших домашних матчей за сезон: 3 лидера лиги + кубок/еврокубок


# 18.07.2012 (пользователь): предел окупаемости сидячих мест (10 лет) снят.
# Условие — деньги: после оплаты на счету остаётся KEEP_BASES порогов на базы и год текущих убытков
KEEP_BASES = 2


def seats(balance, capacity, k, place=50):
    """place — цена места: 50 стоячее, 125 сидячее (0x765DD0: 20 % счёта / цену места, шаг 500, не больше половины стадиона)."""
    n = min(int(balance * 0.2 / (place // k)) // 500 * 500, capacity // 2)
    return n if n >= 1000 else 0


def stadium_cost(n, k):
    return (n // 1000 + 1) * (50_000 // k) + n * (50 // k)


def seated_cost(n, k):
    """19.12.2026: 24.12.2012 игра построила 1 000 СИДЯЧИХ мест за £812 500 (оценивали стоячими: +5 750 за £293 750) — счёт ушёл в минус
    (£762 330 → −£49 670). Цена сидячих (0x765DD0): (мест/1000+1)·750 000/k + мест·125/k."""
    return (n // 1000 + 1) * (750_000 // k) + n * (125 // k)


def best_size(n, short, per_seat, k):
    """Сколько мест выгоднее: выручка за PAYBACK_YEARS минус цена. 18.11.2007: не хватает 1248 мест; 2000 стоят $238 тыс., 1500 — $166 тыс., зрителей столько же."""
    val = lambda m: min(m, short) * per_seat * SEASON_HOME * PAYBACK_YEARS - stadium_cost(m, k)
    return max(range(1000, n + 1, 500), key=lambda m: (val(m), -m), default=n)


CITY_STEP = 3000       # на столько отказ города поднимает потолок (0x767AF8: ADD [STADIUM+0x44], 0xBB8). 22.06.2013 записали 750 — это шаг указателя у Ghidra (750 × 4)


def reseat_cost(standing, k):
    """Со счётом от £5 млн игра вместо пристройки может заменить стоячие места сидячими (0x7674F7) — столько это стоит."""
    return (standing // 1000 + 1) * (50_000 // k) + standing * (75 // k)


def builds_seated(club, capacity):
    """Какие места построит игра (0x765DD0): сидячие — клубу высшего статуса (CLUB +0xEA = 1) или когда их требует турнир (vfunc +0x110); иначе стоячие.
    07.01.2007: проверяли всегда по цене сидячих ($1,5 млн вместо $142 тыс.) → в ноябре–декабре 2006 «денег не хватит», зима без стройки."""
    if M.mem(club + 0xEA, 1)[0] == 1:
        return True
    comp = M.safe_ask(M.u32(M.u32(club) + 0x9C), club)
    return bool(comp) and M.safe_ask(M.u32(M.u32(comp) + 0x110), comp) > capacity


def closure(n, capacity):
    """(сколько мест закрыто, дней стройки) — 0x765230 по доле прибавки: до 15 % стадиона 30–75 дней и ничего не закрывают, до 25 % — 100–160,
    до 50 % — 150–210; закрыто ≈ 13 % мест (03.11.2013: 1 904 из 14 200)."""
    share = n / max(1, capacity)
    return (0, 52) if share <= 0.15 else (round(0.134 * capacity), 130 if share <= 0.25 else 180)


SEASON_DAYS = 235      # апрель — ноябрь


def in_season(o, capacity, per_seat):
    """24.12.2026, пользователь. Потолок города растёт только на 3 000 за отказ, поэтому стройка раз в год —
    +3 000 в год. Строим и в сезон, если место успеет принести больше, чем потеряем на закрытых. → причина ждать ноября или None."""
    if o.get("lift"):
        return None
    if not o["seats"] or not per_seat:
        return "прибавки нет"
    shut, days = closure(o["seats"], capacity)
    o["shut"], o["shut_gbp"] = shut, round(shut * per_seat * SEASON_HOME * days / SEASON_DAYS)
    if (o["year_gbp"] or 0) <= o["shut_gbp"]:
        return f"в сезон закроют {shut} мест (−£{o['shut_gbp']:,}), а новые дадут £{o['year_gbp'] or 0:,} в год — начинаем с ноября по март"
    return None


def options(club_name="FC Baranovichi"):
    s = B.status(club_name)
    club = E.find_club(club_name)
    fin, bal, inc = M.u32(club + 0x118), s["balance_gbp"], s["income_month_gbp"]
    k = max(1, M.mem(M.u32(club + 0xDC) + 0xE4, 1)[0])
    st, out = s["stadium"], []
    gate = sum(struct.unpack("<i", M.mem(fin + o, 4))[0] for o in (0x70, 0x98))
    played = home_played(club_name)
    per_seat = gate / played / st["capacity"] if played else None
    try:                                                              # 24.10.2007: накопитель A копится дольше сезона → место стоило вдвое дороже, чем приносит
        per_seat = json.load(open(DATA / "money_plan.json", encoding="utf-8"))["per_home_game"] / 1.9 / st["capacity"]
    except (OSError, ValueError, KeyError):
        pass
    need = max(st["need_gbp"], 1000 * (50 // k) * 5)                 # меньше — игра отменит стройку
    n = seats(max(bal, need), st["capacity"], k)
    try:
        seated = builds_seated(club, st["capacity"])
    except Exception:
        seated = True                                                 # не узнали — считаем по дорогой цене (зима 2012: счёт ушёл в минус)
    # 15.02.2011: клуб стал профессиональным, игра построила 4 125 сидячих за £2 130 750, а здесь стояла цена 1 000 мест — £812 500
    pro = M.mem(club + 0xEA, 1)[0] == 1
    if pro:
        n = seats(max(bal, need), st["capacity"], k, 125)
    # 18.07.2012 (код 0x765DD0): прибавку режет разрешение города STADIUM+0x44. Считали +6187 мест за £3,0 млн, а игра построила бы 14 200 − 12 375 = 1825
    # за £0,86 млн — из-за неверной цены стройку откладывали. Меньше 1000 — отказ города (и он сам поднимает потолок на 3000)
    room = max(0, st["limit"] - st["capacity"])
    n, city = min(n, room), n > room
    if n < 1000:
        n = 0
    cost = seated_cost(max(n, 1000), k) if pro else max(stadium_cost(n, k), seated_cost(1000, k)) if seated else stadium_cost(n, k)
    # 22.06.2013: потолок города 14 200 = вместимости — просьбу не посылали вовсе, и стадион больше не вырос бы никогда. Отказ города бесплатен и сам
    # поднимает потолок на CITY_STEP → просим, пока не станет можно пристроить 1000 (профи; у стоячих прибавка другая и счёт её не проверял)
    lift = pro and city and not n and st["demand"] > st["capacity"]
    if lift:
        cost = reseat_cost(max(0, st["capacity"] - (st.get("seated") or 0)), k)      # больше этого просьба стоить не может
    extra = min(n, max(0, st["demand"] - st["capacity"]))
    # 19.12.2026 (пользователь): считали только обычный матч (спрос 11 784 при 11 500
    # местах → +284 зрителя). На большой матч (лидеры, кубок, еврокубки) игра ждёт до demand_max (14 140) — BIG_HOME таких дома за сезон
    peak = min(n, max(0, (st.get("demand_max") or 0) - st["capacity"]))
    year = round((extra * (SEASON_HOME - BIG_HOME) + max(extra, peak) * BIG_HOME) * per_seat) if per_seat else None
    busy = int(M.get("/call", ro=1, fn="0x764880", this=hex(B.WORKS), args=hex(club))["ret"], 16)
    pay = round(cost / year, 1) if year else None
    out.append({"what": "стадион", "cost": cost, "need": need, "seats": n, "year_gbp": year, "payback": pay,
                # 19.12.2026 (пользователь):
                # окупаемость больше не условие — только деньги (money_plan в run) и зима
                "ok": not busy,
                "why": "уже строится" if busy else f"спрос {st['demand']} при {st['capacity']} местах: +{n} мест дадут ~£{year or 0:,} в год, окупится за {pay} г."})
    if busy:
        x = B.expansion(club)
        if x:
            out[0].update(building=x, why="уже строится. " + B.works_text(x))
    if lift:
        out[0]["lift"] = True
        if out[0]["ok"]:
            out[0]["why"] = (f"город разрешает не больше {st['limit']} мест, сейчас {st['capacity']}: откажет, но поднимет потолок на {CITY_STEP}; "
                             f"спрос {st['demand']}, на большие матчи {st.get('demand_max')}")
    elif out[0]["ok"] and city and not n:
        out[0].update(ok=False, why=f"город разрешает не больше {st['limit']} мест, сейчас {st['capacity']} — меньше 1000 игра не строит")
    elif out[0]["ok"] and seated:
        main, youth, _ = H.levels()
        keep = round(KEEP_BASES * H.need_cash(main, youth) / H.USD) + 12 * max(0, -(inc or 0))
        if bal - cost < keep:
            out[0].update(ok=False, why=f"+{n} сидячих мест стоят £{cost:,}: после оплаты на счету должно остаться £{keep:,} (базы и год расходов); ждём")
    # размер стройки игра берёт от счёта (20 % счёта) → если меньшая выгоднее, ждём, пока зимние расходы опустят счёт до её ступени
    best = best_size(n, max(0, st["demand"] - st["capacity"]), per_seat, k) if n and per_seat else n
    if out[0]["ok"] and not pro and best < n and (s["date"][5:7] in ("11", "12") or s["date"][5:] < "01-11"):
        top = (best + 500) * (50 // k) * 5
        if bal - top < 60_000:                                    # за зиму уходит около £27 тыс. в месяц
            out[0].update(ok=False, why=f"выгоднее +{best} мест за ~£{stadium_cost(best, k):,}, а не +{n} за £{cost:,}: зрителей поместится почти столько же; "
                          f"игра построит столько, когда на счету станет меньше £{top:,} — ждём")
    hold = (DATA / "bases_hold").exists()            # 12.01.2008: пользователь решает, платить ли за уровни выше положенных по репутации
    for f, name, why in ((s["facilities"][0], "основная", "+2 ко всем девяти оценкам тренировок, бесплатно"),
                         (s["facilities"][1], "молодёжная", "сильнее юниоры (+2 балла новичков за уровень), на 20-м уровне игра даёт академию (+10 баллов)")):
        out.append({"what": name, "cost": 0,                # после согласия совета игра денег за базу не берёт (0x765DD0)
                     "need": f["need_gbp"], "ok": f["level"] < 20 and not hold,
                     "why": f"{why}; сейчас {f['level']} из 20" + ("; ждём решения о цене содержания" if hold else "")})
    if H.on():                                        # честная игра (HONEST.md): базы за деньги, с содержанием, раз в год, в межсезонье
        done = json.load(open(PLAN, encoding="utf-8")).get("done", []) if PLAN.exists() else []
        main, youth, rep = H.levels()
        for o in out:
            if o["what"] in ("основная", "молодёжная"):
                lv, other = (main, youth) if o["what"] == "основная" else (youth, main)
                o.update(H.base_option(o["what"], lv, other, rep, s["date"], bal * H.USD, done))
            elif s["date"][5:7] not in ("11", "12", "01", "02", "03") and (not pro or in_season(o, st["capacity"], per_seat)):      # 17.07.2013: и январь — бюджет зарплат бережёт wage_year.wait ниже
                # 15.08.2007 пользователь — и в феврале–марте: в ноябре денег меньше всего (01.11.2007 ≈£110 тыс. при нужных
                # £125 тыс.), а в феврале приходит спонсор (~$405 тыс.). Сезон с апреля — это ещё межсезонье
                o.update(ok=False, why=(in_season(o, st["capacity"], per_seat) if pro else "стадион начинаем с ноября по март") + "; " + o["why"])
            elif o["ok"]:                              # 22.12.2026: бюджет зарплат на год игра считает 14 февраля от счёта (wage_year)
                import wage_year
                why = wage_year.wait(o["cost"] * H.USD, club_name)
                if why:
                    o.update(ok=False, why=why + "; " + o["why"])
    for o in out:
        o["short"] = max(0, o["need"] - bal)
        o["months"] = round(o["short"] / inc, 1) if o["short"] and inc and inc > 0 else (0 if not o["short"] else None)
    return s, out


def decide(club_name="FC Baranovichi"):
    """→ (состояние, варианты, выбранная цель или None)."""
    s, opts = options(club_name)
    done = json.load(open(PLAN, encoding="utf-8")).get("done", []) if PLAN.exists() else []
    import mod_m12                                        # 16.12: что строится и до какого числа — из списка самой игры
    works = {w["what"]: w["ready"] for w in mod_m12.building(E.find_club(club_name))}
    for o in opts:
        if o["what"] in works:
            o["ok"], o["why"] = False, f"строится, готово {works[o['what']]}"
    good = sorted((o for o in opts if o["ok"]), key=lambda o: (o["what"] == "стадион", o["cost"], o.get("level", 0)) if H.on() else (o["cost"] > 0, o["need"]))      # сначала бесплатное; в честной игре — базы
    # 03.11.2007 стадион за $237 тыс. забрал деньги, и база сдвинулась на год (пользователь 17.12.2026). Теперь зимой сначала база, а стадион —
    # если после него на базу всё равно останется или до базы ещё далеко
    if H.on() and good and good[0]["what"] == "стадион":
        main, youth, rep = H.levels()
        need, bal = H.need_cash(main, youth), s["balance_gbp"] * 1.9
        # 19.12.2026: базы первыми, но стадион не ждёт целый год — держим отказ, только если денег не хватит на ОБЕ стройки этой зимой
        if min(main, youth) < 20 and 0.7 * need <= bal < need + good[0]["cost"] * 1.9 and not any(w in works for w in ("основная", "молодёжная")) \
                and int(s["date"][5:7]) in (11, 12):
            good = []
    goal = next((o for o in good if not o["short"] or (o["months"] is not None and o["months"] <= WAIT_MONTHS)), None)
    goal = goal or next((o for o in good if not o["short"]), None)
    return s, opts, goal, done


def run(club_name="FC Baranovichi"):
    import fmapi
    s, opts, goal, done = decide(club_name)
    res = None
    if goal and not goal["short"] and goal["cost"]:            # 17.12: стадион за $142 тыс. взяли без оглядки на зиму → прогноз −$30 тыс. к апрелю
        import money_plan
        # 28.10.2007 (код 0x765230): на время стройки часть мест закрыта, прибавка до четверти стадиона — 100–160 дней, до половины — 150–210.
        # → начинаем в ноябре–декабре, когда домашних матчей нет: к весне готово. Ради вложения, которое само окупается, согласны на короткую яму
        winter = int(s["date"][5:7]) in (11, 12, 1, 2, 3) or goal["what"] == "стадион"      # в сезон — проверка in_season уже прошла
        if goal["what"] == "стадион" and int(s["date"][5:7]) not in (11, 12, 1):
            # базы первыми (пользователь 19.12.2026): весной и летом стадион — только если после оплаты на ноябрьскую базу всё равно останется
            import transfers as T
            spent = goal["cost"] * 1.9
            winter = s["balance_gbp"] * 1.9 - spent >= T.base_fund(spent=spent)
        base = goal["what"] != "стадион"
        ok = winter and (money_plan.can_spend(cost_usd=goal["cost"] * 1.9, base=base) or money_plan.can_spend(money_plan.KEY_GAIN, goal["cost"] * 1.9, base=base))
        if not ok:
            fmapi.log({"type": "review", "text": f"Развитие клуба: {goal['what']} — подождём", "detail": "после оплаты денег не хватит до весны (money_plan)"})
            free = next((o for o in opts if o["ok"] and not o["cost"] and not o["short"]), None)
            goal = free
    if goal and not goal["short"]:
        res = B.ask(goal["what"], club_name)
        if res.get("agreed") and goal["what"] != "стадион" and H.on():
            main, youth, _ = H.levels()
            H.pay_step(goal["what"], main, youth)
        if goal.get("lift") and res.get("asked"):
            now = B.stadium(E.find_club(club_name))
            fmapi.log({"type": "decision" if now["limit"] > s["stadium"]["limit"] or any(x[1] > 1000 for x in res.get("started") or []) else "alert",
                       "text": f"Город: потолок стадиона {s['stadium']['limit']} → {now['limit']} мест", "detail": f"мест {now['capacity']}, стройка: {res.get('started') or 'нет'}"})
        if res.get("agreed") and (not goal.get("lift") or any(x[1] > 1000 for x in res.get("started") or [])):
            done.append({"what": goal["what"], "date": s["date"], "cost": goal["cost"]})
    line = "цели нет" if not goal else f"{goal['what']}: {goal['why']}; " + (
        f"копим, не хватает £{goal['short']:,} (~{goal['months']} мес.)" if goal["short"] else f"просим совет → {res}")
    json.dump({"date": s["date"], "balance_gbp": s["balance_gbp"], "goal": goal, "options": opts, "result": res, "done": done},
              open(PLAN, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    fmapi.log({"type": "decision" if res else "review", "text": "Развитие клуба: " + (goal["what"] if goal else "цели нет"), "detail": line})
    return line


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    M.attach()
    if sys.argv[1:] == ["run"]:
        print(run())
    else:
        s, opts, goal, _ = decide()
        print(f"{s['date']}: на счету £{s['balance_gbp']:,}, прирост £{s['income_month_gbp'] or 0:,} в месяц")
        for o in opts:
            print(("→ " if goal and o["what"] == goal["what"] else "  ") + f"{o['what']}: работы £{o['cost']:,}, нужно на счету £{o['need']:,}, "
                  f"не хватает £{o['short']:,} ({o['months']} мес.) — {o['why']}" + ("" if o["ok"] else " [не сейчас]"))
