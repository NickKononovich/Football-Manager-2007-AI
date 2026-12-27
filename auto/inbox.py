"""Один разборщик всех писем (пользователь 16.12).
  python inbox.py            — какие письма ждут ответа (только память)
  python inbox.py sweep      — ответить на все

Как быстро: отметка письма (+0x20: 0xFFFE обязательно, 0xFFFD желательно, 0xFFFC особое) читается в памяти — экран открываем, только если кто-то ждёт.
Как решаем: вид письма (RTTI) → правило. Полный список видов и кнопок — news_catalog.json (извлечён из игры). Вопросы прессы — press_score.
Незнакомое обязательное письмо игру не останавливает: самый осторожный ответ + запись в data/inbox_unknown.json + тревога в журнал."""
import json
import re
import struct
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent / "engine"), str(HERE.parent / "fmhook"), str(HERE)]
import fmapi                 # noqa: E402
import fmmem as M            # noqa: E402
import fmui as U             # noqa: E402

DATA = HERE.parent / "data"
UNKNOWN, TIMES, DONE_F = DATA / "inbox_unknown.json", DATA / "inbox_times.jsonl", DATA / "inbox_done.json"
OPEN_NEWS = 0x517240
RED, YELLOW, GREY = 0xFFFE, 0xFFFD, 0xFFFC
LOOK = 90                                                     # столько последних писем проверяем
# кнопки, которые только показывают, — отвечать нечего
INFO = re.compile(r"^(View|Rules$|Rankings|Squad Numbers|Add To Notes|Attacking Table|National Pool|Make Recommendation|Choose Budgets|Set Friendly|Match Bid|Edit Friendly|Ultimatum|Reply$|.*Graph$)", re.I)
# вид письма → (кнопка, почему)
SIMPLE = {
    "ADVERT_RESPOND_NEWS": ("Continue Advert", "объявление о поиске пусть работает"),
    "INTERTOTO_DECISION_NEWS": ("Apply", "Европа — очки для рейтинга лиги и путь к Лиге чемпионов"),
    "RESERVE_TEAM_PARTICIPATION_NEWS": ("Accept", "дублю нужны матчи"),
    "NON_PLAYER_NATION_JOB_OFFER_NEWS": ("Decline Offer", "работаем только в Барановичах"),
    "RED_CARD_BAN_NEWS": ("Don't Appeal", "отказ по апелляции удлиняет бан"),
    "WORK_PERMIT_DECISION_NEWS": ("Appeal", "апелляция бесплатна, игрок нужен"),
    "TRANSFER_DELAYED_NEWS": ("Accept Delay", "переход дороже недели ожидания"),
}
SAFE = ("Don't Appeal", "Decline", "Decline Offer", "Reject", "Reject Offer", "Reject Request", "Reject Delay", "Delay", "Don't release person", "Don't release player",
        "Leave To Physio", "No", "Cancel", "Accept", "Yes", "Confirm")      # незнакомое обязательное: первое из этого списка


TRIES = {}                                                    # ключ → [день игры, попыток]: обязательное письмо может ждать чужого ответа


def _game_day():
    import export_state as E
    return M.u32(E.CURRENT_DATE)


def _advance():
    """advance.py, который сейчас работает: он запущен как __main__, вторая копия завела бы своё состояние."""
    main = sys.modules.get("__main__")
    return main if hasattr(main, "accept_own_signing") else __import__("advance")


def _items():
    import inbox_mem as I
    h = I.human()
    data, n = M.u32(h + 0x38), M.u32(h + 0x3C) & 0xFFFF
    k = min(n, LOOK)
    return struct.unpack(f"<{k}I", M.mem(data + 4 * (n - k), 4 * k)) if k else ()


def _done():
    return set(json.load(open(DONE_F, encoding="utf-8"))) if DONE_F.exists() else set()


def _hold():
    """Адреса писем, которые ждёт сама игра: NEWS_MANAGER 0x01629B9C, +0x10 — пары {письмо, менеджер}."""
    import inbox_mem as I
    try:
        return set(I.pending_addr())
    except Exception:
        return set()


def waiting(stuck=False):
    """[(важность, адрес, вид, ключ)] — письма, ждущие ответа и ещё не разобранные; только чтение памяти."""
    done, out, day = _done(), [], _game_day()
    hold = _hold() if stuck else ()                             # Continue стоит → открыть и те, что уже видели
    for a in _items():
        b = M.try_mem(a, 0x24)
        if not b:
            continue
        f = struct.unpack_from("<H", b, 0x20)[0]
        if f not in (RED, YELLOW, GREY):
            continue
        kind = (M.rtti(a) or "?").replace(".?AV", "").rstrip("@")
        key = f"{struct.unpack_from('<I', b, 0x14)[0]}:{struct.unpack_from('<I', b, 0x1C)[0]}:{kind}"
        if f != RED and key in done and a not in hold:         # желательное уже видели; обязательное — пока не закрыто
            continue                                           # hold: игра сама ждёт это письмо (01.06.2007: после падения отметка осталась от прошлой попытки)
        if TRIES.get(key, [0, 0])[0] == day and TRIES[key][1] >= 2:    # сегодня дважды открывали — ждём завтра
            continue
        out.append((0 if f == RED else 1, a, kind, key))
    return sorted(out, key=lambda x: x[0])


def _open(a):
    """Открыть письмо и дождаться его текста. → (текст, кнопки {текст: адрес}, варианты [(адрес, текст)])"""
    name, scr = U.screen_root()
    if name != "NEWS_SCREEN":
        nb = [b for b in U.buttons(["ACTION_BUTTON"]) if any(p.get("evid") == "NEWS" for _, p in U.action_fields(b["addr"], span=0xF0))]
        if not nb:
            return None
        U.press_addr(nb[0]["addr"], None, None)
        for _ in range(20):
            time.sleep(0.1)
            name, scr = U.screen_root()
            if name == "NEWS_SCREEN":
                break
        else:
            return None
    read = lambda: " ".join(t[3] for t in U.screen_texts(("TEXT",)) if 290 < t[0] < 720 and len(t[3]) > 12)
    before = read()
    M.get("/call", fn=hex(OPEN_NEWS), this=hex(scr), args=f"{a:#x},1")
    last, t0, buttons, radios = None, time.time(), {}, []
    while time.time() - t0 < 3:                                 # письмо ждёт ответа → дождаться и текста, и кнопок (30.05: прочли раньше, чем их нарисовали)
        time.sleep(0.1)
        tx = read()
        bs = [b for b in U.buttons(["ACTION_BUTTON", "RADIO_BUTTON"]) if b["abs"] != (0, 0) and b["abs"][0] > (200 if "RADIO" in b["class"] else 300) and b["abs"][1] > 180]
        buttons = {b["text"]: b["addr"] for b in bs if "ACTION" in b["class"] and b.get("text") and b["text"] not in ("Browse", "Show Filters", "Hide Filters")}
        radios = [(x, t) for x, t in ((b["addr"], (U.widget_text(b["addr"]) or b.get("text") or "")) for b in bs if "RADIO" in b["class"]) if t]
        if tx and tx == last and (tx != before or time.time() - t0 > 1) and (radios or any(b != "Confirm" for b in buttons)):
            break
        last = tx
    return last or "", buttons, radios


def _yes():
    """Окно «точно?» после нашего же решения."""
    time.sleep(0.4)
    y = [b for b in U.buttons(["ACTION_BUTTON"]) if b["abs"] != (0, 0) and b.get("text") == "Yes"]
    if U.current_dialogs() and len(y) == 1:
        U.press_addr(y[0]["addr"], None, None)
        time.sleep(0.5)


def _wanted(text):
    """Зовём ли сейчас этого человека (любой наш список предложений)."""
    for f in ("transfers_sent.json", "willing_sent.json"):
        try:
            for v in json.load(open(DATA / f, encoding="utf-8")).values():
                if v.get("sent") and not v.get("over") and not v.get("cancel") and __import__("transfers").about(v["name"], text):
                    return True
        except (OSError, ValueError, KeyError):
            continue
    return False


def _morale():
    """Мораль основы сейчас: {имя: 1..20} (PLAYER +0x48)."""
    try:
        sys.path.insert(0, str(HERE.parent / "engine"))
        import rating
        return {p["name"]: M.mem(p["ptr"] + 0x48, 1)[0] for p in rating.squad(mode="fast")[1]}
    except Exception:
        return {}


def _press_effect(said, kind, was, options=None):
    """03.11.2007 (пользователь): в день матча у троих мораль упала ровно на 10, хотя накануне была в порядке.
    Подозрение — наш ответ прессе. Пишем мораль до и после каждого ответа → data/press_morale.jsonl."""
    time.sleep(0.7)
    now = _morale()
    diff = {n: [was[n], now[n]] for n in was if n in now and was[n] != now[n]}
    with open(DATA / "press_morale.jsonl", "a", encoding="utf-8") as f:
        f.write(json.dumps({"date": A_date(), "said": said[:160], "kind": kind, "players": len(now), "changed": diff,
                            **({"options": options, "was": was} if options else {})}, ensure_ascii=False) + "\n")


def A_date():
    import export_state as E
    return E.fm_date_to_iso(M.u32(E.CURRENT_DATE))


def _press(text, buttons, radios):
    import press_score as P
    lost = 0
    try:
        d = json.load(open(DATA / "match_live.json", encoding="utf-8"))
        s = d["frames"][-1]["score"]
        lost = s[1 - d["us"]] - s[d["us"]]
    except Exception:
        pass
    rating = None
    try:
        for n, (avg, g, _) in __import__("player_talk").form().items():
            if re.search(r"\b" + re.escape(n.split()[-1]) + r"\b", text):
                rating = avg
    except Exception:
        pass
    opts = [t for _, t in radios]
    n, kind, w = P.choose(opts, text, _wanted(" ".join(opts)), lost, rating)
    was = _morale()
    U.press_addr(radios[n][0], None, None)
    time.sleep(0.25)
    if "Confirm" in buttons:
        U.press_addr(buttons["Confirm"], None, None)
    time.sleep(0.5)
    _yes()
    fmapi.log({"type": "decision", "text": "Ответ прессе", "detail": opts[n][:200], "alternatives": [o[:80] for i, o in enumerate(opts) if i != n], "reason": f"{kind}; вопрос: {text[:160]}"})
    _press_effect(opts[n], kind, was)
    return f"ответили: {kind}"


def _physio(text, buttons):
    low = text.lower()
    # грипп и мелочь — домой, чтобы не заразил; травма на месяцы — специалист; остальное — наш физиотерапевт
    order = ("Send Home", "Leave To Physio") if re.search(r"\bflu\b|virus|illness|cold\b", low) else ("Send To Specialist", "Leave To Physio") if "month" in low else ("Leave To Physio", "Send To Specialist")
    pick = next((b for b in order if b in buttons), None)      # 15.08.2007: нажал «View Draw» от другого письма → только свои кнопки
    if pick is None:                                  # 15.07.2007: письмо врача без кнопок (уже отвечено) — StopIteration три раза подряд
        return "прочитано, отвечать нечего"
    U.press_addr(buttons[pick], None, None)
    _yes()
    fmapi.log({"type": "decision", "text": f"Травма: {pick}", "detail": text[:200]})
    return f"травма: {pick}"


def _contract_end(text, buttons):
    """Контракт кончается: нужен составу — новый предложит contracts.auto, остальных отпускаем (пользователь)."""
    import rating as R
    import squad_plan as S
    gd, pl = R.squad(mode="fast", reserves=True)
    who = next((p for p in pl if re.search(r"\b" + re.escape(p["name"].split()[-1]) + r"\b", text)), None)
    keep = S.plan(pl, gd)["keep"]
    if who and (who["name"] in keep or (who["age"] or 99) <= 18 and who["pa"] >= 90):
        return f"{who['name']}: нужен, продление — contracts"
    if who and "Release From Club" in buttons:
        U.press_addr(buttons["Release From Club"], None, None)
        _yes()
        fmapi.log({"type": "decision", "text": f"Контракт кончился: {who['name']} уходит", "detail": f"{who['age']} лет, уровень {who['ca']}, вне состава"})
        return f"отпустили {who['name']}"
    if not who:                                       # 23.12.2026 (пользователь): не игрок —
        try:                                          # наш сотрудник → продление по его запросу (staff_hire.renew)
            import staff_special as SS
            import staff_hire as SH
            staff = next((n for n, _, _ in SS.club_people() if re.search(r"\b" + re.escape(n.split()[-1]) + r"\b", text)), None)
            if staff:
                r = SH.renew(staff, why="Контракт кончается — продлеваем")
                fmapi.log({"type": "decision" if not r.get("error") else "alert", "text": f"Продление тренера: {staff}" + (" — " + r["error"] if r.get("error") else ""),
                           "detail": text[:200]})
                return f"продление тренера {staff}: {'ошибка' if r.get('error') else 'предложено'}"
        except Exception as e:
            fmapi.log({"type": "alert", "text": "Продление тренера не вышло", "detail": repr(e)[:150]})
    return "оставляем как есть"


def _job(text, buttons, radios):
    """Вакансия в другом клубе: «не интересует» — остаёмся."""
    n = next((i for i, (_, t) in enumerate(radios) if "would not be interested" in t), None)
    n = next((i for i, (_, t) in enumerate(radios) if "Decline to comment" in t), 0) if n is None else n
    U.press_addr(radios[n][0], None, None)
    time.sleep(0.25)
    if "Confirm" in buttons:
        U.press_addr(buttons["Confirm"], None, None)
    time.sleep(0.4)
    return "вакансия: не интересует"


def _stay(text, buttons):
    """Чужая работа (сборная или клуб): отказ. Соглашаться нельзя никогда."""
    b = next((x for x in ("Reject Offer", "Reject", "Decline Offer", "Decline") if x in buttons), None)
    if not b:
        fmapi.log({"type": "alert", "text": "Чужое предложение работы: кнопки отказа нет", "detail": f"{list(buttons)[:8]}; {text[:200]}"})
        return "чужая работа: отказать не вышло"
    U.press_addr(buttons[b], None, None)
    time.sleep(0.8)
    _yes()
    fmapi.log({"type": "decision", "text": "Отказались от чужой работы: остаёмся в Барановичах", "detail": text[:250]})
    return "чужая работа: отказ"


def _lower_wage(text, buttons):
    """Наш игрок согласен уйти на меньшую зарплату, если доплатим: платим, если это меньше 60 % оставшейся у нас зарплаты и он лишний."""
    import transfer_list as T
    import contracts as C
    m = re.search(r"\$([\d,.]+)(K|M)?", text)
    ask = round(float(m[1].rstrip(".").replace(",", "")) * {"K": 1e3, "M": 1e6}.get(m[2], 1)) if m else None
    who = next((n for n in C.read_memory() if re.search(r"\b" + re.escape(n.split()[-1]) + r"\b", text)), None)
    import datetime
    import rating as R
    gd, pl = R.squad(mode="fast", reserves=True)
    c = C.read_memory().get(who) or {}
    rest = (c.get("wage") or 0) * (datetime.date.fromisoformat(c["end"]) - datetime.date.fromisoformat(gd)).days / 30.4 if c.get("end") else 0
    ok = ask is not None and who in T.spare(pl, gd) and ask <= 0.6 * rest
    U.press_addr(buttons["Accept" if ok else "Reject"], None, None)
    _yes()
    fmapi.log({"type": "decision", "text": f"Доплата за уход {who}: {'платим' if ok else 'отказ'}", "detail": f"просит ${ask}, осталось зарплаты ${rest:,.0f}"})
    return f"доплата {who}: {'да' if ok else 'нет'}"


def _unknown(red, kind, text, buttons, radios):
    book = json.load(open(UNKNOWN, encoding="utf-8")) if UNKNOWN.exists() else {}
    act = [b for b in buttons if not INFO.match(b)]
    book[kind] = {"buttons": list(buttons), "options": [t for _, t in radios][:8], "text": text[:500], "red": red}
    __import__("safe_json").dump(book, UNKNOWN)
    if not red or not act:
        return "незнакомое, ответ не обязателен"
    pick = next((s for s in SAFE if s in act), act[0])
    U.press_addr(buttons[pick], None, None)
    _yes()
    fmapi.log({"type": "alert", "text": f"Новое письмо: {kind} — осторожный ответ «{pick}»", "detail": f"кнопки {list(buttons)}; {text[:200]}"})
    return f"незнакомое: {pick}"


def _money(t):
    m = re.search(r"\$([\d.,]+)\s*([KM]?)", t)
    return float(m[1].replace(",", "")) * {"K": 1e3, "M": 1e6}.get(m[2], 1) if m else None


def _choose_budgets(text):
    """21.12.2026 (пользователь): зарплатный бюджет — узкое место усиления (зима 2015: свободно $4,6K при $2 млн
    на счету), а кнопку «Choose Budgets» в письме о бюджете (каждый февраль) считали справочной. Совет предлагает несколько пар
    «трансферный / зарплатный бюджет»: берём вариант с самым большим зарплатным, если трансферного остаётся не меньше MIN_TRANSFER_SHARE
    от предложенного. Экран пишем в data/probe/choose_budgets.json — устройство пока не видели."""
    import json as _j
    bs = [b for b in U.buttons(None) if b["abs"] != (0, 0)]
    cb = next((b for b in bs if (b.get("text") or U.widget_text(b["addr"]) or "").strip() == "Choose Budgets"), None)
    if not cb:
        return "бюджет: кнопки «Choose Budgets» нет"
    U.press_addr(cb["addr"], None, "Письмо о бюджете: Choose Budgets")
    time.sleep(2)
    bs = [b for b in U.buttons(None) if b["abs"] != (0, 0)]
    texts = [t[3] for t in U.screen_texts(("TEXT",)) if len(t[3]) > 3]
    radios = [(b["addr"], (U.widget_text(b["addr"]) or b.get("text") or "")) for b in bs if "RADIO" in b["class"]]
    pops = {}
    for b in bs:
        if "POPUP" in b["class"]:
            try:
                pops[b["addr"]] = [(t, it) for t, _, it in U.popup_items(b["addr"])]
            except Exception:
                pass
    dump = {"screens": U.current_screens(), "dialogs": U.current_dialogs(), "texts": texts[:60],
            "radios": [t for _, t in radios], "popups": {hex(k): [t for t, _ in v][:20] for k, v in pops.items()},
            "buttons": [(b["class"], (b.get("text") or "")[:60]) for b in bs if b.get("text")][:60]}
    _j.dump(dump, open(DATA / "probe" / "choose_budgets.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    # варианты: строки с двумя суммами — первая трансферный, вторая зарплатный (как в тексте письма)
    opts = []
    for addr, t in radios:
        ms = re.findall(r"\$[\d.,]+\s*[KM]?", t)
        if len(ms) >= 2:
            opts.append((addr, _money(ms[0]), _money(ms[1]), t, "radio"))
    for paddr, items in pops.items():
        for t, it in items:
            ms = re.findall(r"\$[\d.,]+\s*[KM]?", t)
            if len(ms) >= 2:
                opts.append(((paddr, t), _money(ms[0]), _money(ms[1]), t, "popup"))
    # 22.12.2026 (07.02.2016, экран записан): два выпадающих списка — трансферный ['$180,000', '$525,000', '$775,000'] и зарплатный
    # ['$275K p/m', '$240K p/m', '$220K p/m'], пары по номеру строки (больше зарплатный — меньше трансферный), кнопки «Ok»/«Cancel»
    if not opts and len(pops) == 2:
        wage_p = next((a for a, v in pops.items() if v and all("p/m" in t for t, _ in v)), None)
        tr_p = next((a for a in pops if a != wage_p), None)
        if wage_p and tr_p and len(pops[wage_p]) == len(pops[tr_p]):
            for (tt, _), (wt, _) in zip(pops[tr_p], pops[wage_p]):
                tv, wv = _money(tt), _money(wt.replace("p/m", ""))
                if tv is not None and wv is not None:
                    opts.append(((wage_p, wt), tv, wv, f"трансферы {tt}, зарплаты {wt}", "popup"))
    base = _money(text) or 0
    good = [o for o in opts if o[1] is not None and o[2] is not None and o[1] >= MIN_TRANSFER_SHARE * base]
    if not good:
        for t in ("Cancel", "Back", "Close"):
            c = [x for x in bs if x.get("text") == t]
            if c:
                U.press_addr(c[0]["addr"], None, f"Бюджет: {t} — варианты не прочитаны")
                break
        fmapi.log({"type": "alert", "text": "Бюджет: варианты не прочитаны — выбор не сделан", "detail": str(dump)[:700]})
        return "бюджет: варианты не прочитаны (экран записан)"
    pick = max(good, key=lambda o: o[2])
    if pick[4] == "radio":
        U.press_addr(pick[0], None, None)
    else:
        U.choose(pick[0][0], pick[0][1])
    time.sleep(0.5)
    for t in ("Confirm", "OK", "Ok", "Done", "Accept"):
        c = [x for x in U.buttons(["ACTION_BUTTON"]) if x.get("text") == t and x["abs"] != (0, 0)]
        if c:
            U.press_addr(c[0]["addr"], None, f"Бюджет: {t}")
            break
    _yes()
    fmapi.log({"type": "decision", "text": f"Бюджет на сезон: зарплаты ${pick[2]:,.0f}, трансферы ${pick[1]:,.0f}",
               "detail": f"выбор из {len(opts)}: " + "; ".join(o[3][:60] for o in opts)})
    return f"бюджет выбран: зарплаты ${pick[2]:,.0f}"


MIN_TRANSFER_SHARE = 0.25   # трансферного бюджета оставляем не меньше этой доли от предложенного (покупки за деньги тоже бывают)


INTL_DAYS = 21      # столько дней после вызова в сборную игрок не в составе (международное окно)


def answer(a, kind, red):
    """Ответить на одно письмо. → что сделано."""
    got = _open(a)
    if got is None:
        return "входящие не открылись"
    text, buttons, radios = got
    A = _advance()
    if kind == "TRANSFER_OFFER_NEWS":
        return "предложение клуба: " + str(__import__("offers").handle())
    if kind in ("TRANSFER_OFFER_CONTRACT_NEWS", "TRANSFER_NEGOTIATION_NEWS"):
        T = __import__("transfers")
        return f"наша покупка: {T.answers()}"
    if kind == "PLAYER_IN_NATIONAL_SQUAD_NEWS":          # 18.12.2026, пользователь
        try:                                            # (Михо 11.05.2010: узнали лишь из окна при выходе на матч, состав пересобирали)
            import datetime
            import json as _j
            import rating as R
            import export_state as ES
            gd = ES.fm_date_to_iso(M.u32(ES.CURRENT_DATE))
            names = [p["name"] for p in R.squad(mode="fast", reserves=True)[1] if p["name"] and p["name"] in text]
            path = HERE.parent / "data" / "unavailable.json"
            unav = _j.load(open(path, encoding="utf-8")) if path.exists() else {}
            # 21.12.2026 (Нафтан 13.06.2015: Герра и Фигероа «в сборной» 21 день с 26.05, в воротах — полевой): держим до последней даты
            # матча сборной из письма (+2 дня на дорогу), а не 21 день
            mons = {m: i + 1 for i, m in enumerate(("January", "February", "March", "April", "May", "June", "July", "August", "September",
                                                    "October", "November", "December"))}
            ds = [datetime.date(int(y), mons[mn], int(d)) for d, mn, y in re.findall(r"(\d{1,2})(?:st|nd|rd|th)? (" + "|".join(mons) + r") (\d{4})", text)]
            until = str(max(ds) + datetime.timedelta(days=2)) if ds else None
            for n in names:
                unav[n] = ["вызван в сборную", gd] + ([until] if until else [])
            _j.dump(unav, open(path, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
            if names:
                fmapi.log({"type": "decision", "text": f"В сборной: {', '.join(names)}", "detail": f"в состав не ставим {INTL_DAYS} дней; {text[:160]}"})
            return f"сборная: {', '.join(names) or 'наших нет'}"
        except Exception as e:
            return f"сборная: не разобрано ({str(e)[:60]})"
    if kind == "SQUAD_NUMBERS_NEWS":                   # 30.03.2010: каждый сезон — «осторожный ответ», хотя номера раздаёт match.submit_numbers_if_needed
        try:
            import match as MA
            # 22.12.2026: писали «розданы и поданы», даже когда экрана номеров не было и ничего не делали
            return "номера: розданы и поданы" if MA.submit_numbers_if_needed() else "номера: экрана номеров нет — подадим перед матчем"
        except Exception as e:
            return f"номера: подадим перед матчем ({str(e)[:60]})"
    if kind == "SQUAD_SELECTION_NEWS" or ("Respond" in buttons and "register players" in (text or "")):
        # 06.07.2011 (пользователь): заявка на ЛЧ открывает
        # экран заявки; без неё Continue. Auto Select → Confirm Selection
        import squad_register as SR                   # fmui — общий U модуля (локальный импорт делал U локальной во всей answer → UnboundLocalError, 29.09.2011)
        find = lambda: [x for x in U.buttons(["ACTION_BUTTON"]) if x["abs"] != (0, 0) and x.get("text") == "Respond"]
        if find() and not SR.is_open():
            __import__("reg_guard").before()          # сейв до заявки (пользователь 23.12.2026) — на случай отката
        b = find()                                    # после сохранения экран пересобран — кнопку ищем заново
        if b and not SR.is_open():
            U.press_addr(b[0]["addr"], None, "Respond: заявка на турнир")
            U.wait(SR.is_open, 5, settle=0.5)
        r = SR.register()
        return f"заявка на турнир: {r}"
    if kind == "CLUB_TRANSFER_BUDGET_ANNOUNCEMENT_NEWS":
        return _choose_budgets(text)
    if kind == "OWN_PLAYER_MEDIA_COMMENT_NEWS_ITEM" and "Respond To Comment" in buttons:
        # 21.12.2026 (BACKLOG «Ответ на слова игрока в прессе»): варианты ответа неизвестны — один раз открываем «Respond To Comment»,
        # записываем варианты (inbox_unknown.json → respond_options) и закрываем, ничего не выбрав. Правило ответа — по записи
        book = json.load(open(UNKNOWN, encoding="utf-8")) if UNKNOWN.exists() else {}
        if not (book.get(kind) or {}).get("respond_options"):
            try:
                U.press_addr(buttons["Respond To Comment"], None, "Ответ на слова игрока: смотрим варианты")
                time.sleep(1.5)
                bs = [b for b in U.buttons(["ACTION_BUTTON", "RADIO_BUTTON", "POPUP_BUTTON"]) if b["abs"] != (0, 0)]
                opts = [U.widget_text(b["addr"]) or b.get("text") or "" for b in bs if "RADIO" in b["class"]]
                acts = [b.get("text") for b in bs if "ACTION" in b["class"] and b.get("text")]
                pops = {b.get("text"): [t for t, _, _ in U.popup_items(b["addr"])][:12] for b in bs if "POPUP" in b["class"] and b.get("text")}
                book.setdefault(kind, {})["respond_options"] = {"radios": opts[:12], "buttons": acts[:20], "popups": pops,
                                                                 "screens": U.current_screens(), "dialogs": U.current_dialogs(),
                                                                 "texts": [t[3][:120] for t in U.screen_texts(("TEXT",)) if len(t[3]) > 12][:20]}
                __import__("safe_json").dump(book, UNKNOWN)
                fmapi.log({"type": "check", "text": "Ответ на слова игрока: варианты записаны", "detail": str(book[kind]["respond_options"])[:600]})
            except Exception as e:
                fmapi.log({"type": "alert", "text": "Ответ на слова игрока: варианты не прочитаны", "detail": repr(e)[:150]})
            for t in ("Cancel", "Back", "Close", "No"):                 # ничего не выбираем
                c = [x for x in U.buttons(["ACTION_BUTTON"]) if x.get("text") == t and x["abs"] != (0, 0)]
                if c:
                    U.press_addr(c[0]["addr"], None, f"Ответ на слова игрока: {t}")
                    time.sleep(0.8)
                    break
            else:                                       # кнопки закрытия нет — пункт меню экрана или Esc
                try:
                    U.choose_modal("Cancel", why="Ответ на слова игрока: Cancel (меню)")
                except Exception:
                    M.get("/key", vk="0x1B")
                time.sleep(0.8)
            return "слова игрока: варианты ответа записаны"
    if kind == "FRIENDLY_INVITATION_NEWS":
        return f"приглашение: {A.answer_friendly()}"
    if kind == "HUMAN_NON_PLAYER_CONTRACT_OFFER_NEWS":
        # 07.08.2011 (пользователь): то же письмо, что и о своём
        # новом контракте, но без → не узнавали, и игра стояла
        if "View Offer" not in buttons or "opportunity to" in text:
            return _stay(text, buttons)
        r = A.answer_manager_contract()
        if r == "чужой" or r is False and "Baranovichi" not in text:
            again = _open(a)                              # окно контракта закрыто — письмо открываем заново
            return _stay(again[0], again[1]) if again else "чужая работа: письмо не открылось"
        return f"контракт менеджера: {r}"
    if {"Agree to termination", "Accept Request"} & set(buttons):
        return f"расторжение или просьба уйти: {__import__('transfer_list').answer_letter()}"
    if kind == "TRANSFER_OFFER_CONFIRMATION_NEWS" or {"Accept", "Cancel"} <= set(buttons):
        return f"подписание: {A.accept_own_signing(chain=False)}"
    if "Negotiate" in buttons:
        return f"переговоры: {__import__('staff_hire').negotiate()}"
    if kind in ("MANAGER_RESIGNS_NEWS", "MANAGER_SACKING_NEWS") and radios:
        return _job(text, buttons, radios)
    if radios and "Confirm" in buttons:
        return _press(text, buttons, radios)
    if "QUESTION" in kind:                                     # варианты ещё не нарисованы: не считать разобранным
        return "варианты не открылись"
    if "PHYSIO" in kind or {"Leave To Physio"} & set(buttons):
        return _physio(text, buttons)
    if kind == "LOWER_WAGE_COMPENSATION_WANTED_NEWS" and {"Accept", "Reject"} <= set(buttons):
        return _lower_wage(text, buttons)
    if "CONTRACT_EXPIRE" in kind or "CONTRACT_AGE" in kind:
        return _contract_end(text, buttons)
    if kind in SIMPLE and SIMPLE[kind][0] in buttons:
        b, why = SIMPLE[kind]
        U.press_addr(buttons[b], None, None)
        _yes()
        fmapi.log({"type": "decision", "text": f"Письмо: {b}", "detail": f"{why}; {text[:160]}"})
        return f"{b} — {why}"
    if not radios and all(INFO.match(b) for b in buttons):
        return "прочитано, отвечать нечего"
    return _unknown(red, kind, text, buttons, radios)


def sweep(limit=25, stuck=False):
    """Разобрать всё, что ждёт. → число писем, на которые ответили."""
    todo = waiting(stuck)
    if not todo:
        return 0
    t0, done, n, notes = time.time(), _done(), 0, []
    for pr, a, kind, key in todo[:limit]:
        t, day = time.time(), _game_day()
        TRIES[key] = [day, (TRIES[key][1] if TRIES.get(key, [0])[0] == day else 0) + 1]
        try:
            what = answer(a, kind, pr == 0)
        except Exception as e:
            what = f"сбой: {type(e).__name__}: {e}"[:160]
            fmapi.log({"type": "alert", "text": f"Письмо {kind} не разобрано", "detail": what})
        if U.current_dialogs():                                  # окно осталось — дальше разберётся answer_known_dialog
            notes.append((kind, what + "; осталось окно"))
            break
        if "варианты не открылись" in what and TRIES[key][1] >= 2:  # 02.06.2007: вопрос о сыгранном матче — игра сама убрала варианты
            what = "вопрос устарел, вариантов уже нет"
        if "не открылись" not in what and "сбой" not in what:
            done.add(key)
        n += not any(x in what for x in ("нечего", "не открылись", "устарел", "оставляем как есть", "незнакомое, ответ не"))
        notes.append((kind, what))
        with open(TIMES, "a", encoding="utf-8") as f:
            f.write(json.dumps({"kind": kind, "red": pr == 0, "sec": round(time.time() - t, 2), "what": what}, ensure_ascii=False) + "\n")
    json.dump(sorted(done)[-3000:], open(DONE_F, "w", encoding="utf-8"))
    fmapi.log({"type": "review", "text": f"Письма: разобрано {len(notes)} за {time.time() - t0:.0f} с", "detail": "; ".join(f"{k}: {w}" for k, w in notes)[:900]})
    return n


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    M.attach()
    t = time.time()
    if sys.argv[1:] == ["sweep"]:
        print("ответов", sweep(), f"{time.time() - t:.1f} с")
    else:
        w = waiting()
        print(f"ждут ответа {len(w)} за {time.time() - t:.2f} с")
        for pr, a, k, key in w:
            print("  обязательно" if pr == 0 else "  желательно ", k, hex(a))
