"""Честная игра: за что платим, сколько, и когда можно строить. Пока только расчёт — включается с новой игрой (пользователь 10.02.2008).

  python honest.py            — таблица цен и что можно сейчас
Правила одни для всех клубов Беларуси (70_mod/HONEST.md): цена — та, что игра берёт с клубов без менеджера-человека; содержание — только от уровня
и цен страны; потолок — по репутации; раз в год в межсезонье. Не тянет содержание 3 месяца → переходит на базу уровнем ниже (не больше уровня в год)."""
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "fmhook"), str(HERE.parent / "auto")]
USD, RESERVE_MONTHS = 1.9, 3


def price(main, youth):
    """Цена +2 уровней ОДНОЙ базе, $: половина того, что игра берёт за +2/+2 (0x766C59: £25 000·(сумма уровней) + £75 000)."""
    return round(USD * (25_000 * (main + youth) + 75_000) / 2)


def ceiling(rep):
    """До какого уровня база «положена» при такой репутации (0x766B2D, действует для всех клубов)."""
    return min(20, int(rep * 0.002) + 8)


def upkeep(level):
    """Содержание одной базы в месяц, $ (без поправки на репутацию)."""
    return round(USD * (level * 200 if level < 6 else (level - 3) * 1000 if level < 16 else level * 4000 - 54000))


YEARS_SAFE = 2        # столько лет по худшему прогнозу (без еврокубков и продаж) счёт должен выдержать после стройки базы
LATE = 3              # столько месяцев нечем платить → переход на базу уровнем ниже, и так пока не станет по карману (пользователь 21.02.2008)
SEAT = 0.25           # содержание одного места стадиона в месяц, $: 100 мест — $25 (пользователь 24.02.2008). Игра со стадионов клубов не высшего статуса не берёт ничего


def monthly(main, youth, rep=None):
    """Содержание обеих баз в месяц, $. Зависит от уровня баз и цен в стране, но не от репутации клуба (пользователь 13.02.2008 — ни в чём: одинаковая база стоит одинаково; в игре плата скачком росла бы на 3250)."""
    return round((upkeep(main) + upkeep(youth)) / __import__("economy").home())        # NATION +0xE4: было постоянное 2; с рейтингом 16 Беларусь станет богатой — вдвое дороже


def need_cash(main, youth, spend_month=0):
    """Сколько должно лежать на счету, чтобы просить +2 уровня: полторы цены (HONEST.md, п. 5)."""
    cost = price(main, youth)
    return max(round(1.5 * cost), cost + RESERVE_MONTHS * round(spend_month))


def reason(main, youth, rep, level, balance, month, stadium=None):
    """Почему базу не улучшаем — по-человечески, для пульта (пользователь 17.12.2026)."""
    need, usd = need_cash(main, youth), lambda v: f"${round(v):,}".replace(",", " ")
    if level >= 20:
        return "База на максимуме — 20."
    out = [f"+2 уровня стоят {usd(price(main, youth))}, на счету должно быть от {usd(need)}; сейчас {usd(balance)}" + (f" — не хватает {usd(need - balance)}." if balance < need else " — хватает.")]
    if month not in (11, 12, 1):
        out.append("Строить можно с ноября по январь — так же, как остальным белорусским клубам. Ближайшая просьба — 1 ноября.")
    if stadium:
        out.append(f"Прошлой зимой деньги ушли на стадион ({stadium}); следующей зимой сначала база.")
    return " ".join(out)


def may(level, other, rep, month, balance, spend_month, year_result, built_this_year=False):
    """Можно ли просить +2 уровня базе. → (да/нет, причина словами)."""
    # 21.12.2026 (пользователь): ceiling(rep) — правило игры для
    # клубов БЕЗ менеджера-человека (0x765DD0/0x766B2D). Наш клуб просит совет: 0x410E40 — деньги (уровень+2)·£125 000, по репутации
    # согласие наверняка до 10/15/20, выше — случай (≈ (21 − уровень)/20 или черта председателя), запрета нет. Для нас потолок — 20
    if level >= 20:
        return False, "выше некуда"
    cost, more = price(level, other), monthly(min(20, level + 2), other) - monthly(level, other)
    if month not in (11, 12, 1):
        return False, f"строим только в межсезонье, с ноября по январь; цена ${cost:,}"
    if built_this_year:
        return False, "эту базу в этом году уже улучшали"
    need = max(round(1.5 * cost), cost + RESERVE_MONTHS * round(spend_month))
    if balance < need:
        return False, f"не хватает ${need - balance:,.0f}: цена ${cost:,} и запас"
    # 03.11.2012: на счету $11 млн, а базам отказали из-за +$1 900 в месяц: прогноз года (−$1,7 млн) не знает доходов от еврокубков и продаж.
    # Как у зарплат (money_plan.WAGE_MONTHS): счёт после стройки должен выдержать два таких года и сохранить запас
    after = balance - cost + YEARS_SAFE * min(0, year_result - 12 * more)
    if year_result - 12 * more < 0 and after < need:
        return False, f"не потянем содержание: +${more:,} в месяц, через {YEARS_SAFE} года на счету осталось бы ${after:,.0f} при запасе ${need:,.0f}"
    return True, f"цена ${cost:,}, содержание +${more:,} в месяц"


FLAG = HERE.parent / "data" / "honest.json"          # {"since": дата} — честные правила включены (только для новой игры)
CHARGE = 0x80                                         # CLUB_FINANCE, слот 32: содержание стадиона и баз — туда же игра пишет и своё


def on():
    return FLAG.exists()


def by_game(main, youth, rep):
    """Сколько за содержание баз берёт сама игра, $ в месяц: £750 + 10 % от остального (0xB95A80), сверено с декабрём 2007."""
    k = 1 if rep >= 4750 else 0.85 if rep >= 3250 else 0.5 if rep >= 1500 else 0.35
    x = (upkeep(main) * k + upkeep(youth)) / USD
    return round(USD * (750 + 0.1 * (x - 750) if x > 750 else x) * (0.75 if rep < 3250 else 1))


def _take(club, usd):
    """Списать со счёта клуба функцией самой игры. → (было, стало) £."""
    import struct
    import fmmem as M
    fin = M.u32(club + 0x118)
    bal = lambda: struct.unpack("<i", M.mem(fin + 4, 4))[0]
    was = bal()
    M.get("/call", fn=hex(M.u32(M.u32(fin) + CHARGE)), this=hex(fin), args=str(round(usd / USD)))
    return was, bal()


def _ours():
    import export_state as E
    return E.find_club("FC Baranovichi")


def pay_step(what, main, youth):
    """Оплата стройки нашей базы — сразу после согласия совета."""
    import fmapi
    if not on():
        return None
    usd = price(main, youth)
    was, now = _take(_ours(), usd)
    ok = abs(was - now - round(usd / USD)) <= 1
    fmapi.log({"type": "decision" if ok else "alert", "text": f"Оплата стройки: {what} база +2, ${usd:,}" + ("" if ok else " — списалось не столько"),
               "detail": f"£{was:,} → £{now:,}"})
    return was, now


def belarus():
    """Клубы Беларуси со счётом: [(адрес, основная, молодёжная, репутация, счёт £, мест на стадионе)]."""
    import struct
    import bases_world as B
    import export_state as E
    import fmmem as M
    import league_rating as L
    import mod_m2 as S
    nat = L.nations()["Belarus"]                      # 01.04.2006: только клубы лиг. Остальным (спортшкола 16/20, любители) игра деньги не считает — счёт $0
    paid = {r["club"] for r in S.clubs(nat["ptr"])}
    out = []
    for c, main, youth, rep, nat in B.clubs():
        fin = M.u32(c + 0x118) if nat == 758 else 0
        if fin > 0x10000 and M.try_mem(fin, 8) and M.fm_string(c + E.L.CLUB["name_long"]) in paid:
            try:
                seats = M.u32(M.u32(M.u32(M.u32(c + 0x68)) + 0x68) + 0x38)
            except Exception:
                seats = 0
            out.append((c, main, youth, rep, struct.unpack("<i", M.mem(fin + 4, 4))[0], seats if 0 < seats < 150_000 else 0))
    return out


def bill(main, youth, rep):
    """Сколько доплатить за месяц сверх того, что уже берёт игра, $."""
    return max(0, monthly(main, youth) - by_game(main, youth, rep))


def _name(c):
    """Имя клуба — ключ счётчиков: адрес в памяти меняется при каждом запуске игры."""
    try:
        import export_state as E
        import fmmem as M
        return M.fm_string(c + E.L.CLUB["name_long"]) or hex(c)
    except Exception:
        return hex(c)


def settle(clubs, unpaid, lowered=None, month=None):
    """План месяца без действий: [(клуб, доплата $, платит ли, уровень вниз: None/смещение поля)], новые счётчики неуплаты {адрес уровней: месяцев}."""
    plan, left = [], {}
    for c, main, youth, rep, bal, seats in clubs:
        usd, key = bill(main, youth, rep) + round(seats * SEAT), _name(c)
        if not usd:
            continue
        pays = bal * USD >= usd * 2                  # после платы что-то остаётся
        n = 0 if pays else unpaid.get(key, 0) + 1
        down = None
        last = (lowered or {}).get(key)                # спонсор платит раз в год, в феврале → не больше одного уровня за 12 месяцев
        fresh = bool(last and month and (int(month[:4]) - int(last[:4])) * 12 + int(month[5:7]) - int(last[5:7]) < 12)
        if n >= LATE and not fresh:
            down, n = (0xEB if upkeep(main) >= upkeep(youth) else 0xE1), 0
        if n:
            left[key] = n
        plan.append((c, usd, pays, down))
    return plan, left


def charge_month(today):
    """Раз в месяц: содержание баз у всех клубов Беларуси. today — date. Только в честной игре."""
    import json
    if not on():
        return None
    d = json.loads(FLAG.read_text(encoding="utf-8"))
    key = today.strftime("%Y-%m")
    if (d.get("charged") or "") >= key or key <= d["since"][:7]:      # 30.01.2012: после отката отметка была «2012-02», и январь списали второй раз
        return None
    import fmapi
    import fmmem as M
    ours = _ours()
    d.setdefault("lowered", {})
    plan, d["unpaid"] = settle(belarus(), d.get("unpaid", {}), d["lowered"], key)
    d["lowered"].update({_name(c): key for c, _, _, down in plan if down})
    d["charged"] = key                                # отметка раньше списания: после сбоя лучше не взять, чем взять дважды
    FLAG.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
    bad = 0
    for c, usd, pays, down in plan:
        if pays:
            was, now = _take(c, usd)
            bad += abs(was - now - round(usd / USD)) > 1
        if down:
            M.write(c + down, bytes([max(1, M.mem(c + down, 1)[0] - 1)]))
    mine = next((x for x in plan if x[0] == ours), None)
    fmapi.log({"type": "alert" if bad else "decision", "text": f"Содержание баз и стадиона за месяц: мы ${mine[1] if mine else 0:,}" + ("" if not mine or mine[2] else " — платить нечем"),
               "detail": f"клубов {len(plan)}, заплатили {sum(x[2] for x in plan)} — ${sum(x[1] for x in plan if x[2]):,}; потеряли уровень {sum(bool(x[3]) for x in plan)}; списалось не столько {bad}"})
    return plan


def levels():
    import struct
    import export_state as E
    import fmmem as M
    c = E.find_club("FC Baranovichi")
    return M.mem(c + 0xEB, 1)[0], M.mem(c + 0xE1, 1)[0], struct.unpack("<h", M.mem(M.u32(M.u32(c + 0x68)) + 0x6C, 2))[0]


def base_option(name, level, other, rep, date, balance_usd, done):
    """Вариант стройки базы для develop.options: цена и причина — словами."""
    import datetime
    import json
    try:
        mp = json.load(open(HERE.parent / "data" / "money_plan.json", encoding="utf-8"))
        year = json.load(open(HERE.parent / "data" / "club.json", encoding="utf-8"))["money"]["year"]["result"]
        spend = mp["players_month"] + mp["staff_month"] + mp["other_month"]
    except (OSError, ValueError, KeyError, TypeError):
        return {"ok": False, "cost": 0, "why": "прогноз денег ещё не построен"}
    day = datetime.date.fromisoformat
    built = any(x["what"] == name and 0 <= (day(date) - day(x["date"])).days < 300 for x in done)
    ok, why = may(level, other, rep, int(date[5:7]), balance_usd, spend, year, built_this_year=built)
    return {"ok": ok, "cost": round(price(level, other) / USD) if level < 20 else 0, "why": f"сейчас {level} из 20; {why}"}


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    m, y, total = 4, 7, 0
    while (m, y) != (20, 20):
        cost = price(m, y) * (2 if m < 20 and y < 20 else 1)
        total += cost
        m2, y2 = min(20, m + 2), min(20, y + 2)
        print(f"{m}/{y} → {m2}/{y2}: ${cost:>9,}  всего ${total:>10,}  содержание ${monthly(m, y):,} → ${monthly(m2, y2):,} в месяц")
        m, y = m2, y2
    if sys.argv[1:] == ["clubs"]:
        import fmmem as M
        M.attach()
        L = belarus()
        plan, _ = settle(L, {})
        print("клубов", len(L), "доплачивают", len(plan), "не тянут", sum(not x[2] for x in plan), "наша доплата", next((x[1] for x in plan if x[0] == _ours()), 0))
