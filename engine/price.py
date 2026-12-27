"""За сколько мы готовы отдать своего (18.08.2007, пользователь).

Оценка игры для клуба нашей лиги ничтожна: Крган (18 лет, уровень 92, потолок 155) — $4 000, а порог был «три оценки», то есть $12 000. Цена меряется тем, что
за таких же просят с НАС: Васкерано (114) $92 тыс., Чхве (113) $99 тыс., Масло (96) $61 тыс., Дрозд $38 тыс. → около $1 700 за пункт уровня выше 60.
  python price.py — наши игроки и цены"""
import datetime
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "fmhook"), str(HERE.parent / "auto")]

PER_CA, FROM_CA = 1700, 60                       # $ за пункт уровня
PER_PA, FROM_PA = 2500, 110                      # $ за пункт потолка молодому
MAIN, GROW, OTHER = 3.0, 2.0, 1.0                # игрок основы (ещё и замену искать посреди сезона), растущий, остальные


def market_usd(ca, pa, age):
    """Сколько за такого попросили бы с нас."""
    usd = PER_CA * max(0, ca - FROM_CA)
    if age <= 23:
        usd += PER_PA * max(0, pa - FROM_PA) * (1.0 if age <= 20 else 0.6)
    elif age >= 31:
        usd *= max(0.25, 1 - 0.2 * (age - 30))
    return round(usd)


def strong(name):
    """Входит ли в наши 25 по чистой силе (squad_register.wanted без квоты) — где бы ни числился, в основе или в резерве."""
    try:
        import rating as R
        gd, pl = R.squad(mode="fast", reserves=True)
        top = sorted((q for q in pl if (q.get("age") or 0) >= 16), key=lambda q: -max((q.get("scores_ca") or q["scores"]).values()))[:25]
        return any(q["name"] == name for q in top)
    except Exception:
        return False


ASK_FN = 0x98F4D0             # цена клуба за игрока (тот же расчёт, которым ИИ-клубы называют цену нам; transfers.club_price_usd)
ASK_K = {"основа": 1.25, "развивать": 1.25, "уходит": 1.0}       # 21.12.2026: от запроса движка; уходящего основного — по полной цене


def engine_ask(p, buyer=None):
    """21.12.2026 (пользователь): сколько
    за этого игрока попросил бы ИИ-клуб, будь он на нашем месте — функция игры 0x98F4D0 с продавцом = мы. Наш прежний «рынок» ($1 700 за
    пункт уровня) занижал в разы: Гусейнов (151) — игра просит $1,17 млн, наша формула дала бы $155 000. → $ или None."""
    try:
        import fmmem as M
        ours = next(c for c in M.fixed("CLUB")[0] if M.rtti(c) == ".?AVCLUB@@" and M.fm_string(c + 0x20) == "FC Baranovichi")
        b = None
        if buyer:
            name = buyer.strip().lower()
            for c in M.fixed("CLUB")[0]:
                if M.rtti(c) == ".?AVCLUB@@":
                    n = M.fm_string(c + 0x20).lower()
                    if n == name or n.endswith(" " + name) or name in n:
                        b = c
                        break
        if b is None or b == ours:
            return None
        r = M.get("/call", ro=1, fn=hex(ASK_FN), this=hex(p["ptr"]), args=",".join(hex(a) for a in (ours, b, 0, 1, 1)))
        a = int(r["ret"], 16)
        a = a - 2 ** 32 if a >= 2 ** 31 else a
        return round(a * 1.9) if a > 0 else None
    except Exception:
        return None


ASK_SIZE = 0x995FB5 - 0x98F4D0     # настоящий конец функции цены (ret 0x14 на 0x995FB2)
OWN_BID = 1.5                      # клуб с такой прибавкой к цене председателя — ждём его собственной ставки


def board_ask(p):
    """С какой ставки председатель отдаёт игрока сам, без нас (0x97A7B0: та же цена 0x98F4D0, четвёртый аргумент 9), $ или None.
    21.07.2013: у семерых сильнейших одна и та же — $2 262 159; покупатель, статус и указания по предложениям её не меняют."""
    import fmmem as M
    us = other = None
    for c in M.fixed("CLUB")[0]:
        if M.rtti(c) == ".?AVCLUB@@":
            if M.fm_string(c + 0x20) == "FC Baranovichi":
                us = c
            else:
                other = other or c
    a = M.safe_ask(0x98F4D0, p["ptr"], (us, other, 0, 9, 1), size=ASK_SIZE)
    return round(a * 1.9) if 0 < a < 2 ** 31 else None


def own_bid(p):
    """Клуб, который уже наметил игрока и может дать намного больше цены председателя. → (клуб, $ сколько может, $ цена председателя) или None.
    Предложенных нами через «Offer To Clubs» председатель продаёт сам по своей цене: Бернардес $2,2 млн (просили 5,0), Аль-Бакави $475 тыс.
    (просили 2,7), «Шахтёр» за Монтейро $2,3 млн (просили 6,2). ЦСКА пришёл сам — сторговались на $5,75 млн."""
    low = board_ask(p)
    if not low:
        return None
    best = None
    for b in buyers(p):
        c = buyer_cap(p, b["name"]) if b["purse"] > 0 and b["name"] != "FC Baranovichi" else None
        v = min(c["cap"], c["money"]) if c else 0
        if v >= OWN_BID * low and (not best or v > best[1]) and _would_go(p, b["club"]):
            best = b["name"], v, low
    return best


WANTS, WANT_SIZE, CAP_FN = 0x162F948, 0x2C, 0xB54E30      # списки целей всех клубов; потолок покупателя за цель (0x89D6C0 — ответ на нашу цену)


_TARGETS, _CLUBS = {"at": 0.0, "by": {}}, {}


def _targets():
    """{номер человека: [(номер клуба, адрес записи, 8 чисел записи)]} — цели всех клубов одним чтением; помним 5 с (опрос 41 игрока читал таблицу 51 раз)."""
    import struct
    import time
    import fmmem as M
    if time.time() - _TARGETS["at"] > 5:
        arr, n = M.u32(WANTS + 0xB4), M.u32(WANTS + 0xB8)
        tab, by = M.mem(arr, n * 0x20), {}
        for i in range(n):
            k, at = struct.unpack_from("b", tab, i * 0x20 + 1)[0], struct.unpack_from("<I", tab, i * 0x20 + 4)[0]
            b = M.try_mem(at, k * WANT_SIZE) if k > 0 and at else None
            for j in range(k if b else 0):
                a = struct.unpack_from("<8i", b, j * WANT_SIZE)
                for w in {a[4], a[5], a[6]}:
                    if w >= 0:
                        by.setdefault(w, []).append((i, at + j * WANT_SIZE, a))
        _TARGETS.update(at=time.time(), by=by)
    return _TARGETS["by"]


def buyers(p):
    """22.12.2026: кто из клубов держит нашего игрока в списке целей — из памяти, без вызовов игры. Таблица 0x162F948: +0xB4 массив по номеру
    клуба (0x20 байт: +1 число целей, +4 записи по 0x2C), запись: +0xC сколько £ отложено на цель, +0x10/+0x18 номер человека."""
    import struct
    import fmmem as M
    # 26.06.2013: номер брали у соседней записи (игрок − 0x110) — ни у одного из 42 он не был верным, поэтому «потолок покупателя» 2,5 года был
    # неизвестен. Верный: человек = игрок + 4 + [[игрок + 4] + 4], номер +0x18. Проверено: ЦСКА держит Монтейру, «Рубин» — Нагбе (их ставки 01–06.2013)
    who = M.u32(p["ptr"] + 4 + M.u32(M.u32(p["ptr"] + 4) + 4) + 0x18)
    out, seen, clubs = [], set(), None
    for i, rec, a in _targets().get(who) or []:           # +0x14 — прежняя цель или та, по которой уже дали ставку
        if i not in seen:
            seen.add(i)
            if _CLUBS.get("pid") != M._pid:               # клубы за запуск игры не меняются
                _CLUBS.update(pid=M._pid, by={M.u32(c + 0x18): c for c in M.fixed("CLUB")[0] if M.rtti(c) == ".?AVCLUB@@"})
            clubs = _CLUBS["by"]
            if i in clubs:
                out.append({"club": clubs[i], "name": M.fm_string(clubs[i] + 0x20), "record": rec, "purse": round(max(0, a[3]) * 1.9)})
    return out


STRAIN = {-2: 1.4, -1: 1.3, 0: 1.2, 1: 1.1, 2: 1.0}      # 0x97AAC0: во сколько раз клуб считает цену выше — по его финансовому состоянию (0xB51F20)


def strain(club):
    """Клуб сравнивает с пределом не цену, а цену × это число. 28.06.2013: ЦСКА за Монтейру — просили $6,40 млн при пределе $6,88 млн, с ×1,1 это $7,04 млн →
    ставку забрали."""
    import fmmem as M
    s = M.mem(club + 0x194, 1)[0]
    if s == ord("d"):                                 # состояние ещё не посчитано
        s = M.safe_ask(0xB51F20, club, (), size=41) & 0xFF
    return STRAIN.get(s - 256 if s > 127 else s, max(STRAIN.values()))


def buyer_cap(p, buyer=None):
    """Больше какой суммы покупатель не заплатит: {"cap": $ потолок, "purse": $ отложено, "name"} или None. Нашу цену не выше потолка ИИ-клуб
    принимает ровно, выше — молча уходит (0x89D6C0). До 22.12.2026 просили в 3,8–13 раз больше ставки: из 19 встречных цен сработали 2."""
    import struct
    import fmmem as M
    every, want = buyers(p), (buyer or "").strip().lower()
    hit = [b for b in every if want and (b["name"].lower() == want or b["name"].lower().endswith(" " + want) or want in b["name"].lower())]
    if not hit:                                       # клуб из письма не прочитан — тот единственный, кто уже отложил деньги
        hit = [b for b in every if b["purse"] > 0]
    if len(hit) != 1:
        return None
    b = hit[0]
    v = M.safe_ask(CAP_FN, b["club"], (p["ptr"], b["record"], 0))
    v = v - 2 ** 32 if v >= 2 ** 31 else v
    # не хватает отложенного — берёт недостающее из бюджета, а у ИИ-клуба это весь счёт минус деньги под другие цели (0x8354D0, +0x34 финансов)
    money = max(0, struct.unpack("<i", M.mem(M.u32(b["club"] + 0x118) + 4, 4))[0]) * 1.9 - _held(b["club"])
    return {"cap": round(v * 1.9 * 0.98 / strain(b["club"])), "purse": b["purse"], "name": b["name"], "money": round(max(0, money) + b["purse"])} if v > 0 else None


def _held(club):
    """Сколько $ клуб уже отложил под все свои цели."""
    import struct
    import fmmem as M
    row = M.mem(M.u32(WANTS + 0xB4) + M.u32(club + 0x18) * 0x20, 8)
    k, at = struct.unpack_from("b", row, 1)[0], struct.unpack_from("<I", row, 4)[0]
    b = M.mem(at, k * WANT_SIZE) if k > 0 and at else b""
    return sum(max(0, struct.unpack_from("<i", b, j * WANT_SIZE + 0xC)[0]) for j in range(max(k, 0))) * 1.9


def _would_go(p, club):
    """Согласен ли наш игрок обсуждать переход в этот клуб (та же функция интереса, что при покупке)."""
    import staff_interest as I
    import willing
    return I.player_interest([p["ptr"]], club=club)[0] >= willing.MIN_INTEREST


def top_cap(p):
    """Сколько даст тот, кто держит игрока в целях: {"cap": $, "name"} или None. 05.04.2013 (probe/who_wanted.py, targets.py): клубы откладывают деньги под 2 % игроков
    135+, и ни срок контракта, ни репутация этого не меняют; 82 предложений 17 уходящих даром — ни одной ставки. Премрла просили за $569 тыс., а предел «Марибора» — $517 тыс."""
    import fmmem as M
    best = None
    for b in buyers(p):
        if b["name"] == "FC Baranovichi":
            continue
        v = M.safe_ask(CAP_FN, b["club"], (p["ptr"], b["record"], 0))
        v = v - 2 ** 32 if v >= 2 ** 31 else v
        if v > 0 and not _would_go(p, b["club"]):        # 29.05.2013 (probe/will_go.py): Марибор, «Белшина», «Соледад» — игрок туда не пойдёт, и ставки не будет
            continue
        if v > 0:
            v /= strain(b["club"])
        if v > 0 and (best is None or v * 1.9 * 0.98 > best["cap"]):
            best = {"cap": round(v * 1.9 * 0.98), "name": b["name"], "purse": b["purse"]}
    return best


def leaving(name):
    """Основной, который от нас уходит: отказался продлевать и контракт кончается в пределах полугода (market.leaving)."""
    try:
        import market
        import rating as R
        import fmmem as M
        gd, sq = R.squad(mode="fast")
        return name in market.leaving(sq, gd)
    except Exception:
        return False


STARTER, SAME = 1.5, 0.5      # основного, у которого есть почти равная замена (потеря не больше SAME пункта), — не дешевле стольких ценников


def starter_floor(p, value=0):
    """Минимум за основного: STARTER ценника и не меньше потери силы состава (сейчас и через год) × цена пункта × запас outgrown.MARGIN.
    02.08.2011: было «втрое дороже оценки» для всех — для Фири $854 тыс., хотя Хассан (142/173) сменяет его с потерей 0,35 пункта ≈ $50 тыс."""
    try:
        import outgrown as G
        import price_matrix as PM
        import rating as R
        gd, pl = R.squad(mode="fast", reserves=True)
        adult = [q for q in pl if (q.get("age") or 0) >= R.MIN_AGE]
        lost = max(G._loss(adult, set(), y, {p["name"]}).get(p["name"], 9) for y in (0, 1))
        if lost > SAME:                               # равной замены нет — прежняя цена (пользователь 23.12.2026)
            return None
        return round(max(STARTER * max(PM.tag(p, gd) or 0, value), G.MARGIN * max(lost, 0) * G._point_usd()))
    except Exception as e:
        __import__("fmapi").log({"type": "alert", "text": f"Минимум за основного не посчитан: {p.get('name')}", "detail": repr(e)[:150]})
        return None


FAX_DAYS, FAX_FLOOR = 60, 0.7  # столько дней после предложения по цене клубов дешевле FAX_FLOOR этой цены не отдаём


def fax_floor(name):
    """Просили цену, которую клубы готовы дать (contracts.offload, fax_sent.json): первая дешёвая ставка — не повод отдать. → $"""
    try:
        import rating as R
        when, usd = json.load(open(HERE.parent / "data" / "fax_sent.json", encoding="utf-8"))[name]
        today = datetime.date.fromisoformat(R.ES.fm_date_to_iso(__import__("fmmem").u32(R.ES.CURRENT_DATE))[:10])
        return round(FAX_FLOOR * usd) if 0 <= (today - datetime.date.fromisoformat(when)).days <= FAX_DAYS else 0
    except (OSError, ValueError, KeyError):
        return 0


def floor(p, verdict, value=0, buyer=None):
    """Ниже этой суммы не отдаём. verdict — основа / развивать / прочее (offers.verdict_of).
    18.12.2026 (пользователь):
    Тек (125, резерв) ушёл за $80 000 — вердикт (в основе не нашли) → 0,7 рынка. Кто в наших 25 по силе — не меньше GROW рынков"""
    k = MAIN if verdict == "основа" else GROW if verdict == "развивать" else OTHER
    if k < GROW and strong(p.get("name")):
        k = GROW
    base = round(max(k * market_usd(p["ca"], p["pa"], p.get("age") or 25), (3 if verdict in ("основа", "развивать") else 1.2) * value))
    ask = engine_ask(p, buyer)
    if verdict == "основа":
        base = min(base, starter_floor(p, value) or base)
    elif strong(p.get("name")):                       # 20.08.2011: Фири на день стал «резерв» → минимум $504 тыс. вместо $702 тыс.; ярлык на день не удешевляет
        base = max(base, starter_floor(p, value) or 0)
    if ask:
        kk = ASK_K["уходит"] if leaving(p.get("name")) else ASK_K.get(verdict, 1.0)
        base = max(base, round(kk * ask))
    return max(base, fax_floor(p.get("name")))


if __name__ == "__main__":
    import fmmem as M
    import offers as O
    import rating as R
    sys.stdout.reconfigure(encoding="utf-8")
    M.attach()
    import struct
    for p in sorted(R.squad(reserves=True)[1], key=lambda p: -p["ca"])[:20]:
        v = round(struct.unpack("<i", M.mem(p["ptr"] + 0x24, 4))[0] * 1.9)
        w = O.verdict_of(p["name"])[0]
        print(f"{p['name']:24}{p['age']:3} {p['ca']:4}/{p['pa']:3} {w:12} игра ${v:>7,}  было от ${round(v * (3 if w in O.KEEP_VERDICTS else 1.2)):>7,}  теперь от ${floor(p, w, v):>8,}")
