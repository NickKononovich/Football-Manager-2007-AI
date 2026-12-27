"""Матч через API (без кликов).

  python -I match.py go      — «Go To Match» (TEXT_BUTTON верхней панели, событие CONT) + подтверждение
                               предупреждений (YES_NO, кнопка Yes с evid 'cfts'): капитан, число запасных.
Состав ставится заранее: lineup.py (командами игры).

Найдено 14.12.2026:
- маленькая кнопка быстрой навигации внизу тоже шлёт CONT, но в день матча лишь переключает
  TEAM_SCREEN <-> TODAYS_FIXTURES_SCREEN; на матч ведёт именно «Go To Match».
- после подтверждения: экраны MATCH_SCREEN + TACTIC_SCREEN (предматчевая тактика, кнопка 'play').
"""
import json
import os
import re
import struct
import sys
import time

sys.path.insert(0, __import__("os").path.join(__import__("os").path.dirname(__import__("os").path.dirname(__import__("os").path.abspath(__file__))), "fmhook"))
sys.stdout.reconfigure(encoding="utf-8")
import fmapi  # noqa: E402
import fmmem as M  # noqa: E402
import fmui as U  # noqa: E402


def _text_button(text):
    for b in U.buttons(None):
        if M.rtti(b["addr"]) == ".?AVTEXT_BUTTON@@" and U.widget_text(b["addr"]) == text:
            return b["addr"]
    return None


def _confirm_yes(timeout=6.0):
    """Подтвердить YES_NO-предупреждение перед матчем; вернуть его текст (для журнала)."""
    t0 = time.time()
    while time.time() - t0 < timeout:
        if "YES_NO_DIALOG" in U.current_dialogs():
            text = " ".join(t[3] for t in U.screen_texts() if t[2] == "TEXT")
            yes = [b for b in U.buttons(None) if U.widget_text(b["addr"]) == "Yes"
                   and U.action_fields(b["addr"], span=0xF0)]          # только кнопка с событием (cfts)
            if yes:
                U.press_addr(yes[0]["addr"], None, "Yes: подтвердить выход на матч")
            else:   # бывает экземпляр диалога с пустым списком действий у Yes — тогда клавиша по умолчанию (API)
                M.get("/key", vk="0x0D")
                fmapi.log({"type": "action", "text": "Yes (Enter): подтвердить выход на матч"})
            return text
        if "MATCH_SCREEN" in U.current_screens():
            return None
        time.sleep(0.5)
    return None


def _button_ev(ev, text=None):
    for b in U.buttons(None):
        f = U.action_fields(b["addr"], span=0xF0)
        if f and f[0][1].get("evid") == ev and U.widget_info(b["addr"])["pos"] != (0, 0) \
                and (text is None or U.widget_text(b["addr"]) == text):
            return b["addr"]
    return None


def scoreboard():
    """Табло матча из текстов MATCH_SCREEN: (хозяева, гости, голы х, голы г, «мм:сс»).
    Заголовок «X 0 - 0 Y (Kick Off)» устаревает — не использовать (ошибка 14.12)."""
    top = sorted((t for t in U.screen_texts() if t[0] < 40), key=lambda t: t[1])
    teams = [t[3] for t in top if t[2] == "TEXT_BUTTON"]
    digits = [t[3] for t in top if t[2] == "TEXT" and t[3].strip().isdigit()]
    # 12.08.2006, кубок: в перерыве дополнительного времени часы «105:00e» — буква в конце, матч стоял
    clock = [m[1] for m in (re.fullmatch(r"(\d\d:\d\d)[a-z]?", t[3].strip()) for t in top if t[2] == "TEXT") if m]
    # 11.08.2007, кубок: дополнительное время «105:12» и пенальти «0-0 P» табло не читало — скрипт ослеп. Время сравнивают строками → 99:xx
    if not clock:
        late = [re.fullmatch(r"(1\d\d):(\d\d)[a-z]?", t[3].strip()) for t in top if t[2] == "TEXT"]
        late = next((m for m in late if m), None)
        pens = any(re.search(r"\d+\s*-\s*\d+\s*P\b", t[3]) for t in top if t[2] == "TEXT")
        clock = [f"99:{int(late[1]) - 100:02d}"] if late else ["99:59"] if pens else []
        EXTRA["sec"] = int(late[2]) if late else 0
        EXTRA["min"] = int(late[1]) if late else 120 if pens else None      # 14.08.2010: настоящая минута 100–120 (строка «99:» — для сравнений)
    if len(teams) < 2 or len(digits) < 2 or not clock:
        return None
    # 04.10.2007, ответный кубковый матч: между счётом и часами стоят мелкие цифры суммы двух матчей (1 |2| 27:39 |3| 0) → читали 1:2 вместо 1:0.
    # Счёт матча — крайние цифры, сумма двух матчей — внутренние
    AGGREGATE["v"] = (int(digits[1]), int(digits[-2])) if len(digits) >= 4 else None
    return teams[0], teams[1], int(digits[0]), int(digits[-1]), clock[0]


AGGREGATE = {"v": None}
EXTRA = {"min": None, "sec": 0}        # минута дополнительного времени ≥100 (табло пишем «99:мм»), 120 — серия пенальти


def goals_for_plan(b):
    """Счёт для решений (наши, их): в ответном матче важна сумма двух матчей, а не счёт одного."""
    h, a = AGGREGATE["v"] or (b[2], b[3])
    if AGGREGATE["v"] and h == a:                     # по сумме поровну → решают голы в гостях: гости сегодня b[3], хозяева — в первом матче (h − b[2])
        guest, host = b[3], h - b[2]
        h, a = h + (host > guest), a + (guest > host)
    return (h, a) if b[0] == OUR else (a, h)


STAKE = {"x": None}          # что на кону сегодня (engine/stakes.py): {"must_win", "draw_ok", "why"} или None


def goals_at_stake(b):
    """Счёт для решений о тактике и заменах. 12.11.2006: нужна была только победа, а при 1:1 скрипт берёг очко → ничья, которая ничего не даёт,
    считается отставанием; ничья, которая устраивает, с 70′ — ведением."""
    u, t = goals_for_plan(b)
    x = STAKE["x"]
    STAKE["level"] = (u, t) if x and u == t and x["must_win"] else None      # 27.08.2012: в записях «проигрываем 0:1» при 0:0 сбивало с толку
    if x and u == t:
        if x["must_win"]:
            return u, t + 1
        if x["draw_ok"] and int(b[4].split(":")[0]) >= 70:
            return u + 1, t
    if x and x.get("need_by") and 0 < u - t < x["need_by"] <= u - t + 2:      # 10.12.2009: до выхода из группы не хватало двух мячей при 3:0 — не бережём, идём вперёд
        return u, u
    if x and x.get("need_margin") and u - t == 1:      # 18.12.2026: разница мячей решает место — ведя в один, играем как при ничьей
        return u, t + 1
    return u, t


SET_REPLAYS = 0x006BF010         # MATCH_CONTROLLER thiscall(n): меню Replays — 0 None (RMno), 1 RMgl, 2 RMhl
SET_HIGHLIGHT_MODE = 0x006BF0E0   # MATCH_CONTROLLER thiscall(mode, 0): 0 весь матч, 1 расширенные, 2 ключевые, 3 только комментарий


WATCH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "data", "watch.json")
MODES = {0: "весь матч", 1: "расширенные моменты", 2: "ключевые моменты", 3: "только комментарий"}


def _watch():
    """Как показывать матч (09.06.2007, пользователь). data/watch.json: mode — для официальных игр,
    friendly — для товарищеских (0 весь матч, 1 расширенные, 2 ключевые, 3 только комментарий), highlights — скорость эпизодов 1..15.
    Файл читается на каждом матче — менять можно на ходу, без перезапуска. → (режим, скорость эпизодов)"""
    d = {"mode": 2, "friendly": 3, "highlights": 15, "speed": 8.0}      # ползунки — на максимум (пользователь 17.12.2026)
    try:
        d.update(json.load(open(WATCH, encoding="utf-8")))
    except (OSError, ValueError):
        json.dump(d, open(WATCH, "w", encoding="utf-8"))
    m = d["friendly"] if _friendly_today() else d["mode"]
    return (m if m in MODES else 3), max(1, min(15, int(d["highlights"]))), max(0.6, min(8.0, float(d["speed"])))


def fast(mode=None):
    """Режим показа матча (как меню Highlight Mode) — из data/watch.json. «Только комментарий» быстрее всего.
    Объект — MATCH_CONTROLS_PANEL+0x70 (MATCH_CONTROLLER), режим хранится в +0x2850."""
    pan = [o for o in M.objects("MATCH_CONTROLS_PANEL")[0] if M.rtti(o) == ".?AVMATCH_CONTROLS_PANEL@@"]
    if not pan:
        return None
    ctl = M.u32(pan[0] + 0x70)
    if not ctl or M.rtti(ctl) != ".?AVMATCH_CONTROLLER@@":
        return None
    want, ep, sp = _watch()
    mode = want if mode is None else mode
    if M.mem(ctl + 0x2850, 1)[0] != mode:
        M.get("/call", fn=hex(SET_HIGHLIGHT_MODE), this=hex(ctl), args=f"{mode},0")
        fmapi.log({"type": "action", "text": f"Матч: показ — {MODES.get(mode, mode)}"})
    M.get("/call", fn=hex(SET_REPLAYS), this=hex(ctl), args="0")   # Replays: None (RMno) — без повторов голов/эпизодов
    max_speed(ctl, 8.0 if _friendly_today() else sp if mode != 3 else 5.5, ep)      # 19.08.2006: проход теперь 0,5 с вместо 1,8 → с 3 подняли до 5,5. 03.06.2006: на 8 скрипт видел 56-ю, 66-ю и 75-ю минуты — травму можно проспать
    # 15.12: set_speed (fire_pvl 'sped'/'2dsp' с образцом _template_pvl) дважды дал HTTP 400 = исключение в игре;
    # после таких исключений интерфейс ломался (составы не принимались). Ползунки — косметика (режим 3 уже ~10×) →
    # отключено до переписывания через штатный PVL ползунка (как choose_modal).
    return M.mem(ctl + 0x2850, 1)[0]


def _friendly_today():
    try:
        import fixtures as FX
        day = _game_day()
        return any(f["date"] == day and "FRIENDLY" in f["comp"] for f in FX.fixtures())
    except Exception:
        return False


def max_speed(ctl, speed=8.0, highlights=15):
    """Скорость матча и эпизодов — на максимум, прямо функциями контроллера (22.03.2006): 0x6BEE70(double) → +0x2848, 0x6BEF40(число) → +0x2840.
    Ползунок Match Speed 1..5 = 0,6 / 0,72 / 1 / 3 / 8 (0x6C41A0). В новой игре стояло 3 и 8 — комментарий шёл в 8 раз медленнее."""
    now = lambda: (struct.unpack("<d", M.mem(ctl + 0x2848, 8))[0], M.mem(ctl + 0x2840, 1)[0])
    was = now()
    if was == (speed, highlights) or not 0.5 <= was[0] <= 8 or not 1 <= was[1] <= 15:      # не те поля — не трогаем
        return was
    try:
        M.safe_call(0x6BEE70, ctl, struct.unpack("<2I", struct.pack("<d", speed)))
        M.safe_call(0x6BEF40, ctl, (highlights,))
        fmapi.log({"type": "action" if now() == (speed, highlights) else "alert", "text": f"Матч: скорость {was[0]:g} → {now()[0]:g}, эпизоды {was[1]} → {now()[1]}"})
    except Exception as e:
        fmapi.log({"type": "alert", "text": "Скорость матча не выставлена", "detail": repr(e)[:150]})
    return now()


def set_speed(panel, speed=5, highlights=15):
    """Ползунки матч-центра: Match Speed (1..5 — скорость течения матча) и Highlights (1..15 — скорость
    проигрывания эпизодов). Событие панели `sped`/`2dsp` со свойством `valu` (без valu игра откатывает ползунок):
    sped → 0x6C41A0(valu) → MATCH_…0x6BEE70(double); 2dsp → 0x6BEF40(valu). Проверено 24.03: ползунки встали 5 и 15."""
    to_i = lambda t: struct.unpack(">I", t.encode("latin-1"))[0]
    for ev, val in (("sped", speed), ("2dsp", highlights)):
        e = U.clone_pvl(U._template_pvl(), {"evid": to_i(ev), "evtg": to_i("this")}, {"valu": (val, "evfl")})
        U.fire_pvl(e, panel)


def keep_changes():
    """«You have made tactical changes. Do you want to keep these changes and return to the match» → Yes."""
    if "YES_NO_DIALOG" not in U.current_dialogs() or not any("keep these changes" in t[3] for t in U.screen_texts(("TEXT",))):
        return False
    y = [b for b in U.buttons(["ACTION_BUTTON"]) if b.get("text") == "Yes" and b["abs"] != (0, 0)]
    if y:
        U.press_addr(y[0]["addr"], None, "Yes: сохранить указания до свистка")
        time.sleep(2)
    return bool(y)


TALKED = {"final": False}      # разговор после матча уже был
DISCIPLINE = {"on": False}     # 18.12.2026: режим дисциплины на матч (2+ удаления за 5 официальных) — аккуратный отбор обороне и центру
DISC_SLOTS = {1, 2, 3, 4, 7, 8}  # DR, DL, DC, DC, MC, MC
DISC_REDS, DISC_LAST = 2, 5
RISK_DIRT, RISK_TEMPER = 14, 5   # 21.12.2026: грубость не ниже / темперамент не выше — аккуратный отбор с первой минуты


def discipline_on():
    """18.12.2026 (пользователь): 2011 — 6 удалений за 11 матчей (3 в одном,
    01.06 в Жодино). Фолы как обычно (12–17), значит дело не в рисунке — снижаем риск сами: аккуратный отбор с первой минуты
    защитникам и центру поля и прессинг не выше своей тактики, пока за последние DISC_LAST официальных было ≥ DISC_REDS удалений."""
    import glob
    reds = []
    for f in sorted(glob.glob(str(_PP(__file__).resolve().parent.parent / "data" / "match_live" / "*.json")))[-12:]:
        try:
            d = json.load(open(f, encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if "FRIENDLY" in str(d.get("comp") or "") or "sent_off" not in d.get("fields", []):
            continue
        i = d["fields"].index("sent_off")
        reds.append(sum(1 for r in d["frames"][-1]["rows"][d["us"]] if r[i]))
    return sum(reds[-DISC_LAST:]) >= DISC_REDS
PRE = {}              # указания, выставленные до свистка: {место в заявке соперника: флаги}


def _trial(want, had):
    """Указания с учётом опыта с прессингом (engine/press_trial.py) и того, что уже стоит. 01.06.2011: поставленную до свистка опеку скрипт сам снимал
    на 15–20′ (184 раза за 249 матчей): «пока не бил» — а не бил, может быть, из-за опеки → указания по ходу только добавляем."""
    try:
        import press_trial as P
        press = P.arm(_game_day())
    except Exception as e:
        fmapi.log({"type": "alert", "text": "Опыт с прессингом не прочитан — указания как раньше", "detail": repr(e)[:150]})
        return want
    out = {}
    for n, (flags, name, _, why) in want.items():
        flags = P.trim(flags, press) | had.get(n, 0)
        if flags:
            out[n] = (flags, name, P.words(flags), why)
    return out


def prematch_orders():
    """Разведка (engine/opp_scout.py) → указания против опасных игроков на экране тактики до матча. Кто на каком месте заявки — по
    указателям сессии; не узнали хотя бы 8 игроков → не трогаем: лучше указания с первых минут, чем не тому."""
    import sys as _s
    _s.path.insert(0, str(_PP(__file__).resolve().parent.parent / "engine"))
    import opp_scout
    import tactics as T
    b = scoreboard()
    opp = b and (b[1] if b[0] == OUR else b[0])
    actual = {}
    try:                                              # настоящая заявка соперника: указатель игрока и его место на поле
        s0 = T.session(wait=10)
        ids = {}
        import opponent as _O
        for p in M.team_players(_O.any_team(opp)):
            ids[p] = ids[p + 0xD4] = struct.unpack("<i", M.mem(p + 0xEC, 4))[0]
        for k in range(18):
            row = M.mem(s0 + T.OPP_SHIFT + 0xFA0 + k * 0x68, 0x68)
            ptr, slot = struct.unpack_from("<I", row, 0)[0], row[T.ROW_SLOT]
            if ptr in ids and slot < 11:
                actual[slot] = ids[ptr]
    except Exception as e:
        fmapi.log({"type": "review" if _friendly_today() else "alert", "text": "Заявка соперника не прочитана, берём вероятный состав", "detail": repr(e)[:150]})
    r = opp_scout.report(opp, actual) if opp else None
    if not r:
        n = len(opp_scout.squad(opp)) if opp else 0      # 14.07.2011: у андоррцев в базе 4 игрока, остальных игра придумывает — разведывать некого, это не сбой
        few = 0 < n < 11
        fmapi.log({"type": "review" if few or _friendly_today() else "alert", "text": "Разведка соперника: в базе неполный состав" if few else "Разведка соперника не получилась",
                   "detail": f"{opp}: игроков {n}" if few else f"табло {b}"})
        return
    fmapi.log({"type": "review", "text": f"Разведка: {opp}", "detail": r["text"]})
    import opponent
    s = T.session(wait=10)
    who = {}
    for p in M.team_players(opponent.any_team(opp)):
        uid = struct.unpack("<i", M.mem(p + 0xEC, 4))[0]
        who.update({p: uid, p + 0xD4: uid})
    raw = [M.u32(s + T.OPP_SHIFT + 0xFA0 + k * 0x68) for k in range(18)]
    place = {who[v]: k for k, v in enumerate(raw) if v in who}
    if len(place) < 8:
        raise RuntimeError(f"узнали {len(place)} игроков из заявки; указатели {[hex(v) for v in raw[:4]]}, игрок {hex(next(iter(who), 0))}")
    want = _trial({place[u]: o for u, o in opp_scout.orders(r).items() if u in place}, {})
    got = T.set_opposition({k: o[0] for k, o in want.items()}) if want else {}
    for k, (flags, name, what, why) in want.items():
        ok = got.get(k) == flags
        fmapi.log({"type": "decision" if ok else "alert", "text": f"До матча: {name} — {what}", "detail": why + ("" if ok else f" | встало {got}")})
        if ok:
            PRE[k] = flags


def prematch_roles(title="Роли до матча"):
    """Кто как играет в атаке и обороне — под сегодняшний состав (пользователь 13.06.2007).
    Раньше личные указания жили в файле тактики с 09.2006 и относились к Богушу, Савчуку, Малому и Полякову."""
    import lineup as L
    import tactics as T
    sys.path.insert(0, str(_PP(__file__).resolve().parent.parent / "engine"))
    import rating as R
    import tac_build as B
    name = USER_TACTIC.get("name") or ""
    base = next((b for b in sorted(B.STYLE, key=len, reverse=True) if name.startswith(b)), None)
    if not base:
        return
    # 01.06.2011 «узнали 8 наших из 11»: на поле были игроки дубля (заявлены из резерва) — их нет в основе, роли не ставились.
    # Ищем среди основы и дубля
    by = {p["ptr"]: p for p in R.squad(mode="fast", reserves=True)[1]}
    team = list(M.team_players(L.first_team()))
    try:
        import export_state as E
        import diagnose as D
        for t in D.club_teams(E.find_club("FC Baranovichi"))[1:2]:
            team += [q for q in M.team_players(t) if q not in team]
    except Exception:
        pass
    on = {k: by[v] for k, v in T.on_slots(team).items() if v in by}
    reds = sum(1 for r in (_our_rows()[0] or []) if r.get("sent_off"))
    if len(on) < 11 - reds and len(on) < 9:           # после удаления наших десять (11.08.2007)
        raise RuntimeError(f"узнали {len(on)} наших из 11")
    back = {"R": (1,), "L": (2,)}.get(name[-1:] if name[-2:-1] == " " else "", ())
    styled = STYLE0.get("name") is not None and STYLE0.get("day") == _game_day()      # манера на сегодня уже выставлена
    log = T.set_roles(on, B.STYLE[base], back, BRAIN.get("like"), styled=styled)
    if title == "Роли до матча":
        try:
            DISCIPLINE["on"] = discipline_on()
        except Exception:
            DISCIPLINE["on"] = False
    # 21.12.2026 (первопричина удалений, полный движок 0xA53EA0/0xADDE10, агент): склонность к фолу ≈ 0,75·грубость + 4,6, жёсткий
    # отбор +5, мягкий −5; низкий темперамент держит досаду высокой (фолы, споры, грубость). У нас: Бака (темп. 2), Кола (грубость 17,
    # темп. 5), Васкес (17) — их удаления и дисквалификации. Таким — аккуратный отбор с первой минуты, независимо от режима дисциплины
    risky = set()
    try:
        import character as CH
        for slot, q in on.items():
            if slot == 0:
                continue
            dirt = (q.get("hidden") or {}).get("Dirtiness") or 10
            temp = CH.of(q["ptr"]).get("темперамент") or 10
            if dirt >= RISK_DIRT or temp <= RISK_TEMPER:
                risky.add(slot)
    except Exception as e:
        fmapi.log({"type": "alert", "text": "Риск удаления не посчитан", "detail": repr(e)[:150]})
    if title == "Роли до матча":                              # новый матч — список заново (BRAIN между матчами не сбрасывается)
        BRAIN["easy_slots"] = set(risky)
        BRAIN["booked_def"] = False
    else:
        BRAIN.setdefault("easy_slots", set()).update(risky)  # чтобы по ходу матча (жёлтые) не сбросили им отбор обратно
    if risky and not DISCIPLINE["on"]:
        try:
            T.set_easy(risky | {s for s in BRAIN.get("easy_slots", set())})
            if title == "Роли до матча":
                fmapi.log({"type": "decision", "text": f"Аккуратный отбор склонным к фолам: места {sorted(risky)}",
                           "detail": ", ".join(f"{on[s]['name']}" for s in sorted(risky)) + f" — грубость ≥ {RISK_DIRT} или темперамент ≤ {RISK_TEMPER}"})
        except Exception as e:
            fmapi.log({"type": "alert", "text": "Аккуратный отбор склонным к фолам не выставлен", "detail": repr(e)[:150]})
    if DISCIPLINE["on"]:
        try:
            T.set_easy(set(DISC_SLOTS) | risky | {s for s in BRAIN.get("easy_slots", set())})
            if title == "Роли до матча":
                fmapi.log({"type": "decision", "text": "Дисциплина: аккуратный отбор защитникам и центру поля",
                           "detail": f"удалений за последние {DISC_LAST} официальных ≥ {DISC_REDS}; прессинг не выше своей тактики"})
        except Exception as e:
            fmapi.log({"type": "alert", "text": "Дисциплина: аккуратный отбор не выставлен", "detail": repr(e)[:150]})
    set_piece_plan(on, [p for p in by.values() if p not in on.values() and not p.get("injured")] if title == "Роли до матча" else (), title == "Роли до матча")
    ROLES["done"] = True
    try:
        play_style(on)
    except Exception as e:
        fmapi.log({"type": "alert", "text": "Манера игры не выставлена — играем как в файле тактики", "detail": repr(e)[:250]})
    got = {}
    for who, what, old, new in log:
        got.setdefault(who.split()[-1], []).append(f"{what} {old}→{new}")
    fmapi.log({"type": "decision", "text": f"{title}: изменено у {len(got)} игроков", "detail": "; ".join(f"{w}: {', '.join(v)}" for w, v in got.items())[:900] or "всё уже подходит составу"})


def prematch_verify():
    """Перед свистком: ещё раз посчитать, кому что положено, и сверить с тем, что стоит. Функции пишут только разницу — на верной тактике это одно
    чтение; нашлась разница — она же и исправлена, остаётся сказать о ней. 22.07.2006, пользователь."""
    import lineup as L
    import tactics as T
    t0, wrong, seen = time.time(), [], []             # wrong — исправлено записью; seen — то, что одной записью не исправить
    try:
        sys.path.insert(0, str(_PP(__file__).resolve().parent.parent / "engine"))
        import json as _js
        import advance as A
        import rating as R
        import tac_build as B
        name = USER_TACTIC.get("name") or ""
        base = next((b for b in sorted(B.STYLE, key=len, reverse=True) if name.startswith(b)), None)
        by = {p["ptr"]: p for p in R.squad(mode="fast", reserves=True)[1]}
        on = {k: by[v] for k, v in T.on_slots(M.team_players(L.first_team())).items() if v in by}
        if base:
            back = {"R": (1,), "L": (2,)}.get(name[-1:] if name[-2:-1] == " " else "", ())
            wrong += [f"{w.split()[-1]}: {what} стояло {old}, нужно {new}" for w, what, old, new in T.set_roles(on, B.STYLE[base], back, BRAIN.get("like"), styled=True)]
        plan = _js.load(open(A.LINEUP_CFG, encoding="utf-8")).get("xi") or []       # кого ставил движок
        gone = [n for n in plan if n not in {p["name"] for p in on.values()}]
        if gone:
            seen.append("не на поле из плана: " + ", ".join(gone))
        if len(on) != 11:
            seen.append(f"узнали {len(on)} из 11")
    except Exception as e:
        fmapi.log({"type": "alert", "text": "Настройки перед матчем не сверены", "detail": repr(e)[:200]})
        return
    text = "состав не тот, что ставили" if seen else "нашли и исправили расхождения" if wrong else "всё стоит как надо"
    fmapi.log({"type": "alert" if seen else "review" if wrong else "system", "text": f"Настройки перед матчем: {text}",
               "detail": ("; ".join(seen + wrong)[:600] or f"{len(on)} игроков, тактика {name or '?'}") + f" | {time.time() - t0:.1f} с"})


def opponent_backs():
    """Центральные защитники соперника на поле (строки его заявки в сессии тактики)."""
    import opponent as O
    import rating as R
    import tactics as T
    s, gd, b = T.session(wait=5), R.squad(mode="fast")[0], scoreboard()
    opp = b and (b[1] if b[0] == OUR else b[0])
    ids = {q: p for p in M.team_players(O.any_team(opp)) for q in (p, p + 0xD4)} if opp else {}
    out = []
    for k in range(18):
        row = M.mem(s + T.OPP_SHIFT + 0xFA0 + k * 0x68, 0x68)
        ptr, slot = struct.unpack_from("<I", row, 0)[0], row[T.ROW_SLOT]
        if ptr in ids and slot < 11:
            q = R.ES.read_player(ids[ptr], gd)
            if R.familiarity(q["position_raw"], "DC") >= 0.9 and (slot in (3, 4) or not any(R.familiarity(q["position_raw"], r) >= 0.9 for r in ("MC", "DR", "DL"))):
                out.append(q)                         # по позиции, а не по номеру места: у Торпедо (02.05.2008) так узнали одного из двух
    return out[:3]


def play_style(on):
    """Через таргетмена, на скорость или в ноги — по нападающим, что на поле сейчас, против их центральных (engine/play_style.py); до матча и после каждой замены."""
    import play_style as P
    import tactics as T
    try:
        backs = opponent_backs()
    except Exception:
        backs = []
    like = BRAIN.get("like") or {}
    # 02.05.2008, Торпедо: на 30′ перешли на 4-3-3, роли вернули навесы «часто», а манера «на скорость» при новой схеме не ставилась → команда играла наполовину так, наполовину так
    st = P.choose(on, backs, [s for s in on if like.get(s, s) in (9, 10)])
    if not st:
        return
    # 20.12.2026 (разбор: Корона 2013 — «через таргетмена» всю игру, Михо выиграл верховых 1 из 16, Бака 1 из 7, Али 1 из 6):
    # паспорт «сильнее в воздухе» на поле не подтвердился → по факту матча: наши выигрывают < AIR_MIN верховых (от AIR_N попыток) —
    # таргетмен не наш путь, берём следующую манеру
    if st["name"] == "через таргетмена":
        try:
            rows = [r for r in (_our_rows()[0] or []) if not r.get("off_min")]
            won, att = sum(r.get("headers_won") or 0 for r in rows), sum(r.get("headers_att") or 0 for r in rows)
            if att >= AIR_N and won / att < AIR_MIN:
                alt = P.choose(on, [], [s for s in on if like.get(s, s) in (9, 10)], no_target=True)
                fmapi.log({"type": "decision", "text": f"Манера: не таргетмен — верховые выигрываем {won} из {att}",
                           "detail": f"паспорт: {st['why']}; вместо — {alt['name'] if alt else 'своя'}"})
                st = alt
                if not st:
                    return
        except Exception as e:
            fmapi.log({"type": "alert", "text": "Проверка верховых не вышла", "detail": repr(e)[:120]})
    day = _game_day()
    if STYLE0.get("day") != day:
        STYLE0.update(day=day, passing=M.mem(T.session(wait=5) + T.BASE + 6, 1)[0], name=None)
    log, bad = T.set_style(on, st, STYLE0["passing"], like)
    if log or bad:
        fmapi.log({"type": "alert" if bad else "decision", "text": f"Манера: {st['name']}" + (" — встало не всё" if bad else ""),
                   "detail": f"{st['why']} | изменено: {', '.join(log) or 'ничего'}" + (f" | {bad}" if bad else "") + f" | их центральных узнали {len(backs)}"})
    STYLE0["name"] = st["name"]


STYLE0 = {}                  # день матча, длина паса в исходной тактике, нынешняя манера
AIR_N, AIR_MIN = 10, 0.35    # 20.12.2026: от 10 верховых за матч — нужна доля побед ≥ 35 %, иначе не «через таргетмена»


def set_piece_plan(on, spare, captain=True):
    """Стандарты: кто бьёт, кто где стоит — под тех, кто на поле (пользователь 17.12.2026). Ошибка не мешает матчу."""
    try:
        import set_pieces as S
        import tactics as T
        seat = BRAIN.get("seat") or {}
        on = {seat.get(s, s): p for s, p in on.items()}
        want, log = T.set_places(on, spare, captain, {v: k for k, v in seat.items()})
        last = lambda p: p["name"].split()[-1]
        pl = S.places(on, want)
        fmapi.log({"type": "decision", "text": f"Стандарты: штрафные {last(want[0][0])}/{last(want[1][0])}, угловые {last(want[2][0])}/{last(want[3][0])}, "
                   f"ауты {last(want[4][0])}/{last(want[5][0])}, пенальти {last(want[6][0])}, капитан {last(want[7][0])}",
                   "detail": "; ".join(f"{last(on[s])} (воздух {S.air(on[s]):.0f}): свой угловой — {d['att_cor']}, чужой — {d['def_cor']}" for s, d in sorted(pl.items()))})
    except Exception as e:
        fmapi.log({"type": "alert", "text": "Стандарты не выставлены — играем как в файле тактики", "detail": repr(e)[:250]})


ROLES = {"done": False}      # роли под состав уже стоят в этом матче


def start_match():
    """Предматчевый TACTIC_SCREEN → Play (Team Talk) → Back To Match → Play в матч-центре (MATCH_CONTROLS_PANEL).
    Разговор с командой пока пропускается (задача движка); «Confirm» без выбранных слов не действует."""
    # 15.12: с тактикой пользователя (без tactics.session) порядок не открывал матч-центр (Пинск 15.07,
    # Сморгонь 22.07) — сначала «Back To Match» напрямую, «Play» — только если не помогло.
    PRE.clear()
    ROLES["done"] = False
    keep_changes()
    t0 = time.time()                              # 09.06.2007, Торпедо: старт обогнал появление экрана тактики → без разведки и указаний до свистка
    while time.time() - t0 < 10 and not {"TACTIC_SCREEN", "MATCH_SCREEN"} & set(U.current_screens()):
        time.sleep(0.3)
    if "TACTIC_SCREEN" not in U.current_screens() and "MATCH_SCREEN" in U.current_screens():
        b0 = scoreboard()                         # 20.06.2007: правка состава увела сразу в матч-центр → открыть тактику самим, пока часы на нуле
        if b0 and b0[4] in ("00:00", "0:00"):
            open_tactics()
            time.sleep(1.5)
    if "TACTIC_SCREEN" not in U.current_screens():
        fmapi.log({"type": "alert", "text": "До матча экран тактики не появился: указания дадим с первых минут", "detail": str(U.current_screens())})
    if "TACTIC_SCREEN" in U.current_screens():
        try:
            import tactics as T
            T.session(wait=10)
            prematch_roles()
        except Exception as e:
            fmapi.log({"type": "alert", "text": "Роли до матча не выставлены — играем по файлу тактики", "detail": repr(e)[:250]})
        try:                                      # 12.11 (пользователь): сильный край соперника накрываем ДО свистка
            prematch_orders()
        except Exception as e:
            fmapi.log({"type": "alert", "text": "Указания до матча не выставлены — дадим с первых минут", "detail": repr(e)[:250]})
        try:                                      # 15.12: разговор перед матчем (раньше пропускался)
            halftime_talk(scoreboard() or (OUR, "?", 0, 0, "00:00"), pre=True)
        except Exception as e:
            fmapi.log({"type": "alert", "text": "Разговор перед матчем не выполнен", "detail": str(e)[:150]})
        prematch_verify()
        __import__("tactic_check").save(_game_day())
        back = _button_ev("CONT", "Back To Match")
        if back:
            U.press_addr(back, None, "Back To Match")
            back_done(10)                         # 26.03.2007, Дарида: после указаний до свистка игра спрашивает «keep these changes?»
    if "TACTIC_SCREEN" in U.current_screens() and "MATCH_SCREEN" not in U.current_screens():
        U.press_addr(_button_ev("play"), None, "Play: к разговору с командой")
        time.sleep(2)
        back = _button_ev("CONT", "Back To Match")
        if back:
            U.press_addr(back, None, "Back To Match")
            time.sleep(3)
        for _ in range(10):                       # 15.12: матч-центр иногда появляется позже 3 с
            if "MATCH_SCREEN" in U.current_screens():
                break
            back = _button_ev("CONT", "Back To Match")
            if back:
                U.press_addr(back, None, "Back To Match (повтор)")
            time.sleep(2)
    if "MATCH_SCREEN" not in U.current_screens():
        raise RuntimeError(f"нет матч-центра: {U.current_screens()}")
    fast()
    ok = press_play()
    fmapi.log({"type": "action", "text": "Матч: старт", **({} if ok else {"detail": f"свистка нет, повторим: {match_flags()}"})})


SENT_AT = {"t": 0.0}         # когда последний раз ответили «Yes» на «keep these changes»


NEVER_TIME = b"\xff\xff\xff\x7f"      # время, которого в матче не бывает


def _unsend_waiting(s):
    """04.11.2006 (очередь матча в журнале): экран тактики не ушёл, часы нового матча стоят ровно на времени записи замены — игра её ещё не выполняла.
    Повтор «Back To Match» без записи отменял замену, с записью — ставил вторую такую же. Поэтому гасим первую в очереди (время, которого не будет:
    0xA21F80 берёт записи только с временем = нынешнему), а запись сессии оставляем — уйдёт ровно одна. → сколько погашено"""
    mine = {(b, a) for a, b in (tuple(M.mem(s + 0x61C + 12 * i + 8, 2)) for i in range(11)) if (a, b) != (0xFF, 0xFF)}
    us, n = (_brain().REC or {}).get("us"), 0
    found = _sub_records(last=20)
    ripe = {(t, o, i) for _, now, subs in found for _, at, t, o, i in subs if t == us and (o, i) in mine and at == now}
    for gm, _, subs in found if ripe else ():
        d = M.u32(int(gm, 16) + 0xB54)
        for k, at, t, o, i in subs:
            if (t, o, i) in ripe:
                M.write(M.u32(d + 4 * k) + 8, NEVER_TIME)
                n += 1
    if n:
        fmapi.log({"type": "system", "text": f"Замена отправляется повторно без дубля: погашено записей {n}", "detail": f"(команда, уходит, выходит): {sorted(x[0:3] for x in ripe)}"})
    return n


def drop_sent_subs():
    """Перед повторным «Back To Match»: замена, уже отправленная в матч, второй раз уйти не должна."""
    try:
        s = _tactic_session(wait=1)
        if any(M.mem(s + 0x61C + 12 * i + 8, 2) != b"\xff\xff" for i in range(11)):      # записи есть — тогда читаем очередь матча
            was = _sub_records(last=4)
            _unsend_waiting(s)
            if _clear_done_subs(use_queue=True):
                # 30.09, 14.10 и 18.10.2006: экран тактики не ушёл сам, запись сняли (иначе «previously subbed») — и три замены из четырёх пропали:
                # повторное «Back To Match» без записи отменяет ту, что ещё ждёт остановки игры. Прошедшая выходит за 1–4′ → проверяем через
                # RECHECK минуты, а не через STUCK; ещё на поле — просим снова
                sub = BRAIN.get("subbed") or {}
                last = max(sub.values(), default=None)
                sub.update({n: at - (STUCK - RECHECK) for n, at in sub.items() if at == last})
                fmapi.log({"type": "system", "text": f"Замена могла отмениться: проверим через {RECHECK} минуты",
                           "detail": f"очередь матча (матч, время сейчас, [номер, время, команда, уходит, выходит]): {was}"[:400]})
    except Exception as e:
        fmapi.log({"type": "alert", "text": "Перед повтором Back To Match записи замен не сверены", "detail": repr(e)[:150]})


RECHECK = 4


BUSY_MAX = 120


def busy():
    """Игра сама считает (другие матчи дня): наверху вместо «Continue» — «Processing…». 27.02.2012: так «зависали» старт и выход из матча."""
    if any((b.get("text") or "").startswith("Processing") for b in U.buttons(["TEXT_BUTTON"])):
        return True
    # 08.03.2012, 86′: при выходе из тактики — окно OK_DIALOG «Processing...  Please wait» без кнопок
    return "OK_DIALOG" in str(U.current_dialogs()) and any((x[3] or "").startswith("Processing") for x in U.screen_texts(("TEXT",)))


def wait_busy(where, limit=BUSY_MAX):
    """Ждать, пока игра досчитает, и ничего не нажимать. → сколько ждали, с (0 — не была занята)."""
    t = time.time()
    if not busy():
        return 0
    while busy() and time.time() - t < limit:
        time.sleep(0.5)
    n = round(time.time() - t, 1)
    if n >= 5:
        fmapi.log({"type": "review" if n < limit else "alert", "text": f"Матч: игра считает другие матчи — ждали {n:.0f} с ({where})", "detail": "«Processing…» наверху; ничего не нажимали"})
    return n


def note_stuck(where, wait=0.0):
    """Экран матча не отпускает: записать, что на нём. wait — столько секунд ждать окно с вопросом (оно бывает на миг). → True, если окно было."""
    end, dlg = time.time() + wait, U.current_dialogs()
    while not dlg and time.time() < end:
        time.sleep(0.2)
        dlg = U.current_dialogs()
    try:
        fmapi.log({"type": "review", "text": f"Матч: {where}, что на экране", "detail":
                   (f"экраны {U.current_screens()}, окна {dlg}; тексты {[t[3][:160] for t in U.screen_texts(('TEXT',)) if len(t[3]) > 12][-12:]}; "
                    f"кнопки {[x.get('text') for x in U.buttons(['ACTION_BUTTON']) if x['abs'] != (0, 0)][:14]}")[:1500]})
    except Exception as e:
        fmapi.log({"type": "alert", "text": f"Матч: {where}, экран не прочитан", "detail": repr(e)[:150]})
    return bool(dlg)


def resume(top=False):
    """Перерыв/пауза: TACTIC_SCREEN → «Back To Match» (в перерыве этого достаточно), затем «Play», если на паузе."""
    # 29.07.2006, Звезда-БГУ 75′: замену подтвердили, игра ещё секунду показывала тактику — здесь нажали «Back To Match» второй раз, и та же
    # запись ушла в матч дважды (31076 и 31318) → «previously subbed» на каждом продолжении. Только что подтвердили — ждём, пока экран уйдёт
    # сам; не ушёл — перед нажатием снимаем записи замен, которые уже в очереди матча
    while time.time() - SENT_AT["t"] < 8 and "TACTIC_SCREEN" in U.current_screens() and not talk_here(0):
        time.sleep(0.3)
    back = _button_ev("CONT", "Back To Match") if "TACTIC_SCREEN" in U.current_screens() else None
    if back:                                       # 13.05: после поправки тактики кнопки уже нет — не падать
        drop_sent_subs()
        U.press_addr(back, None, "Back To Match")
        if not back_done():
            fmapi.log({"type": "action", "text": "Матч: продолжить", "detail": f"«Play» не нажимали: {U.current_screens()[:1]} {U.current_dialogs()}"})
            return False
    stuck = False
    if top:                                       # не первый круг: Play возвращал на разговор
        try:
            stuck = trapped() and not unwind()
        except Exception as e:
            fmapi.log({"type": "alert", "text": "Матч: история экранов не прочитана", "detail": repr(e)[:150]})
    ok = press_play()
    fmapi.log({"type": "alert" if stuck and not ok else "action", "text": "Матч: продолжить", **({} if ok else {"detail": f"матч не пошёл: {match_flags()}"})})
    return ok


def _controller():
    """MATCH_CONTROLLER открытого матч-центра или None."""
    pan = [o for o in M.objects("MATCH_CONTROLS_PANEL")[0] if M.rtti(o) == ".?AVMATCH_CONTROLS_PANEL@@"]
    ctl = M.u32(pan[0] + 0x70) if pan else 0
    return ctl if ctl and M.rtti(ctl) == ".?AVMATCH_CONTROLLER@@" else None


SCID_MATCH, SCID_TACTIC = 22, 10      # номера экранов в истории игры (LINK 'scid')


def screen_history():
    """История экранов игры (как в браузере): SCREEN_STATE_LIST = [GAME_SCREEN_CLIENT+0x70]: +4 записи, +8 число, +0x14 текущая; у записи список свойств
    на +0x30. → ([(номер экрана, tcro)], текущая, адрес)"""
    sc = next(o for o in M.objects("GAME_SCREEN_CLIENT")[0] if M.rtti(o) == ".?AVGAME_SCREEN_CLIENT@@")
    h = M.u32(sc + 0x70)
    d, n, cur = M.u32(h + 4), M.u32(h + 8), M.u32(h + 0x14)
    out = []
    for i in range(min(n, 400)):
        p = dict(U.pvl(M.u32(d + 4 * i) + 0x30))
        out.append((p.get("scid"), p.get("tcro")))
    return out, cur, h


def trapped():
    """25.07.2012, Динамо Тбилиси (и 27.02.2012, 16.02.2012, 21.09.2011, 01.04.2008): круг «разговор с командой ↔ экран матча» без конца.
    Continue (0x4FE3B0) сначала ищет в истории экранов тактику матча (0x4F62E0: scid 10, tcro 0); есть раньше текущего — открывает её, а команду «дальше»
    игре не посылает. Уход с разговора добавляет новую запись матча после неё — и так по кругу, настоящая мышь даёт то же."""
    it, cur, _ = screen_history()
    return 0 <= cur < len(it) and it[cur][0] == SCID_MATCH and (SCID_TACTIC, 0) in it[:cur]


def unwind(limit=60):
    """Выход из круга: кнопкой «назад» самой игры отмотать историю до первой записи матча (каждое «назад» стирает хвост). → стоим на ней"""
    t0, miss, steps, was = time.time(), 0, 0, screen_history()[:2]
    while time.time() - t0 < limit and miss < 6:
        it, cur, h = screen_history()
        first = next((i for i, x in enumerate(it) if x[0] == SCID_MATCH), None)
        if first is None or cur <= first:
            break
        if "YES_NO_DIALOG" in U.current_dialogs():    # 21.09.2013, «Белшина»: «назад» с тактики спросил «keep these changes?», ответа не было — 7 с впустую
            back_done(2)
        b = next((x for x in U.buttons(["ACTION_BUTTON"]) if x.get("path") == "button/custom/back/button" and x["abs"] != (0, 0)), None)
        if not b or U.current_dialogs():
            miss += 1
            time.sleep(0.4)
            continue
        U.press_addr(b["addr"], None, "Назад по истории экранов")
        t = time.time()
        # 24.12.2026 (07.04.2014): ждали 0,8 с, а экран менялся дольше → второе «назад» проскакивало запись матча (9 вместо 10 из 11), круг
        # оставался, и подтверждение двух замен по травме в том же матче снова терялось
        while time.time() - t < 3 and M.u32(h + 0x14) == cur and "YES_NO_DIALOG" not in U.current_dialogs():
            time.sleep(0.05)
        miss, steps = (miss + 1, steps) if M.u32(h + 0x14) == cur else (0, steps + 1)
    it, cur, _ = screen_history()
    ok = cur < len(it) and it[cur][0] == SCID_MATCH and (SCID_TACTIC, 0) not in it[:cur]
    if ok:                                        # запись сменилась — экран рисуется следом
        U.wait(lambda: U.shown_screen()[0] == "MATCH_SCREEN", 4, settle=0.2)
    # 03.11.2013, «Шахтёр»: отмотали 4 шага, проверка записей не сошлась — тревога, а «Play» тут же сработал. Тревогу даёт resume, если матч не пошёл
    fmapi.log({"type": "system", "text": f"Матч: круг «разговор — матч» {'разомкнут' if ok else 'отмотан не до конца'}",
               "detail": f"назад по истории экранов: {steps} шагов за {time.time() - t0:.0f} с, запись {cur} из {len(it)}"
                         + f"; было: запись {was[1]}, история {was[0][-16:]}"
                         + ("" if ok else f"; экран {U.shown_screen()[0]}, окна {U.current_dialogs()}, стало {it[-14:]}")})
    return ok


def match_flags():
    """Для журнала: состояние матча (+0x10: 1 до начала, 3 стоит, 4 идёт, 7 эпизод) и отметки экрана тактики, от которых зависит возврат (0x7034F0, 0x707490)."""
    try:
        c = _controller()
        s = _tactic_session(wait=0.5) if "TACTIC_SCREEN" in U.current_screens() else 0
        return {"экран": U.screen_root()[0], "матч": M.u32(c + 0x10) if c else None,
                "тактика": {hex(k): M.mem(s + k, 1)[0] for k in (0x22, 0x26, 0x3D, 0x44, 0x48, 0x49)} if s else None}
    except Exception as e:
        return repr(e)[:120]


def back_done(limit=8):
    """После «Back To Match»: дождаться матч-центра и ответить на «keep these changes?». → можно ли жать «Play».
    25.07.2012, Динамо Тбилиси: «Play» нажимали через 3 с вслепую — вопрос игры был ещё открыт или только появлялся, матч-центр снова отдавал экран
    разговора, и так 81 раз (9 стартов из 298 буксовали 5–16 кругов). Поэтому «Play» — только когда вопроса нет и матч-центр сверху две проверки подряд."""
    t, calm = time.time(), 0
    while time.time() - t < limit:
        dlg = U.current_dialogs()
        if "YES_NO_DIALOG" in dlg:
            y = [x for x in U.buttons(["ACTION_BUTTON"]) if x.get("text") == "Yes" and x["abs"] != (0, 0)]
            if not any("keep these changes" in x[3] for x in U.screen_texts(("TEXT",))) or not y:
                return False                      # другой вопрос — разберёт цикл матча
            press_yes(y[0]["addr"], "Yes: сохранить изменения и вернуться в матч")
            calm = 0
        elif not dlg and U.shown_screen()[0] == "MATCH_SCREEN":
            calm += 1
            if calm >= 2:
                return True
        else:
            calm = 0
        time.sleep(0.3)
    return False


def press_play(limit=3):
    """«Play» и проверка, что матч пошёл (состояние 4 или 7)."""
    play = _button_ev("play", "Play")              # та же кнопка показывает «Pause», когда матч идёт
    if play:
        U.press_addr(play, None, "Play")
    t = time.time()
    while time.time() - t < limit:
        c = _controller()
        if c and M.u32(c + 0x10) in (4, 7):
            return True
        if U.current_dialogs() or U.shown_screen()[0] == "TACTIC_SCREEN":
            return False
        time.sleep(0.2)
    return False


def snapshot(team, tag=None):
    """Снимок живого матча до Continue (данные матча освобождаются после): по каждому нашему игроку — сырые 0x10C0 байт
    GAME_MATCH_PLAYER (hex), на поле, слот заявки; табло. → data/match_raw/<дата>_<tag>.json (вход для match_report)."""
    import collections
    import json
    import os
    from datetime import date, timedelta
    names = {p + 0xD4: M.person_name(p) for p in M.team_players(team)}
    groups = collections.defaultdict(dict)
    for o in M.objects("GAME_MATCH_PLAYER", all=1)[0]:
        if M.u32(o) != GMP_VT:
            continue
        gmt, gm, ap = M.u32(o + GMP_TEAM), M.u32(o + GMP_MATCH), M.u32(o + GMP_PLAYER)
        if not gmt or M.u32(gmt + GMT_TEAM) != team or not ap or M.rtti(gm) != ".?AVGAME_MATCH@@" or not M.u32(gm + 8):
            continue
        groups[gm][names.get(ap, hex(ap))] = o
    if not groups:
        return None
    gm, pl = max(groups.items(), key=lambda kv: len(kv[1]))
    v = M.u32(0x016325B4)
    d = (date(v >> 16, 1, 1) + timedelta(days=v & 0xFFFF)).isoformat()
    out = {"date": d, "board": scoreboard(), "game_match": hex(gm), "players": {
        n: {"on": struct.unpack("<h", M.mem(o + GMP_ONPITCH, 2))[0] == 0, "idx": M.mem(o + GMP_SLOT, 1)[0],
            "raw": M.mem(o, 0x10C0).hex()} for n, o in pl.items()}}
    # статистика матча (удары, владение…) — живые GAME_MATCH_STATS, сырые байты для сопоставления с панелью Match Stats
    stats = {}
    for so in M.objects("GAME_MATCH_STATS", all=1)[0]:
        if M.rtti(so) == ".?AVGAME_MATCH_STATS@@":
            raw = M.try_mem(so, 0x200)
            if raw and any(raw[0x0C:0x18]) and so % 8 == 0:   # заполненные (сыгранный/идущий матч); +4 — псевдонимы
                stats[hex(so)] = raw.hex()
    out["game_match_stats"] = stats
    root = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "data", "match_raw")
    os.makedirs(root, exist_ok=True)
    path = os.path.join(root, f"{d}_{tag or 'end'}.json")
    json.dump(out, open(path, "w", encoding="utf-8"))
    fmapi.log({"type": "system", "text": f"Снимок матча сохранён: {os.path.basename(path)}", "detail": str(out["board"])})
    return path


LAST_PLAYER_STATS = {"clock": None, "teams": None}


def _tick_player_stats(board):
    """По ходу матча хранить последнюю статистику игроков: после свистка объект освобождается (06.05)."""
    try:
        ps = player_stats()
        if ps:
            LAST_PLAYER_STATS.update(clock=board[4], teams=ps, board=list(board))
            _brain().record(board, ps, _game_day(), USER_TACTIC.get("name"), BASE_DIFF["ca"])
    except Exception:
        pass


BRAIN = {"level": 0, "at": None, "base": None}      # ступень риска, минута последней смены, ползунки своей тактики


def _brain():
    e = str(_PP(__file__).resolve().parent.parent / "engine")
    if e not in sys.path:
        sys.path.insert(0, e)
    import match_brain
    return match_brain


def _game_day():
    import export_state as E
    return E.fm_date_to_iso(M.u32(E.CURRENT_DATE))


def _apply_level(level, why, minute, apply=True):
    """На экране тактики: ползунки своей тактики + поправки ступени → применить. Возвращает новые значения."""
    if STAKE.get("level"):
        u, t = STAKE["level"]
        why = why.replace(f"проигрываем {u}:{t + 1}", f"{u}:{t}, нужна только победа")
    import tactics as T
    MB = _brain()
    T.session(wait=10)
    now = T.show()
    if not BRAIN["base"]:
        BRAIN["base"] = dict(now)                     # тактика, с которой вышли: все ступени считаем от неё
    name, delta = MB.LEVELS[level]
    want = MB.sliders(BRAIN["base"], level)
    diff = {k: v for k, v in want.items() if now.get(k) != v}
    if diff:
        T.set_team(diff, why=f"Тактика {minute}′: {name} — {why}"[:180], apply=apply)
    BRAIN.update(level=level, at=minute)
    APPLIED.clear()
    APPLIED.update(want)
    MB.action(f"Тактика: {name}", why + ("; " + ", ".join(f"{RU.get(k, k)} {now.get(k)}→{v}" for k, v in sorted(diff.items())) if diff else ""), minute)
    return diff


RU = {"mentality": "настрой", "tempo": "темп", "closing_down": "прессинг", "defensive_line": "линия", "time_wasting": "затяжка времени", "width": "ширина"}


def fresh_opponents(minute, done):
    """Соперник сделал замену → сразу указание против вышедшего, без ожидания 15 минут (пользователь 13.06.2007).
    → (были ли новые, {место: указание})."""
    new = [x for x in _brain().newcomers() if f"opp {x[0]}" not in done]
    done.update(f"opp {x[0]}" for x in new)
    for uid, n, name, role, out, order in new:
        fmapi.log({"type": "review", "text": f"Замена у соперника {minute}′: вышел {name} вместо {out} ({role})", "detail": order[2] + " — " + order[3] if order else "указание не нужно"})
    return bool(new), {n: order for _, n, _, _, _, order in new if order}


STUCK = 7                 # 18.12.2026 (пользователь): 08.03.2011 три замены на 69′ ждали остановки игры,
                          # через 4 минуты (5 с) скрипт снова открыл тактику «подтвердить» — второй заход в ту же паузу. Ждём до 7 минут


def _stuck_subs(minute):
    """Кого заказали заменить STUCK минут назад, а он всё ещё на поле (по последнему кадру)."""
    MB, asked = _brain(), BRAIN.get("subbed") or {}
    if not asked or not MB.REC.get("frames"):
        return []
    off = MB.F.index("off_min")
    on = {MB.REC["people"][str(r[0])][0] for r in MB.REC["frames"][-1]["rows"][MB.REC["us"]] if not r[off]}
    # 29.04.2012: Вальехос ушёл на 29′ (Алас вышел), а на 45:00, пока игра начинала второй тайм («Processing…»), в кадре он снова числился на
    # поле → ложная тревога «не прошла, решаем заново» (так же 02.10.2011). Кто хоть раз был записан ушедшим, тот ушёл
    gone = {MB.REC["people"].get(str(r[0]), [""])[0] for f in MB.REC["frames"][:-1] for r in f["rows"][MB.REC["us"]] if r[off]}
    return [n for n, m in asked.items() if minute - m >= STUCK and n in on and n not in gone]


def _our_rows(b=None):
    ps = LAST_PLAYER_STATS.get("teams") or []
    b = b or LAST_PLAYER_STATS.get("board")
    if len(ps) < 2 or not b:
        return [], []
    return (ps[0], ps[1]) if b[0] == OUR else (ps[1], ps[0])


def _on(rows):
    return [i for i, r in enumerate(rows) if (i < 11 or r["on_min"]) and not r["off_min"]]


def _short(b, minute):
    """Нас меньше одиннадцати → (сколько полевых, название нужной схемы, пора ли перестраиваться)."""
    import ten_men as TM
    ours, _ = _our_rows(b)
    reds = {i for i, r in enumerate(ours) if r.get("sent_off")}
    if not reds:
        return None
    lead = goals_at_stake(b)[0] - goals_at_stake(b)[1]
    n = len(_on(ours)) - 1
    want = TM.name(TM.shape(n, lead, minute))
    new = reds != BRAIN.get("reds")
    again = want != BRAIN.get("want") and minute - (BRAIN.get("scheme_at") or 0) >= 8       # счёт изменился — схему меняем не чаще раза в 8 минут
    return {"n": n, "want": want, "reds": reds, "lead": lead, "due": (new or again) and 0 < n < 10}


def base_blocks(ses):
    """Расстановка одиннадцати до всех перестановок: {место: (точки, маска)} — из файла тактики (11.08.2007: если скрипт подхватил матч на ходу,
    в сессии уже наши правки), а нет файла — из сессии."""
    import tactics as T
    import ten_men as TM
    block = lambda s: ses + T.SLOT0 + s * T.SLOT_SIZE
    now = {s: (M.mem(block(s) + TM.POINTS, 48), M.u32(block(s) + TM.MASK)) for s in range(11)}
    try:
        import tac_file as F
        name = USER_TACTIC.get("name") or ""
        f = next(F.TACTICS.glob(name + " (*.tac"))
        b = f.read_bytes()
        out = {}
        for s in range(11):
            o = F.player_off(b, s)
            out[s] = (b[o:o + 48], struct.unpack_from("<I", b, o + 48)[0])
        if sum(out[s][1] == now[s][1] for s in range(11)) >= 7:      # тот самый файл: большинство мест совпадает
            return out
    except Exception:
        pass
    return now


def reshape(minute, short):
    """Перестроить команду после удаления: места, точки на поле, новая схема. Экран тактики открыт, подтверждает вызвавший. → кого передвинули."""
    import rating as R
    import tactics as T
    import ten_men as TM
    import lineup as L
    ses = T.session(wait=10)
    ours, _ = _our_rows()
    at = lambda k: ses + 0x6DC + k * 0x68 + 2
    block = lambda s: ses + T.SLOT0 + s * T.SLOT_SIZE
    if not BRAIN.get("blocks"):                       # расстановка одиннадцати — от неё считаем все следующие
        BRAIN["blocks"] = base_blocks(ses)
    base = BRAIN["blocks"]
    if any(max(p) > 120 for p, _ in base.values()) or base[0][1] & 0xFF != 1:
        raise RuntimeError("точки расстановки не разобраны: " + str(base[0])[:120])
    # 16.06.2007, Кобрин (пользователь): номер места в строке заявки игра не берёт — Хлебосолов остался нападающим,
    # а центр пустовал. Место игрока не меняем: seat — {его место: чьи точки на поле он получает}, и точки пишем в ЕГО блок
    seat = BRAIN.get("seat") or {}
    real = {k: M.mem(at(k), 1)[0] for k in range(min(len(ours), 23)) if M.mem(at(k), 1)[0] < 11 and not ours[k].get("sent_off")}
    occ = {seat.get(a, a): k for k, a in real.items()}
    by = {struct.unpack("<i", M.mem(p["ptr"] + 0xEC, 4))[0]: p for p in R.squad()[1]}
    who = {k: by.get(r["id"]) for k, r in enumerate(ours)}
    power = lambda k, role: ((who[k].get("scores_ca") or who[k]["scores"]).get(role, 0) if who.get(k) else 0) * min(1.0, (ours[k]["condition"] or 100) / 97)
    sh, moves, need = TM.plan(occ, power, short["lead"], minute)
    for k, to in moves.items():
        BRAIN.setdefault("slot_of", {})[k] = to
        seat = {**seat, real[k]: to}
    BRAIN["seat"] = BRAIN["like"] = seat
    stands = {seat.get(a, a): a for a in real.values()}         # место на поле → блок игрока, который его занимает
    look = {stands[s]: v for s, v in TM.layout(need, base).items() if s in stands}
    # 11.08.2007, Мозырь: Воронов вышел на место удалённого Пикадо, обе клетки совпали — игра показывала пустую клетку удалённого, центр защиты пустовал.
    # Блокам без игроков отдаём освободившиеся места: двух одинаковых клеток быть не должно
    used = {m for _, m in look.values()}
    for a in (s for s in range(11) if s not in real.values()):
        v = next((base[s] for s in range(10, 0, -1) if base[s][1] not in used), None)
        if v:
            look[a] = v
            used.add(v[1])
    for s, (pts, mask) in look.items():
        M.write(block(s) + TM.POINTS, pts)
        M.write(block(s) + TM.MASK, struct.pack("<I", mask))
    bad = [s for s, v in look.items() if (M.mem(block(s) + TM.POINTS, 48), M.u32(block(s) + TM.MASK)) != v]
    names = lambda k: who[k]["name"] if who.get(k) else "?"
    BRAIN.update(reds=set(short["reds"]), scheme=TM.name(sh), want=short["want"], scheme_at=minute)
    used = max(sum(1 for r in ours if r["on_min"]), len(BRAIN.get("subbed") or {}))
    for k, to in moves.items():                       # в обороне временно стоит не защитник → следующим заходом выпускаем настоящего
        role = R.SLOTS_442[to]
        bench = [j for j, r in enumerate(ours) if j >= 11 and who.get(j) and not r["on_min"] and not r["off_min"] and who[j]["best_role"] != "GK"]
        best = max(bench, key=lambda j: power(j, role), default=None)
        if role in ("DR", "DL", "DC") and best is not None and used < MAX_SUBS and power(best, role) >= 1.1 * power(k, role):
            BRAIN["follow"] = {"out": k, "in": best, "minute": minute, "why": f"в обороне нужен защитник ({role})"}
            break
    text = f"Нас {short['n'] + 1}: играем {TM.name(sh)}"
    detail = "; ".join(f"{names(k)} → {R.SLOTS_442[to]}" for k, to in moves.items()) or "остальные сдвигаются и закрывают пустое место"
    gone = ", ".join(names(k) for k in sorted(short["reds"]))
    fmapi.log({"type": "alert" if bad else "decision", "text": f"{text} ({minute}′)", "detail": f"удалён {gone}; {detail}" + (f"; не встало: места {bad}" if bad else "")})
    _brain().action(text, f"удалён {gone}; {detail}", minute)
    return set(moves)


def _squad_rows():
    """Наши строки матча с силой игроков: ({место: {k, starter, power, speed, name}}, [запасные])."""
    import late_shape as LS
    import rating as R
    ours, _ = _our_rows()
    by = {struct.unpack("<i", M.mem(p["ptr"] + 0xEC, 4))[0]: p for p in R.squad()[1]}

    def one(k):
        p, r = by.get(ours[k]["id"]), ours[k]
        if not p:
            return None
        fit = min(1.0, (r["condition"] or 100) / 97)
        return {"k": k, "starter": k < 11, "name": p["name"], "speed": LS.speed(p) * fit, "best": p["best_role"],
                "power": lambda role, p=p, fit=fit: (p.get("scores_ca") or p["scores"]).get(role, 0) * fit}
    slot_of = BRAIN.get("slot_of") or {}
    field = {slot_of.get(k, k): one(k) for k in _on(ours) if slot_of.get(k, k) < 11}
    bench = [one(k) for k, r in enumerate(ours) if k >= 11 and r["id"] > 0 and not r["on_min"] and not r["off_min"]]
    keep = spared()
    return {s: p for s, p in field.items() if p}, [p for p in bench if p and p["best"] != "GK" and p["name"] not in keep]


def _late_shape(b, minute, subs):
    """Пора ли сменить схему (engine/late_shape.py): ведём и прижали → 5-4-1, проигрываем под конец → третий нападающий. → решение или None."""
    import late_shape as LS
    MB = _brain()
    if BRAIN.get("reds") or _men_up() < 0 or minute < 10 or not MB.REC.get("frames"):
        return None
    last = BRAIN.get("shape_ch") or {}
    moved = bool(last) and last.get("in") is None     # прошлая смена — перестановкой: вернуть можно без замены
    gf, ga = goals_at_stake(b)
    c, ours, theirs = MB.window(MB.REC["frames"], MB.REC["us"])
    want, why = LS.wish(minute, gf - ga, c, theirs, ours, BASE_DIFF["ca"] + 15 * _men_up(), BRAIN.get("shape"), BRAIN.get("shape_at") or 0,
                        BRAIN.get("level") or 0, minute - (BRAIN.get("at") or 0), moved)
    if not want:
        return None
    field, bench = _squad_rows()
    busy_out, busy_in = {x[0] for x in subs} | {k for k, p in ((p["k"], p) for p in field.values()) if p["name"] in (BRAIN.get("subbed") or {})}, {x[1] for x in subs}
    field = {s: {**p, "starter": p["starter"] and p["k"] not in busy_out} for s, p in field.items()}
    bench = [p for p in bench if p["k"] not in busy_in]
    ours_rows, _ = _our_rows(b)
    left = MAX_SUBS - max(sum(1 for r in ours_rows if r["on_min"]), len(BRAIN.get("subbed") or {})) - len(subs) - keep_subs(minute, gf - ga)      # схема — не травма: запас не трогаем
    if want == "4-4-2":
        ch = {"name": "4-4-2", "home": True, "out": None, "in": None} if moved else LS.back(BRAIN.get("shape"), last.get("slot"), field, bench, left)
    else:                                             # рано тратить замену — переставляем тех, кто на поле; позже свежий игрок лучше
        own = LS.inner(want, field)
        # 20.05.2008: на 15′ при 0:1 перешли на 4-3-3 заменой — до перерыва схему меняем только перестановкой, замены бережём (пользователь)
        ch = own if own and minute < 65 or minute < 46 else LS.choose(want, field, bench, left) or own
    if not ch:
        key = f"{want} {BRAIN.get('shape')}"
        if key not in BRAIN.setdefault("shape_no", set()):      # одна строка за матч: почему не сменили
            BRAIN["shape_no"].add(key)
            fmapi.log({"type": "review", "text": f"Схема {minute}′: нужна {want}, но менять некем", "detail": f"{why}; свободных замен {left} (на травмы держим {keep_subs(minute, gf - ga)}), на лавке {len(bench)}"})
        return None
    names = {p["k"]: p["name"] for p in list(field.values()) + bench}
    return {**ch, "why": why, "out_name": names.get(ch["out"], ""), "in_name": names.get(ch["in"], ""), "stay_name": field[ch["stay"]]["name"] if "stay" in ch else "",
            "score": [gf, ga], "control": c, "shots": [ours, theirs]}


def apply_shape(ch, minute):
    """Экран тактики открыт, подтвердит вызвавший: замена, точки и маски мест новой схемы."""
    import late_shape as LS
    import tactics as T
    import ten_men as TM
    ses = T.session(wait=10)
    at = lambda k: ses + 0x6DC + k * 0x68 + 2
    block = lambda s: ses + T.SLOT0 + s * T.SLOT_SIZE
    if not BRAIN.get("blocks"):
        BRAIN["blocks"] = base_blocks(ses)
    base = BRAIN["blocks"]
    if any(max(p) > 120 for p, _ in base.values()) or base[0][1] & 0xFF != 1:
        raise RuntimeError("точки расстановки не разобраны: " + str(base[0])[:120])
    if ch.get("home"):                                # перестановку отменяем: каждому его прежние точки
        plan = {s: base[s] for s in (3, 4, 7, 8, 9, 10)}
        BRAIN["like"] = {}
    elif ch["in"] is None:                            # схема без замены
        plan, BRAIN["like"] = LS.layout(ch, base), LS.like(ch)
    elif ch["name"] == "4-4-2":                         # пропустили: сначала переставить, нападающий выйдет следующим заходом (_follow_sub)
        extra, weak = ch["swap"]
        who = {M.mem(at(k), 1)[0]: k for k in range(23) if M.mem(at(k), 1)[0] < 11}
        if who.get(weak) != ch["out"] or extra not in who:
            raise RuntimeError(f"на поле не те места: {who}")
        plan = {**{s: base[s] for s in (3, 4, 7, 8, 9, 10)}, extra: base[weak], weak: base[extra]}      # меняем точки, а не номера мест (см. reshape)
        for k, s in ((who[extra], weak), (who[weak], extra)):
            BRAIN.setdefault("slot_of", {})[k] = s
        BRAIN["follow"] = {"out": ch["out"], "in": ch["in"], "minute": minute, "why": "возвращаем второго нападающего"}
        BRAIN["seat"] = BRAIN["like"] = {extra: weak, weak: extra}
    else:
        slot = M.mem(at(ch["out"]), 1)[0]
        if slot != ch["slot"]:
            raise RuntimeError(f"{ch['out_name']} на месте {slot}, ждали {ch['slot']}")
        substitute(slot, ch["in"], why=f"Замена {minute}′: вышел {ch['in_name']}, ушёл {ch['out_name']} ({ch['name']})", confirm=False)
        BRAIN.setdefault("subbed", {})[ch["out_name"]] = minute
        BRAIN.setdefault("slot_of", {})[ch["in"]] = slot
        plan, BRAIN["like"] = LS.layout(ch, base), LS.like(ch)
    for s, (pts, mask) in plan.items():
        M.write(block(s) + TM.POINTS, pts)
        M.write(block(s) + TM.MASK, struct.pack("<I", mask))
    bad = [s for s, v in plan.items() if (M.mem(block(s) + TM.POINTS, 48), M.u32(block(s) + TM.MASK)) != v]
    ours, _ = _our_rows()
    MB = _brain()
    a, b2 = MB.totals(MB.REC["frames"][-1]["rows"][MB.REC["us"]]), MB.totals(MB.REC["frames"][-1]["rows"][1 - MB.REC["us"]])
    BRAIN.update(shape=None if ch["name"] == "4-4-2" else ch["name"], shape_at=minute, shape_ch=ch)
    BRAIN.setdefault("shapes", []).append({"minute": minute, "name": ch["name"], "why": ch["why"], "score": ch["score"], "shots": [a["shots"], b2["shots"]]})
    text = f"Схема {minute}′: {ch['name']}"
    detail = f"{ch['why']}; " + (f"вышел {ch['in_name']} вместо {ch['out_name']}" if ch["in"] is not None else "без замены, перестановкой") + (f", впереди один {ch['stay_name']}" if ch["name"] in LS.HOLD else "")
    fmapi.log({"type": "alert" if bad else "decision", "text": text, "detail": detail + (f"; не встало: места {bad}" if bad else "")})
    MB.action(text, detail, minute)


def shape_result(board):
    """После матча: что стало после смены схемы (счёт и удары до и после) → data/shape_log.jsonl."""
    import json as _json
    MB, rows = _brain(), BRAIN.get("shapes") or []
    if not rows or not MB.REC.get("frames") or not board:
        return
    a, b2 = (MB.totals(MB.REC["frames"][-1]["rows"][i]) for i in (MB.REC["us"], 1 - MB.REC["us"]))
    out = {"date": _game_day(), "final": list(goals_for_plan(board)), "shots_end": [a["shots"], b2["shots"]], "changes": rows}
    with open(_PP(__file__).resolve().parent.parent / "data" / "shape_log.jsonl", "a", encoding="utf-8") as f:
        f.write(_json.dumps(out, ensure_ascii=False) + "\n")
    x = rows[0]
    fmapi.log({"type": "review", "text": f"Схема {x['name']} с {x['minute']}′: счёт {x['score'][0]}:{x['score'][1]} → {out['final'][0]}:{out['final'][1]}",
               "detail": f"удары после смены {a['shots'] - x['shots'][0]}:{b2['shots'] - x['shots'][1]}"})
    BRAIN["shapes"] = []


def _men_up():
    """Насколько нас больше, чем соперников, на поле (−1 — мы вдесятером)."""
    a, b = _our_rows()
    return len(_on(a)) - len(_on(b)) if a and b else 0


def _follow_sub(minute):
    """Вторая половина перестановки: полевой встал на чужое место в прошлый заход → теперь обычная замена. Сразу вдвоём нельзя:
    11.08.2007 (Снов) вратаря ввели одним заходом на другое место — статистика матча застыла."""
    f = BRAIN.get("follow")
    ours, _ = _our_rows()
    if not f or minute <= f["minute"] or not ours or f["out"] not in _on(ours) or ours[f["in"]]["on_min"]:
        return None
    people = _brain().REC.get("people") or {}
    nm = lambda i: (people.get(str(ours[i]["id"])) or ["?"])[0]
    return (f["out"], f["in"], nm(f["out"]), nm(f["in"]), f["why"])


SETTLE = 20      # секунд игры: столько ждём, не отменят ли гол


def _settled(b, done):
    """Счёт на табло уже окончательный? 15.10.2009, Red Star: гол на 19′ (1:0) отменили, а скрипт за эти секунды перешёл на «ведём» и до 24′
    играл не тем. Отменённый гол бывает в каждом десятом матче и пропадает за 20 с игры (не меньше 53 случаев из 65, 697 матчей) → решаем через SETTLE."""
    score, now = (b[2], b[3]), int(b[4].split(":")[0]) * 60 + int(b[4].split(":")[1])
    if b[4].startswith("99:") and EXTRA.get("min"):        # 04.10.2012, Кубок: «99:04» — это 104-я минута, а не секунды: 20 с ждали до свистка, гол 104′
        now = EXTRA["min"] * 60 + EXTRA.get("sec", 0)      # (вылет по голам в гостях) остался без единого решения
    ok = BRAIN.get("score_ok")
    if ok is None or score == ok:
        BRAIN.update(score_ok=score, score_new=None)
        return True
    new = BRAIN.get("score_new")
    if not new or new[0] != score or now < new[1]:         # часы назад — начался второй тайм (45+3 → 45:00)
        BRAIN["score_new"] = new = (score, now)
    if now - new[1] < SETTLE:
        return False
    if sum(score) < sum(ok):                               # отменили уже принятый гол: решаем заново и сейчас, и когда забьют снова
        done.difference_update({f"score {score[0]}:{score[1]}", f"score {ok[0]}:{ok[1]}"})
    BRAIN.update(score_ok=score, score_new=None)
    return True


def in_match_decision(b, done):
    """Каждые 5 минут и сразу после гола: менять ли тактику и кого-то из игроков (пользователь 27.09). → True, если выходили на экран тактики."""
    if not _settled(b, done):
        return False
    MB = _brain()
    minute = int(b[4].split(":")[0])
    et = BRAIN.get("et") and b[4] >= "90:00"
    if et:                                            # 14.08.2010: в доп. время решений не было вовсе (стоп на 88′)
        minute = EXTRA["min"] if b[4].startswith("99:") and EXTRA.get("min") else max(minute, 91)
        if minute >= 118:
            return False
    sense = minute - 30 if et else minute             # для «мозга» и схемы: 91–118′ — как 61–88′ (полчаса до конца)
    score_key, slot_key = f"score {b[2]}:{b[3]}", f"min {minute // MB.EVERY}"
    goal = score_key not in done and (b[2], b[3]) != (0, 0)
    early = minute < 5 and "prep" not in done and not goal     # 12.11: указания против опасных — с первых минут, а не с десятой
    if early:
        done.add("prep")
    fresh, against = fresh_opponents(minute, done) if 5 <= minute < 88 else (False, {})
    crossed = {x["id"] for i, x in enumerate(_our_rows(b)[0]) if x.get("cross") and (i < 11 or x["on_min"]) and not x["off_min"]}
    booked = {x["id"] for i, x in enumerate(_our_rows(b)[0]) if x.get("yellow") and (i < 11 or x["on_min"]) and not x["off_min"]}
    carded = booked - BRAIN.setdefault("easy", set())          # новая жёлтая: сразу просим играть в отборе аккуратно
    hit = (set(MB.knocked()) | crossed | (carded if minute < 85 else set())) - BRAIN.setdefault("hit", set())      # только что ударили — не ждём плановой проверки
    BRAIN["hit"] |= hit
    # 21.07.2007: замену 25′ игра не приняла, Сичяк доиграл до 33′ с 54 % сил; так же 17.06 (30→41) и 08.07 (52→65): срабатывала через минуту
    # после повторного подтверждения. Ждём STUCK минут и подтверждаем снова, не дожидаясь плановой проверки
    stuck = _stuck_subs(minute)
    short, follow = _short(b, minute), _follow_sub(minute)
    crisis = bool(short and short["due"] or follow)
    if (minute < 5 and not early and not hit and not crisis) or (minute >= 88 and not et) or (slot_key in done and not goal and not fresh and not hit and not stuck and not crisis):
        return False
    done.update((score_key, slot_key))
    gf, ga = goals_at_stake(b)
    level, why = MB.decide(sense, gf, ga, BRAIN["level"], BRAIN["at"], new_score=goal, strength=BASE_DIFF["ca"] + 15 * _men_up())
    if et:
        why = f"доп. время {minute}′: " + why
    # игра выпускает запасного только в паузе, через 1–3 минуты; до этого уходящий ещё числится на поле — не просить снова
    asked_at = BRAIN.setdefault("subbed", {})
    for n in stuck:                                   # 18.10.2006: пропавшая замена 70′ числилась использованной — на одну меньше до конца матча
        fmapi.log({"type": "alert", "text": f"Замена не подтвердилась: {n} ещё на поле к {minute}′, подтверждаем снова", "detail": f"просили на {asked_at.pop(n)}′ или позже"})
    subs = [x for x in condition_subs_plan() if minute - asked_at.get(x[2], -99) >= STUCK]
    if follow:
        subs = ([follow] + [x for x in subs if x[0] != follow[0] and x[1] != follow[1]])[:max(1, MAX_SUBS - len(asked_at))]
    shape = None
    if not crisis:
        try:
            shape = _late_shape(b, sense, subs)
        except Exception as e:
            fmapi.log({"type": "alert", "text": f"Схема {minute}′ не посчитана", "detail": repr(e)[:250]})
    change = level != BRAIN["level"]
    MB.check(minute, ("Меняем: " if change else "Не меняем: ") + MB.LEVELS[level][0], why, change)
    want = _trial(MB.orders(), BRAIN["orders"])
    new_orders = {n: o for n, o in want.items() if BRAIN["orders"].get(n) != o[0]}
    if (minute < MB.FIRST_LOOK and not early) or (BRAIN["orders_at"] is not None and minute - BRAIN["orders_at"] < 15):
        new_orders = {}                               # указания — не чаще раза в 15 минут: каждый выход в тактику останавливает матч
    new_orders.update(_trial(against, {}))                        # против только что вышедших — сразу
    late_roles = not ROLES["done"] and USER_TACTIC.get("name") and minute < 80      # до свистка не вышло (или матч подхвачен) — ставим при первой возможности
    if not change and not subs and not new_orders and not late_roles and not crisis and not shape and not carded:
        return False
    opened = open_tactics()
    if not opened:                                    # 21.10: на 30′ и 75′ экран не открылся с первого раза — решение терялось на 5 минут
        time.sleep(1.5)
        opened = open_tactics()
    if not opened:
        MB.check(minute, "Экран тактики не открылся", "повторим через минуту", False)
        done.discard(slot_key)
        return False
    import tactics as T
    T.session(wait=10)
    # 24.06.2007 (пользователь): указания, тактика, каждая замена и роли шли отдельными
    # заходами — до четырёх остановок матча подряд. Теперь всё пишем за один заход и подтверждаем один раз
    if late_roles:
        ROLES["done"] = True                          # одна попытка: каждый выход в тактику останавливает матч
    if new_orders:
        BRAIN["orders_at"] = minute                   # и после сбоя ждём 15 минут
        try:
            got = T.set_opposition({n: o[0] for n, o in new_orders.items()})
            for n, (flags, name, what, reason) in new_orders.items():
                ok = got.get(n) == flags
                MB.action(f"Против {name}: {what}" + ("" if ok else " — не встало"), reason, minute, "opp")
                fmapi.log({"type": "decision" if ok else "alert", "text": f"Указание {minute}′: {name} — {what}", "detail": reason + ("" if ok else f" | встало {got}")})
                if ok:
                    BRAIN["orders"][n] = flags
            MB.REC["orders"] = list(BRAIN["orders"])
        except Exception as e:
            fmapi.log({"type": "alert", "text": f"Указания против соперника {minute}′ не выставлены", "detail": repr(e)[:200]})
    if change:
        try:
            _apply_level(level, why, minute, apply=False)
            if et:
                BRAIN["at"] = sense                   # «мозг» в доп. время считает по сдвинутой минуте
        except Exception as e:
            fmapi.log({"type": "alert", "text": f"Тактика {minute}′ не применена", "detail": repr(e)[:200]})
            MB.check(minute, "Тактика не применилась", "повторим на следующей проверке", False)
    made, moved = [], set()
    if short and short["due"]:
        try:
            moved = reshape(minute, short)
        except Exception as e:
            BRAIN.update(reds=set(short["reds"]), want=short["want"], scheme_at=minute)       # не повторять на каждом кадре
            fmapi.log({"type": "alert", "text": f"Перестроиться в меньшинстве не вышло {minute}′", "detail": repr(e)[:250]})
    for i_out, k, out_n, in_n, reason in subs:
        if i_out in moved:                            # место только что сменили: замену — следующим заходом
            continue
        if made:                                      # 20.12.2026: 27.07.2013 три замены одним заходом (84′) → игра провела их, но дальше
            fmapi.log({"type": "decision", "text": f"Замена {minute}′ отложена: {out_n} → {in_n}",      # каждое Back To Match —
                       "detail": "не больше одной замены за заход («previously subbed» после тройной); следующая — на следующей проверке"})
            break                                     # «previously subbed», на 90:45 матч встал
        try:
            ses = T.session(wait=10)
            slot = M.mem(ses + 0x6DC + i_out * 0x68 + 2, 1)[0]
            if slot >= 11:                            # замена уже ждёт остановки игры: только подтвердим её ещё раз
                BRAIN.setdefault("subbed", {})[out_n] = minute
                continue
            substitute(slot, k, why=f"Замена {minute}′: вышел {in_n}, ушёл {out_n} ({reason})", confirm=False)
        except RuntimeError as e:
            fmapi.log({"type": "alert", "text": f"Замена {minute}′ не записана: {out_n} → {in_n}", "detail": str(e)[:120]})
            continue
        MB.action(f"Замена: вышел {in_n}, ушёл {out_n}", reason, minute, "sub")
        BRAIN.setdefault("subbed", {})[out_n] = minute
        BRAIN.setdefault("slot_of", {})[k] = (BRAIN.get("seat") or {}).get(slot, slot)
        if follow and i_out == follow[0]:
            BRAIN["follow"] = None
        made.append(in_n)
    if shape:
        try:
            apply_shape(shape, minute)
            made += [shape["in_name"]] if shape["in"] is not None else []
            moved = True
        except Exception as e:
            BRAIN.update(shape=BRAIN.get("shape") or "не вышло", shape_at=minute)      # не повторять на каждом кадре
            fmapi.log({"type": "alert", "text": f"Схему {shape['name']} поставить не вышло {minute}′", "detail": repr(e)[:250]})
        if et:
            BRAIN["shape_at"] = sense                 # схема в доп. время: минута по той же шкале, что у _late_shape
    if made or late_roles or moved:
        try:                                          # вышел другой игрок — его роль под его навыки, а не под ушедшего
            prematch_roles(f"Роли {minute}′" + (" после замен" if made else ""))
        except Exception as e:
            fmapi.log({"type": "alert", "text": f"Роли {minute}′ не выставлены", "detail": repr(e)[:200]})
    if carded or made and BRAIN.get("easy"):
        try:
            import lineup as L
            at = {M.u32(p + 0xEC): slot for slot, p in T.on_slots(M.team_players(L.first_team())).items()}
            # 21.12.2026 (разбор 2015: 4 красные, две — через 2–8 мин после «ва-банк» с прессингом до 20): жёлтая у защитника или центрального
            # полузащитника — прессинг не выше своей тактики (match_brain.sliders)
            BRAIN["booked_def"] = any(at.get(u) in (1, 2, 3, 4, 7, 8) for u in booked)
            T.set_easy({at[u] for u in booked if u in at} | (set(DISC_SLOTS) if DISCIPLINE["on"] else set()) | set(BRAIN.get("easy_slots") or ()))
            BRAIN["easy"] |= booked
            if carded:
                who = [M.person_name(p) for p in M.team_players(L.first_team()) if M.u32(p + 0xEC) in carded]
                fmapi.log({"type": "decision", "text": f"Жёлтая {minute}′: {', '.join(who)} — в отборе аккуратно", "detail": f"с карточками на поле {len(booked)}"})
        except Exception as e:
            BRAIN["easy"] |= booked
            fmapi.log({"type": "alert", "text": f"Осторожный отбор {minute}′ не выставлен", "detail": repr(e)[:200]})
    if minute in (45, 46) and not BRAIN.get("ht") and talk_here(0.6):      # 23 и 30.06.2007: правка на 45′ открывала экран уже в перерыве, и «назад в матч» съедал разговор
        BRAIN["ht"] = True
        try:
            halftime_talk(b)
        except Exception as e:
            fmapi.log({"type": "alert", "text": "Разговор в перерыве не выполнен", "detail": repr(e)[:150]})
    asked = confirm_tactics()
    if made and not asked:
        sub = BRAIN.get("subbed") or {}
        sub.update({n: minute - STUCK + 1 for n, at in sub.items() if at == minute})      # не ждать 4 минуты: проверить и подтвердить уже на следующей
        fmapi.log({"type": "alert", "text": f"Замена {minute}′: игра не спросила подтверждения", "detail": ", ".join(made) + " | повторим через минуту, если не выйдут"})
    # 23.06.2007, Лида: замена на 45′ подтвердилась уже в перерыве, «продолжить» проскочило разговор с командой → перерыв оставляем циклу матча
    if U.shown_screen()[0] == "TACTIC_SCREEN" and not (minute in (45, 46) and talk_here()):
        resume(top=not asked)                         # игра не спросила — похоже на круг экранов: размыкаем сразу, а не через заход
    return True


def talk_here(wait=1.5):
    """На экране меню «Set Overall Team Talk» — это перерыв или конец матча, а не обычная тактика."""
    t0 = time.time()
    while True:
        if any(b["abs"] != (0, 0) and "Team Talk" in (b.get("text") or "") for b in U.buttons(["POPUP_BUTTON"])):
            return True
        if time.time() - t0 > wait:
            return False
        time.sleep(0.3)


def press_yes(addr, why):
    """«Yes» в вопросе игры. 06.05.2006: у кнопки бывает пустое действие — нажатие возвращает 0, окно остаётся, матч стоял 70 с
    и на 26.03 столько же → через секунду проверяем и жмём Enter."""
    U.press_addr(addr, None, why)
    for _ in range(4):
        time.sleep(0.3)
        if "YES_NO_DIALOG" not in U.current_dialogs():
            return True
    M.get("/key", vk="0x0D")
    time.sleep(1)
    return "YES_NO_DIALOG" not in U.current_dialogs()


def close_keep_dialog():
    """Матч подхвачен, а на экране висит «…keep these changes and return to the match?» → Yes и назад в матч (06.05.2006)."""
    if "YES_NO_DIALOG" not in U.current_dialogs() or not any("keep these changes" in t[3] for t in U.screen_texts(("TEXT",))):
        return False
    y = [b for b in U.buttons(["ACTION_BUTTON"]) if b.get("text") == "Yes" and b["abs"] != (0, 0)]
    ok = press_yes(y[0]["addr"], "Yes: сохранить изменения тактики") if y else bool(M.get("/key", vk="0x0D"))
    fmapi.log({"type": "action" if ok else "alert", "text": "Матч: висел вопрос о сохранении тактики — " + ("ответили Yes" if ok else "не закрылся")})
    time.sleep(1.5)
    return ok


WARN_VISIT = {"t": 0.0}


def _native_guard():
    """Окно Windows поверх игры: предупреждение о замене/тактике — закрыть «OK» и играть дальше, прочее — причина присмотру и перезапуск."""
    import settings_guard as G
    t = G.native_dialog(M._pid)
    if not t:
        return False
    if t.startswith("Warning"):
        ok = G.press_ok(M._pid)
        fmapi.log({"type": "alert", "text": "Матч: предупреждение игры закрыто" if ok else "Матч: предупреждение игры не закрылось", "detail": t[:250]})
        time.sleep(1)
        if "previously subbed" in t and SUB_TRACE:    # что было в сессии перед последними заменами — один раз на матч
            fmapi.log({"type": "check", "text": "Разбор «previously subbed»: записи замен и слоты перед заменами", "detail": str(SUB_TRACE)[:1500]})
            SUB_TRACE.clear()
        if "previously subbed" in t:
            try:
                fmapi.log({"type": "check", "text": "Разбор «previously subbed»: очередь замен матча", "detail": str(_sub_records())[:1500]})
            except Exception as e:
                fmapi.log({"type": "check", "text": "Очередь замен матча не прочитана", "detail": repr(e)[:150]})
        # 20.12.2026 (пользователь): 06.05.2014 каждое из 11 предупреждений давало ещё заход
        # в тактику → снова коммит → снова предупреждение. Заходим чистить не чаще раза в 3 минуты, иначе — только OK
        if "previously subbed" in t and time.time() - WARN_VISIT["t"] < 180:
            fmapi.log({"type": "check", "text": "Предупреждение о замене: тактику не открываем — чистили меньше 3 минут назад"})
        elif "previously subbed" in t:                # 19.12.2026: 17.04.2013 предупреждение на каждом «продолжить» — запись выполненной замены
            WARN_VISIT["t"] = time.time()
            try:                                      # висит в сессии тактики; чистим сразу (открыть тактику — там _clear_done_subs — и назад)
                if open_tactics():
                    _clear_done_subs(force=True)      # игра отвергла запись — снять и ждущие, вернуть состав сессии
                    resume()
            except Exception as e:
                fmapi.log({"type": "alert", "text": "Записи замен после предупреждения не сняты", "detail": repr(e)[:150]})
        return True                                   # 19.12.2026: предупреждение — никогда не повод перезапускать игру (см. advance.guard_native)
    import json as _json
    _json.dump({"why": f"окно Windows «{t[:150]}»", "at": time.time()}, open(_PP(__file__).resolve().parent.parent / "data" / "hung.json", "w", encoding="utf-8"), ensure_ascii=False)
    raise SystemExit("игра показала окно Windows: " + t[:150])


def confirm_tactics():
    """«Back To Match» → «…keep these changes» → Yes, с ожиданием кнопок. → текст вопроса игры или ''."""
    __import__("tactic_check").save(_game_day())      # что оставили в матче — сверим при следующем заходе
    back = None
    for _ in range(12):
        back = _button_ev("CONT", "Back To Match")
        if back or "YES_NO_DIALOG" in U.current_dialogs():
            break
        time.sleep(0.3)
    if back:
        U.press_addr(back, None, "Back To Match")
    for _ in range(12):
        time.sleep(0.25)
        if "YES_NO_DIALOG" in U.current_dialogs() or U.shown_screen()[0] != "TACTIC_SCREEN":
            break
    # 22.09.2007: вопрос не появился за 3 с, и замены 70′ вышли только на 75′ вместе с травмой. Нажатие могло пропасть, а вопрос — открыться чуть позже ухода с экрана
    if "YES_NO_DIALOG" not in U.current_dialogs():
        if U.shown_screen()[0] == "TACTIC_SCREEN" and not talk_here(0.3):
            # 20.12.2026: 06.05 и 28.05.2014 — замена по травме попала в очередь матча дважды (24512 и 24754): первое «Back To Match»
            # уже отправило её, вопрос не появился, второе нажатие отправило ту же запись снова → «previously subbed», а повтор
            # матча (второй GAME_MATCH) прокручивал её снова и снова. Перед повтором снимаем записи, уже стоящие в очереди матча
            drop_sent_subs()
            back = _button_ev("CONT", "Back To Match")
            if back:
                U.press_addr(back, None, "Back To Match (повтор)")
        for _ in range(8):
            time.sleep(0.25)
            if "YES_NO_DIALOG" in U.current_dialogs():
                break
        else:
            return ""
    text = next((t[3] for t in U.screen_texts(("TEXT",)) if "keep these changes" in t[3]), "да/нет")
    y = [b for b in U.buttons(None) if U.widget_text(b["addr"]) == "Yes" and U.action_fields(b["addr"], span=0xF0)]
    press_yes(y[0]["addr"], "Yes: сохранить замены и тактику") if y else M.get("/key", vk="0x0D")
    SENT_AT["t"] = time.time()
    for _ in range(16):
        time.sleep(0.25)
        if "YES_NO_DIALOG" not in U.current_dialogs() and U.shown_screen()[0] != "TACTIC_SCREEN":
            break
    return text


def _end_snapshot():
    try:
        shape_result(LAST_PLAYER_STATS.get("board"))
    except Exception as e:
        fmapi.log({"type": "alert", "text": "Итог смены схемы не записан", "detail": repr(e)[:150]})
    try:
        _brain().finish(LAST_PLAYER_STATS.get("board"))
    except Exception as e:
        fmapi.log({"type": "alert", "text": "Запись матча не закрыта", "detail": repr(e)[:150]})
    try:
        import json as _json
        import os as _os
        if LAST_PLAYER_STATS.get("teams"):
            path = _os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "..", "data", "match_players_last.json")
            _json.dump(LAST_PLAYER_STATS, open(path, "w", encoding="utf-8"), ensure_ascii=False)
        import lineup as L
        snapshot(L.first_team())
    except Exception as e:                        # снимок — вспомогательный, не ломать ведение матча
        fmapi.log({"type": "alert", "text": "Снимок матча не сохранён", "detail": str(e)})


def run_to_end(timeout=900, on_tick=None):
    """Вести матч до конца: продолжать после перерыва, возвращать финальное табло.
    Конец матча: в матч-центре нет «Pause»/«Play» с часами ≥ 90:00, либо игра ушла с MATCH_SCREEN."""
    global MAX_SUBS
    MAX_SUBS = 3
    try:                                              # 06.10.2007, Лида: в товарищеском игра разрешает до 12 запасных, а скрипт остановился на трёх
        import fixtures as FX
        day = _game_day()
        if any(f["date"] == day and "FRIENDLY" in f["comp"] for f in FX.fixtures()):
            MAX_SUBS = 7
    except Exception as e:
        fmapi.log({"type": "alert", "text": "Вид матча для числа замен не определён", "detail": repr(e)[:150]})
    try:
        _brain()
        import stakes
        STAKE["x"] = stakes.need() if MAX_SUBS == 3 else None      # товарищеский — ставок нет
        if STAKE["x"] and (STAKE["x"]["must_win"] or STAKE["x"]["draw_ok"] or STAKE["x"].get("need_margin") or (STAKE["x"].get("need_by") or 0) > 1):
            fmapi.log({"type": "decision", "text": "На кону: " + ("нужна только победа" if STAKE["x"]["must_win"] else "ничья нас устраивает" if STAKE["x"]["draw_ok"]
                       else f"нужна победа в {STAKE['x']['need_by']} мяча и больше" if (STAKE["x"].get("need_by") or 0) > 1 and not STAKE["x"].get("need_margin")
                       else f"важна разница мячей: второй мяч +{STAKE['x']['margin']:.0%} к цели"), "detail": STAKE["x"]["why"]})
    except Exception as e:
        STAKE["x"] = None
        fmapi.log({"type": "alert", "text": "Что на кону, не посчитано", "detail": repr(e)[:200]})
    t0, last, halftime_done, ps_t, checks_done = time.time(), None, False, 0, set()
    APPLIED.clear()
    BRAIN.update(score_ok=None, score_new=None, level=0, at=None, base=None, orders=dict(PRE), orders_at=0 if PRE else None, ht=False, subbed={}, hit=set(), easy=set(), seat={}, slot_of={}, blocks=None, reds=set(),
                 scheme=None, want=None, scheme_at=None, follow=None, shape=None, shape_at=None, shape_ch=None, shape_no=set(), held_subs=set(), shapes=[], like=None, et=False)
    EXTRA["min"] = None
    try:                                              # 22.06.2011: после подмены скрипта посреди матча режим дисциплины терялся (прессинг 18 на 75′)
        DISCIPLINE["on"] = discipline_on()
    except Exception:
        DISCIPLINE["on"] = False
    if PRE:
        checks_done.add("prep")
    LAST_PLAYER_STATS.update(clock=None, teams=None)
    seen = [None, time.time(), False]                 # последнее время на табло, когда видели, был ли сигнал
    prev, passes, loops, loop_at = None, [], 0, None
    while time.time() - t0 < timeout:
        # 01.10.2007: проход длился 5–6 с (окна искали по 5 раз, по 0,8 с), игра за это время уходила на 4–16 минут → ушиб Ахаладзе и красную Сечака
        # увидели поздно. Окна ищем один раз за проход, кнопку «Play» — только если часы стоят
        _native_guard()
        sc, dlg = U.current_screens(), U.current_dialogs()
        b = scoreboard() if "MATCH_SCREEN" in sc else None
        if "TACTIC_SCREEN" in sc and not b:
            b = scoreboard()                      # табло видно и над экраном тактики
        # 21.12.2026 (26.02.2015, Мозырь 3:0): после «keep these changes → Yes» игра открыла профиль игрока (PERSON_SCREEN), а прогон
        # перезапустился посреди выхода — last = None, и цикл ждал матч-центр бесконечно. Табло видно над любым экраном: берём его
        if not b and last is None and not {"MATCH_SCREEN", "TACTIC_SCREEN"} & set(sc):
            b = scoreboard()
        if b and b[4] != seen[0]:
            seen[:] = [b[4], time.time(), False]
        elif time.time() - seen[1] > 60 and not seen[2]:      # 11.08.2007: десять минут молчания никто не заметил
            seen[2] = True
            fmapi.log({"type": "alert", "text": f"Матч: минуту не вижу, как идёт игра (последнее время {seen[0]})",
                       "detail": f"экраны {sc}, окна {dlg}, табло {[t[3] for t in U.screen_texts() if t[0] < 40][:9]}"[:400]})
        still, prev = bool(b) and b[4] == prev, b[4] if b else prev
        if b:
            passes.append((b[4], round(time.time() - t0, 1)))
            if _brain().REC.get("live"):              # пустую запись не трогаем: иначе при подхвате матча она не продолжится (04.10.2007)
                _brain().REC["passes"] = passes       # как часто смотрели на матч — для разбора после игры
            last = b
            try:                                      # 29.07.2006: оставленная тактика не появилась в самом матче → зайти и поставить снова
                try:
                    __import__("tactic_check").theirs(_game_day(), b and b[4], b and [b[2], b[3]])
                except Exception as e:                # только наблюдение: матчу не мешает
                    __import__("tactic_check").THEIRS["at"] = time.time() + 600
                    fmapi.log({"type": "system", "text": "Установки соперника не прочитаны", "detail": repr(e)[:150]})
                if not still and "MATCH_SCREEN" in sc and __import__("tactic_check").lost() and open_tactics():
                    confirm_tactics()
                    resume()
            except Exception as e:
                fmapi.log({"type": "alert", "text": "Тактика в матче не сверена", "detail": repr(e)[:150]})
            if on_tick:
                on_tick(b)
            if b[4] < "90:00" or BRAIN.get("et") and b[4] != "99:59":
                _tick_player_stats(b)                 # кадр для пульта — каждый проход цикла
            if "MATCH_SCREEN" in sc and "TACTIC_SCREEN" not in sc and LAST_PLAYER_STATS.get("teams"):
                try:
                    if __import__("prof").call("match", in_match_decision, b, checks_done):
                        time.sleep(1)
                        continue
                except Exception as e:
                    fmapi.log({"type": "alert", "text": "Решение по ходу матча не выполнено", "detail": repr(e)[:250]})
        if ("MATCH_SCREEN" in sc and "TACTIC_SCREEN" not in sc and still and _button_ev("play", "Play")
                and not (b[4] >= "90:00" and _button_ev("CONT", "Continue"))):   # 13.05: пауза на 91:18 после поправки
            U.press_addr(_button_ev("play", "Play"), None, "Play: матч на паузе (после замены/перерыва)")
            time.sleep(2)
            continue
        if "YES_NO_DIALOG" in dlg and any("keep these changes" in t[3] or "keep these changes and retur" in t[3] for t in U.screen_texts(("TEXT",))):
            y = [x for x in U.buttons(["ACTION_BUTTON"]) if x.get("text") == "Yes" and x["abs"] != (0, 0)]
            if y:                                 # 16.09 (Минск): замена на 80' — окно дожило до свистка, дальше всё «ослепло»
                press_yes(y[0]["addr"], "Yes: сохранить замены")
                continue
        # 13.06.2007, Снов 94:41: травма в добавленное время — окно «There is still an injured player on the pitch» закрыло «Back To Match», и
        # матч сочли оконченным (прогон ходил по кругу). Пока открыто окно OK, конец матча не определяем — ниже его разберут
        if "TACTIC_SCREEN" in sc and last and last[4] >= "90:00" and "OK_DIALOG" not in dlg and _button_ev("CONT", "Back To Match"):
            fmapi.log({"type": "decision", "text": "Дополнительное время: продолжаем", "detail": f"{last[2]}:{last[3]}"})
            if not BRAIN.get("et"):                   # 14.08.2010, кубок с Неманом: 30 минут доп. времени без единого решения → серия проиграна
                BRAIN["et"] = True                    # минуты основного времени сдвигаем на −30: доп. время для «мозга» — последние полчаса
                for k in ("at", "shape_at"):
                    if BRAIN.get(k) is not None:
                        BRAIN[k] -= 30      # «Continue» бывает только после матча
            resume()
            time.sleep(3)
            continue
        if "TACTIC_SCREEN" in sc and last and last[4] >= "90:00" and "OK_DIALOG" not in dlg:
            _end_snapshot()
            try:                                          # 16.05.2011: на каждом круге «из матча не выйти» разговор повторялся (3 раза)
                if not TALKED["final"]:
                    TALKED["final"] = bool(halftime_talk(scoreboard() or last, final=True))
            except Exception as e:
                fmapi.log({"type": "alert", "text": "Разговор после матча не выполнен", "detail": str(e)[:150]})
            return last, sc                       # послематчевый Team Talk: матч окончен (кнопка Continue)
        if "MATCH_SCREEN" not in sc and "TACTIC_SCREEN" not in sc and not (last and last[4] >= "90:00"):
            back = _button_ev("CONT", "Back To Match")   # игра ушла на другой экран посреди матча (24.03: Fixtures)
            if back:
                U.press_addr(back, None, "Back To Match: вернуться в матч")
                time.sleep(3)
                continue
        if "YES_NO_DIALOG" in dlg and any("keep these changes" in t[3] for t in U.screen_texts() if t[2] == "TEXT"):
            y = [x for x in U.buttons(["ACTION_BUTTON"]) if x.get("text") == "Yes" and U.action_fields(x["addr"], span=0xF0)]
            U.press_addr(y[0]["addr"], None, "Yes: сохранить замены/тактику движка") if y else M.get("/key", vk="0x0D")
            time.sleep(2)                         # 03.06: две замены по травме → диалог висел без ответа
            continue
        if "OK_DIALOG" in dlg and any("not selected a goalkeeper" in t[3] for t in U.screen_texts() if t[2] == "TEXT"):
            import lineup as L
            handle_no_keeper(L.first_team())          # 11.08.2007, Снов: Свирков удалён на 5′ — матч стоял десять минут
            continue
        if "OK_DIALOG" in dlg and any("injured player" in t[3] for t in U.screen_texts() if t[2] == "TEXT"):
            import lineup as L
            handle_injury(L.first_team())
            continue
        if "TACTIC_SCREEN" in sc and last and "45:00" <= last[4] < "47:00" and not halftime_done and not BRAIN.get("ht") and talk_here(1.5):   # только перерыв: на экране есть меню разговора (11.08.2007 — приняли за перерыв закрывающуюся тактику 45′)
            halftime_done = True
            adjust_tactics(last, why="Перерыв")   # установки по счёту (tactics.in_match_plan) → Back To Match → Yes
        if "TACTIC_SCREEN" in sc and last and last[4] < "90:00":
            held = wait_busy(f"на поле {last[4]}") if loops else 0      # первое нажатие уже было, а игра занята
            if held:
                seen[1] = time.time()
                if held < BUSY_MAX:               # 15.03.2012, 73′: досчитала — смотрим экран заново, а не жмём ещё раз
                    continue
            loops = loops + 1 if loop_at == last[4] else 1
            loop_at = last[4]
            if loops == 2:                        # 16.02.2012 («Рома»): 11 кругов по 6,5 с на 00:00 — висел вопрос игры, а какой, не записали (25 матчей из 286)
                note_stuck(f"из тактики не выйти ({last[4]})")
            if loops > 3:                         # 25.07.2012: частые повторы не помогали — даём игре постоять
                time.sleep(min(5 * (loops - 3), 20))
            resume(top=loops % 2 == 0)            # старт/перерыв: вернуться в матч-центр и нажать Play; через раз — разомкнуть круг (unwind)
            U.wait(lambda: "TACTIC_SCREEN" not in U.current_screens(), 3, settle=0.3)      # 15.03.2012: было всегда 3 с
        elif "MATCH_SCREEN" not in sc and "TACTIC_SCREEN" not in sc and last:
            return last, sc
        elif (b and b[4].startswith("99:") and EXTRA["min"] and 100 <= EXTRA["min"] < 120 and _button_ev("CONT", "Continue")
              and not any(re.search(r"\d+\s*-\s*\d+\s*P\b", t[3]) for t in U.screen_texts() if t[0] < 40 and t[2] == "TEXT")):
            # 20.12.2026 (18.05.2014, финал кубка с Нафтаном): перерыв доп. времени (105′) тоже даёт «Continue» — приняли за конец, разбор
            # «0:0, ничья» записан до голов 107′ и 117′ (выиграли 2:0). Перерыв доп. времени — жмём Continue и играем дальше
            fmapi.log({"type": "decision", "text": f"Перерыв дополнительного времени ({EXTRA['min']}′): продолжаем", "detail": f"{b[2]}:{b[3]}"})
            U.press_addr(_button_ev("CONT", "Continue"), None, "Continue: перерыв доп. времени")
            time.sleep(3)
            continue
        elif b and b[4] >= "90:00" and _button_ev("CONT", "Continue"):
            _end_snapshot()
            return last, sc                       # конец матча: появилась «Continue» (скрытая «Pause» повторов есть всегда)
        time.sleep(0.2)
    raise TimeoutError(f"матч не закончился: {last}")


OUR = "Baranovichi"
APPLIED = {}        # установки, выставленные движком в текущем матче (чтобы не открывать тактику ради того же)
USER_TACTIC = {}     # 15.12: тактика пользователя на матч (user_tactics) — ползунки по ходу не трогаем
import json  # noqa: E402
from pathlib import Path as _PP  # noqa: E402
_UT_FILE = _PP(__file__).resolve().parent.parent / "data" / "user_tactic.json"


def save_user_tactic(name, day):
    USER_TACTIC["name"] = name
    json.dump({"name": name, "date": str(day)}, open(_UT_FILE, "w", encoding="utf-8"), ensure_ascii=False)


def load_user_tactic(day):
    """15.12: перезапуск прогона посреди матча → тактика пользователя не забывается (иначе в перерыве — ползунки движка)."""
    if not USER_TACTIC.get("name") and _UT_FILE.exists():
        d = json.load(open(_UT_FILE, encoding="utf-8"))
        if d.get("date") == str(day):
            USER_TACTIC["name"] = d["name"]
    return USER_TACTIC.get("name")
BASE_DIFF = {"ca": 0.0}   # 15.12: разница CA с соперником, % (для удержания счёта раньше)
BASE_PLAN = {}      # база матча = план под соперника (engine/opponent.py); поправки по счёту — поверх неё


def ensure_base(board):
    """15.12: если матч начался не через advance.match_day (возобновление после сбоя) — BASE_PLAN пуст и в перерыве
    вставал старый ATTACKING (настрой 18). План под соперника считаем по табло прямо в матче."""
    if BASE_PLAN or not board:
        return BASE_PLAN
    try:
        import sys as _s
        from pathlib import Path as _P
        _s.path.insert(0, str(_P(__file__).resolve().parent.parent / "engine"))
        import opponent
        opp = board[1] if board[0] == OUR else board[0]
        op = opponent.plan(opp)
        BASE_PLAN.update(op["plan"])
        BASE_DIFF["ca"] = (op.get("diff") or {}).get("ca", 0.0)
        fmapi.log({"type": "decision", "text": f"План под соперника ({opp}) посчитан в матче",
                   "detail": "; ".join(op["why"])})
    except Exception as e:
        fmapi.log({"type": "alert", "text": "План под соперника в матче не посчитан", "detail": str(e)[:200]})
    return BASE_PLAN


# Фразы разговоров с командой (начало строки; полный список игры — fm.exe 0xF1F000–0xF21700, набор зависит от счёта и матча).
TALK = {
    "pre_fav": ("Tell the players you expect them to win", "Wish the team luck", "Tell the players they can win this game"),
    "pre_even": ("Wish the team luck", "Tell the players they can win this game", "Tell the side that they can win this"),
    "pre_weak": ("Tell the players they can win this game", "Wish the team luck", "Show encouragement"),
    "half_lead2": ("Tell the squad you don't expect", "Declare yourself pleased", "Tell the squad you want a performance like this", "Tell the squad you are thrilled", "Tell the team not to get complacent"),
    "half_lead1": ("Declare yourself pleased", "Tell the squad you don't expect", "Show encouragement", "Tell the team not to get complacent"),
    "half_draw_fav": ("Tell the players they can win this game", "Show encouragement", "Tell the side that they can win this", "Tell the side that they only need", "Tell the side that they are unlucky"),
    "half_draw": ("Show encouragement", "Declare yourself pleased", "Tell the side that they can win this"),
    # 23.12.2026 (аудит 2017): против более сильного «pleased»/«thrilled» в перерыве → пропускали на 49–59′ (Ман Сити, Интер 0:1; Лацио,
    # «Рейнджерс» — 2:0 упустили). Против сильнее: ободрение или «не упустите», без похвалы
    "half_draw_strong": ("Show encouragement", "Tell the side that they can win this", "Tell the side that they only need"),
    # 24.09.2009, Boavista (3:0 по сумме): игра дала другой набор, в нём из подходящих — только «не расслабляйтесь»; промолчали
    "half_lead1_strong": ("Tell the squad you don't expect", "Tell the team not to get complacent", "Show encouragement"),
    "half_lead2_strong": ("Tell the squad you don't expect", "Tell the team not to get complacent", "Show encouragement"),
    "half_lose_fav": ("Tell the team that you expect them to perform much better", "Show your disappointment", "Show encouragement"),
    "half_lose": ("Show encouragement", "Tell the side that they can win this", "Tell the players they can win this game", "Tell the side that they are unlucky"),
    "full_win3": ("Let them know their performance was sensational", "Tell the squad you are thrilled", "Tell the squad you are delighted", "Tell the squad you are elated", "Tell the team that it was a fantastic result", "Tell the lads they have done well", "Declare yourself pleased", "Tell the team they have done brilliantly to reach", "Congratulate the team on reaching", "Tell the squad you want a performance like this"),
    "full_win": ("Tell the lads they have done well", "Tell the squad you are delighted", "Let the team know they did well", "Tell the team that it was a fantastic result", "Declare yourself pleased", "Declare that the team did what was needed", "Tell the team they have done brilliantly to reach", "Congratulate the team on reaching", "Tell the squad you want a performance like this"),
    "full_draw_fav": ("Declare yourself pleased", "Let the team know they did well", "Show your disappointment", "Let it be known you are pleased despite", "Tell the side it was a good effort", "Sympathize with team"),
    "full_draw": ("Let the team know they did well", "Declare yourself pleased", "Let it be known you are pleased despite", "Tell the side it was a good effort", "Show your disappointment"),
    # 21.12.2026 (разбор 2015): «Show your disappointment» после поражения — по нашим замерам −2,9 морали; в июне мораль основы упала до 6
    "full_lose_fav": ("Let the team know that they simply weren't good enough", "Tell the side it was a good effort", "Let it be known you are pleased despite"),
    "full_lose": ("Tell the side it was a good effort", "Let it be known you are pleased despite", "Let the team know that they simply weren't good enough", "Sympathize with team"),
}


# 12.11 (Слоним, 0:1 в перерыве): игра предложила другой набор фраз, ни одна из списка не подошла — молчали. Запас для любого счёта:
TALK_ANY = {"pre": ("Wish the team luck", "Tell the side that they can win this", "Tell the players to do this for the supporters"),
            "half": ("Tell the side that they can win this", "Tell the players they can win this game", "Tell the players to do this for the supporters", "Show encouragement",
                     "Explain that the team's pride is at stake"),
            "full": ("Let the team know they did well", "Tell the side it was a good effort", "Sympathize with team", "Declare yourself pleased")}


def talk_key(d, fav, final):
    if final:
        return "full_win3" if d >= 3 else "full_win" if d > 0 else ("full_draw" if d == 0 else "full_lose") + ("_fav" if fav else "")
    return "half_lead2" if d >= 2 else "half_lead1" if d == 1 else ("half_draw" if d == 0 else "half_lose") + ("_fav" if fav else "")


def halftime_talk(board, final=False, pre=False):
    """Разговор с командой в перерыве и после матча (TACTIC_SCREEN, меню «Set Overall Team Talk»). Правило — счёт и сила
    (фаворит: CA ≥ +5%): первая доступная фраза из TALK. Нет ни одной — не молчим в журнале: пишем весь список."""
    home, away, hg, ag, _ = board
    gf, ga = goals_for_plan(board)                # ответный матч: считаем сумму двух
    when, key = ("после матча" if final else "в перерыве"), talk_key(gf - ga, BASE_DIFF["ca"] >= 5, final)
    strong = not final and BASE_DIFF["ca"] < 0 and gf >= ga and key + "_strong" in TALK
    if strong:
        key += "_strong"
    if pre:
        when, key = "перед матчем", "pre_fav" if BASE_DIFF["ca"] >= 5 else "pre_weak" if BASE_DIFF["ca"] <= -5 else "pre_even"

    def find_pop(tries):
        for _ in range(tries):                      # меню узнаём по названию кнопки, а не по фразам (они меняются)
            hit = [b for b in U.buttons(["POPUP_BUTTON"]) if b["abs"] != (0, 0) and "Team Talk" in (b.get("text") or "")]
            if hit:
                return hit
            time.sleep(1)
        return []
    pop = find_pop(6)
    if not pop and U.modal_menu_of("Baran Team Talk"):   # боковое меню матча (MODAL_MENU 'tacm')
        U.choose_modal("Baran Team Talk", why="Меню матча → Baran Team Talk")
        time.sleep(2)
        pop = find_pop(4)
    if not pop:
        fmapi.log({"type": "alert", "text": f"Разговор {when}: меню нет на экране", "detail": f"экраны {U.current_screens()}"})
        return False
    have = [t for t, _, _ in U.popup_items(pop[0]["addr"]) if t and t != "None"]
    want, note = next((t for w in TALK[key] + TALK_ANY[key.split("_")[0]] for t in have if t.startswith(w)), None), ""
    try:                                              # 30.09.2006: из допустимых — та, после которой мораль по опыту растёт (engine/talk_learn.py)
        import talk_learn
        fit = list(dict.fromkeys(t for w in TALK[key] for t in have if t.startswith(w)))
        want2, note = talk_learn.choose("pre" if pre else "full" if final else "half", gf - ga, fit)
        want = want if strong else (want2 or want)      # против сильнее опыт морали не решает (он не видит, что было во 2-м тайме)
    except Exception as e:
        fmapi.log({"type": "alert", "text": f"Разговор {when}: опыт не посчитан", "detail": repr(e)[:150]})
    if not want:
        fmapi.log({"type": "alert", "text": f"Разговор {when}: подходящей фразы нет ({key})", "detail": str(have)[:900]})
        return False
    U.choose(pop[0]["addr"], want, why=f"Разговор {when} ({gf}:{ga}): {want}")
    if note:
        fmapi.log({"type": "review", "text": f"Почему эти слова: {want[:60]}", "detail": note})
    time.sleep(1)
    if not pre:
        try:
            personal_talk(board, gf - ga, final, when)
        except Exception as e:
            fmapi.log({"type": "alert", "text": f"Личный разговор {when} не вышел", "detail": repr(e)[:250]})
    c = [b for b in U.buttons(["ACTION_BUTTON", "TEXT_BUTTON"]) if b.get("text") == "Confirm" and b["abs"] != (0, 0)]
    if c:
        U.press_addr(c[0]["addr"], None, "Разговор: Confirm")
        time.sleep(1)
    return True


def personal_talk(board, lead, final, when):
    """Личные слова поверх общих: кого похвалить, кого поддержать, с кого спросить (match_brain.personal_talk)."""
    import rating as R
    import tactics as T
    MB = _brain()
    ps = player_stats()                               # 16.06.2007: на экране разговора таблицы матча уже нет → последний кадр
    rows = ps[0 if board and board[0] == OUR else 1] if ps and ps[0] else _our_rows(board)[0]
    if not rows:
        fmapi.log({"type": "system", "text": f"Личный разговор {when}: оценок нет"})
        return
    by = {M.u32(p["ptr"] + 0xEC): p for p in R.squad(mode="fast")[1]}
    now = 90 if final else 45
    data = [(r["id"], r["rating"], (r["off_min"] or now) - (r["on_min"] or 0), by[r["id"]].get("age") or 25)
            for i, r in enumerate(rows) if r["id"] in by and (i < 11 or r["on_min"]) and (final or not r["off_min"])]
    want = MB.personal_talk(data, lead, final, {u: p.get("morale") or 12 for u, p in by.items()})
    if not want:
        fmapi.log({"type": "system", "text": f"Личный разговор {when}: никто не выделился", "detail": "оценки " + " ".join(str(x[1]) for x in data)})
        return
    got = T.talk_players({by[u]["ptr"]: w for u, (w, _) in want.items()})
    ok = [(u, w, why) for u, (w, why) in want.items() if got.get(by[u]["ptr"])]
    fmapi.log({"type": "decision" if ok else "alert", "text": f"Личный разговор {when}: " + (", ".join(f"{by[u]['name'].split()[-1]} — {w}" for u, w, _ in ok) or "не встал"),
               "detail": "; ".join(f"{by[u]['name']}: {why}" for u, _, why in ok) or str(want)[:300]})


def adjust_tactics(board, why="По ходу матча"):
    if why == "Перерыв":
        try:
            halftime_talk(board)
        except Exception as e:
            fmapi.log({"type": "alert", "text": "Разговор в перерыве не выполнен", "detail": str(e)[:150]})
    """На экране тактики матча: ATTACKING + поправка tactics.in_match_plan(счёт, минута) → применить. Ошибка не роняет матч."""
    if USER_TACTIC.get("name") and "TACTIC_SCREEN" in U.current_screens():
        # 15.12: разведка — меню экрана тактики матча (для переключения тактик пользователя по ходу); пишем один раз
        out = _PP(__file__).resolve().parent.parent / "data" / "match_tactic_menus.json"
        if not out.exists():
            try:
                menus = [{"text": b.get("text"), "abs": b["abs"], "items": [t for t, _, _ in U.popup_items(b["addr"])]}
                         for b in U.buttons(["POPUP_BUTTON"]) if b["abs"] != (0, 0)]
                menus += [{"text": b.get("text"), "abs": b["abs"], "class": b["class"]}
                          for b in U.buttons(["ACTION_BUTTON", "TEXT_BUTTON"]) if b["abs"] != (0, 0)]
                __import__("safe_json").dump(menus, out)
            except Exception as e:
                fmapi.log({"type": "alert", "text": "Меню экрана тактики матча не записаны", "detail": str(e)[:150]})
    try:                                         # 27.09 (пользователь): скрипт меняет и его тактику — поправками к её ползункам
        MB = _brain()
        home, away, hg, ag, clock = board
        gf, ga = goals_at_stake(board)                # ответный матч: считаем сумму двух; что даёт ничья — stakes
        if MB.REC.get("frames"):
            level, reason = MB.decide(45, gf, ga, BRAIN["level"], None, strength=BASE_DIFF["ca"])
            change = level != BRAIN["level"]
            MB.check(45, ("Перерыв. Меняем: " if change else "Перерыв. Не меняем: ") + MB.LEVELS[level][0], reason, change)
            if change:
                _apply_level(level, reason, 45)
            return
    except Exception as e:
        fmapi.log({"type": "alert", "text": "Решение в перерыве не выполнено", "detail": repr(e)[:250]})
        return
    if USER_TACTIC.get("name"):
        return
    try:
        import tactics as T
        home, away, hg, ag, clock = board
        gf, ga = goals_for_plan(board)                # ответный матч: считаем сумму двух
        minute = int(clock.split(":")[0])
        ensure_base(board)
        plan = T.in_match_plan(gf, ga, minute, BASE_DIFF["ca"], base=BASE_PLAN)
        APPLIED.clear()
        APPLIED.update({**(BASE_PLAN or T.ATTACKING), **plan})
        T.session(wait=10)
        T.set_team({**(BASE_PLAN or T.ATTACKING), **plan},
                   why=f"Тактика ({why}, {gf}:{ga}, {minute}'): " + (", ".join(f"{k}={v}" for k, v in plan.items()) or "план под соперника без изменений"))
    except Exception as e:
        fmapi.log({"type": "alert", "text": f"Тактика ({why}) не выставлена", "detail": str(e)})


def live_stats():
    """GAME_MATCH_STATS живого матча: MATCH_CONTROLS_PANEL+0x70 → MATCH_CONTROLLER+0x3C → MATCH +0x5F234 (0x6D2850)."""
    for pan in U.widgets("MATCH_CONTROLS_PANEL"):
        ctl = M.u32(pan + 0x70)
        m = M.u32(ctl + 0x3C) if ctl else 0
        g = M.u32(m + 0x5F234) if m else 0
        if g and M.rtti(g) == ".?AVGAME_MATCH_STATS@@":
            return g
    return 0


# 14.12 (статика, 0xA366F0 — геттер показателя i записи игрока; подписи 0xA36A20): смещения в записи 0x54
PLAYER_STAT_OFF = {"pass_att": 0x42, "pass_ok": 0x43, "key_passes": 0x44, "tackles_att": 0x45, "tackles_won": 0x46,
                   "key_tackles": 0x47, "headers_att": 0x48, "headers_won": 0x49, "key_headers": 0x4A, "assists": 0x1A,
                   "shots": 0x18, "shots_on": 0x19, "interceptions": 0x4B, "runs_past": 0x1B, "offsides": 0x1E,
                   "fouls": 0x1C, "fouled": 0x1D, "rating": 0x34, "goals": 0x13}


def team_totals(stats):
    """Сумма показателей игроков команды (удары, в створ, передачи, отборы, единоборства…) — командная статистика."""
    keys = [k for k in PLAYER_STAT_OFF if k != "rating"]
    return [{k: sum(p.get(k, 0) for p in rows) for k in keys} for rows in (stats or [])]


def player_stats():
    """Статистика игроков по ходу матча (обе команды, 0 — хозяева): записи 0x54 байт (0x6EF070/0x6EE3A0).
    Проверено 06.05 (перерыв → 85'): +0x11 кондиция, +0x42/+0x43 передачи всего/точные, +0x23 минута ухода по замене,
    +0x26 минута выхода; +0x34 оценка по ходу матча (13.05: 83' против итога — 9 из 12 совпали, остальные ±1); гипотезы:, +0x14 сейвы (у вратаря), +0x1C/+0x1D удары?"""
    g = live_stats()
    if not g:
        return None
    out = []
    for t in (0, 1):
        n = M.mem(g + (t * 0x42 + 0x29) * 4, 1)[0]
        arr = M.u32(g + (t * 0x42 + 0x5F) * 4)
        rows = []
        for k in range(min(n, 30)):
            r = M.mem(arr + k * 0x54, 0x54)
            pid = struct.unpack_from("<i", r, 8)[0]
            if pid < 0:
                continue
            row = {"id": pid, "shirt": r[0xC], "condition": r[0x11],
                   # кондиция в % как в игре (0xA366F0 случай 0x11): ((+0x12 + +0x11*6)*100)/7 → 0xA36660
                   "condition_raw": ((r[0x12] + r[0x11] * 6) * 100) // 7,
                   "passes": r[0x42], "passes_ok": r[0x43], "off_min": r[0x23] or None, "on_min": r[0x26] or None}
            row.update({k: r[o] for k, o in PLAYER_STAT_OFF.items()})
            # 30.09.2007 (Сечак, красная на 61′): минуты ухода по замене (+0x23) нет, зато стоит время ухода (+0x30) и +0x20 = 1
            t_off = struct.unpack_from("<I", r, 0x30)[0]
            row["yellow"] = int(r[0x1F] != 0 and not r[0x20])      # жёлтая (значок в таблице игроков, 0x6EE3A0); +0x20 — удалён
            row["cross"] = r[0x10]                    # крестик = тяжесть (0xA587E0): ушиб 0–34, травма от 25 (Демидчик 2, Ахаладзе 9, Алексеенко 25 — ушёл с поля)
            row["sent_off"] = t_off != 0xFFFFFFFF and not r[0x23] and r[0x20] > 0
            if row["sent_off"]:
                row["off_min"] = max(1, min(90, round(t_off / 334 if t_off <= 15100 else 45 + (t_off - 19635) / 322)))
            rows.append(row)
        out.append(rows)
    return out


def open_tactics():
    """Экран тактики посреди матча без мыши: кнопка с именем нашей команды над табло — событие 'htac' (хозяева) /
    'atac' (гости), матч встаёт на паузу. Проверено 13.05 (30:05)."""
    for b in U.buttons(["TEXT_BUTTON"]):
        if b.get("text") == OUR and b["abs"][1] < 40:
            f = U.action_fields(b["addr"], span=0x60)
            if f and f[0][1].get("evid") in ("htac", "atac"):
                U.press_addr(b["addr"], None, "Тактика из матч-центра")
                for _ in range(20):
                    time.sleep(0.3)
                    if U.shown_screen()[0] == "TACTIC_SCREEN":
                        try:
                            _clear_done_subs()
                        except Exception as e:
                            fmapi.log({"type": "alert", "text": "Записи замен не проверены", "detail": repr(e)[:150]})
                        try:                          # 22.07.2006: всё ли, что ставили, дошло до матча
                            import tactics as T
                            T.session(wait=5)
                            b = scoreboard()
                            __import__("tactic_check").check(_game_day(), b and b[4].split(":")[0])
                        except Exception as e:
                            fmapi.log({"type": "alert", "text": "Настройки матча не сверены", "detail": repr(e)[:150]})
                        return True
    return False


def _clear_done_subs(force=False, use_queue=False):
    """22.06.2011: после замены 40′ (Михо вместо Мукандьо) каждый заход в тактику давал «Trying to sub a previously subbed player»
    (11 раз за матч) — запись замены в сессии (+0x61C, 11 × 12 байт: +8 кто выходит по номеру заявки, +9 кого меняет) оставалась
    и отправлялась снова. Выполненная — когда вышедший (номер +8) уже на поле, а заменённый (+9) — нет: такую чистим (FF FF)."""
    s = _tactic_session()
    if not s:
        return 0
    slot = lambda k: M.mem(s + 0x6DC + k * 0x68 + 2, 1)[0] if 0 <= k < 23 else 0xFF
    n = 0
    # 20.12.2026 (06.05.2014): замена по травме (Васкес за Мукандьо) ушла в очередь матча (запись 8581), а при следующем заходе в тактику
    # её запись в сессии ещё висела — данные матча (on_min) не успели обновиться → отправили второй раз (9303) → «previously subbed»
    # ×11. Сверяемся с очередью самого матча: такая (уходит, выходит) уже есть у нашей команды — запись снимаем
    # 21.12.2026 (09.08.2014): при обычном заходе в тактику сверка с очередью сняла ЖДУЩУЮ замену 70′ (Хаке за Эль-Халаби стояла
    # в очереди, но ещё не выполнилась) — коммит без неё отменил замену, вышел только на 84′. Очередь — только перед повтором
    # «Back To Match» в confirm_tactics (там и был дубль)
    queued = set()
    try:
        if not use_queue:
            raise StopIteration
        us = (_brain().REC or {}).get("us")           # на экране тактики табло может не читаться — дома вышло бы «чужая команда»
        if us not in (0, 1):
            b0 = scoreboard()
            us = 0 if b0 and b0[0] == OUR else 1
        for _, _, subs in _sub_records(last=20):
            queued |= {(o, i) for _, at, t, o, i in subs if t == us and at != int.from_bytes(NEVER_TIME, "little")}      # погашенные не в счёт
    except Exception:
        pass
    for i in range(11):
        e = s + 0x61C + 12 * i
        a, b = M.mem(e + 8, 2)
        if (a, b) == (0xFF, 0xFF):
            continue
        # 19.12.2026: 17.04.2013 Лота вышел за Жумабаева (40′), сам травмировался и ушёл (Хаке за него) — запись «Лота за Жумабаева»
        # не чистилась (Лота уже не на поле) → игра выполняла её снова: «Trying to sub a previously subbed player». Выполнена —
        # если заменённый уже не на поле, а вышедший выходил (даже если потом и его заменили)
        # 20.12.2026: по расстановке сессии нельзя — наша замена ставит слоты сразу, и 07.05.2013 ждущая замена 54′ (Пласконный за
        # Жумабаева) была снята на 57′, травмированный доиграл до 61′. Только по данным матча: вышедший уже выходил или заменённый
        # уже ушёл. force (после предупреждения игры) — снять и ждущие, вернув слоты сессии к составу на поле
        if _subbed_in(a) or _subbed_off(b) or (b, a) in queued:
            M.write(e + 8, b"\xff\xff")
            n += 1
        elif force and slot(b) == 0xFF and slot(a) < 11:
            M.write(s + 0x6DC + b * 0x68 + 2, bytes([slot(a)]))
            M.write(s + 0x6DC + a * 0x68 + 2, b"\xff")
            M.write(e + 8, b"\xff\xff")
            n += 1
    if n:
        fmapi.log({"type": "system", "text": f"Сняты выполненные записи замен: {n}", "detail": "иначе игра: «Trying to sub a previously subbed player»"})
    return n


def _sub_records(last=8):
    """20.12.2026 (Ghidra): GAME_MATCH +0xB50 — очередь изменений тактики (+0xB54 данные, +0xB58 число, вся история матча); 0xA21F80
    обрабатывает записи, чьё время (+8) = нынешнему (+0x5F254), 0xA1F690 — одну: +4 тип (4 — замена), +0xC команда (0/1), +0x10 кто
    уходит, +0x11 кто выходит (номера заявки); уходящий не на поле → «Trying to sub a previously subbed player».
    → [(матч, время, [(i, время, команда, уходит, выходит)])] — последние last замен каждого живого матча."""
    gms = set()
    for o in M.objects("GAME_MATCH_PLAYER", all=1)[0]:
        if M.u32(o) != GMP_VT:
            continue
        gm = M.u32(o + GMP_MATCH)
        if M.rtti(gm) == ".?AVGAME_MATCH@@" and M.u32(gm + 8):
            gms.add(gm)
    out = []
    for gm in gms:
        n, d = struct.unpack("<h", M.mem(gm + 0xB58, 2))[0], M.u32(gm + 0xB54)
        subs = []
        for i in range(max(0, n - 200), n):
            r = M.u32(d + 4 * i)
            if r and M.try_mem(r, 0x14) and M.mem(r + 4, 1)[0] == 4:
                b_ = M.mem(r, 0x14)
                subs.append((i, struct.unpack_from("<I", b_, 8)[0], b_[0xC], b_[0x10], b_[0x11]))
        out.append((hex(gm), M.u32(gm + 0x5F254), subs[-last:]))
    return out


def _subbed_off(k):
    """Игрок с номером заявки k уже ушёл с поля по данным матча (off_min)."""
    ours = _our_rows()[0] or []
    return 0 <= k < len(ours) and bool(ours[k].get("off_min"))


def _subbed_in(k):
    """Игрок с номером заявки k уже вышел на поле по данным матча (on_min)."""
    ours = _our_rows()[0] or []
    return 0 <= k < len(ours) and bool(ours[k].get("on_min"))


IN_MATCH_CHECKS = ("60:00", "75:00", "85:00")
TIRED = 65          # кондиция ниже — замена (правило v1; вратаря не меняем)
POOR = 5            # оценка по ходу матча не выше — замена после 60'
KNOWS = 0.5         # знание позиции (0..1), с которого человек там играет, а не занимает место
MAX_SUBS = 3
FRESH = 0.0033      # на сколько слабее в своей роли делает игрока каждый потерянный процент сил (probe/fresh.py)


ROTATE_FROM, ROTATE_LEAD, ROTATE_LEVEL = 70, 2, 0.8
SAD, SAD_FROM, SAD_LEVEL = 8, 80, 0.97      # мораль, с которой выход на замену важнее всего; при +1 — с 80′ и только равный по силе


def _role(i):
    """Роль игрока с номером i в заявке: после перестановок в меньшинстве — по новому месту."""
    import rating as R
    k = (BRAIN.get("slot_of") or {}).get(i, i)
    return R.SLOTS_442[k] if k < 11 else "MC"




def _rotation_subs(b, rows, on, bench, plan, used, minute, id2name, sc, morale, talent=()):
    """15.12 (пользователь; Корчагин: CA 73, с 03.06 ни минуты, мораль 2/20): ведём ≥ 2 после
    70' → выпускаем давно не игравших. Очередь — меньше матчей из последних 5, затем ниже мораль; уровень ≥ 80% уходящего на
    его позиции; уходит самый усталый. До 85' одна замена остаётся на травму."""
    import rating as R
    import player_talk
    if not b or minute < ROTATE_FROM:
        return []
    lead = goals_at_stake(b)[0] - goals_at_stake(b)[1]
    # 03.05.2011 (probe/morale_back.py): выход даже на 15′ в выигранном матче поднимает мораль ≤ 6 на 8,1 ± 1,2 из 20 (без игры за те же дни +0,7) → унылые
    # первыми, раньше талантов; при счёте +1 — с 80′ и только тот, кто не слабее уходящего
    sad = {n for n, m in morale.items() if m <= SAD}
    if lead < 1 or lead < ROTATE_LEAD and minute < SAD_FROM:
        return []
    form = player_talk.form()
    room = MAX_SUBS - used - len(plan) - (0 if minute >= 85 else 1)
    gone, out = {x[0] for x in plan}, []
    # 25.09.2007 (growth_world): рост уровня идёт 3 раза в год и зависит от игрового времени; Хлебосолов (17, 83/111) растёт медленнее ровесников → минуты при крупном счёте сначала ему
    for k in sorted(bench, key=lambda k: (id2name.get(rows[k]["id"], "") not in sad, id2name.get(rows[k]["id"], "") not in talent, form.get(id2name.get(rows[k]["id"], ""), (0, 0, 0))[1], morale.get(id2name.get(rows[k]["id"], ""), 10))):
        if len(out) >= room:
            break
        inn = id2name.get(rows[k]["id"], "")
        if lead < ROTATE_LEAD and (inn not in sad or rows[k]["condition"] < 88):
            continue
        cand = [(r["condition"], i, r) for i, r in on if i < 11 and i not in gone and _role(i) != "GK"
                and sc.get(inn, {}).get(_role(i), 0) >= (SAD_LEVEL if lead < ROTATE_LEAD else TALENT_LEVEL if inn in talent and (lead >= 3 or minute >= 80) else ROTATE_LEVEL) * sc.get(id2name.get(r["id"], ""), {}).get(_role(i), 99)]
        if not cand:
            continue
        cond, i, r = min(cand, key=lambda x: x[:2])
        gone.add(i)
        out.append((i, k, id2name.get(r["id"], "?"), inn, f"{cond}%, ведём {lead} — даём время" + (f": мораль {morale[inn]}, игра её поднимет" if inn in sad else "")))
    return out


TALENT_LEVEL = 0.65       # талант выходит и заметно слабее основного, если счёт уже сделан
PRACTICE_FROM, PRACTICE_LOW, PRACTICE_LEVEL = 45, 85, 0.95


def _practice_subs(rows, on, bench, plan, used, minute, lead, id2name, sc, sharp, best_role):
    """30.06.2007 (пользователь). Сильный запасной без практики выходит с перерыва, если со своей практикой он не слабее того, кого сменит. До 70′ одна
    замена остаётся на травму; забившего и лучшего на поле не снимаем; того, кто сам набирает практику, — тоже."""
    import rating as R
    if minute < PRACTICE_FROM or minute >= 80 or used + len(plan) >= (1 if minute < 70 else MAX_SUBS):
        return []
    gone, out = {x[0] for x in plan}, []
    fresh = lambda r: min(1.0, (r["condition"] or 100) / 97)
    for k in bench:
        inn = id2name.get(rows[k]["id"], "")
        if sharp.get(inn, 100) >= PRACTICE_LOW or rows[k]["condition"] < 88 or best_role.get(inn) == "GK":
            continue
        for i, r in on:
            if i >= 11 or i in gone or _role(i) == "GK" or r["goals"] or r["rating"] >= 8:
                continue
            if lead < 0 and _role(i) in ("DR", "DL", "DC"):            # проигрываем — замены нужны атаке
                continue
            who, role = id2name.get(r["id"], "?"), _role(i)
            if sharp.get(who, 100) < PRACTICE_LOW and minute < 60:              # тоже набирает: час ему, полчаса следующему
                continue
            if sc.get(inn, {}).get(role, 0) < sc.get(who, {}).get(role, 99):      # даём практику сильным, а не всем подряд (Шаков 77 вместо Кокшарова 82)
                continue
            his, mine = sc.get(inn, {}).get(role, 0) * fresh(rows[k]), sc.get(who, {}).get(role, 99) * fresh(r)
            if his >= PRACTICE_LEVEL * mine:
                out.append((his, -mine, i, k, who, inn, f"набирает практику ({sharp[inn]:.0f}%), по силе не слабее"))
    best = max(out, default=None)                     # сначала самый сильный из тех, кому нужна игра; вместо слабейшего
    return [best[2:]] if best else []


def keep_subs(minute, lead):
    """Сколько замен держать на травмы. 06.05.2008, пользователь.
    90 матчей: вынужденных замен 51 (0,57 на матч); после 30′ — 0,39, после 45′ — 0,30, после 60′ — 0,18, после 80′ — 0,09. 02.05.2008, Торпедо: две из трёх ушли на 30′ без всякой травмы.
    До перерыва держим две, дальше одну; последнюю тратим по желанию с 80′, а если проигрываем — с 60′ (09.04.2011: при 0:2 на 62′ третьего нападающего
    не выпустили до 75′; настоящих травм после 60′ — 10 на 233 матча, 4 %; остальное — ушибы, с ними доигрывают)."""
    return 2 if minute < 46 else 1 if minute < (60 if lead < 0 else 80) else 0


def forced(why, condition=100):
    """Замена, которую откладывать нельзя: травма, тяжёлый ушиб, нет вратаря, некому играть в обороне после удаления. Лёгкий ушиб при силах от 80 % — подождёт, если запас нужен."""
    if why.startswith("крестик: ушиб") or why.startswith("подбит"):
        return condition < 80
    return why.startswith(("травма", "крестик", "вратарь", "в обороне нужен"))


def sparing(plan, rows, used, minute, lead):
    """Из плана замен — все вынужденные и столько остальных, чтобы запас на травмы уцелел."""
    must = [x for x in plan if forced(x[4], rows[x[0]]["condition"] if x[0] < len(rows) else 100)]
    left = MAX_SUBS - used - len(must)
    free = max(0, left - keep_subs(minute, lead))
    rest = [x for x in plan if x not in must]
    if len(rest) > free and rest:
        key = f"{rest[free][2]} {keep_subs(minute, lead)}"
        if key not in BRAIN.setdefault("held_subs", set()):      # одна строка на игрока, пока запас не изменится
            BRAIN["held_subs"].add(key)
            fmapi.log({"type": "review", "text": f"Замену бережём {minute}′: {rest[free][2]} пока играет", "detail": f"{rest[free][4]}; осталось замен {MAX_SUBS - used}, на травмы держим {keep_subs(minute, lead)}"})
    return must + rest[:free]


def spared():
    """Кого сегодня бережём к другому матчу, но посадили в запас (advance.match_day): выходят только вместо травмированного. → {имена}"""
    try:
        d = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "lineup_current.json"), encoding="utf-8"))
        names = set(d.get("spared") or []) if d.get("date") == str(_game_day()) else set()
    except (OSError, ValueError):
        return set()
    # 15.09.2011, Висла 1:2: Хачаторяна (ML 13,7) берегли к лиге и при 0:2 вместо него вышел защитник Сандерс (ML 11,5). Проигрываем → запасные все,
    # кроме тех, кого бережём к матчу намного важнее сегодняшнего (advance.REST: if_behind)
    if names and d.get("if_behind"):
        b = scoreboard()
        if b and goals_at_stake(b)[0] < goals_at_stake(b)[1]:
            names -= set(d["if_behind"])
    return names


def condition_subs_plan():
    """Замены по кондиции: [(слот на поле, индекс запасного, имя уходящего, имя выходящего, кондиция)].
    Индекс строки статистики = индекс в заявке (порядок совпадает с сессией тактики +0x6DC)."""
    import os
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "engine"))
    import rating as R
    ps = player_stats()
    if not ps:
        return []
    b = scoreboard()
    rows = ps[0 if b and b[0] == OUR else 1]
    # 08.07.2007: замена, которая ждёт остановки, ещё не видна на поле → к 64′ ушли все три. Считаем и заказанные
    used = max(sum(1 for r in rows if r["on_min"]), len(BRAIN.get("subbed") or {}))
    if used >= MAX_SUBS:
        return []
    import lineup as L
    team = L.first_team()
    id2name = {struct.unpack("<i", M.mem(p + 0xEC, 4))[0]: M.person_name(p) for p in M.team_players(team)}
    _, pl = R.squad()
    sc = {p["name"]: (p.get("scores_ca") or p["scores"]) for p in pl}   # 15.12: как и состав — по CA (role_score обманывал)
    on = [(i, r) for i, r in enumerate(rows) if (i < 11 or r["on_min"]) and not r["off_min"]]
    hot = {p["name"]: max(p["attrs"]["Aggression"], p["hidden"]["Dirtiness"]) for p in pl}
    best_role = {p["name"]: p["best_role"] for p in pl}
    raw_pos = {p["name"]: p["position_raw"] for p in pl}
    know = lambda q, role: R.familiarity(raw_pos[id2name[q["id"]]], role) if id2name.get(q["id"]) in raw_pos else 0
    bench = [i for i, r in enumerate(rows) if i >= 11 and r["id"] > 0 and not r["on_min"] and not r["off_min"]
             and best_role.get(id2name.get(r["id"], ""), "") != "GK"]     # запасного вратаря — только за вратаря
    keep = spared()
    saved = {i for i in bench if id2name.get(rows[i]["id"]) in keep}
    plan = []
    minute = int(b[4].split(":")[0]) if b else 0
    lead = goals_at_stake(b)[0] - goals_at_stake(b)[1] if b else 0
    avg = sum(r["rating"] for _, r in on) / max(1, len(on))
    MB = _brain()
    # 17.06.2007 (пользователь): вратаря не меняли никогда. Теперь — если запасной с учётом сил заметно сильнее
    gk = next((r for i, r in on if i == 0), None)
    spare_gk = [i for i, r in enumerate(rows) if i >= 11 and r["id"] > 0 and not r["on_min"] and not r["off_min"] and best_role.get(id2name.get(r["id"], ""), "") == "GK"]
    dazed = MB.dazed(minute)
    if gk and gk["id"] in dazed and not gk.get("cross"):
        gk = None
    if gk and spare_gk and (minute >= 15 and gk["condition"] < 80 or gk.get("cross")):
        # 21.10.2006: Свиркова (9,5) сняли на 42′ при силах 79 % ради Рубацкого (8,1) — треть замен. По 622 матчам (data/probe/keeper_tired.py) гол с
        # удара в створ: силы 90+ — 9 %, 80–89 — 9 %, 70–79 — 12 % ± 3 → до 80 % вратарь не слабеет, дальше — пропорционально
        now = lambda r: sc.get(id2name.get(r["id"], ""), {}).get("GK", 0) * min(1.0, r["condition"] / 80)
        k = max(spare_gk, key=lambda i: now(rows[i]))
        if gk.get("cross"):
            plan.append((0, k, id2name.get(gk["id"], "?"), id2name.get(rows[k]["id"], "?"), "травма: у вратаря крестик"))
        elif now(rows[k]) > 1.05 * now(gk):
            plan.append((0, k, id2name.get(gk["id"], "?"), id2name.get(rows[k]["id"], "?"), f"вратарь: сил {gk['condition']}%, с ними он слабее запасного"))
    hurt, fresh_legs = MB.knocked(), []
    for i, r in sorted(on, key=lambda x: (-(x[1].get("cross") or 0), x[1]["id"] not in hurt, x[1]["condition"] >= TIRED, x[1]["rating"], x[1]["condition"])):
        if len(plan) + used >= MAX_SUBS or not bench:
            break
        if i >= 11:                                    # 30.09: замена вышедшего на замену → игра: «Trying to sub a previously subbed
            continue                                   # player» (substitute пишет место стартового игрока, а он уже ушёл)
        if r["id"] in dazed and not r.get("cross"):
            continue
        role = _role(i) if i < 11 else "MC"     # роль по стартовому слоту (точный слот — из сессии после входа)
        reason = MB.sub_reason(r, role, minute, lead, avg, used + len(plan), fresh=bool(r["on_min"]) and minute - r["on_min"] < 15)
        if not reason and role != "GK" and r.get("yellow"):       # 17.12.2026 (пользователь)
            reason = MB.card_reason(r, role, minute, lead, used + len(plan), hot.get(id2name.get(r["id"], ""), 10), sum(1 for _, x in on if x.get("yellow")))
        if r["id"] in hurt and role != "GK" and r["condition"] < 75:      # лёгкий ушиб (Перес 99→89 на 2′) замены не стоит
            reason = f"подбит: силы {hurt[r['id']][0]}→{hurt[r['id']][1]}%"
        if r.get("cross"):                             # 04.10.2007 (пользователь)
            reason = f"крестик: {'травма' if r['cross'] >= 25 else 'ушиб'}, тяжесть {r['cross']}, сил {r['condition']}%"
        if not reason:
            continue
        name = id2name.get(r["id"], "?")
        # 21.12.2026 (Верас 1:1, 03.05.2006): уставшего нападающего при ничьей сменил центральный защитник — нападающих в запасе не было.
        # Без травмы выходит только тот, кто умеет играть на этом месте; ради крестика и удара — любой лучший, чтобы не остаться вдесятером
        forced = r.get("cross") or r["id"] in hurt
        fit = [k for k in bench if (forced or know(rows[k], role) >= KNOWS) and (k not in saved or r.get("cross"))]
        if not fit:
            continue
        # 06.08.2009 (Килмарнок): на 40′ вышел Ортис — только после травмы, ×0,55 к силе — вместо свежего Тамира: лучшего искали по чистой силе.
        # Теперь — с учётом сил, как в выборе состава (rating.fitness_factor): × силы, а ниже R.TIRED ещё ×0,8
        ready = lambda q: max(0.5, min(1.0, (q["condition"] or 100) / 97)) * (0.8 if (q["condition"] or 100) < R.TIRED else 1.0)
        best = max(fit, key=lambda k: sc.get(id2name.get(rows[k]["id"], ""), {}).get(role, 0) * ready(rows[k]))
        # 17.06.2007: силы входят в силу — свежий 86 полезнее уставшего (80 %) 112, раньше замену отбрасывали по паспортному уровню
        fresh_k = lambda q: min(1.0, (q["condition"] or 100) / 97)
        mine, his = sc.get(name, {}).get(role, 0) * fresh_k(r), sc.get(id2name.get(rows[best]["id"], ""), {}).get(role, 0) * ready(rows[best])
        # 08.07.2007: за оценку 6 сняли Демидчика (112) ради 16-летнего Хлебосолова (81) → без крайней нужды запасной должен быть почти равен
        need = r["condition"] < TIRED or r["rating"] <= POOR or r["id"] in hurt or r.get("cross") or reason.startswith("жёлтая")
        if need and his < 0.7 * mine:
            continue
        if not need:
            # 11.08.2013: было his ≥ 0,92 × сила × силы/97 — при 82 % сил пускали на 22 % слабее. По 641 замене (probe/fresh.py) свежесть стоит +0,13 ± 0,12
            # действия за 30′, а 10 пунктов уровня — 0,12 → 15 % сил ≈ 5 % силы места. Проигрываем — допуск 3 %, иначе только не слабее
            mine = sc.get(name, {}).get(role, 0) * (1 - FRESH * (100 - (r["condition"] or 100)))
            if his >= mine * (0.97 if lead < 0 else 1.0):
                fresh_legs.append((his - mine, i, best, name, reason))
            continue
        bench.remove(best)
        plan.append((i, best, name, id2name.get(rows[best]["id"], "?"),
                     reason))
    # 12.04.2012, «Кайсериспор» 1:1: «свежие силы» нужны были любому, и Макгинли вышел вместо Хорнби (FC 13,6 → 12,6), хотя вместо Мартинеса (MC 12,5 →
    # 13,2) команда становилась сильнее: брали первого по списку. Теперь — ту замену, что больше прибавляет (или меньше теряет)
    fresh_legs = [x for x in fresh_legs if x[2] in bench]
    if fresh_legs and len(plan) + used < MAX_SUBS:
        gain, i, best, name, reason = max(fresh_legs)
        bench.remove(best)
        plan.append((i, best, name, id2name.get(rows[best]["id"], "?"), f"{reason}; сила места {gain:+.1f}"))
    bench = [k for k in bench if k not in saved]
    plan += _practice_subs(rows, on, bench, plan, used, minute, lead, id2name, sc, {p["name"]: p.get("sharp") or 100 for p in pl}, best_role)
    plan += _rotation_subs(b, rows, on, [k for k in bench if k not in {x[1] for x in plan}], plan, used, minute, id2name, sc, {p["name"]: p.get("morale") or 10 for p in pl}, R.talents(pl))
    return sparing(plan, rows, used, minute, lead)      # [(индекс уходящего, индекс выходящего, имена, кондиция)]


def on_pitch_live():
    """Кто на поле у нас по статистике матча (надёжнее флага +0x46: у ушедшего по замене он остаётся 0 — 13.05):
    стартовый (первые 11 записей) без минуты ухода + вышедшие на замену без минуты ухода. → [номер на футболке]."""
    ps = player_stats()
    if not ps:
        return None
    b = scoreboard()
    rows = ps[0 if b and b[0] == OUR else 1]
    return [r["shirt"] for i, r in enumerate(rows) if (i < 11 or r["on_min"]) and not r["off_min"]]


def _tactic_session(wait=10):
    """Сессия правки тактики живой панели; ждёт, пока создастся (24.05: сразу после входа — 0 → чтение по адресу 0+…)."""
    t0 = time.time()
    while True:
        pan = U.widgets("TACTIC_PANEL")
        s = M.u32(pan[0] + 0x70) if pan else 0
        if s or time.time() - t0 > wait:
            break
        time.sleep(0.5)
    if not s:
        raise RuntimeError("нет сессии тактики (экран тактики матча)")
    return s


SUB_TRACE = []                                    # 19.12.2026: записи замен и слоты перед каждой заменой — для разбора «previously subbed»


def substitute(out_idx, in_idx, why="Замена", confirm=True):
    """Замена по ходу матча (экран тактики матча): out_idx — слот на поле 0..10, in_idx — номер в заявке 11..15.
    Найдено 14.12.2026 сравнением памяти до/после перетаскивания: сессия [TACTIC_PANEL+0x70]:
      +0x61C — 11 записей CLIENT_SUBSTITUTION по 12 байт, байты +8/+9 = (кто выходит, на чьё место);
      +0x6DC + k*0x68 — запись игрока k заявки, байт +2 = слот на поле (0xFF — не на поле).
    Затем «Back To Match» → YES_NO «… has been brought on to replace … keep these changes?» → Yes."""
    s = _tactic_session()
    for _ in range(20):                            # сессия появляется не сразу после входа в тактику
        if s:
            break
        time.sleep(0.5)
        s = _tactic_session()
    try:                                              # 19.12.2026: до новой замены — снять выполненные (иначе игра шлёт их снова: «previously subbed»)
        _clear_done_subs()
    except Exception:
        pass
    SUB_TRACE.append({"before": [M.mem(s + 0x61C + 12 * i + 8, 2).hex() for i in range(11)],
                      "slots": [M.mem(s + 0x6DC + k * 0x68 + 2, 1)[0] for k in range(23)], "in": in_idx, "out": out_idx})
    del SUB_TRACE[:-6]
    who = next((k for k in range(23) if k != in_idx and M.mem(s + 0x6DC + k * 0x68 + 2, 1)[0] == out_idx), out_idx)      # после перестановок номер ≠ место
    if who >= 11:                                     # 05.04.2007: вышедший на замену сам сломался (Прокопюк) — меняем и его, по правилам футбола можно
        fmapi.log({"type": "system", "text": f"Меняем того, кто сам вышел на замену (номер {who})", "detail": f"место {out_idx}"})
    for i in range(11):
        e = s + 0x61C + 12 * i
        if M.mem(e + 8, 2) == b"\xff\xff":
            # 27.09.2006: второй байт — НОМЕР уходящего в заявке, а не место. Пюзина (8) стоял на месте удалённого Воронова (3), записали 3 →
            # окно «Trying to sub a previously subbed player», матч встал
            M.write(e + 8, bytes([in_idx, who]))
            break
    else:
        raise RuntimeError("нет свободной записи замены")
    M.write(s + 0x6DC + who * 0x68 + 2, b"\xff")
    M.write(s + 0x6DC + in_idx * 0x68 + 2, bytes([out_idx]))
    fmapi.log({"type": "action", "text": why, "detail": f"замена: заявка {in_idx} → слот {out_idx}"})
    if confirm:
        __import__("tactic_check").save(_game_day())
    if not confirm:                                   # подтверждает тот, кто вызвал, — одним разом вместе с тактикой
        return []
    back = None
    for _ in range(12):                               # 21.10: кнопки ещё не было → press_addr(None), решение обрывалось на середине
        back = _button_ev("CONT", "Back To Match")
        if back or "YES_NO_DIALOG" in U.current_dialogs():
            break
        time.sleep(0.4)
    if back:
        U.press_addr(back, None, "Back To Match")
    time.sleep(2)
    if "YES_NO_DIALOG" in U.current_dialogs():
        y = [b for b in U.buttons(None) if U.widget_text(b["addr"]) == "Yes" and U.action_fields(b["addr"], span=0xF0)]
        U.press_addr(y[0]["addr"], None, "Yes: сохранить замену") if y else M.get("/key", vk="0x0D")
        time.sleep(2)
    return U.current_dialogs()


GMP_INJ_FLAG = 0xDA2   # s16 = -1 у травмированного на поле (21.03 Гицелев; у 10 остальных 0); +0xE7C/+0xEBC != 0 — сверка


def injured_on_pitch(team):
    """Травмированные на поле: [(имя, индекс заявки)]. Правило (проверено на 2 травмах):
    по сессии тактики игрок стоит в слоте основы (байт +2 записи +0x6DC+idx*0x68 < 11), а в данных матча
    GAME_MATCH_PLAYER либо «не на поле» (+0x46 = -1, 15.04 Борисик), либо +0xDA2 = -1 (21.03 Гицелев)."""
    import collections
    try:
        ses = _tactic_session()
    except RuntimeError:
        return []
    names = {p + 0xD4: M.person_name(p) for p in M.team_players(team)}
    groups = collections.defaultdict(list)
    for o in M.objects("GAME_MATCH_PLAYER", all=1)[0]:
        if M.u32(o) != GMP_VT:
            continue
        gmt, gm, ap = M.u32(o + GMP_TEAM), M.u32(o + GMP_MATCH), M.u32(o + GMP_PLAYER)
        if not gmt or M.u32(gmt + GMT_TEAM) != team or not ap or M.rtti(gm) != ".?AVGAME_MATCH@@" or not M.u32(gm + 8):
            continue
        groups[gm].append(o)
    if not groups:
        return []
    # только живой объект матча: в нём больше всего «на поле» (устаревшие копии дают ложные срабатывания — 15.04 Козеко)
    objs = max(groups.values(), key=lambda g: sum(1 for o in g if struct.unpack("<h", M.mem(o + GMP_ONPITCH, 2))[0] == 0))
    just_in = {M.mem(ses + 0x61C + 12 * i + 8, 1)[0] for i in range(11)} - {0xFF}   # вышли по замене — матч ещё не обновил
    found, sure = set(), set()
    for _ in (0,):
        for o in objs:
            idx = M.mem(o + GMP_SLOT, 1)[0]
            slot = M.mem(ses + 0x6DC + idx * 0x68 + 2, 1)[0]
            on = struct.unpack("<h", M.mem(o + GMP_ONPITCH, 2))[0] == 0
            flag = struct.unpack("<h", M.mem(o + GMP_INJ_FLAG, 2))[0] == -1
            if slot < 11 and idx not in just_in and (not on or flag):
                found.add((names.get(M.u32(o + GMP_PLAYER)), idx))
                if not on:
                    sure.add((names.get(M.u32(o + GMP_PLAYER)), idx))
    # 20.06.2007, Витебск: травмирован был Родригес (ушёл с поля), а признак +0xDA2 стоял и у здорового Невинского — сняли его, потратив замену.
    # Кто ушёл с поля — травмирован точно; признак без ухода берём, только если таких нет
    return sorted(sure or found, key=lambda x: x[1])


def cancel_substitution(in_idx=None):
    """Отменить НЕподтверждённую замену (до «keep these changes»): очистить запись CLIENT_SUBSTITUTION и вернуть слоты.
    in_idx — индекс в заявке вышедшего игрока; None — последняя запись. Проверено 15.04 (Козеко/Козлов).
    Подтверждённую замену отменить нельзя (Undo Last не возвращает)."""
    ses = _tactic_session()
    recs = [(i, M.mem(ses + 0x61C + 12 * i + 8, 2)) for i in range(11)]
    recs = [(i, r[0], r[1]) for i, r in recs if r != b"\xff\xff"]
    if in_idx is not None:
        recs = [r for r in recs if r[1] == in_idx]
    if not recs:
        return False
    i, inc, slot = recs[-1]
    M.write(ses + 0x61C + 12 * i + 8, b"\xff\xff")
    M.write(ses + 0x6DC + inc * 0x68 + 2, b"\xff")              # вышедший — обратно в запас
    # ушедший — обратно на поле; верно для игрока стартового состава (у него индекс заявки = слот)
    M.write(ses + 0x6DC + slot * 0x68 + 2, bytes([slot]))
    fmapi.log({"type": "decision", "text": f"Отмена неподтверждённой замены (заявка {inc} → слот {slot})"})
    return True


def handle_no_keeper(team):
    """Вратарь удалён (или ушёл, а ворота пусты): OK_DIALOG «you have not selected a goalkeeper». Выходит запасной вратарь, уходит слабейший на сейчас
    нападающий, нет нападающих — крайний полузащитник. Замены кончились или вратаря в запасе нет — в ворота встаёт этот же полевой."""
    import rating as R
    if U.current_dialogs():
        M.get("/key", vk="0x0D")
        time.sleep(1)
    ses = _tactic_session(wait=10)
    at = lambda k: ses + 0x6DC + k * 0x68 + 2
    slot = {k: M.mem(at(k), 1)[0] for _, _, k in match_players(team)}
    names = {k: n for n, _, k in match_players(team)}
    if 0 in slot.values():
        fmapi.log({"type": "alert", "text": "Вратарь на месте, а игра его не видит", "detail": str(slot)})
        confirm_tactics()
        return False
    sc = {p["name"]: p for p in R.squad()[1]}
    mark = lambda k: (sc[names[k]].get("scores_ca") or sc[names[k]]["scores"])[R.SLOTS_442[slot[k]]]
    for roles in (("FC",), ("MR", "ML"), ("MC", "DR", "DL", "DC")):
        field = [k for k, v in slot.items() if v < 11 and names[k] in sc and R.SLOTS_442[v] in roles]
        if field:
            break
    out = min(field, key=mark)
    recs = [M.mem(ses + 0x61C + 12 * i + 8, 2) for i in range(11)]
    done = sum(1 for r in (player_stats() or [[], []])[0 if (scoreboard() or (OUR,))[0] == OUR else 1] if r["on_min"])
    used = max(done, sum(r != b"\xff\xff" for r in recs), len(BRAIN.get("subbed") or {}))
    rows = {k for k, v in slot.items() if k >= 11 and v == 0xFF}
    gone = {r[0] for r in recs if r != b"\xff\xff"}
    keeper = [k for k in rows - gone if names[k] in sc and R.familiarity(sc[names[k]]["position_raw"], "GK") >= 0.7]
    # 11.08.2007 (Снов): вратаря ввели на место нападающего и тут же записали в ворота — матч застыл. Теперь в два захода: сперва в ворота
    # встаёт нападающий (без этого игра не продолжит), а как только матч пошёл — обычная замена его на запасного вратаря
    M.write(at(out), b"\x00")                          # этого хватает, чтобы игра пустила матч дальше, но на поле он остаётся на своём месте (16.06.2007)
    import tactics as T
    import ten_men as TM
    block = lambda s: ses + T.SLOT0 + s * T.SLOT_SIZE
    if not BRAIN.get("blocks"):                       # расстановку одиннадцати запоминаем до правок: от неё считает reshape
        BRAIN["blocks"] = base_blocks(ses)
    mine, base = slot[out], BRAIN["blocks"]
    if base[0][1] & 0xFF == 1:                        # точки и маска вратаря — в блок его настоящего места: встаёт в ворота сам и сменщик на его место тоже
        M.write(block(mine) + TM.POINTS, base[0][0])
        M.write(block(mine) + TM.MASK, struct.pack("<I", base[0][1]))
        M.write(block(0) + TM.POINTS, base[mine][0])      # удалённому вратарю — освободившееся место: две одинаковые клетки игра путает (11.08.2007)
        M.write(block(0) + TM.MASK, struct.pack("<I", base[mine][1]))
        BRAIN["seat"] = BRAIN["like"] = {**(BRAIN.get("seat") or {}), mine: 0}
        BRAIN["gk_try"] = BRAIN.get("gk_try", 0) + 1
        if BRAIN["gk_try"] % 2 == 0:                  # с номером места 0 игра не приняла — пробуем без него, по одной маске
            M.write(at(out), bytes([mine]))
    BRAIN.setdefault("slot_of", {})[out] = 0
    minute = int((scoreboard() or (0, 0, 0, 0, "0:0"))[4].split(":")[0])
    if keeper and used < MAX_SUBS:
        k = max(keeper, key=lambda k: sc[names[k]]["ca"])
        BRAIN["follow"] = {"out": out, "in": k, "minute": minute, "why": "запасной вратарь в ворота"}
        what = f"в воротах пока {names[out]}, следующим заходом выйдет {names[k]}"
    else:
        what = f"в ворота встал {names[out]}: " + ("замены кончились" if used >= MAX_SUBS else "запасного вратаря нет")
    asked = confirm_tactics()
    fmapi.log({"type": "decision", "text": "Вратарь удалён: " + what, "detail": asked[:200] or "игра не спросила подтверждения"})
    return True


def injured_uncovered():
    """23.12.2026 (data/probe/formula_halftime_injury.json, проверка игры 0x69D430 из 0x700BA0): травмирован — байт +0x27 записи статистики
    матча (stats = [сессия+0x1C], t = s8[сессия+0x14], запись = u32(stats+0x17C+t*0x108) + 0x54*k; +8 — id игрока); уже ушёл — +0x23;
    закрыт заменой — k стоит «уходящим» (байт сессия+0x625+12c) в записи замены. → [k] травмированных без замены."""
    ses = _tactic_session()
    stats, t = M.u32(ses + 0x1C), struct.unpack("<b", M.mem(ses + 0x14, 1))[0]
    base = M.u32(stats + 0x17C + t * 0x108)
    outs = {M.mem(ses + 0x625 + 12 * c, 1)[0] for c in range(11)}
    out = []
    for k in range(23):
        if not M.u32(ses + 0x70 + 4 * k):
            continue
        rec = base + 0x54 * k
        if M.mem(rec + 0x27, 1)[0] and not M.mem(rec + 0x23, 1)[0] and k not in outs:
            out.append(k)
    return out


def handle_injury(team, close_dialog=True):
    """OK_DIALOG «There is still an injured player on the pitch.» → замена лучшим по роли запасным."""
    import os
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "engine"))
    import rating as R
    if close_dialog and U.current_dialogs():
        M.get("/key", vk="0x0D")
        time.sleep(1)
    inj = []
    try:                                          # 23.12.2026: правило самой игры (флаг +0x27 статистики, закрыт записью замены)
        nm = {k: n for n, _, k in match_players(team)}
        inj = [(nm.get(k, f"#{k}"), k) for k in injured_uncovered()]
        if not inj:
            fmapi.log({"type": "check", "text": "Травма: по правилу игры все травмированные закрыты заменами — подтверждаем"})
            return confirm_tactics()
    except Exception as e:
        fmapi.log({"type": "alert", "text": "Травма: правило игры не прочитано, старый способ", "detail": repr(e)[:150]})
        inj = injured_on_pitch(team)
    if not inj:
        # 23.12.2026 (09.04.2017, прогон встал 12 раз): на 45′ скрипт уже заменил подбитого Каморникова, а игра не спросила подтверждения —
        # в тактике он на скамейке, на поле ещё стоит; «There is still an injured player» — это он. Неподтверждённая замена есть → подтверждаем её
        try:
            ses = _tactic_session()
            pending = [M.mem(ses + 0x61C + 12 * i + 8, 2) for i in range(11)]
            pending = [r for r in pending if r != b"\xff\xff"]
        except Exception:
            pending = []
        if False and pending:                       # 23.12.2026: отмена ждущих замен снимала замену другого травмированного — выключено
            BRAIN["inj_cancel"] = BRAIN.get("inj_cancel", 0) + 1
            cancel_substitution()
            time.sleep(1)
            inj = injured_on_pitch(team)
            fmapi.log({"type": "decision", "text": "Травма: неподтверждённая замена отменена, травмированный — " + (inj[0][0] if inj else "не найден"),
                       "detail": f"неподтверждённых замен было {len(pending)}"})
    if not inj:
        fmapi.log({"type": "alert", "text": "Травма: не удалось определить травмированного — нужна доработка (стоп)"})
        raise RuntimeError("травмированный не определён")
    name, k = inj[0]
    ses = _tactic_session()
    slot = M.mem(ses + 0x6DC + k * 0x68 + 2, 1)[0]            # позиция на поле (слот схемы 0..10)
    there = (BRAIN.get("seat") or {}).get(slot, slot)          # после удаления он мог стоять уже на другом месте
    role = R.SLOTS_442[there] if there < 11 else "MC"
    _, pl = R.squad()
    sc = {p["name"]: p["scores"] for p in pl}
    used = {x[0] for x in match_players(team) if x[1]}
    bench = [(n, kk) for n, on, kk in match_players(team) if not on and kk >= 11 and n != name
             and M.mem(ses + 0x6DC + kk * 0x68 + 2, 1)[0] == 0xFF and n in sc]
    bench = [b for b in bench if (role == "GK") == (max(sc[b[0]], key=sc[b[0]].get) == "GK")] or bench
    if not bench:
        raise RuntimeError("нет запасных для замены")
    # 23.12.2026 (09.04.2017): замену Мьо Зо Туна за травмированного Колу игра не принимала (снова «injured player on the pitch»,
    # 10+ раз) — тот же запасной раз за разом. Кого уже пробовали за этого травмированного — в следующий раз следующий по силе
    tried = BRAIN.setdefault("inj_tried", {}).setdefault(name, [])
    bench = [b for b in bench if b[0] not in tried] or bench
    best = max(bench, key=lambda b: sc[b[0]][role])
    tried.append(best[0])
    fmapi.log({"type": "decision", "text": f"Замена из-за травмы: выходит {best[0]}, уходит {name}" + (f" (до него не приняли: {', '.join(tried[:-1])})" if len(tried) > 1 else ""),
               "detail": f"роль {role}: лучший запасной {sc[best[0]][role]:.1f}"})
    substitute(slot, best[1], why=f"Замена: вышел {best[0]}, ушёл {name} (травма)", confirm=False)
    BRAIN.setdefault("subbed", {})[name] = int((scoreboard() or (0, 0, 0, 0, "0:0"))[4].split(":")[0])
    BRAIN.setdefault("slot_of", {})[best[1]] = there
    try:                                              # 17.12.2026 (пользователь)
        prematch_roles("Роли после травмы")
    except Exception as e:
        fmapi.log({"type": "alert", "text": "Роли после травмы не выставлены", "detail": repr(e)[:200]})
    # 23.12.2026 (09.04.2017, перерыв): вместе с заменой по травме висела ещё неподтверждённая (Ефремов за подбитого Каморникова) — игра
    # снова и снова «injured player on the pitch», очередь матча пуста. Перед подтверждением снимаем прочие ждущие замены: сначала травма
    try:
        ses = _tactic_session()
        for i in range(11):
            a_, b_ = M.mem(ses + 0x61C + 12 * i + 8, 2)
            if False and (a_, b_) != (0xFF, 0xFF) and a_ != best[1]:      # 23.12.2026: не снимаем — у другой записи может быть травмированный
                cancel_substitution(a_)
                fmapi.log({"type": "decision", "text": "Травма: прочую ждущую замену сняли до подтверждения", "detail": f"вход {a_}, выход {b_}"})
    except Exception as e:
        fmapi.log({"type": "alert", "text": "Травма: прочие замены не сняты", "detail": repr(e)[:150]})
    return confirm_tactics()


def pending_confirm():
    """Открыто предупреждение «Proceed to match?»."""
    return "YES_NO_DIALOG" in U.current_dialogs() and any(
        "Proceed to match" in t[3] for t in U.screen_texts() if t[2] == "TEXT")


NUMBER_TOP = 22
NUM_FAIL = {}


def _numbers_check():
    """Кто из NUMBER_TOP сильнейших на экране номеров без номера (список «Pkd» строки показывает «-»). → [имена]."""
    import rating as R
    gd, pl = R.squad(mode="fast")
    strength = lambda p: max((p.get("scores_ca") or p["scores"]).values())
    top = {p["name"] for p in sorted(pl, key=strength, reverse=True)[:NUMBER_TOP] if not p.get("injured") or True}
    # 05.05.2009: строки экрана не читались никогда («строки нет» у всех, и в 2017-м) → проверка всегда отвечала «все с номерами».
    # Номера лежат в контрактах (+0x31) → сверяем по ним, экран — только если контракты не прочитались
    try:
        import contracts as C
        C._MEM["key"] = None
        cons = C.read_memory()
        if cons:
            return sorted(n for n in top if n in cons and cons[n].get("number") is None)
    except Exception as e:
        fmapi.log({"type": "alert", "text": "Номера по контрактам не проверены", "detail": repr(e)[:150]})
    pops = [b for b in U.buttons(["POPUP_BUTTON"]) if b["abs"] != (0, 0) and b["abs"][0] < 420 and b["abs"][1] > 250]
    out = []
    for y, x, _, name in U.screen_texts(("TEXT", "CLICKABLE_TEXT")):
        if name not in top:
            continue
        row = min(pops, key=lambda b: abs(b["abs"][1] - y), default=None)
        if row and abs(row["abs"][1] - y) <= 12 and (row.get("text") or "").strip() in ("", "-"):
            out.append(name)
    return out


def _number_missing():
    """20.12.2026 (пользователь, скриншот 25.03.2014): Auto Number игры пропускает часть
    сильных (Кола DR 15,4, Герра). Без номера в лиге не сыграть, а в еврозаявку — только при свободном номере (SQUAD_SELECTION_RULE).
    Строка игрока: имя (TEXT) и на той же высоте левее — список «Pkd» (POPUP_BUTTON «-» или номер). Сильнейшим NUMBER_TOP без номера —
    первый свободный номер из списка. Что увидели — в журнал (отладка способа)."""
    import rating as R
    gd, pl = R.squad(mode="fast")
    strength = lambda p: max((p.get("scores_ca") or p["scores"]).values())
    top = [p["name"] for p in sorted(pl, key=strength, reverse=True)[:NUMBER_TOP]]
    texts = [t for t in U.screen_texts(("TEXT", "CLICKABLE_TEXT")) if t[3] in top]
    pops = [b for b in U.buttons(["POPUP_BUTTON"]) if b["abs"] != (0, 0) and b["abs"][0] < 420 and b["abs"][1] > 250]
    done, seen = [], []
    for y, x, _, name in texts:
        row = min(pops, key=lambda b: abs(b["abs"][1] - y), default=None)
        if not row or abs(row["abs"][1] - y) > 12:
            continue
        cur = (row.get("text") or "").strip()
        if cur and cur != "-":
            continue
        items = [t for t, _, _ in U.popup_items(row["addr"]) if t]
        seen.append(f"{name}: {items[:8]}")
        free = next((t for t in items if t.strip().isdigit()), None)
        if free:
            U.choose(row["addr"], free)
            time.sleep(0.6)
            done.append(f"{name} → {free}")
    fmapi.log({"type": "decision" if done else "check", "text": f"Номера сильным без номера: {len(done)}",
               "detail": ("; ".join(done) or "никому") + " | списки: " + "; ".join(seen)[:600]})
    return done


SHIRT = {"GK": [1], "DR": [2], "DL": [3], "DC": [4, 5], "MC": [6, 8], "MR": [7], "ML": [11], "FC": [9, 10]}      # 4-4-2 по слотам основы


def _number_rows():
    """{имя: (адрес списка «Pkd», текущий номер)} — строки экрана номеров (имя TEXT и список левее на той же высоте)."""
    pops = [b for b in U.buttons(["POPUP_BUTTON"]) if b["abs"] != (0, 0) and b["abs"][0] < 420 and b["abs"][1] > 250]
    out = {}
    for y, x, _, name in U.screen_texts(("TEXT", "CLICKABLE_TEXT")):
        row = min(pops, key=lambda b: abs(b["abs"][1] - y), default=None)
        if row and abs(row["abs"][1] - y) <= 12 and name not in out:
            out[name] = (row["addr"], (row.get("text") or "").strip())
    return out


def _numbers_scheme():
    """22.12.2026 (пользователь, скриншот 29.03.2016): Auto Number дал №1 четвёртому
    вратарю Жуку, основному Гомесу — 17, основным центральным защитникам — 23 и 30. Схема: сильнейший XI 4-4-2 (без учёта травм) —
    1 вратарь, 2/3 крайние защитники, 4/5 центр защиты, 6/8 центр поля, 7/11 фланги, 9/10 нападение; 12 — второй вратарь.
    Номер занят другим — сначала тому первый свободный от 13 и выше. Что не вышло — в журнал (проверка _numbers_check всё равно перед подачей)."""
    import rating as R
    gd, pl = R.squad(mode="fast")
    xi, _ = R.pick_442([{**q, "injured": False, "condition": 100.0, "sharp": 100.0} for q in pl])
    want = {}
    used = {k: 0 for k in SHIRT}
    for i, q in enumerate(xi):
        role = R.SLOTS_442[i]
        want[q["name"]] = SHIRT[role][min(used[role], len(SHIRT[role]) - 1)]
        used[role] += 1
    gks = sorted((q for q in pl if q.get("best_role") == "GK" and q["name"] not in want), key=lambda q: -(q.get("scores_ca") or q["scores"])["GK"])
    if gks:
        want[gks[0]["name"]] = 12
    done, miss = [], []
    for name, num in sorted(want.items(), key=lambda t: t[1]):
        rows = _number_rows()
        if name not in rows:
            miss.append(f"{name}: строки нет")
            continue
        addr, cur = rows[name]
        if cur == str(num):
            continue
        holder = next((n for n, (_, c) in rows.items() if c == str(num) and n != name), None)
        if holder:                                       # освободить номер: держателю — первый свободный от 13
            items = [t for t, _, _ in U.popup_items(rows[holder][0]) if t and t.strip().isdigit() and int(t) >= 13]
            if not items:
                miss.append(f"{name} {num}: у {holder} нет свободного номера")
                continue
            U.choose(rows[holder][0], items[0])
            time.sleep(0.5)
            rows = _number_rows()
            addr = rows.get(name, (addr, cur))[0]
        items = [t.strip() for t, _, _ in U.popup_items(addr) if t]
        if str(num) not in items:
            miss.append(f"{name} {num}: номера нет в списке")
            continue
        U.choose(addr, str(num))
        time.sleep(0.5)
        done.append(f"{name.split()[-1]} {num}")
    fmapi.log({"type": "decision" if done else "check", "text": f"Номера по схеме состава: {len(done)}",
               "detail": ("; ".join(done) or "без изменений") + (" | не вышло: " + "; ".join(miss) if miss else "")})
    return done, miss


def submit_numbers_if_needed():
    """Лига требует номера: вместо матча открывается экран номеров («Squad Numbers Assigned»).
    События экрана по id пунктов бокового меню: 'ausn' Auto Number, 'cfsn' Submit Numbers → YES_NO → Yes. Проверено 15.04."""
    if not any("Squad Numbers Assigned" in t[3] for t in U.screen_texts() if t[2] == "TEXT"):
        return False
    # 15.12: пункты бокового меню действий (MODAL_MENU) — fmui.choose_modal (как щелчок по пункту); прежний
    # send_event('ausn','scrn') с кнопки Go To Match давал HTTP 400 (исключение в игре → интерфейс ломался)
    U.choose_modal("Auto Number", why="Номера: Auto Number")
    time.sleep(2)
    try:
        _numbers_scheme()
    except Exception as e:
        fmapi.log({"type": "alert", "text": "Номера по схеме состава не расставлены", "detail": repr(e)[:200]})
    # 20.12.2026 (пользователь):
    # подаём, только когда у всех NUMBER_TOP сильнейших есть номер; не вышло — тревога, не подаём (вернёмся к экрану на следующем круге)
    left = None
    for _ in range(2):
        try:
            _number_missing()
        except Exception as e:
            fmapi.log({"type": "alert", "text": "Номера сильным без номера не поставлены", "detail": repr(e)[:200]})
        left = _numbers_check()
        if left:
            left = __import__("numbers_audit").give(left)      # свободный номер прямо в контракт — то же поле, что пишет Submit
        if not left:
            break
    if left:
        NUM_FAIL["n"] = NUM_FAIL.get("n", 0) + 1
        fmapi.log({"type": "alert", "text": f"Номера НЕ поданы: без номера сильные — {', '.join(left)}",
                   "detail": f"проверка перед Submit не прошла (попытка {NUM_FAIL['n']}); номера ставим списком «Pkd» в строке"})
        if NUM_FAIL["n"] < 3:
            return True
        fmapi.log({"type": "alert", "text": "Номера: третья неудача — подаём как есть, чтобы игра не встала",
                   "detail": f"без номера: {', '.join(left)} — разобрать способ отметки"})
    U.choose_modal("Submit Numbers", why="Номера: Submit Numbers")
    time.sleep(2)
    if "YES_NO_DIALOG" in U.current_dialogs():
        y = [b for b in U.buttons(["ACTION_BUTTON"]) if b.get("text") == "Yes" and U.action_fields(b["addr"], span=0xF0)]
        U.press_addr(y[0]["addr"], None, "Yes: подать номера") if y else M.get("/key", vk="0x0D")
        time.sleep(2)
    lost = _numbers_check()                       # Auto Number снимает номера «лишним» — после подачи ещё раз
    if lost:
        lost = __import__("numbers_audit").give(lost)
    fmapi.log({"type": "alert" if lost else "decision", "text": "Номера игроков розданы и поданы (Auto Number → Submit)",
               "detail": f"проверено по контрактам: у {NUMBER_TOP} сильнейших номера " + ("есть" if not lost else "нет: " + ", ".join(lost))})
    return True


def to_numbers():
    """«Squad numbers will have to be given … Proceed to squad number selection?» → Yes (27.05.2006: у кнопки два события, tspb и cfts,
    нажатие первого ничего не делало, прогон встал) → Enter, он и есть «Yes» по умолчанию."""
    if "YES_NO_DIALOG" not in U.current_dialogs() or not any("squad number selection" in t[3] for t in U.screen_texts(("TEXT",))):
        return False
    M.get("/key", vk="0x0D")
    for _ in range(12):
        time.sleep(0.5)
        if "YES_NO_DIALOG" not in U.current_dialogs():
            fmapi.log({"type": "action", "text": "Номера: переходим к раздаче"})
            time.sleep(1.5)
            return True
    return False


def go_to_match(timeout=20.0, numbers=0):
    if not pending_confirm():                             # иначе предупреждение уже открыто — только подтвердить
        addr = _text_button("Go To Match")
        if not addr:
            raise RuntimeError("нет кнопки «Go To Match» (не день матча?)")
        fmapi.log({"type": "action", "text": "Go To Match"})
        U.press_addr(addr, None, "Go To Match")
    for _ in range(6):                                    # 15.12: предупреждение о легионерах не подтверждать — вернуть состав
        if U.current_dialogs():
            break
        time.sleep(0.5)
    if U.current_dialogs():
        txt = " ".join(t[3] for t in U.screen_texts(("TEXT",)))
        if "foreign player" in txt:
            no = [b for b in U.buttons(["ACTION_BUTTON"]) if b.get("text") == "No" and b["abs"] != (0, 0)]
            if no:
                U.press_addr(no[0]["addr"], "Предупреждение о легионерах → No")
            else:
                M.get("/key", vk="0x0D")
            time.sleep(1.5)
            raise RuntimeError("foreign players: " + txt[:300])
    warn = _confirm_yes()
    to_numbers()
    if warn:
        fmapi.log({"type": "action", "text": "Подтверждено предупреждение перед матчем", "detail": warn})
    t0 = time.time()
    while time.time() - t0 < timeout:
        if "MATCH_SCREEN" in U.current_screens() or "TACTIC_SCREEN" in U.current_screens():
            return U.current_screens()
        if time.time() - t0 > 2 and not U.current_dialogs() and any("Squad Numbers Assigned" in t[3] for t in U.screen_texts(("TEXT",))):
            break                                     # экран номеров уже открыт — 20 с ждать нечего
        time.sleep(0.5)
    if submit_numbers_if_needed():                # экран номеров вместо матча — раздать, подать, повторить
        time.sleep(2)
        if "MATCH_SCREEN" in U.current_screens() or "TACTIC_SCREEN" in U.current_screens():
            return U.current_screens()            # 03.06: после подачи номеров игра сама вошла в матч
        if numbers >= 2:                          # 14.04.2007: номера подавались по кругу без предела
            raise RuntimeError("номера поданы три раза, а матч не открывается")
        return go_to_match(timeout, numbers + 1)
    raise RuntimeError(f"матч не открылся: {U.current_screens()} {U.current_dialogs()}")


GMP_VT = 0x012C036C        # GAME_MATCH_PLAYER (23 на команду, шаг 0x10C0)
GMP_MATCH, GMP_TEAM, GMP_PLAYER = 0x64, 0x68, 0x86C   # GAME_MATCH, GAME_MATCH_TEAM, ACTUAL_PLAYER
GMP_SLOT = 0x914           # byte: слот 0..10 схема (на поле), 11+ запасные — проверено на 2 прогонах

GMT_TEAM = 0x59C           # GAME_MATCH_TEAM -> TEAM


GMP_ONPITCH = 0x46         # s16: 0 = на поле, -1 = нет (верно до матча и после замены; +0xBF2 = 1 на поле — сверка)


def match_players(team):
    """Игроки команды team в живом матче: [(имя, на_поле, слот_заявки)] — из объектов матча, не из экрана.
    В памяти бывает несколько «живых» GAME_MATCH (+0x08 != 0) и объекты MATCH прошлых матчей: берётся GAME_MATCH,
    у которого на поле ровно 11 (по +0x46), иначе — с наибольшим числом на поле."""
    import collections
    names = {p + 0xD4: M.person_name(p) for p in M.team_players(team)}
    groups = collections.defaultdict(list)
    for o in M.objects("GAME_MATCH_PLAYER", all=1)[0]:
        if M.u32(o) != GMP_VT:
            continue
        gmt = M.u32(o + GMP_TEAM)
        if not gmt or M.u32(gmt + GMT_TEAM) != team:
            continue
        gm = M.u32(o + GMP_MATCH)
        ap = M.u32(o + GMP_PLAYER)
        if not ap or M.rtti(gm) != ".?AVGAME_MATCH@@" or not M.u32(gm + 0x08):
            continue
        on = struct.unpack("<h", M.mem(o + GMP_ONPITCH, 2))[0] == 0
        groups[gm].append((names.get(ap, hex(ap)), on, M.mem(o + GMP_SLOT, 1)[0]))
    if not groups:
        return []
    best = sorted(groups.values(), key=lambda g: (sum(1 for x in g if x[1]) != 11, -sum(1 for x in g if x[1])))[0]
    return sorted(best, key=lambda x: x[2])


def check_eleven(team, wait=6):
    """(сколько на поле, кто, запасные). 20.09.2006: спросили раньше, чем игра расставила состав — «на поле 10», прогон прервался → ждём до wait с."""
    t0 = time.time()
    pl = match_players(team)
    while sum(bool(f) for _, f, _ in pl) != 11 and time.time() - t0 < wait:
        time.sleep(0.4)
        pl = match_players(team)
    on = [n for n, f, _ in pl if f]
    return len(on), on, [n for n, f, _ in pl if not f]


def pre_kickoff_injuries(team):
    """До стартового свистка (00:00, экран тактики): игрок основы с флагом +0x46 = −1 в живом матче — травмирован
    (13.05 Любчук, 03.06 Козеко/Котюк: после старта игра требовала замен). Меняем местами с лучшим по роли запасным прямо
    в сессии (слоты записей игроков, без записи замены — правка состава до матча) → применить. Возвращает [(вышел, вошёл)]."""
    import os
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "engine"))
    import rating as R
    pl = match_players(team)                       # [(имя, на_поле, индекс заявки)]
    ses = _tactic_session(wait=5)
    slot_of = {k: M.mem(ses + 0x6DC + k * 0x68 + 2, 1)[0] for _, _, k in pl}
    hurt = [(n, k) for n, on, k in pl if slot_of.get(k, 0xFF) < 11 and not on]
    if not hurt:
        return []
    # 28.10: флаг −1 у Богуша оказался ложным (сыграл весь матч) — травма только та, что держится на трёх чтениях подряд
    for _ in range(2):
        time.sleep(1.5)
        off = {k for _, on, k in match_players(team) if not on}
        hurt = [(n, k) for n, k in hurt if k in off]
    if not hurt:
        fmapi.log({"type": "system", "text": "До старта: флаг травмы пропал сам, состав не трогаем"})
        return []
    # 27.06.2007 (пользователь): правка состава до свистка на игру не действует — отмеченный
    # выходил всегда (Богуш, Кокшаров — весь матч, Пинто здоров), а роли уходили не тому. Травму, если она есть, игра покажет сама
    fmapi.log({"type": "system", "text": "До старта: у игры отметка «не на поле», состав не трогаем", "detail": ", ".join(n for n, _ in hurt)})
    return []


def session_eleven():
    """Сколько игроков стоит на позициях 0..10 в сессии тактики (до старта надёжнее флага +0x46: 13.05 Любчук, 03.06
    Козеко — флаг −1 до начала матча, хотя игрок в составе)."""
    try:
        s = _tactic_session(wait=5)
    except Exception:
        return None
    return sum(1 for i in range(18) if M.mem(s + 0x6DC + i * 0x68 + 2, 1)[0] < 11)


if __name__ == "__main__":
    if sys.argv[1:] == ["go"]:
        print(go_to_match())
    elif sys.argv[1:] == ["start"]:
        start_match()
    elif sys.argv[1:] == ["fast"]:
        print("режим показа:", fast())
    elif sys.argv[1:] == ["resume"]:
        resume()
    elif sys.argv[1:] == ["run"]:
        res = run_to_end(on_tick=lambda b: print(b, flush=True))
        print("итог:", res)
        fmapi.log({"type": "result", "text": f"Матч окончен: {res[0][0]} {res[0][2]}:{res[0][3]} {res[0][1]}"})
    elif sys.argv[1:] == ["board"]:
        print(scoreboard())
    elif sys.argv[1:] == ["check"]:
        sys.path.insert(0, __import__("os").path.dirname(__import__("os").path.abspath(__file__)))
        import lineup as L
        n, on, bench = check_eleven(L.first_team())
        print("на поле:", n, on)
        print("запасные:", bench)
        fmapi.log({"type": "check", "text": f"Матч: на поле {n} (данные GAME_MATCH_PLAYER)", "detail": ", ".join(on)})
    else:
        print(__doc__)
