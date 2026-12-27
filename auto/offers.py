"""Трансферные предложения за наших игроков — решение движка, без ИИ.

  python -I offers.py        — если в новостях есть «Respond», открыть предложение, решить, ответить

Найдено 14.12.2026 (Динамо Брест за Чудука): предложение блокирует Continue, пока нет ответа.
  NEWS_SCREEN: ACTION_BUTTON «Respond» (событие grsc) → TRANSFER_OFFER_SCREEN (текст «… is currently valued at $X.
  <клуб> are offering $A up front then $B over N months … $C after …»), пункты бокового меню «Accept Proposal»,
  «Stall Offer», «Reject Proposal» (evid fini). Reject → TRANSFER_REASON_DIALOG: RADIO_BUTTON причины (setr, reas)
  и инструкции (rejn/reja/ralo/rala), «Yes» без события → Enter.
Правило v1: игрока со вердиктом «основа»/«развивать» продаём только за ≥ 3× оценки (сумма всех частей),
остальных — за ≥ 1.2× оценки; иначе отказ с причиной.
"""
import re
import os
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "fmhook"))
sys.path.insert(0, str(HERE.parent / "engine"))
import fmapi  # noqa: E402
import fmmem as M  # noqa: E402
import fmui as U  # noqa: E402

KEEP_VERDICTS = {"основа", "развивать"}


def _money(s):
    s = s.replace(",", "")
    m = re.match(r"\$?([\d.]+)\s*([KkMm]?)", s)
    if not m:
        return 0
    v = float(m.group(1))
    return int(v * (1000 if m.group(2).lower() == "k" else 1_000_000 if m.group(2).lower() == "m" else 1))


def respond_button():
    for b in U.buttons(["ACTION_BUTTON"]):
        if b.get("text") == "Respond" and U.widget_info(b["addr"])["pos"] != (0, 0):
            return b["addr"]
    return None


def parse_plain(texts):
    """Предложение без слов «are offering» — условия отдельными строками (13.11.2007, Гончарук: «currently valued at $2,000. The offer also includes a 20% of
    next sale clause» и «- Potential value of transfer is in excess of $3,000»; 09.08.2007, Крган: «- Overall value of transfer is $0»). → как read_offer или None."""
    # 20.12.2026: 17.06.2014 Перич ($350 000) — на экране подсказка игры «When sending a player out on loan, a club can prevent …» →
    # « loan» в тексте → приняли за аренду, «не прочитано — отказ по умолчанию». Подсказки («When …», «Processing…») не в счёт
    texts = [t for t in texts if not re.match(r"(When |Processing|Next Available|View Highlights)", t)]
    tx = " | ".join(texts)
    m = re.search(r"'s ([^|]+?) is currently valued at (\$[\d,.]+[KM]?)", tx)
    v = re.search(r"(?:Overall|Potential) value of transfer is (?:in excess of )?(\$[\d,.]+[KM]?)", tx)
    # 16.01.2010 (Мирный, $75 000): подсказка «Players at parent clubs are more open to accepting loan offers…» — опять «аренда» → отказ.
    # Об аренде говорят только строки о самом игроке или условия (с «- »), остальное — подсказки
    if not m or not v or any(" loan" in t and ("Baranovichi's" in t or t.startswith("-") or " offer" in t and m.group(1).split()[-1] in t) for t in texts):
        return None
    pct = re.search(r"(\d+)% of next sale", tx)
    club = next((t for t in texts[:2] if 2 < len(t) < 40 and "," not in t and not re.match(r"\d+\.", t)), "клуб")
    total = _money(v.group(1).rstrip("."))
    return {"player": m.group(1), "value": _money(m.group(2).rstrip(".")), "club": club, "total": total, "parts": [total], "next_sale_pct": int(pct.group(1)) if pct else 0, "text": tx[:900]}


def remember_screen():
    """Всё устройство экрана предложения — в data/offer_screens.jsonl: по нему научим скрипт просить встречную цену (пользователь 17.12.2026)."""
    import json
    row = {"texts": [t[3][:200] for t in U.screen_texts()], "screens": U.current_screens(), "buttons": [], "menus": {}}
    for b in U.buttons(None):
        if b.get("abs") == (0, 0):
            continue
        row["buttons"].append([M.rtti(b["addr"]).replace(".?AV", "").rstrip("@"), b.get("text") or U.widget_text(b["addr"])])
        if "POPUP" in row["buttons"][-1][0]:
            try:
                row["menus"][str(b.get("text"))] = [t for t, _, _ in U.popup_items(b["addr"])]
            except Exception:
                pass
    try:                                              # боковое меню целиком: в нём и должна быть встречная цена
        src = M.u32(U.modal_menu_of("Reject Proposal")[0] + 0x5C)
        mil = M.u32(src + 0x24)
        arr, n = M.u32(mil + 4), M.u32(mil + 8) & 0xFFFF
        row["side"] = [{k: str(v)[:60] for k, v in U.item_props(M.u32(arr + 4 * i)).items()} for i in range(min(n, 40))]
    except Exception as e:
        row["side"] = repr(e)[:150]
    row["on"] = {t: _on(t) for t in ("Accept Proposal", "Reject Proposal", "Negotiate", "Negotiate Proposal", "Make Counter Offer", "Suggest Terms", "Delay Response", "Withdraw") if U.find_menu_item(t)}
    with open(HERE.parent / "data" / "offer_screens.jsonl", "a", encoding="utf-8") as f:
        f.write(json.dumps(row, ensure_ascii=False) + "\n")


def letters(name=None, days=14):
    """02.02.2011: письма с предложениями за наших — из памяти (TRANSFER_OFFER_NEWS): точная сумма и клуб. На экране клуб часто не назван («клуб из
    письма»), и потолок покупателя не считался: Иванова отдали по первой ставке. +0x20 (младшее слово): 0 — приняли, 5 — отказали, 6 — встречная цена,
    другое — без ответа (07.02.2011, Пири: не FFFF, клуб не узнали); +0x28 игрок + 0xD4; +0x2C команда покупателя; +0x3C номер предложения; +0x40 сумма £. → [{…}], у письма бывает копия — берём одну"""
    import datetime
    import export_state as E
    import rating as R
    pl = R.squad(mode="fast", reserves=True)[1]
    me = ours(name, pl) if name else None
    if name and me is None:
        return []
    who = {p["ptr"] + 0xD4: p["name"] for p in pl}
    today, out = datetime.date.fromisoformat(E.fm_date_to_iso(M.u32(E.CURRENT_DATE))), {}
    for o in M.steady("TRANSFER_OFFER_NEWS")[0]:
        d, p = E.fm_date_to_iso(M.u32(o + 0x14)), who.get(M.u32(o + 0x28))
        if not d or not p or (me and p != me["name"]) or not 0 <= (today - datetime.date.fromisoformat(d)).days <= days:
            continue
        t = M.u32(o + 0x2C)
        c = M.u32(t + 0x38) if t else 0
        ans = M.u32(o + 0x20) & 0xFFFF
        key = (M.u32(o + 0x1C), M.u32(o + 0x3C))
        if key not in out or ans in (0, 5):
            out[key] = {"player": p, "date": d, "club": M.fm_string(c + 0x20) if c else "", "usd": round(M.u32(o + 0x40) * 1.9), "answer": ans}
    return sorted(out.values(), key=lambda x: (x["date"], x["usd"]))


def this_letter(off):
    """Письмо, чей экран открыт: тот же игрок, без ответа, сумма на экране (округлена) — та же. → запись letters или None"""
    wait = [x for x in letters(off["player"]) if x["answer"] not in (0, 5, 6)]      # 6 — ответили встречной ценой
    # 09.02.2011: ЦСКА за Пири — $200 000 частями, в письме сумма 0 → если без ответа одно письмо, это оно
    hit = [x for x in wait if abs(x["usd"] - off["total"]) <= max(1500, 0.04 * off["total"])] or [x for x in wait if not x["usd"]]
    return hit[-1] if len({x["club"] for x in hit}) == 1 else None


DEAR, PATIENCE, EARLY = 50_000, 30, 1.2      # от такой оценки торгуемся; столько дней на продаже просим EARLY оценки игры
BEST = 0.9                     # ставку меньше такой доли лучшей живой ставки за того же игрока не принимаем


def better_bid(off):
    """Лучшая ставка другого клуба за того же игрока, на которую ещё не ответили отказом. → запись letters или None"""
    # принятая ставка живёт до сделки 3–4 дня: 09.02.2011 из-за сорванной сделки с «Динамо» (02.02) отказали Пловдиву
    all_, new = letters(off["player"], days=10), letters(off["player"], days=5)
    rest = [x for x in all_ if (x["answer"] not in (0, 5, 6) or x["answer"] == 0 and x in new) and x["club"] != off.get("club") and off["total"] < BEST * x["usd"]]
    return max(rest, key=lambda x: x["usd"]) if rest else None


def read_offer():
    txt = " ".join(t[3] for t in U.screen_texts() if t[2] == "TEXT" and "valued at" in t[3])
    m = re.search(r"'s (.+?) is currently valued at (\$[\d,.]+[KM]?)\. (.+?) are offering (.+?) for ", txt)
    if not m:
        return parse_plain([t[3] for t in U.screen_texts() if len(t[3]) > 2])
    player, value, club, terms = m.group(1), _money(m.group(2)), m.group(3), m.group(4)
    # 19.12.2026: «… valued at $40,000. Baranovichi have set an asking price of $500,000 for Komac.  Dinamo Minsk are offering …» —
    # клубом записали всю фразу о нашей цене; клуб — последнее предложение перед «are offering»
    club = re.split(r"\.\s+", club)[-1].strip()
    # 18.12.2026 (пользователь): Тек → в попала НАША цена $120 000: насчитали $200 000 и согласились, ушёл за $80 000.
    # Части — только из условий после «are offering»
    rest = txt.split(" are offering ", 1)[1] if " are offering " in txt else txt.split("valued at", 1)[1]
    parts = [_money(x) for x in re.findall(r"\$[\d,.]+[KM]?", rest)]
    pct = re.search(r"(\d+)% of next sale", txt)
    return {"player": player, "value": value, "club": club, "total": sum(parts), "parts": parts,
            "next_sale_pct": int(pct.group(1)) if pct else 0, "text": txt}


def ours(name, pl):
    """Наш игрок по имени из письма. 10.01.2010: игра звала Оливейру коротко — «Victor»; точного совпадения не было →
    вердикт «?», порог как у рядового ($216 тыс.), встречная цена $270 тыс. за лучшего игрока. Полное имя, иначе
    единственное совпадение по имени или фамилии (если совпадений несколько — не угадываем)."""
    exact = [x for x in pl if x["name"] == name]
    if exact:
        return exact[0]
    words = set(name.split())
    part = [x for x in pl if words and x["name"].strip() and (words <= set(x["name"].split()) or x["name"].split()[-1] == name.split()[-1])]
    return part[0] if len(part) == 1 else None


def verdict_of(name):
    import rating as R
    gd, pl = R.squad(reserves=True)                   # 19.12.2026: Комач в дубле → «?» (не найден), порог как у рядового
    xi, subs = R.pick_442(pl)
    R.verdicts(pl, xi, subs)
    p = ours(name, pl)
    return (p["verdict"], p["verdict_why"]) if p else ("?", "игрок не найден в составе")


def _radio(text):
    for b in U.buttons(None):
        if M.rtti(b["addr"]) == ".?AVRADIO_BUTTON@@" and U.widget_text(b["addr"]) == text:
            return b["addr"]
    return None


def reject(reason="The club feel the offer isn't good enough",
           rule="No instructions"):
    # 02.08.2011: было «Reject all offers of a lower or equivalent value» — и дальше игра отказывала сама, не показывая письма как вопрос:
    # за Фири ЦСКА и киевское «Динамо» четыре раза с 29.06 давали по $859 тыс. (оценка $285 тыс.), скрипт их не видел. Решаем всегда сами
    U.press_menu_item("Reject Proposal", "Трансфер: Reject Proposal")
    t0 = time.time()
    while "TRANSFER_REASON_DIALOG" not in U.current_dialogs() and time.time() - t0 < 6:
        time.sleep(0.5)
    try:                                              # какие причины и правила отказа вообще есть: «Reject all offers of a lower…» само ставит игроку дешёвую запрошенную цену
        seen = sorted({U.widget_text(b["addr"]) for b in U.buttons(None) if M.rtti(b["addr"]) == ".?AVRADIO_BUTTON@@"} - {""})
        (HERE.parent / "data" / "reject_reasons.json").write_text(__import__("json").dumps(seen, ensure_ascii=False, indent=1), encoding="utf-8")
    except Exception:
        pass
    for t in (reason, rule):
        a = _radio(t)
        if a:
            U.press_addr(a, None, f"Причина/инструкция: {t}")
    time.sleep(0.5)
    M.get("/key", vk="0x0D")             # «Yes» без события — клавиша по умолчанию
    time.sleep(2)


COUNTERS, HOPE, BARGAIN, QUIET = HERE.parent / "data" / "counters.json", 0.05, 1.25, 60


FAIR = 0.8                     # 25.03.2010: за лишнего Азовского (оценка $95 000, $1 300 в месяц до 2012) давали $85 000 — отказали, покупатель пропал. Если
                               # торговаться не вышло, лишнего отдаём от такой доли оценки игры
NEAR = 0.9                     # 26.06.2013: цену не выше потолка ИИ-клуб принимает ровно (0x89D6C0) — просим почти весь потолок, а не свой порог
MORE, AGAIN = 1.1, 14          # и за подходящую ставку просим больше, если покупатель уже отложил хотя бы на столько больше; не чаще раза в 14 дней


def cap_of(off):
    """Потолок покупателя (price.buyer_cap) или None — тогда торгуемся по-старому."""
    try:
        import price
        import rating as R
        me = ours(off["player"], R.squad(reserves=True)[1])
        cap = price.buyer_cap(me, off.get("club")) if me else None
        # молодёжную цель клуб оценивает иначе: «Рубин» за Нагбе дал $70 тыс., а функция потолка — $20 тыс. → такой потолок не в счёт
        return cap if cap and cap["cap"] >= off["total"] else None
    except Exception as e:
        fmapi.log({"type": "alert", "text": f"Потолок покупателя за {off['player']} не посчитан", "detail": repr(e)[:200]})
        return None


def counter(off, need, cap=None):
    """Встречная цена: сумма в то же окно и пункт бокового меню «Make New Proposal» (evid fini, trde 3; экран записан 17.11.2007, Гончарук). Пользователь 17.12.2026. Просим на четверть выше нашего порога; клубу, который дал меньше HOPE порога или уже получал от нас цену, — отказ. → True, если отправили"""
    import json
    import transfer_offer as T
    import export_state as E
    import datetime
    today = E.fm_date_to_iso(M.u32(E.CURRENT_DATE))
    try:
        done = json.load(open(COUNTERS, encoding="utf-8"))
    except (OSError, ValueError):
        done = {}
    key, ask = f"{off['player']}|{off['club']}", int(round(need * BARGAIN, -3))
    last = done.get(key)
    since = (datetime.date.fromisoformat(today) - datetime.date.fromisoformat(last["date"])).days if last else -1
    raised = last and off["total"] > MORE * last["bid"]      # 07.07.2013: ЦСКА забрал ставку, а через 9 дней вернулся с $1,5 млн вместо $200 тыс. → торгуемся снова
    if cap:                                           # 22.12.2026: потолок покупателя известен — просим ровно то, что он заплатит
        if cap["cap"] < need or 0 <= since < AGAIN and not raised:
            fmapi.log({"type": "review", "text": f"Торг за {off['player']}: {cap['name']} даст не больше ${cap['cap']:,}",
                       "detail": f"наш порог ${int(need):,}, отложено ${cap['purse']:,}, давали ${off['total']:,} — встречную цену не шлём"})
            return False
        # ЦСКА за Монтейру давал $250 тыс. при потолке $6,6 млн; просили бы $1,09 млн — свой порог
        pays = NEAR * min(cap["cap"], cap["money"])
        if pays < need:
            fmapi.log({"type": "review", "text": f"Торг за {off['player']}: у {cap['name']} столько нет", "detail": f"порог ${int(need):,}, свободно ${cap['money']:,}, потолок ${cap['cap']:,}"})
            return False
        if 0 <= since < QUIET:                        # на прежнюю цену уже ушли — просим заметно меньше
            pays = min(pays, NEAR * last["ask"])
            if pays < max(need, MORE * off["total"]):
                return False
        ask = int(pays // 1000) * 1000
    elif 0 <= since < QUIET or off["total"] < HOPE * need:
        return False
    o = T._screen()
    if not o:
        fmapi.log({"type": "review", "text": f"Торг за {off['player']}: встречную цену предложить нельзя", "detail": "экран предложения закрыт"
                   + f"; потолок покупателя {cap}, наш порог ${int(need):,}, давали ${off['total']:,}"})
        return False
    gbp = round(ask / T.GBP_TO_USD)
    M.get("/call", fn=hex(T.HANDLER), this=hex(o), args=f"{int.from_bytes(b'chch', 'big'):#x},{U.make_pvl({'valu': gbp}):#x}")
    time.sleep(0.8)
    line = next((t for t in T.texts() if "value of transfer is" in t), "")
    m = re.search(r"(\$[\d,.]+[KM]?)", line)
    shown = _money(m.group(1).rstrip(".")) if m else 0
    if abs(shown - ask) > max(1000, 0.15 * ask):      # сумма не встала — не отправляем что попало
        fmapi.log({"type": "alert", "text": f"Встречная цена за {off['player']} не вписалась", "detail": f"хотели ${ask:,}, на экране «{line[:120]}»"})
        return False
    # 26.06.2013: «Make New Proposal» — та же кнопка, что «Accept Proposal»: меняется, только когда сумма уже другая (0x57A070). Искали её до ввода
    # суммы → на 17 ставок (ЦСКА за Монтейру, «Пас» за Махдави) встречную цену не послали вовсе
    for _ in range(10):
        if U.modal_menu_of("Make New Proposal"):
            break
        time.sleep(0.3)
    else:
        fmapi.log({"type": "alert", "text": f"Встречная цена за {off['player']}: кнопка не появилась", "detail": f"хотели ${ask:,}; отменяем правку"})
        U.press_menu_item("Undo Changes", "Трансфер: Undo Changes")
        time.sleep(0.8)
        return False
    if not U.confirm_screen("TRANSFER_OFFER_SCREEN", "Make New Proposal"):
        fmapi.log({"type": "alert", "text": f"Встречная цена за {off['player']} не отправлена", "detail": f"экран {U.current_screens()[:2]}, окна {U.current_dialogs()}"})
        return False
    time.sleep(1.5)
    if U.current_dialogs():
        M.get("/key", vk="0x0D")
        time.sleep(1.5)
    done[key] = {"date": today, "bid": off["total"], "ask": ask}
    __import__("safe_json").dump(done, COUNTERS)
    fmapi.log({"type": "decision", "text": f"Встречная цена {off['club']} за {off['player']}: ${ask:,}", "detail": f"давали ${off['total']:,}, наш порог ${int(need):,}; потолок покупателя {cap}; экран {U.current_screens()[:2]}"})
    return True


def accept():
    U.press_menu_item("Accept Proposal", "Трансфер: Accept Proposal")
    time.sleep(2)
    if U.current_dialogs():
        M.get("/key", vk="0x0D")
        time.sleep(2)


def _on(text):
    """Есть ли на экране включённый пункт меню. 09.12.2007: признак «disa» — младший бит, выше мусор (0xDEAE0200) →
    сравнение с нулём считало «Accept Proposal» выключенным, и аренду Пюзины пропустили."""
    return any(not ((p.get("disa") or 0) & 1) for _, p in U.find_menu_item(text))


def _listed(name):
    import json
    try:
        return name in json.load(open(HERE.parent / "data" / "transfer_list.json", encoding="utf-8"))
    except (OSError, ValueError):
        return False


ASKED = HERE.parent / "data" / "asked_about.json"


def _remember(name):
    """Кем из наших интересовались клубы: {игрок: дата} — их в окно предлагаем первыми (contracts.offload)."""
    import json
    import export_state as E
    d = json.loads(ASKED.read_text(encoding="utf-8")) if ASKED.exists() else {}
    d[name] = E.fm_date_to_iso(M.u32(E.CURRENT_DATE))
    ASKED.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")


def _loan_out(name, pct):
    """Какую часть зарплаты отданного в аренду платит клуб → data/loans_out.json (transfer_list.our_share)."""
    import json
    import export_state as E
    p = HERE.parent / "data" / "loans_out.json"
    d = json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}
    d[name] = {"pct": pct, "date": E.fm_date_to_iso(M.u32(E.CURRENT_DATE))}
    p.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")


def enquiry(tx):
    """«Лида хотела бы знать, сколько вы хотите за Бычковского»: выставленному называем цену, которую игра подставила
    (выставленная), остальным не отвечаем. → решение или None, если это не вопрос о цене."""
    m = re.search(r"Baranovichi's (.+?) is currently valued at (\$[\d,.]+[KM]?)", tx)
    if not m or " are offering " in tx or not _on("Respond To Enquiry"):
        return None
    _remember(m.group(1))
    ask = re.search(r"asking price of (\$[\d,.]+[KM]?)", tx)
    sell = _listed(m.group(1))
    U.press_menu_item("Respond To Enquiry" if sell else "Ignore Enquiry", f"Вопрос о цене {m.group(1)}: {'отвечаем' if sell else 'не продаём'}")
    time.sleep(2)
    if U.current_dialogs():
        M.get("/key", vk="0x0D")
        time.sleep(1.5)
    fmapi.log({"type": "decision", "text": f"Вопрос о цене: {m.group(1)} — " + ("продаём, цена " + (ask.group(1) if ask else m.group(2)) if sell else "не продаём"),
               "detail": f"после ответа экран {U.current_screens()[:2]}; {tx[:300]}"})
    return "enquiry answered" if sell else "enquiry ignored"


_SEEN = set()      # тексты сообщений «Respond», на которые отвечать нечего (не открывать повторно)


def handle():
    """Ответить на предложение, если оно ждёт. Возвращает решение или None."""
    if _SEEN and any(s[:60] in " | ".join(t[3] for t in U.screen_texts(("TEXT",))) for s in _SEEN):
        return None
    b = respond_button()
    if not b:
        return None
    U.press_addr(b, None, "Respond: новость, требующая ответа")
    time.sleep(3)
    sc = U.current_screens()
    if "TRANSFER_OFFER_SCREEN" not in sc:
        # «Respond» бывает не только у трансферов (25.03: открылся TEAM_SCREEN) — ничего не нажимать вслепую
        texts = [t[3][:160] for t in U.screen_texts() if t[2] == "TEXT" and len(t[3]) > 40][:4]
        # 29.03.2011: «Respond» письма о номерах игроков открывает TEAM_SCREEN — номера подаёт inbox (submit_numbers_if_needed), это не сбой
        fmapi.log({"type": "review" if "TEAM_SCREEN" in sc else "alert", "text": f"Respond открыл не предложение, а {sc[:2]} — ответ не дан",
                   "detail": " | ".join(texts)})
        return None
    try:                                              # 27.01: встречное предложение по НАШЕЙ покупке — решает transfers
        import os
        sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "engine"))
        import transfers
        if transfers.counter_open():
            return "counter"
    except Exception as e:
        fmapi.log({"type": "alert", "text": "Ответ по нашей покупке не дан", "detail": repr(e)[:200]})
    # 18.12.2026 (пользователь): remember_screen — запись всего экрана для исследования
    # встречной цены (её давно нашли) — занимала 120 с на каждое письмо (обход всех кнопок и меню). Отключено
    off = read_offer()
    if not off:
        # 11.07.2007: ответ на наше «возьмите в аренду» — «Baranovichi's X is currently listed for loan … <клуб> are offering …»
        tx = " ".join(t[3] for t in U.screen_texts() if t[2] == "TEXT" and len(t[3]) > 40)
        m = re.search(r"Baranovichi's (.+?) is (?:not )?currently", tx)      # 03.12 и 31.12.2008: «Goncharuk is not currently listed for loan» — аренду невыставленного читали как «не прочитано»
        asked = enquiry(tx)
        if asked:
            return asked
        if m and "loan" in tx and ("offering" in tx or "will pay" in tx) and _on("Accept Proposal"):      # 05.12.2007: «Slonim will pay 100% of the player's wages»
            import rating as R
            import squad_plan as S
            gd, pl = R.squad(mode="fast", reserves=True)
            ok = m.group(1) in S.plan(pl, gd)["extra"] and m.group(1) in __import__("transfer_list").out_since(pl, gd, 14)
            ok = ok and m.group(1) not in S.heirs(pl, gd)           # 17.07.2011: Хассан сменит Сандерса
            ok = ok and m.group(1) not in S.quota_keep(pl)          # 21.12.2026: белорус под квоту еврозаявки — в аренду не отдаём
            fmapi.log({"type": "decision", "text": f"Аренда {m.group(1)}: {'отдаём' if ok else 'нужен составу, отказ'}", "detail": tx[:400]})
            pay = re.search(r"will pay (\d+)%", tx)
            if ok and pay:
                _loan_out(m.group(1), int(pay.group(1)))
            accept() if ok else reject()
            return "loan accept" if ok else "loan reject"
        txt = " | ".join(t[3][:200] for t in U.screen_texts() if t[2] == "TEXT" and len(t[3]) > 40)[:600]
        # 15.12: сообщение «X is currently listed for loan» (клуб предлагает нам игрока) — «Respond» открывает экран
        # предложения без «Reject Proposal»; прогон падал LookupError. Отклонять нечего → запомнить и идти дальше.
        if not _on("Reject Proposal"):
            _SEEN.add(txt[:120])
            fmapi.log({"type": "decision", "text": "Сообщение о доступном игроке — пропущено (не предложение нам)",
                       "detail": txt[:300]})
            return None
        full = " | ".join(t[3][:200] for t in U.screen_texts() if len(t[3]) > 12)[:900]      # короткие строки — сами условия («- $3,000 up front»)
        # 08.01.2008: за Бычковского (выставлен за $3 тыс.) пришло предложение без слов «are offering» → отказали по умолчанию. Выставленного отдаём.
        if m and _listed(m.group(1)) and "loan" not in tx and _on("Accept Proposal"):
            fmapi.log({"type": "decision", "text": f"Продаём {m.group(1)}: выставлен, условия принимаем", "detail": full})
            accept()
            return "accept"
        fmapi.log({"type": "alert", "text": "Предложение не прочитано — отказ по умолчанию", "detail": full})
        reject()
        return "reject"
    try:                                              # 02.02.2011: клуб и точная сумма — из письма
        mine = this_letter(off)
        if mine and mine["club"]:
            off["club"] = mine["club"]
    except Exception as e:
        fmapi.log({"type": "alert", "text": "Письмо о предложении не прочитано", "detail": repr(e)[:150]})
    if not _on("Accept Proposal") and _on("Make New Proposal") and _on("Reject Proposal"):
        # 06.08.2010, Гомель об Эрстиче: «would like to know how much Baranovichi want» — вопрос о цене в виде экрана предложения
        # (наша цена уже стоит), «принять» нечего; было 5 сбоев по 28 с. Выставленному — называем цену, иначе — отказ
        sell = _listed(off["player"])
        want = off["value"]
        if sell and not leaves_free(off["player"]):       # 17.07.2011: называли оценку игры — теперь 1,4 ценника, как в «предложить клубам»
            try:
                import contracts as C_
                import price_matrix as PM
                import rating as R_
                import transfer_offer as T_
                gd_, pl_ = R_.squad(mode="fast", reserves=True)
                me_, o_ = ours(off["player"], pl_), T_._screen()
                ask_ = round(C_.HIGH * max(off["value"], me_ and PM.tag(me_, gd_) or 0))
                if o_:
                    M.get("/call", fn=hex(T_.HANDLER), this=hex(o_), args=f"{int.from_bytes(b'chch', 'big'):#x},{U.make_pvl({'valu': round(ask_ / T_.GBP_TO_USD)}):#x}")
                    time.sleep(1.5)
                    m_ = re.search(r"(\$[\d,.]+[KM]?)", next((t for t in T_.texts() if "value of transfer is" in t), ""))
                    want = _money(m_.group(1).rstrip(".")) if m_ else want
            except Exception as e:
                fmapi.log({"type": "alert", "text": f"Цена на вопрос о {off['player']} не вписалась", "detail": repr(e)[:150]})
        U.press_menu_item("Make New Proposal" if sell else "Reject Proposal", f"Вопрос о цене {off['player']}: {'называем цену' if sell else 'не продаём'}")
        time.sleep(2)
        if U.current_dialogs():
            M.get("/key", vk="0x0D")
        fmapi.log({"type": "decision", "text": f"Вопрос о цене {off['player']}: " + (f"называем ${want:,}" if sell else "не продаём"),
                   "detail": "экран без «Accept Proposal» — это вопрос клуба, сколько хотим"})
        return "enquiry"
    if (off.get("club") or "").strip() in ("Baranovichi", "FC Baranovichi") and _on("Accept Proposal"):
        # 19.12.2026: 29.12.2012 Динамо Москва за Паласиоса («offer worth up to $141,000») — на экране нет «X are offering», только
        # «Overall value of transfer is $140,000» и кнопки Accept/Reject → это предложение, а не экран нашей цены; клуб — из письма
        off["club"] = "клуб из письма"
    if (off.get("club") or "").strip() in ("Baranovichi", "FC Baranovichi"):      # 06.08.2010: экран нашей же цены за Эрстича (дубль) читался
        _SEEN.add(" ".join(str(x) for x in (off.get("player"), off.get("value"))))   # как «предложение Baranovichi» — Accept Proposal нет, 4 раза по 28 с
        fmapi.log({"type": "review", "text": f"Не предложение: экран нашей цены за {off['player']}", "detail": "пропускаем"})
        try:
            U.open_menu_link("Manager", "Baranovichi Tactics")
        except Exception:
            pass
        return None
    try:                                              # 22.12.2026: игроки, которых пользователь велел оставить (data/keep_players.json) — не продаём ни за какие деньги
        import json as _j
        keep = _j.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "data", "keep_players.json"), encoding="utf-8"))
        k = keep.get(off["player"])
        import export_state as _E
        if k and _E.fm_date_to_iso(M.u32(_E.CURRENT_DATE)) <= k["until"]:
            fmapi.log({"type": "decision", "text": f"Отклонить предложение {off['club']} за {off['player']}: оставляем до {k['until']}",
                       "detail": f"{k['why']}; давали ${off['total']:,}"})
            reject()
            return "reject"
    except (OSError, ValueError):
        pass
    v, why = verdict_of(off["player"])
    need = off["value"] * (3 if v in KEEP_VERDICTS or v == "?" else 1.2)      # не узнали игрока — не продаём дёшево
    try:                                              # 18.08.2007: цена — по рынку, а не по оценке игры (Крган: $12 000 → см. engine/price.py)
        import price
        import rating as R
        me = ours(off["player"], R.squad(reserves=True)[1])
        if me is None:
            raise LookupError(f"нет в составе: {off['player']}")
        need = price.floor(me, v, off["value"], buyer=off.get("club"))      # 21.12.2026: и не ниже того, что за него попросил бы ИИ-клуб
    except Exception as e:
        fmapi.log({"type": "alert", "text": f"Цена {off['player']} не посчитана", "detail": repr(e)[:150]})
        need = max(need, 50000) if v in KEEP_VERDICTS else need
    sell, on_list = off["total"] >= need, False
    try:                                              # 03.04.2007: выставленного лишнего отдаём за любые деньги — зарплата дороже
        import json
        listed = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "data", "transfer_list.json"), encoding="utf-8"))
        # 19.12.2026 (пользователь): выставленного отдавали за любые деньги
        # (Комач — $40 000 при пороге $210 800). Теперь выставленного — не дешевле оценки игры; меньше — встречная цена ниже
        # 05.01.2010: Мирный (21, 112/148, вне состава) — давали $75 000, ровно столько просила бы сама игра, а порог был $290 800 («развивать» ×2 по
        # нашей формуле). Лишний, который уже не дорастёт, — по цене игры; лишний, который ещё растёт, — в полтора раза дороже
        import transfer_list as TL_
        import squad_plan as S_
        gd_, pl_ = R.squad(mode="fast", reserves=True)
        spare_, sale_ = set(S_.plan(pl_, gd_)["extra"]), TL_.surplus(pl_, gd_)
        # 11.09.2011: переросших на трансфер не ставим, но цена за них та же, что за выставленных (ключевых — по цене основы)
        on_list = off["player"] in listed or off["player"] in sale_ or off["player"] in set(TL_.outgrown(pl_, gd_)) - TL_.key_sale(pl_, gd_)
        if not on_list and off["player"] in spare_:
            need = min(need, round(1.5 * max(off["value"], price.engine_ask(me, off.get("club")) or 0)))
            sell = off["total"] >= need
        # 21.12.2026 (пользователь): лишнего — не дешевле половины того, что за него попросил бы ИИ-клуб (0x98F4D0),
        # и не дешевле оценки игры; раньше — ровно оценка игры (у нас она в 3–5 раз ниже запроса движка)
        # 17.07.2011 (пользователь): не дешевле ценника по рынку
        # (price_matrix: медиана похожих по уровню, возрасту и запасу роста в клубах нашей репутации). Кто всё равно уйдёт даром — ниже, своя ветка
        tag_ = __import__("price_matrix").tag(me, gd_) or 0
        if not on_list and off["player"] in spare_:
            need = max(need, tag_)
            sell = off["total"] >= need
        floor_l = max(off["value"], tag_)
        try:
            a = price.engine_ask(me, off.get("club"))
            floor_l = max(floor_l, round(0.5 * a)) if a else floor_l
        except Exception:
            pass
        # 19.06.2007: Кудаш (68, $1 005 в месяц до 2011) — уход сберегает $53 000 зарплат, и место ждут Карчава с Шеменой → у слишком дорогого
        # лишнего (больше SUB_SHARE фонда) из порога вычитаем зарплату до конца контракта: отдадим и даром
        try:
            if on_list:
                import datetime
                import contracts as C
                import transfer_list as TL
                c = C.read_memory().get(off["player"]) or {}
                if (c.get("wage") or 0) > C.SUB_SHARE * TL.budget()[1] and c.get("end"):
                    gd = R.ES.fm_date_to_iso(M.u32(R.ES.CURRENT_DATE))
                    months = max(0, (datetime.date.fromisoformat(c["end"]) - datetime.date.fromisoformat(gd)).days / 30.4)
                    floor_l = max(0, round(floor_l - c["wage"] * months))
        except Exception as e:
            fmapi.log({"type": "alert", "text": f"Зарплата {off['player']} в цене не учтена", "detail": repr(e)[:150]})
        # 02.02.2011: первая же ставка бывает низкой, а на «предложить клубам» приходят 1,3–1,7 оценки → первые PATIENCE дней на продаже просим больше
        import datetime as dt_
        import export_state as E_
        day_ = dt_.date.fromisoformat(E_.fm_date_to_iso(M.u32(E_.CURRENT_DATE)))
        since_ = (day_ - dt_.date.fromisoformat(listed.get(off["player"], day_.isoformat()))).days
        if on_list and off["value"] >= DEAR and since_ < PATIENCE and __import__("search_window").market_open(day_ + dt_.timedelta(days=14)):
            floor_l = max(floor_l, round(EARLY * off["value"]))
        # 06.03.2011: Сандерс, Эскобар, Галан продлевать не станут, контракт до ноября — даром уйдут в любом случае, а половина запроса движка бывает
        # втрое выше оценки игры: никто столько не даёт (с июля 2010 выше оценки игры — 2 ставки из 26). Просим оценку, за две недели до конца окна — FAIR
        elif on_list and off["player"] in __import__("outgrown").last_chance(day_.isoformat()):
            floor_l = round((1.0 if __import__("search_window").market_open(day_ + dt_.timedelta(days=14)) else FAIR) * off["value"])
        sell = off["total"] >= floor_l if on_list else sell
        if on_list:                                   # лишнего продаём по рынку: торгуемся от этой цены, а не от «цены для нас»
            need = min(need, floor_l)                 # (иначе встречная цена ×1,25 от $210 000 — никто не берёт, и в итоге отпускаем даром)
    except (OSError, ValueError):
        pass
    # 24.08.2011: ЦСКА за Тамира дал $550 тыс. — отказ (порог $599 999: цена движка для этого клуба), а через минуту мы сами предложили его
    # клубам за $559 тыс. → за сколько просили, за столько и отдаём (экран округляет до 5 % вниз)
    try:
        own = asked_price(off["player"])
        if own:                                       # 11.07.2012: новичков (Премрл, Кошта) предложили клубам по ошибке — прошенная цена не в счёт
            import contracts as C_
            import export_state as X_
            if off["player"] in C_.newcomers(X_.fm_date_to_iso(M.u32(X_.CURRENT_DATE))):
                own = None
        if own and off["total"] >= 0.95 * own and not sell:
            sell, need = True, min(need, own)
    except Exception as e:
        fmapi.log({"type": "alert", "text": f"Наша цена для клубов не прочитана: {off['player']}", "detail": repr(e)[:150]})
    try:                                              # 02.02.2011: Иванов — приняли и $325 тыс., и $425 тыс.; уйти мог к тому, кто дал меньше
        top = better_bid(off)
    except Exception as e:
        top = None
        fmapi.log({"type": "alert", "text": "Другие ставки не прочитаны", "detail": repr(e)[:150]})
    if top:
        fmapi.log({"type": "decision", "text": f"Отклонить предложение {off['club']} за {off['player']}: есть ставка лучше",
                   "detail": f"дают ${off['total']:,}, а {top['club']} — ${top['usd']:,} ({top['date']})"})
        reject()
        return "reject"
    fmapi.log({"type": "decision",
               "text": f"{'Принять' if sell else 'Отклонить'} предложение {off['club']} за {off['player']}",
               "detail": f"вердикт «{v}» ({why}); оценка ${off['value']:,}, предложение всего ${off['total']:,} "
                         f"(части {off['parts']}, {off['next_sale_pct']}% от след. продажи); порог ${int(need):,}"})
    cap = cap_of(off)
    if sell and not cap:
        fmapi.log({"type": "review", "text": f"Торг за {off['player']}: потолок {off.get('club')} неизвестен", "detail": "клуба нет в списках целей — принимаем как есть"})
    if sell:
        try:
            more = NEAR * min(cap["cap"], cap["money"]) if cap else 0
            if more >= MORE * off["total"] and counter(off, more, cap):
                return "counter"
        except Exception as e:
            fmapi.log({"type": "alert", "text": f"Встречная цена за {off['player']}: сбой", "detail": repr(e)[:200]})
        if "TRANSFER_OFFER_SCREEN" in U.current_screens():
            accept()
            return "accept"
        return "reject"
    try:
        if counter(off, need, cap):
            return "counter"
    except Exception as e:
        fmapi.log({"type": "alert", "text": f"Встречная цена за {off['player']}: сбой", "detail": repr(e)[:200]})
    if "TRANSFER_OFFER_SCREEN" in U.current_screens() and loan_peak(off):
        fmapi.log({"type": "decision", "text": f"Принять предложение {off['club']} за {off['player']}: в аренде он на пике цены",
                   "detail": f"дают ${off['total']:,} при оценке ${off['value']:,}; после возвращения к нам оценка упадёт, встречная цена не прошла"})
        accept()
        return "accept"
    if on_list and off["value"] and off["total"] >= FAIR * off["value"] and floor_l <= off["value"] and leaves_free(off["player"]) and "TRANSFER_OFFER_SCREEN" in U.current_screens():
        fmapi.log({"type": "decision", "text": f"Принять предложение {off['club']} за {off['player']}: больше не дадут",
                   "detail": f"лишний; дают ${off['total']:,} при оценке ${off['value']:,}, встречная цена не прошла — отказ оставил бы нас с его зарплатой"})
        accept()
        return "accept"
    if "TRANSFER_OFFER_SCREEN" in U.current_screens():
        reject()
    return "reject"


ASKED_DAYS = 30              # столько дней действует цена, за которую мы сами предложили игрока клубам


def asked_price(name):
    """$ — за сколько мы сами предложили игрока клубам (contracts.offload → data/clubs_price.json); None — не предлагали или давно."""
    import datetime
    import json
    import export_state as E
    try:
        day, usd = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "data", "clubs_price.json"), encoding="utf-8"))[name]
    except (OSError, ValueError, KeyError):
        return None
    old = (datetime.date.fromisoformat(E.fm_date_to_iso(M.u32(E.CURRENT_DATE))) - datetime.date.fromisoformat(day)).days
    return usd if 0 <= old <= ASKED_DAYS else None


def leaves_free(name):
    """Скидку даём только тому, кто иначе уйдёт даром (контракт кончается, продлевать не станет)."""
    try:
        import export_state as E
        return name in __import__("outgrown").last_chance(E.fm_date_to_iso(M.u32(E.CURRENT_DATE)))
    except Exception as e:
        fmapi.log({"type": "alert", "text": f"Уйдёт ли {name} даром — не посчитано", "detail": repr(e)[:150]})
        return False


PEAK_LOW = 0.6
PEAK = 1.5                    # во сколько раз ставка должна быть выше нашей домашней цены


def loan_peak(off):
    """Отданный нами в аренду лишний: стоит ли брать ставку ниже оценки игры. 02.07.2011: оценку ведёт репутация арендатора, а не наша
    (206 аренд мира, data/probe/loan_price.py): Прямицин у нас стоил $58 тыс., в московском «Динамо» — $741 тыс.; вернётся — снова подешевеет.
    Поэтому сравниваем не с оценкой, а с тем, что дали бы за него у нас (price.market_usd)."""
    try:
        import contracts as C
        import price
        import rating as R
        pl = R.squad(reserves=True)[1]
        me = ours(off["player"], pl)
        if not me or any(__import__("value_audit").future(pl).get(off["player"]) or ["?"]):      # через 0…4 года нужен хотя бы в запас — ждём полной цены
            return False
        # 17.07.2011: и не дешевле PEAK_LOW оценки, пока до конца окна больше двух недель: дальше он вернётся и подешевеет
        import datetime
        import export_state as E
        day = datetime.date.fromisoformat(E.fm_date_to_iso(M.u32(E.CURRENT_DATE)))
        home = max(price.market_usd(me["ca"], me["pa"], me.get("age") or 25), __import__("price_matrix").tag(me, day.isoformat()) or 0)
        low = PEAK_LOW * off["value"] if __import__("search_window").market_open(day + datetime.timedelta(days=14)) else 0
        return bool((C.our_contracts().get(off["player"]) or {}).get("out") and off["total"] >= max(PEAK * home, low))
    except Exception as e:
        fmapi.log({"type": "alert", "text": f"Цена в аренде не посчитана: {off.get('player')}", "detail": repr(e)[:150]})
        return False


ANSWERED = HERE.parent / "data" / "offers_answered.json"


def pending(days=14, look=False):
    """Письма TRANSFER_OFFER_NEWS не старше days дней, на которые так и не ответили (кнопка «Respond» ещё есть): открыть и решить.
    look=True — только показать. Номера разобранных писем помним, чтобы не открывать их каждый день."""
    import datetime
    import json
    import export_state as E
    import transfers as T
    today = datetime.date.fromisoformat(E.fm_date_to_iso(M.u32(E.CURRENT_DATE)))
    old = set(json.loads(ANSWERED.read_text(encoding="utf-8"))) if ANSWERED.exists() else set()
    todo, out = {}, []
    for o in M.objects("TRANSFER_OFFER_NEWS")[0]:
        d = E.fm_date_to_iso(M.u32(o + 0x14))
        if d and 0 <= (today - datetime.date.fromisoformat(d)).days <= days and f"{d}:{M.u32(o + 0x1C)}" not in old:
            todo[f"{d}:{M.u32(o + 0x1C)}"] = o
    for key, o in sorted(todo.items()):
        T.open_letter(o)
        wait = respond_button() is not None
        if look:
            out.append((key, "ждёт ответа" if wait else "отвечено"))
            continue
        if wait:
            _SEEN.clear()
            out.append((key, handle()))
        old.add(key)
    if todo and not look:
        ANSWERED.write_text(json.dumps(sorted(old)[-60:]), encoding="utf-8")
        U.open_menu_link("Manager", "Baranovichi Tactics")
    return out


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    print(pending(look=True) if sys.argv[1:] == ["pending"] else handle())
