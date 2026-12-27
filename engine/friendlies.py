"""Товарищеские матчи предсезонки — назначает скрипт (16.12; 18.03.2007 форма игроков была 57–70 %, в первом же матче две травмы).
  python friendlies.py plan   — какие дни и соперники; python friendlies.py run — назначить

Календарь команды (раздел Fixtures) → кнопка «Arrange Friendly» → FRIENDLY_PANEL. Дата — событие 'slfd' панели календаря FIXTURES_PANEL (0x8EC6D0)
со свойством slct = {indx: номер строки}; строка 0 = сегодня, дальше по дням (сверяем через 0xE24B90). Соперник — меню «Choose…». Confirm → Yes.
Правило: с 1 февраля (или с июля — нет, только перед сезоном) до первого тура матч каждые 4 дня, не ближе 4 дней к туру и 3 — к другой игре."""
import datetime
import json
import struct
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "fmhook"), str(HERE.parent / "auto")]
import export_state as E     # noqa: E402
import fmmem as M            # noqa: E402

DATA = HERE.parent / "data"
SENT = DATA / "friendlies.json"
TYPES, GET_ROW, ROWS, PANEL_EVENT = 0x183F60C, 0xE24B90, 0xE21B00, 0x8EC6D0      # база типов свойств: +0x14 число, +0x30 список, +0x3C дата
GAP, BEFORE_LEAGUE, HORIZON = 4, 4, 45
WAIT_ANSWER = 4              # дней ждём ответа; нет матча в календаре — клуб отказал, зовём другого
POOL = ("Minsk", "Mozyr", "Belshina", "Kommunalnik Slonim", "Lokomotiv Minsk", "Mikashevichi", "Torpedo Zhodino", "Khimik Svetlogorsk",
        "Lokomotiv Vitebsk", "Dnepr Mogilev", "Neman Grodno")
RESERVES = "Baranovichi Reserves"      # 22.12.2026: с 1 ноября до ~22 декабря белорусские клубы «unavailable», а еврокубковые группы идут (8 отказов подряд
                                       # осенью 2009, перед «Удинезе» 21 день без игр) → матч со своим дублем: он в списке соперников и всегда свободен
_BRK = {"flex": 0, "on": False}        # перерыв посреди сезона: сколько следующих дней можно пробовать


def today():
    return datetime.date.fromisoformat(E.fm_date_to_iso(M.u32(E.CURRENT_DATE)))


BREAK, AFTER, BEFORE, NEED = 14, 6, 4, 4      # перерыв от 14 дней; матч не раньше 6 дней после игры и не позже 4 до следующей; от 4 здоровых без практики


def break_day():
    """Перерыв посреди сезона → день товарищеского для тех, кто потерял практику (сентябрь 2007: у шестерых 63–73 %,
    до игры с «Даридой» три недели). Практика растёт только в матчах; пользователь. → дата или None."""
    import fixtures as F
    import rating as R
    d0, fx = today(), F.fixtures()
    day = lambda f: datetime.date.fromisoformat(f["date"])
    real = [f for f in fx if "FRIENDLY" not in f["comp"]]
    nxt = min((day(f) for f in real if not f.get("score") and day(f) >= d0), default=None)
    # календарь в памяти держит только будущие игры → последняя — из записей матчей (и товарищеский там же: второй за перерыв не назначим)
    past = [datetime.date.fromisoformat(f.stem) for f in (DATA / "match_live").glob("20??-??-??.json")]
    last = max((x for x in past if x <= d0), default=None)
    if nxt and last and (nxt - last).days > 60:     # 01–08.11.2008: сезон кончился, следующий тур 04.04.2009 — это межсезонье, не перерыв; игра дни не давала
        return None
    if not nxt or not last or (nxt - last).days < BREAK or any("FRIENDLY" in f["comp"] and last < day(f) < nxt for f in fx):
        return None
    d = max(last + datetime.timedelta(days=AFTER), d0 + datetime.timedelta(days=3))
    if (nxt - d).days < BEFORE:
        return None
    _, pl = R.squad(mode="fast")
    rusty = [p for p in pl if not p.get("injured") and (p.get("sharp") or 100) < R.RUSTY]
    _BRK.update(on=True, flex=(nxt - d).days - BEFORE)
    return d if len(rusty) >= NEED else None


WINTER_GAP, WINTER_REST = 7, 10      # межсезонье: матч раз в неделю, первый — через 10 дней после последней игры сезона


_OFF = {"on": False}
VACATION = (11, 12, 1)               # отпуск после сезона: товарищеские не назначаем (перерыв посреди еврокубка — другое правило, break_day)


def on_holiday(d0, fx):
    """Ноябрь–январь, и ни одного матча чемпионата или кубка страны в ближайшие 30 дней — отпуск: товарищеских нет вовсе.
    07.12.2010 (пользователь): перед последним матчем группы Кубка УЕФА 16.12 сработало правило перерыва
    посреди сезона (break_day) — просили матч на 10.12. Практика перед одним матчем травм и отпуска не стоит."""
    home = [f for f in fx if "FRIENDLY" not in f["comp"] and "EUR" not in f["comp"] and not f.get("score")]
    return d0.month in VACATION and not any(0 <= (datetime.date.fromisoformat(f["date"]) - d0).days <= 30 for f in home)


def offseason(d0, fx, sent):
    """11.08.2007 (пользователь): с конца ноября до предсезонки домашних игр нет 3–4 месяца, а счёт теряет
    ≈$35 тыс. в месяц; домашний товарищеский совет оценивает в ≈$8 тыс. выручки (март 2007: два матча → $20,5 тыс. у ворот), стадион
    полон при любом сопернике (спрос 5 189 на 3 000 мест). → [(дата, соперник)] или None, если сейчас не межсезонье."""
    day = lambda f: datetime.date.fromisoformat(f["date"])
    nxt = min((day(f) for f in fx if "FRIENDLY" not in f["comp"] and not f.get("score") and day(f) >= d0), default=None)
    if nxt and (nxt - d0).days <= HORIZON + BEFORE_LEAGUE:
        return None                                        # сезон или предсезонка — там свои правила
    if d0.month in VACATION:                               # 10.12.2009 (пользователь):
        return []                                          # выручка $6–12 тыс. за матч того не стоит — первые матчи в феврале
    past = [datetime.date.fromisoformat(f.stem) for f in (DATA / "match_live").glob("20??-??-??.json")]
    last = max((x for x in past if x <= d0), default=None)
    if any("FRIENDLY" in f["comp"] and not f.get("score") and day(f) >= d0 for f in fx):
        return []                                          # следующий уже в календаре
    ago = lambda x: (d0 - datetime.date.fromisoformat(x["asked"])).days
    if any(x["ok"] and 0 <= ago(x) < 3 for x in sent):
        return []                                          # ждём ответа (отказ приходит молча)
    d = d0 + datetime.timedelta(days=3)
    if last:
        friendly = any(x["ok"] and x["date"] == str(last) for x in sent)
        d = max(d, last + datetime.timedelta(days=WINTER_GAP if friendly else WINTER_REST))
    if nxt and (nxt - d).days <= HORIZON + BEFORE_LEAGUE:
        return []                                          # дальше — предсезонка
    busy = {x["date"] for x in sent if not x["ok"] and ago(x) < 30}
    while str(d) in busy and [x["date"] for x in sent if not x["ok"] and ago(x) < 30].count(str(d)) >= 2:
        d += datetime.timedelta(days=1)                    # день, который игра не даёт, — на следующий
    free = [c for c in POOL if not any(x["opponent"] == c and (0 <= ago(x) < 60 and x["ok"] or "нет в списке" in str(x.get("error")) and 0 <= ago(x) < 120) for x in sent)]
    return [(d, free[0])] if free else []


def plan():
    """Свободные дни до первого тура: [(дата, соперник)]. Соперники — по кругу: сначала примерно равные (сила ±), чтобы была и игра, и касса."""
    import fixtures as F
    d0 = today()
    _BRK.update(on=False, flex=0)
    if on_holiday(d0, F.fixtures()):
        _OFF["on"] = True
        return []
    try:
        off = offseason(d0, F.fixtures(), json.load(open(SENT, encoding="utf-8")) if SENT.exists() else [])
        _OFF["on"] = off is not None
        if off is not None:
            return off
    except (OSError, ValueError, KeyError):
        pass
    try:                                                   # 12.05.2007: посреди сезона товарищеский — лишний риск травм
        if any(r["p"] for r in json.load(open(DATA / "state.json", encoding="utf-8"))["table"]["rows"]) and d0.month in range(4, 13):      # 22.12.2026: и декабрь — группы еврокубков
            d, sent = break_day(), json.load(open(SENT, encoding="utf-8")) if SENT.exists() else []
            ago = lambda x: (d0 - datetime.date.fromisoformat(x["asked"])).days
            if any(x["ok"] and -21 <= (d0 - datetime.date.fromisoformat(x["date"])).days <= 14 and
                   (DATA / "match_live" / f"{x['date']}.json").exists() for x in sent):      # за этот перерыв уже сыграли (Лида, 06.10.2007)
                return []
            if d and any(not x["ok"] and x["date"] == str(d) and "не отметилась" in str(x.get("error")) for x in sent):
                return []                         # 07–10.10.2008: день перерыва игра не даёт (сборные?) — Лида, Мозырь, Белшина подряд на занятый день
            if not d or any(x["ok"] and 0 <= ago(x) < 3 for x in sent):       # отказ приходит молча («Минск», 06.09.2007) → через 3 дня зовём следующего
                return []
            free = [c for c in POOL if not any(x["opponent"] == c and 0 <= ago(x) < 60 for x in sent)]
            return [(d, free[0])] if free else []
    except (OSError, ValueError, KeyError):
        pass
    fx = [f for f in F.fixtures() if not f.get("score")]
    league = sorted(datetime.date.fromisoformat(f["date"]) for f in fx if "FRIENDLY" not in f["comp"])
    if not league or not 5 <= (league[0] - d0).days <= HORIZON + BEFORE_LEAGUE or any(f.get("score") for f in F.fixtures()):
        return []                                          # не предсезонка
    busy = [datetime.date.fromisoformat(f["date"]) for f in fx]
    sent = json.load(open(SENT, encoding="utf-8")) if SENT.exists() else []
    busy += [datetime.date.fromisoformat(x["date"]) for x in sent if x["date"] >= str(d0) and x["ok"]
             and (d0 - datetime.date.fromisoformat(x["asked"])).days < WAIT_ANSWER]      # 10.04.2007: Мозырь и Слоним молча отказали — день считался занятым, матчей не было
    # сегодняшний/вчерашний матч тоже считается
    last = DATA / "match_live.json"
    if last.exists():
        busy.append(datetime.date.fromisoformat(json.load(open(last, encoding="utf-8"))["date"]))
    used = {x["opponent"] for x in sent if x["ok"] and (d0 - datetime.date.fromisoformat(x["asked"])).days < 60}
    # «Лиды» в меню соперников нет (другая лига) — 28.02–05.03.2008 её пробовали трижды, день пропадал
    used |= {x["opponent"] for x in sent if not x["ok"] and "нет в списке" in str(x.get("error")) and (d0 - datetime.date.fromisoformat(x["asked"])).days < 120}
    pool = [c for c in POOL if c not in used]
    fail = [x["date"] for x in sent if not x["ok"] and (d0 - datetime.date.fromisoformat(x["asked"])).days < 30]
    busy += [datetime.date.fromisoformat(x) for x in set(fail) if fail.count(x) >= 2]      # 28.03.2007: день не отмечался пять раз подряд — по 5 с впустую
    out, d = [], d0 + datetime.timedelta(days=3)
    while d <= league[0] - datetime.timedelta(days=BEFORE_LEAGUE) and pool:
        if all(abs((d - b).days) >= GAP for b in busy):
            out.append((d, pool.pop(0)))
            busy.append(d)
        d += datetime.timedelta(days=1)
    return out


def _pvl(items):
    import fmui as U
    base = int(M.get("/alloc", size=64 + 16 * len(items))["addr"], 16)
    nodes = []
    for k, (v, tr, key) in enumerate(items):
        a = base + 64 + 12 * k
        M.write(a, struct.pack("<3I", v, tr, struct.unpack(">I", key.encode())[0]))
        nodes.append(a)
    M.write(base + 16, struct.pack(f"<{len(nodes)}I", *nodes))
    M.write(base, struct.pack("<4I", U.PVL_VPTR, base + 16, len(nodes), len(nodes)))
    return base


def arrange(d, opponent, send=True, flex=0):
    """Один матч: дома, 90 минут. → {ok|error, revenue, date}. flex — сколько следующих дней пробовать, если день не даётся
    (межсезонье, 21.11–04.12.2007: «дата не отметилась» три раза подряд)."""
    import fmapi
    import fmui as U

    def live(cls):
        return next((o for o in U.widgets(cls) or M.objects(cls)[0] if U._live_widget(o)), None)

    def button(text):
        b = [b for b in U.buttons(["ACTION_BUTTON"]) if b["abs"] != (0, 0) and b.get("text") == text]
        return b[0]["addr"] if b else None
    arranging = lambda: (o := live("FIXTURES_TABLE")) and M.mem(o + 0x194, 1)[0] in (3, 4)      # режим календаря: 0 обычный, 3 — выбор дней товарищеского
    if not arranging() and button("Arrange Friendly"):          # мы уже в календаре, панель закрылась после прошлого матча
        U.press_addr(button("Arrange Friendly"), None, "Arrange Friendly")
        U.wait(arranging, 2.5)
    if not arranging():
        U.open_menu_link("Manager", "Baranovichi")
        U.wait(lambda: (U.select_section("Fixtures"), True)[1], 4)
        U.wait(lambda: button("Arrange Friendly"), 3)
        if not button("Arrange Friendly"):
            return {"error": "нет кнопки Arrange Friendly"}
        U.press_addr(button("Arrange Friendly"), None, "Arrange Friendly")
        U.wait(lambda: arranging() and live("FRIENDLY_PANEL"), 3)
    fp, cal, table = live("FRIENDLY_PANEL"), live("FIXTURES_PANEL"), live("FIXTURES_TABLE")
    if not (fp and cal and table):
        return {"error": f"панель не открылась: {fp} {cal} {table}"}
    t = M.u32(TYPES)
    n = int(M.get("/call", fn=hex(ROWS), this=hex(table), args="")["ret"], 16) & 0xFFFF

    def row_date(i):
        buf = int(M.get("/alloc", size=16)["addr"], 16)
        M.write(buf, struct.pack("<2I", 0, t))
        M.get("/call", fn=hex(GET_ROW), this=hex(table), args=f"{i},{int.from_bytes(b'date', 'big'):#x},{buf:#x}")
        v = M.u32(buf)
        return E.fm_date_to_iso(M.u32(v + 4)) if v > 0x100000 else None
    first = row_date(0)                                 # в режиме назначения строки — все дни подряд
    i = (d - datetime.date.fromisoformat(first)).days if first else -1
    if not (0 <= i < n and row_date(i) == str(d)):
        i = next((k for k in range(min(n, 90)) if row_date(k) == str(d)), -1)
    if i < 0:
        return {"error": f"строка даты не найдена: {d}, первая {first}"}
    tried = []
    for k in range(i, min(n, i + flex + 1)):
        ev = _pvl([(_pvl([(k, t + 0x14, "indx")]), t + 0x30, "slct")])
        M.get("/call", fn=hex(PANEL_EVENT), this=hex(cal), args=f"{int.from_bytes(b'slfd', 'big'):#x},{ev:#x}")
        U.wait(lambda: M.mem(fp + 0x9C, 1)[0] == 1, 1.5 if k == i else 0.6, settle=0.3)
        if M.mem(fp + 0x9C, 1)[0] == 1:
            d = datetime.date.fromisoformat(row_date(k))
            break
        tried.append(k)
    else:
        return {"error": "дата не отметилась (день занят?)" + (f"; пробовали {len(tried)} дней подряд" if flex else "")}
    ch = [x for x in U.buttons(["POPUP_BUTTON"]) if x["abs"] != (0, 0) and x["abs"][1] < 700 and any(q == "Choose Other..." for q, _, _ in U.popup_items(x["addr"]))]
    if not ch or opponent not in [q for q, _, _ in U.popup_items(ch[0]["addr"])]:
        return {"error": f"соперника «{opponent}» нет в списке"}
    U.choose(ch[0]["addr"], opponent)
    time.sleep(0.3)                                      # надпись прошлого соперника успевает смениться
    U.wait(lambda: any("board estimate" in x[3] for x in U.screen_texts(("TEXT",))) and button("Confirm"), 1.5)
    note = next((x[3] for x in U.screen_texts(("TEXT",)) if "board estimate" in x[3]), "")
    if not send:
        return {"ok": True, "note": note}
    U.press_addr(button("Confirm"), None, f"Товарищеский {d}: Confirm")
    return {**confirm(), "note": note[:160], "date": str(d)}


def confirm():
    """Окно после Confirm: «Are you sure you want to create this friendly?» → Yes; другое окно — причина отказа."""
    import fmui as U
    U.wait(U.current_dialogs, 2.5, settle=0.3)
    tx = " ".join(x[3] for x in U.screen_texts(("TEXT",)))[:200] if U.current_dialogs() else ""
    b = {x["text"]: x["addr"] for x in U.buttons(["ACTION_BUTTON"]) if x["abs"] != (0, 0) and x.get("text") in ("Yes", "No", "Ok", "OK")}
    if "create this friendly" in tx and "Yes" in b:
        U.press_addr(b["Yes"], None, "Создать товарищеский: Yes")
        U.wait(lambda: not U.current_dialogs(), 3, settle=0.3)
        return {"ok": not U.current_dialogs()}
    if b:
        U.press_addr(b.get("No") or b.get("Ok") or b.get("OK"), None, "Товарищеский: закрыть окно")
        time.sleep(1)
    if U.current_dialogs():
        M.get("/key", vk="0x0D")
        time.sleep(1)
    return {"error": tx or "нет окна подтверждения"}


CLASH = 4                    # товарищеский ближе 4 дней к настоящему матчу — отменяем
CANCELS = DATA / "friendlies_cancel.json"


def clashes(fx, d0):
    """Будущие товарищеские, рядом с которыми появился настоящий матч (жребий кубка бывает позже согласия). → [(товарищеский, матч)]"""
    day = lambda f: datetime.date.fromisoformat(f["date"])
    real = [f for f in fx if "FRIENDLY" not in f["comp"]]
    out = []
    for f in fx:
        if "FRIENDLY" in f["comp"] and not f.get("score") and day(f) > d0:
            near = [r for r in real if abs((day(r) - day(f)).days) < CLASH]
            if near:
                out.append((f, min(near, key=lambda r: abs((day(r) - day(f)).days))))
    return out


def cancel(f):
    """Отменить товарищеский, как кнопкой в календаре: событие 'caf?' панели FIXTURES_PANEL со свойством fixt (0x8EC6D0 → 0x8EA7A0) →
    вопрос «Cancel the friendly match against X on …?» → Yes. → {ok|error}"""
    import fixtures as F
    import fmui as U
    live = lambda cls: next((o for o in U.widgets(cls) or M.objects(cls)[0] if U._live_widget(o)), None)
    U.open_menu_link("Manager", "Baranovichi")
    U.wait(lambda: (U.select_section("Fixtures"), True)[1], 4)
    U.wait(lambda: live("FIXTURES_PANEL"), 3)
    cal, table = live("FIXTURES_PANEL"), live("FIXTURES_TABLE")
    if not cal or not table:
        return {"error": "календарь не открылся"}
    if U.current_dialogs():
        return {"error": "открыт другой вопрос"}
    # событию нужен не FIXTURE из памяти, а объект строки таблицы (свойство fixt): с адресом FIXTURE игра отвечала ошибкой (02.03.2012)
    t = M.u32(TYPES)

    def cell(i, key):
        buf = int(M.get("/alloc", size=16)["addr"], 16)
        M.write(buf, struct.pack("<2I", 0, t))
        got = int(M.get("/call", fn=hex(GET_ROW), this=hex(table), args=f"{i},{int.from_bytes(key, 'big'):#x},{buf:#x}")["ret"], 16) & 0xFF
        return struct.unpack("<2I", M.mem(buf, 8)) if got else (0, 0)
    n = int(M.get("/call", fn=hex(ROWS), this=hex(table), args="")["ret"], 16) & 0xFFFF
    row = None
    for i in range(min(n, 120)):
        v, tr = cell(i, b"fixt")
        if v > 0x100000 and M.rtti(v) == ".?AVCLIENT_FIXTURE@@" and E.fm_date_to_iso(M.u32(v + 0x10)) == f["date"]:
            row = (v, tr)
            break
    if not row:
        return {"error": f"матча нет в таблице календаря (строк {n})"}
    ev = _pvl([(row[0], row[1], "fixt")])
    M.get("/call", fn=hex(PANEL_EVENT), this=hex(cal), args=f"{int.from_bytes(b'caf?', 'big'):#x},{ev:#x}")
    U.wait(U.current_dialogs, 2.5, settle=0.3)
    tx = " ".join(x[3] for x in U.screen_texts(("TEXT",)) if "Cancel the friendly match" in x[3])
    b = {x["text"]: x["addr"] for x in U.buttons(["ACTION_BUTTON"]) if x["abs"] != (0, 0) and x.get("text") in ("Yes", "No", "Ok", "OK", "Cancel")}
    if "Yes" not in b or f["opponent"].replace("FC ", "") not in tx:      # не тот вопрос — не соглашаемся
        no = b.get("No") or b.get("Cancel") or b.get("Ok") or b.get("OK")
        if no:
            U.press_addr(no, None, "Отмена товарищеского: не тот вопрос, закрываем")
        return {"error": f"нет вопроса об отмене: {tx[:120]} {sorted(b)}"}
    U.press_addr(b["Yes"], None, f"Отменить товарищеский {f['date']} {f['opponent']}: Yes")
    U.wait(lambda: not U.current_dialogs(), 3, settle=0.5)
    same = lambda: any(x["date"] == f["date"] and x["opponent"] == f["opponent"] for x in F._fixtures())
    if same():
        time.sleep(1.5)
    return {"error": "нажали Yes, а матч в календаре остался"} if same() else {"ok": True, "question": tx[:150]}


def drop_clashes():
    """02.03.2012 (пользователь): на приглашение согласились 05.02, а жребий дал позже."""
    import fixtures as F
    import fmapi
    import fmui as U
    try:
        tried = json.load(open(CANCELS, encoding="utf-8"))
    except (OSError, ValueError):
        tried = {}
    todo = [(f, r) for f, r in clashes(F.fixtures(), today()) if tried.get(f"{f['date']}|{f['opponent']}") != str(today())]
    for f, r in todo:
        res = cancel(f)
        tried[f"{f['date']}|{f['opponent']}"] = str(today())
        __import__("safe_json").dump(tried, CANCELS)
        fmapi.log({"type": "decision" if res.get("ok") else "alert", "text": f"Товарищеский {f['date']} {f['opponent']}: " + ("отменён" if res.get("ok") else "НЕ отменён"),
                   "detail": f"рядом {r['date']} {r['opponent']} ({r['comp']}), нужно не меньше {CLASH} дней; {res}"})
    if todo:
        U.open_menu_link("Manager", "Baranovichi Tactics")


def run():
    import fmapi
    import fmui as U
    try:
        drop_clashes()
    except Exception as e:
        fmapi.log({"type": "alert", "text": "Проверка товарищеских рядом с матчами не прошла", "detail": repr(e)[:200]})
    sent = json.load(open(SENT, encoding="utf-8")) if SENT.exists() else []
    done = []
    days = plan()
    flex = 30 if _OFF["on"] else _BRK["flex"] if _BRK["on"] else 0
    # 12.12.2007: запасных брали только из ни разу не звавших — к зиме таких не осталось, и «нет в списке» (Микашевичи) обрывал попытку
    ago = lambda x: (today() - datetime.date.fromisoformat(x["asked"])).days
    spare = [c for c in POOL if c not in {o for _, o in days} and not any(
        x["opponent"] == c and (x["ok"] and 0 <= ago(x) < 60 or "нет в списке" in str(x.get("error")) and 0 <= ago(x) < 120) for x in sent)]
    for d, opp in days:
        r = arrange(d, opp, flex=flex)
        for _ in range(1 if _BRK["on"] and today().month in (11, 12) else 3):                                  # «X are unavailable for a friendly» → следующий соперник на тот же день
            sent.append({"date": str(d), "opponent": opp, "asked": str(today()), "ok": False, "error": r.get("error")}) if "нет в списке" in str(r.get("error")) and spare else None
            if r.get("ok") or not any(w in str(r.get("error")) for w in ("unavailable", "нет в списке")) or not spare:
                break
            opp = spare.pop(0)
            r = arrange(d, opp, flex=flex)
        if not r.get("ok") and _BRK["on"] and any(w in str(r.get("error")) for w in ("unavailable", "нет в списке")):
            opp, r = RESERVES, arrange(d, RESERVES, flex=flex)      # клубы заняты — играем со своим дублем
        # 21.12.2026: «дата не отметилась» — день игра не даёт (окно сборных: 22.05, 21.08, 02.10.2015); plan этот день больше не берёт,
        # а через несколько дней предлагает следующий (05.10.2015 Слоним — предложен). Обработанный случай, не поломка
        busy = any(w in str(r.get("error")) for w in ("unavailable", "нет в списке", "не отметилась"))     # 19.12.2026: занят; 20.12.2026: нет в списке (Лида)
        fmapi.log({"type": "decision" if r.get("ok") else "review" if busy else "alert", "text": f"Товарищеский {d}: {opp} — " + ("предложен" if r.get("ok") else "занят" if busy else "не вышло"), "detail": str(r)[:250]})
        d = datetime.date.fromisoformat(r["date"]) if r.get("date") else d
        sent.append({"date": str(d), "opponent": opp, "asked": str(today()), "ok": bool(r.get("ok")), "error": r.get("error")})
        __import__("safe_json").dump(sent, SENT)
        if r.get("ok"):
            done.append(str(d))
    if days:                                               # и после отказа: форма с выбранным днём оставалась открытой на экране
        U.open_menu_link("Manager", "Baranovichi Tactics")
    return done


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    print(run() if sys.argv[1:] == ["run"] else [(str(d), o) for d, o in plan()])
