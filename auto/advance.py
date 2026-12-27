"""Продвижение игры и сохранение — только через API (события игры), без мыши и скриншотов.

  python -I advance.py continue [--days N]     — нажимать Continue, пока дата не сдвинется на N дней (по умолч. 1)
  python -I advance.py load-last               — из главного меню загрузить последний сейв («Load Last Game»)
  python -I advance.py save "Baranovichi API"  — сохранить игру под именем (через меню/диалог)

День матча (есть кнопка «Go To Match»): Continue не жмётся, вместо этого match_day():
состав (lineup.py, командами игры; пока из lineup_current.json — потом решение движка) → «Go To Match»
(match.py) → проверка по данным матча, что на поле 11; иначе стоп с ошибкой (не выходить неполным составом).

Continue = TEXT_BUTTON «Continue» (событие 'CONT' экрану). Первое Continue новой игры открывает
FILE_SELECT_DIALOG «Where would you like to save the game?»: имя вводится символами в EDIT_BOX
(текст проверяется по памяти, встроенная строка EDIT_BOX+0xC0), затем «Save» (событие 'slct').
Сохранения пишутся в общую папку games — имя должно быть новым, чтобы не перезаписать настоящие сейвы.
"""
import json
import re
import struct
import sys
import time
from datetime import date, timedelta
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "fmhook"))
sys.path.insert(0, str(HERE))
sys.path.insert(1, str(HERE.parent / "engine"))   # 15.12: match_report/diagnose — до первого refresh_engine
import fmapi  # noqa: E402
import fmmem as M  # noqa: E402
import fmui as U  # noqa: E402

CURRENT_DATE = 0x016325B4
PROTECTED = {"Baranovichi Vysshaya", "Baranovichi VysshayaV2", "Baranovichi VysshayaV3", "Baranovichi Claude",
             "Baranovichi Champions", "Baranovichi ChampionsV2"}   # настоящие сейвы пользователя — не перезаписывать


def game_date():
    v = M.u32(CURRENT_DATE)
    return date(v >> 16, 1, 1) + timedelta(days=v & 0xFFFF)


def handle_save_dialog(name):
    if "FILE_SELECT_DIALOG" not in U.current_dialogs():
        return False
    if name in PROTECTED:
        raise RuntimeError(f"«{name}» — настоящий сейв пользователя, перезапись запрещена")
    for _ in range(30):                               # 11.10.2007: за 6 с окно не успело → ждём до 15; 10.08.2007: окно уже есть, а поле имени ещё нет → IndexError
        inside = set(U.tree(U.screen_root()[1]))      # 17.08.2007: первым нашлось чужое поле («first») → только поле самого окна сохранения
        boxes = [b for b in U.buttons(["EDIT_BOX"]) if b["addr"] in inside]
        if boxes and U.screen_root()[0] == "FILE_SELECT_DIALOG":
            break
        time.sleep(0.5)
    if not boxes or U.screen_root()[0] != "FILE_SELECT_DIALOG":
        raise RuntimeError("в окне сохранения нет поля имени")
    time.sleep(1.2)                                   # 17.08.2006: окно теперь находим сразу, а поле ещё не готово принимать буквы → сейв пропал
    for _ in range(6):
        inside = set(U.tree(U.screen_root()[1]))      # поле за это время могли пересоздать — берём живое
        boxes = [b for b in U.buttons(["EDIT_BOX"]) if b["addr"] in inside] or boxes
        eb = boxes[0]["addr"]
        now = M.fm_string(eb + 0xC0) or ""
        if now == name:                               # 24.08.2006: игра сама подставляет прошлое имя — печатать поверх нельзя (сейв пропал)
            break
        for _ in range(len(now) + 2 if now else 0):
            M.get("/key", vk="0x08")                  # стереть прежнее, потом набрать
        time.sleep(0.4)
        M.get("/type", text=name)                     # 02.08.2007: поле приняло только « API» — первые буквы терялись → повтор
        time.sleep(0.8)
    if M.fm_string(eb + 0xC0) != name:
        raise RuntimeError(f"имя файла не встало: «{M.fm_string(eb + 0xC0)}»")
    # 19.12.2026: 16.07.2012 U.press("Save") нажал пункт меню «Save» (событие itsl), а не кнопку окна — окно висело, сейв пропал
    # (остался только «prev»). Жмём кнопку «Save» внутри окна выбора файла
    inside = set(U.tree(U.screen_root()[1]))
    sv = [b for b in U.buttons(["ACTION_BUTTON"]) if b.get("text") == "Save" and b["addr"] in inside and b["abs"] != (0, 0)]
    if sv:
        U.press_addr(sv[0]["addr"], None, f"Сохранение игры как «{name}»")
    else:
        U.press("Save", f"Сохранение игры как «{name}»")
    t0 = time.time()
    # 15.12 (пользователь): вопрос (YES_NO) открывается
    # ПОВЕРХ окна выбора файла → ждали закрытия FILE_SELECT_DIALOG 120 с, и только потом save_game жал Yes (сейв ~2.5 мин).
    while "FILE_SELECT_DIALOG" in U.current_dialogs() and "YES_NO_DIALOG" not in U.current_dialogs() \
            and time.time() - t0 < 120:
        time.sleep(0.3)
    if "YES_NO_DIALOG" in U.current_dialogs():        # 06.03.2006: первое сохранение новой игры просит сама игра, а файл старой карьеры уже есть → вопрос висел
        txt = " ".join(t[3] for t in U.screen_texts(("TEXT",)) if "?" in t[3])
        y = [b for b in U.buttons(["ACTION_BUTTON"]) if b.get("text") == "Yes" and b["abs"] != (0, 0)]
        if "already exists" in txt and name in txt and len(y) == 1:
            U.press_addr(y[0]["addr"], None, f"Yes: перезаписать рабочий сейв «{name}»")
            time.sleep(1)
    return True


SAVE_AS = 0x004F0190   # «Save As»: диалог «Where would you like to save the game» (cdecl, без аргументов), найдено 14.12


SAVES = (Path(__import__("os").environ.get("FM2007_DIR", r"C:\fm2007_mod")) / r"userdata\Sports Interactive\Football Manager 2007\games")   # 15.12: локально (хук 0.7.7), не OneDrive


SAVE_FLAGS = ((0x1839EC0, lambda v: v != 0), (0x161C885, lambda v: v not in (1, 2)), (0x1620E70, lambda v: v != 1), (0x1620E60, lambda v: v != 0))


def can_save(wait=0):
    """Разрешает ли игра сохраняться сейчас: те же четыре флага, что проверяет сама 0x4F0190. 13, 16 и 23.06.2007 сразу после матча было нельзя —
    окно не открывалось, и неделя игры оставалась без сейва."""
    t0 = time.time()
    while True:
        bad = [f"{a:#x}={M.mem(a, 1)[0]}" for a, ok in SAVE_FLAGS if not ok(M.mem(a, 1)[0])]
        if not bad or time.time() - t0 > wait:
            return not bad, ", ".join(bad)
        time.sleep(0.5)


def save_game(name="Baranovichi Fair", timeout=420):      # 18.03.2007: 194 с при занятой игре
    """Сохранение тестового сейва без мыши: 0x4F0190 → FILE_SELECT_DIALOG (имя, Save) → «already exists … replace?» Yes.
    Только тестовый сейв: имена из PROTECTED запрещены. После падения 14.12 (потерян месяц) — после каждого матча."""
    if name in PROTECTED:
        raise RuntimeError(f"«{name}» — настоящий сейв пользователя")
    # 15.12 (пользователь): сейвы локально (хук 0.7.7 → userdata), перезаписывать, не плодить; → перед сохранением текущий файл становится «<имя> prev.fm» (одна копия назад).
    ok, bad = can_save(wait=3)
    if not ok:
        raise RuntimeError(f"игра сейчас не даёт сохраняться ({bad})")
    f0 = SAVES / f"{name}.fm"
    prev = SAVES / f"{name} prev.fm"
    if f0.exists():
        # 20.12.2026: было rename (f0 → prev) — прогон остановили между переименованием и записью (25.10.2013), рабочего сейва не стало:
        # при падении игры присмотру нечего было бы загружать. Теперь копия: основной файл есть всегда, игра перезапишет его сама («replace?»)
        try:
            import shutil
            shutil.copy2(f0, prev)
        except OSError as e:
            fmapi.log({"type": "alert", "text": "Сохранение: прошлый сейв не отложен", "detail": str(e)})
    t0 = time.time()
    for n in range(4):                                # 13 и 16.06.2007: с экрана после матча окно не открылось, игра осталась без сейва на неделю → повторяем
        M.get("/call", fn=hex(SAVE_AS), conv="cdecl", args="")
        t1 = time.time()
        while "FILE_SELECT_DIALOG" not in U.current_dialogs() and time.time() - t1 < 6:
            time.sleep(0.3)
        if "FILE_SELECT_DIALOG" in U.current_dialogs():
            break
        fmapi.log({"type": "system", "text": f"Сохранение: окно не открылось, попытка {n + 1}", "detail": f"экраны {U.current_screens()}, окна {U.current_dialogs()}"})
        if n:                                         # со второй попытки — с другого экрана
            U.open_menu_link("Manager", "News")
            time.sleep(1.5)
    if not handle_save_dialog(name):
        if prev.exists() and not f0.exists():         # не сохранились — рабочий сейв возвращаем на место
            __import__("shutil").copy2(prev, f0)
        raise RuntimeError("диалог сохранения не открылся")
    if "YES_NO_DIALOG" in U.current_dialogs():
        txt = " ".join(t[3] for t in U.screen_texts(("TEXT",)) if "?" in t[3])
        if "already exists" in txt and name in txt:
            y = [b for b in U.buttons(["ACTION_BUTTON"]) if b.get("text") == "Yes" and b["abs"] != (0, 0)]
            U.press_addr(y[0]["addr"], None, f"Yes: перезаписать тестовый сейв «{name}»") if y else M.get("/key", vk="0x0D")
    while U.current_dialogs() and time.time() - t0 < timeout:
        time.sleep(1)
    # 14.12: перезапуск игры сразу после «Yes» оставил только «(Backup)» — основной файл не успел записаться.
    # Ждём, пока файл появится, станет новее старта сохранения и его размер перестанет меняться.
    f = SAVES / f"{name}.fm"
    last, stable = -1, 0
    while time.time() - t0 < timeout:
        try:
            st = f.stat()
            ok_time = st.st_mtime >= t0 - 2
            if ok_time and st.st_size == last and st.st_size > 0:
                stable += 1
                if stable >= 3:
                    break
            else:
                stable = 0
            last = st.st_size
        except OSError:
            pass
        time.sleep(1)
    else:
        fmapi.log({"type": "alert", "text": f"Сохранение «{name}» не подтвердилось за {timeout} с (файл не готов)"})
        return False
    fmapi.log({"type": "system", "text": f"Игра сохранена: «{name}» ({game_date()}), файл {round(last / 1e6)} МБ, "
                                         f"{round(time.time() - t0)} с"})
    return True


def _recruit(d):
    """Набор тренеров: раз в 3 дня, а если в прошлый раз предложений не было — раз в 7 (04.11: по 30–45 с впустую)."""
    last = _LAST_REFRESH.get("recruit")
    gap = 7 if _LAST_REFRESH.get("recruit_empty") else 3
    if gap == 7:                                       # 24.02.2008: 33 с за заход, шесть раз подряд «0» при сильном штабе → нет слабых мест — раз в три недели
        try:
            import coach_search as C
            rs = [r for _, _, r in C.ours()]
            gap = 21 if min(C.effs(rs, C.assign(rs)[1])) >= C.WEAK else 7
        except Exception:
            pass
    if last and (d - last).days < gap:
        return
    done = __import__("coach_search").recruit(5)
    _LAST_REFRESH["recruit"], _LAST_REFRESH["recruit_empty"] = d, not done


def press_continue():
    b = [x for x in U.buttons(["TEXT_BUTTON"]) if x["text"] == "Continue"]
    if not b:
        return False
    if U.shown_screen()[0] == "MATCH_SCREEN":     # 25.07.2012: после матча Continue возвращал на разговор с командой без конца
        try:
            import match as MA
            if MA.trapped() and MA.unwind():
                b = [x for x in U.buttons(["TEXT_BUTTON"]) if x["text"] == "Continue"] or b
        except Exception as e:
            fmapi.log({"type": "alert", "text": "Выход из матча: история экранов не прочитана", "detail": repr(e)[:150]})
    U.press_addr(b[0]["addr"], "Continue", "Continue")
    return True


LINEUP_CFG = HERE / "lineup_current.json"


_MD_MISS = {"d": None, "n": 0}


def _fixture_today():
    """Наш официальный или товарищеский матч сегодня по календарю и ещё не сыгран (счёта нет)."""
    try:
        import fixtures as FX
        d = str(game_date())
        return any(str(x["date"]) == d and x.get("score") is None for x in FX.fixtures())
    except Exception:
        return False


def is_match_day():
    return any(b.get("text") == "Go To Match" for b in U.buttons(["TEXT_BUTTON"]))   # только TEXT_BUTTON: в 3 раза быстрее


_GO = {"d": None, "seen": None}


def _go_ready(day):
    """Готов ли выход на матч — последняя проверка перед Continue. 08.04.2012 (и 5 раз раньше, всегда сразу после долгих работ дня): кнопки ещё не
    было, а через 2 с Continue открыл «Proceed to match?». Раз в день матча ждём её до 2 с, не веря памяти об окнах (BRIEF), и запоминаем,
    какие кнопки видели, — если тревога повторится, причина будет в её тексте."""
    U.BRIEF[0], was = False, U.BRIEF[0]
    try:
        if is_match_day():
            return True
        if _GO["d"] == str(day) or not _fixture_today():
            return False
        _GO["d"], t0 = str(day), time.time()
        while time.time() - t0 < 2:
            time.sleep(0.3)
            if is_match_day():
                fmapi.log({"type": "system", "text": "Кнопка «Go To Match» появилась позже — готовим день матча", "detail": f"через {time.time() - t0:.1f} с"})
                return True
        _GO["seen"] = f"{U.shown_screen()[0]}: " + ", ".join(sorted({b.get("text") or "" for b in U.buttons(["TEXT_BUTTON"]) if b["abs"] != (0, 0)}))[:200]
        return False
    finally:
        U.BRIEF[0] = was


LINEUP_DAY = {"d": None}         # 20.12.2026: день, когда match_day выбрал состав


def match_day(cfg_path=LINEUP_CFG):
    """Состав → выход на матч → проверка 11 по данным матча. Возвращает (на поле, запасные)."""
    import json
    import lineup as L
    import match as MA
    sys.path.insert(0, str(HERE.parent / "engine"))
    import rating as R
    team = L.first_team()
    MA.USER_TACTIC.clear()
    try:
        import match_report
        match_report.before()                     # сезонная статистика до матча → оценки за матч после
    except Exception as e:
        fmapi.log({"type": "alert", "text": "Статистика до матча не снята", "detail": str(e)})
    unav_path = HERE.parent / "data" / "unavailable.json"
    raw = json.load(open(unav_path, encoding="utf-8")) if unav_path.exists() else {}
    today = game_date()
    # 18.12.2026 (пользователь) — про один турнир (кубок, еврокубок), а держали
    # 30 дней на все матчи → 01.04.2011 в лиге не было Баки и Ваккерано. Теперь — только в тот же день (игра скажет снова перед матчем)
    keep = {"травма": 5, "дисквалификация": 5, "не заявлен на турнир": 1, "вызван в сборную": 21}     # 27.07.2011: Мьо Зо Тун в сборной и 13.07, и 27.07 — турниры сборных длиннее 10 дней     # дней держать без перепроверки игрой
    unav, keep_all = {}, {}
    try:
        import fixtures as FX
        comp_now = next((x["comp"] for x in FX.fixtures() if x["date"] == str(today)), None)
    except Exception:
        comp_now = None
    for n, v in raw.items():
        v = v if isinstance(v, list) else [v, str(today)]
        kind, d, comp = v[0], v[1], (v[2] if len(v) > 2 else None)
        days = (today - date.fromisoformat(d)).days
        # 20.07.2011 (пользователь) на еврокубок держим весь этап (до новой заявки,
        # EURO_REG дней) и только для матчей этого турнира; для других турниров — как раньше, день
        if kind == "не заявлен на турнир" and comp and "EUR" in comp:
            if 0 <= days < EURO_REG:
                keep_all[n] = v
                if comp == comp_now:
                    unav[n] = v
            continue
        # 22.12.2026 (пользователь — 11.08.2016 Кубок УЕФА, Брондбю: Герра и Фигероа по письму
        # (в состав не ставим от даты письма), а окно их сборных — позже; в воротах вышел четвёртый вратарь Жук). Письмо говорит, ЧТО вызван,
        # а не КОГДА уехал. Когда — по окнам сборной в памяти (national_away, ниже): письмо само игрока не снимает, если окно читается
        if kind == "вызван в сборную" and _na_readable(n):
            continue
        if kind == "вызван в сборную":
            if comp and len(str(comp)) == 10 and str(comp)[4] == "-":
                if 0 <= days and str(today) <= str(comp):
                    unav[n] = v
            elif 0 <= days < 10:
                unav[n] = v
            continue
        # 14.12: запись «из будущего» (дата > сегодня — осталась от ветки до перезагрузки сейва) — недействительна
        if 0 <= days < keep.get(kind, 5):
            unav[n] = v
    try:                                          # 03.11.2007 (пользователь): забаненного видно заранее — не выходить на матч ради отказа игры
        import bans
        import fixtures as FX
        now = next((x for x in FX.fixtures() if x["date"] == str(today)), None)
        if not now or "FRIENDLY" not in now["comp"]:
            out = bans.ours(R.squad(mode="fast")[1])
            unav = {n: v for n, v in unav.items() if v[0] not in ("дисквалификация", "недоступен") or n in out or v[1] == str(today)}      # отбыл — снова в строю
            unav.update({n: ["дисквалификация", str(today)] for n in out})
            if out:
                fmapi.log({"type": "check", "text": "Дисквалифицированы: " + ", ".join(f"{n} (ещё {k})" for n, k in out.items()), "detail": "учтено до выбора состава"})
    except Exception as e:
        fmapi.log({"type": "alert", "text": "Дисквалификации не прочитаны", "detail": repr(e)[:150]})
    now_eu = None
    try:                                          # 22.12.2026 (пользователь): еврокубковый матч — незаявленных
        import fixtures as _FX                    # видно в памяти (заявка = запись TEAM, тип 0x19/0x1A у игрока); раньше узнавали из окна игры
        import squad_register as _SQ              # при выходе на матч и пересобирали состав
        now_eu = next((x for x in _FX.fixtures() if x["date"] == str(today) and "EUR" in str(x["comp"])), None)
        if now_eu:
            all_eu = R.squad(mode="fast", reserves=True)[1]
            in_eu = _SQ.entered(all_eu)
            out_eu = [q["name"] for q in all_eu if q["name"] not in in_eu]
            # 26.06.2009: Тамир и Азовский заявлены 23.06, а пометка «не заявлен» с прошлого матча (19.06, старая заявка) осталась —
            # в центр защиты вышел полузащитник. Читаются записи заявки (кто-то заявлен) — верим только им
            pool = [q["name"] for q in R.squad(mode="fast", reserves=True)[1]]
            if len(out_eu) < len(pool):
                back = [n for n, v in unav.items() if v[0] == "не заявлен на турнир" and n in pool and n not in out_eu]
                for n in back:
                    unav.pop(n, None)
                    keep_all.pop(n, None)
                if back:
                    fmapi.log({"type": "check", "text": "Снова заявлены: " + ", ".join(back), "detail": "старая пометка снята: по памяти они в новой заявке"})
            for n in out_eu:
                unav[n] = ["не заявлен на турнир", str(today), now_eu["comp"]]
            if out_eu:
                fmapi.log({"type": "check", "text": f"Не заявлены на {now_eu['comp']}: " + ", ".join(out_eu), "detail": "по записям заявки в памяти; учтено до выбора состава"})
    except Exception as e:
        fmapi.log({"type": "alert", "text": "Заявка на еврокубок по памяти не прочитана", "detail": repr(e)[:150]})
    try:                                          # 22.12.2026: сборная по календарю сборной в памяти (engine/national_away.py) — без письма и без окна игры
        import national_away as NA
        away = NA.away_list(R.squad(mode="fast", reserves=True)[1], today)
        for n, until in away.items():
            unav[n] = ["вызван в сборную", str(today), until]
        if away:
            fmapi.log({"type": "check", "text": "В сборной сегодня: " + ", ".join(f"{n} (до {u})" for n, u in away.items()), "detail": "окна матчей сборной из памяти; учтено до выбора состава"})
    except Exception as e:
        fmapi.log({"type": "alert", "text": "Сборные по календарю не прочитаны", "detail": repr(e)[:150]})
    if {**keep_all, **unav} != raw:                               # 02.05.2007: старые записи (октябрь 2006) лежали в файле, и наш уровень для выбора тактики считали без троих игроков
        json.dump({**keep_all, **unav}, open(unav_path, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    try:                                          # 16.12.2010 (пользователь): каждый матч еврокубков — разбор заявки по каждому игроку
        if now_eu:
            __import__("euro_review").snapshot(today, now_eu["comp"], unav)
    except Exception as e:
        fmapi.log({"type": "alert", "text": "Снимок заявки перед матчем не снят", "detail": repr(e)[:150]})
    try:
        _keeper_guard(unav)
    except Exception as e:
        fmapi.log({"type": "alert", "text": "Проверка вратаря не выполнена", "detail": repr(e)[:150]})
    for attempt in range(6):
        # состав — решение движка перед каждым матчем (а не раз в прогон), без недоступных
        _, pl = R.squad()
        R.TRIAL_DUAL = R.dual()["counts_as"] == "unknown"      # опыт: двойное гражданство = свой? (ответит сама игра)
        try:                                      # товарищеский в перерыве: практику получают запасные
            import fixtures as FX
            now = next((x for x in FX.fixtures() if x["date"] == str(today)), None)
            # 10.04.2010: в марте основа с практикой 100 % играла все товарищеские (21, 25, 29.03) — к апрелю травмы у Османи, Галана, Карчавы. Правило
            # было только с апреля → круглый год; последний матч перед официальным — всем, у кого меньше LAST_SHARP
            R.FRIENDLY["on"] = bool(now and "FRIENDLY" in now["comp"])
            real = min((x["date"] for x in FX.fixtures() if x["date"] > str(today) and "FRIENDLY" not in x["comp"]), default=None)
            R.FRIENDLY["need"] = LAST_SHARP if real and (date.fromisoformat(real) - today).days <= LAST_DAYS else R.RUSTY
        except Exception as e:
            fmapi.log({"type": "alert", "text": "Вид матча не определён", "detail": repr(e)[:150]})
        try:
            rest = {}
            REST["later"] = set()
            try:                                      # 18.12.2026 (пользователь
                rest = euro_rest(pl, unav, today)
            except Exception as e:
                fmapi.log({"type": "alert", "text": "Ротация к еврокубку не посчитана", "detail": repr(e)[:150]})
            try:
                rest = {**rest, **title_rest(pl, unav, today)}
            except Exception as e:
                fmapi.log({"type": "alert", "text": "Ротация к матчу за титул не посчитана", "detail": repr(e)[:150]})
            try:                                      # 18.07.2010: Glentoran 5:0 дома — в ответном матче рисковать сильнейшими незачем
                rest = {**rest, **lead_rest(pl, unav, rest, today)}
            except Exception as e:
                fmapi.log({"type": "alert", "text": "Ротация в решённой паре не посчитана", "detail": repr(e)[:150]})
            try:                                      # 09.08.2009: Кубок, соперник вдвое слабее — играла вся основа между двумя матчами с Килмарноком
                rest = {**rest, **easy_rest(pl, unav, rest, today)}
            except Exception as e:
                fmapi.log({"type": "alert", "text": "Ротация против слабого не посчитана", "detail": repr(e)[:150]})
            __import__("safe_json").dump({"date": str(today), "rest": rest}, HERE.parent / "data" / "rest_day.json")      # для разбора еврокубкового матча: отдых — не ошибка
            xi, subs = R.pick_442(pl, exclude=list(unav.keys()) + list(rest))
            # 29.10.2009, Benfica: четверо отдыхали, и на скамейке остался один вратарь — травма оставила бы нас вдесятером.
            # Пустые места запаса — отдыхающим: выходят только вместо травмированного (match.spared)
            spared = sorted((p for p in pl if p["name"] in rest and p["name"] not in unav and not p.get("injured")), key=lambda p: -(p.get("ca") or 0))[:max(0, R.SUBS - len(subs))]
            subs = list(subs) + spared
        finally:
            R.FRIENDLY["on"] = False
        try:                                      # роли форвардов в тактиках v2: слот 9 — «столб», 10 — «бегун»
            import tac_build
            xi = list(xi)
            xi[9], xi[10] = tac_build.order_forwards(xi[9], xi[10])
        except Exception as e:
            fmapi.log({"type": "alert", "text": "Роли форвардов не расставлены", "detail": str(e)[:150]})
        # 21.12.2026 (Нафтан 1:5, в воротах полевой с силой 0,6): любое место XI, где сила игрока в роли ниже SLOT_MIN, — ищем в дубле
        # того, кто на этой роли сильнее, поднимаем в основу и выбираем состав заново (один подъём за попытку)
        # 21.12.2026: страховочная проверка (не замена причине): место XI с силой в роли ниже SLOT_MIN — тревога, чтобы такое не прошло молча
        weak = [(R.SLOTS_442[i], q["name"], round((q.get("scores") or {}).get(R.SLOTS_442[i], 0), 1)) for i, q in enumerate(xi)
                if (q.get("scores") or {}).get(R.SLOTS_442[i], 0) < SLOT_MIN]
        if weak:
            # 16.09.2006: ML Брещенко травмирован, вышел запасной — это нехватка запаса (разбирает поиск в окно), а не сбой выбора состава
            in_xi = {id(q) for q in xi}
            out_by = {sl: next((q["name"] for q in pl if id(q) not in in_xi and q.get("injured") and (q.get("scores") or {}).get(sl, 0) >= SLOT_MIN), None) for sl, _, _ in weak}
            fmapi.log({"type": "review" if all(out_by.values()) else "alert", "text": f"Слабое место в составе: {weak}", "detail": ("травмированы: " + ", ".join(sorted({v for v in out_by.values() if v})) + " | " if any(out_by.values()) else "") + "план основы не обеспечил игрока на роль — разобрать причину"})
        squad_foreign = sum(1 for p in xi + subs if p.get("nation") not in (None, R.HOME_NATION))   # по первому гражданству
        R.TRIAL_DUAL = False
        cfg = {"xi": [p["name"] for p in xi], "subs": [p["name"] for p in subs], "spared": [p["name"] for p in spared],
               "if_behind": [p["name"] for p in spared if p["name"] not in REST["later"]], "date": str(today)}
        __import__("safe_json").dump(cfg, cfg_path)
        try:                                  # 15.12: причины выбора (сила × физ/мораль/форма) — в ленту решений
            fmapi.decision("Состав на матч: 4-4-2 по силе × состоянию", R.lineup_reasons(xi, subs, pl, {**unav, **{n: [w] for n, w in rest.items()}}),
                           inputs={"годных": len([p for p in pl if not p.get("injured") and (p.get("age") or 99) >= R.MIN_AGE]),
                                   "травмы": sum(1 for p in pl if p.get("injured")),
                                   "запасных": len(subs)},
                           alternatives=[{"option": p["name"].split()[-1] + " (запас)", "score": round(max(p["scores"].values()), 1),
                                          "chosen": False} for p in subs[:3]])
        except Exception:
            pass
        L.open_squad()
        rejected = L.set_lineup(team, cfg["xi"], cfg["subs"],
                                why="Состав на матч (движок)" + (f", без: {', '.join(unav)}" if unav else ""))
        if rejected:
            raise RuntimeError(f"игра не приняла часть состава: {rejected}")
        LINEUP_DAY["d"] = str(game_date())
        try:                                      # 15.12: тактика пользователя (.tac) вместо своих ползунков
            import user_tactics as UT
            import opponent
            b0 = MA.scoreboard()
            import fixtures as FX                 # 15.12: календарь прямо из памяти (кубок 05.07 не было в json)
            fx = FX.fixtures()
            f = next((x for x in fx if x["date"] == str(today)), None)
            opp, home = (f["opponent"], f["home"]) if f else (None, True)
            oca = opponent.team_ca(int(f["opp_team"], 16)) if f and f.get("opp_team") else opponent.their_ca(opp) if opp else 0
            dca = 100 * (opponent.our_ca() - oca) / max(oca, 1) if oca else 0
            UT.review()                           # v2 хуже порога → назад к тактикам пользователя
            plain, eff, why = UT.pick(home, dca), dca, f"{'дома' if home else 'в гостях'} против {opp}: разница CA {dca:+.1f}%"
            try:                                  # 12.11 (пользователь): готовимся к сопернику — поле и результаты, а не только уровень
                import prep
                UT.HOME_NOW["home"] = bool(home)
                plain, f, why = prep.prepare(opp, home, opponent.our_ca(), oca)
                eff = f["eff"]
                __import__("loss_review").remember(str(today), opp, home, f)
                fmapi.log({"type": "decision", "text": f"Подготовка к {opp}: {plain}", "detail": why})
            except Exception as e:
                fmapi.log({"type": "alert", "text": "Подготовка к сопернику не посчитана", "detail": repr(e)[:200]})
            name = UT.with_version(plain)
            try:                                  # 16.12: у соперника сильный край → наш защитник на этом краю не убегает вперёд
                import opp_scout
                import tac_flank
                sc = opp_scout.report(opp)
                if sc:
                    name, flank = tac_flank.choose(name, sc["zones"])
                    why += flank
            except Exception as e:
                fmapi.log({"type": "alert", "text": "Край соперника не оценён", "detail": repr(e)[:200]})
            UT.record(today, name, opp, home, dca)
            UT.apply(name, why=why)
            MA.save_user_tactic(name, today)
            # 21.12.2026 (разбор 2015): сюда шёл прогноз (20 × ожидаемая разница голов), а match_brain (FAVOURITE = 10, BOLD = −3), выбор
            # разговоров и in_match_plan читают BASE_DIFF["ca"] как перевес состава в % — на выезде мы «фаворит» были в 1 матче из 11 при
            # среднем перевесе 28 %, скрипт отступал при 0:0 и при 1:0 с 65′ (6 отступлений, 7 очков). Перевес — в %, прогноз — отдельно
            MA.BASE_DIFF["ca"] = dca
            MA.BASE_DIFF["eff"] = eff
        except Exception as e:
            fmapi.log({"type": "alert", "text": "Тактика пользователя не выставлена", "detail": str(e)[:200]})
        # 30.12.2008: письмо «Li Huajun has agreed to terminate his contract…» с кнопками ждало ответа — «Go To Match» не открывал матч,
        # 13 повторов «матч не открылся». Утром дня матча застревание не считается (_fixture_today), и разборщик писем не вызывался.
        # Письма с кнопками-ответами разбираем перед выходом на матч
        try:
            # 24.02.2009: то же самое, но открыто было другое письмо, и проверка кнопок на экране ничего не увидела → список обязательных
            # писем берём из памяти игры (inbox.waiting: красные), разбирает общий разборщик
            if any(w[0] == 0 for w in __import__("inbox").waiting(stuck=True)):
                __import__("inbox").sweep(stuck=True)
        except Exception as e:
            fmapi.log({"type": "alert", "text": "Письмо перед матчем не разобрано", "detail": repr(e)[:200]})
        try:
            MA.go_to_match()
            if R.dual()["counts_as"] == "unknown" and squad_foreign > R.max_foreign_now():
                R.set_dual("home")
                fmapi.log({"type": "check", "text": f"Двойное гражданство: игра приняла заявку с {squad_foreign} игроками не из Беларуси "
                           "по первому гражданству → такие игроки НЕ легионеры", "detail": str(R.dual()["players"])})
            break
        except RuntimeError as err:
            if str(err).startswith("foreign players: "):       # окно уже закрыто в go_to_match
                if R.dual()["counts_as"] != "unknown":
                    raise                                  # лимит нарушен и по прежнему правилу — разбираться, не зациклиться
                R.set_dual("foreign")
                fmapi.log({"type": "check", "text": "Двойное гражданство: игра отказала в заявке → считаются легионерами",
                           "detail": str(err)[:300]})
                continue
            msg = " ".join(t[3] for t in U.screen_texts(("TEXT",))) if U.current_dialogs() else ""
            if "foreign player" in msg and R.dual()["counts_as"] == "unknown":
                R.set_dual("foreign")
                fmapi.log({"type": "check", "text": "Двойное гражданство: игра отказала в заявке → считаются легионерами",
                           "detail": msg[:300]})
                M.get("/key", vk="0x0D")
                time.sleep(1.5)
                continue                          # состав пересоберётся по прежнему правилу
            if "OK_DIALOG" not in U.current_dialogs():
                raise
            new = L.unavailable() or {}           # список игры: травмы/дисквалификации
            # 26.03.2007: «Dmitriy Khlebosolov is away on international duty, and is unavailable» — в списке его нет, имя только в тексте окна
            # 13.07.2011 (ЛЧ): в одном окне и сборная, и «ineligible for this match» (не в заявке на турнир) — разбираем по предложениям
            for part in re.split(r"(?<=\.)\s+", msg):
                kind = "вызван в сборную" if "international" in part else "не заявлен на турнир" if "ineligible" in part or "registered" in part else "недоступен"
                new.update({p["name"]: kind for p in pl if p["name"] in part and p["name"] not in new})
            M.get("/key", vk="0x0D")
            time.sleep(1)
            if not new or set(new) <= set(unav.keys()):
                raise
            unav.update({k: [v, str(today)] + ([comp_now] if v == "не заявлен на турнир" and comp_now else []) for k, v in new.items()})
            json.dump({**keep_all, **unav}, open(unav_path, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
            fmapi.log({"type": "decision", "text": f"Недоступны: {', '.join(f'{k} ({v})' for k, v in new.items())}",
                       "detail": f"по проверке игры при выходе на матч; состав пересобран без них; окно игры: {msg[:300]}"})
    else:
        raise RuntimeError("не удалось выйти на матч за 6 попыток")
    for _ in range(4):                            # 13.05: сразу после выхода флаг +0x46 бывает переходным (−1 у игрока
        n, on, bench = MA.check_eleven(team, wait=3)      # основы, через секунды 0) — перепроверить до остановки
        if n == 11 or MA.session_eleven() == 11:          # 09.04.2007: отметка у одного ложная, в расстановке все 11 — ждали впустую 40 с
            break
        time.sleep(3)
    if n != 11 and MA.session_eleven() == 11:
        MA.pre_kickoff_injuries(team)             # только запись в журнал: до свистка игра состав уже не меняет (27.06.2007)
    elif n != 11:
        fmapi.log({"type": "alert", "text": f"СТОП: в данных матча на поле {n}, а не 11", "detail": ", ".join(on)})
        raise RuntimeError(f"на поле {n}: {on}")
    fmapi.log({"type": "check", "text": "Матч: на поле 11 (данные матча)", "detail": ", ".join(on)})
    if MA.USER_TACTIC.get("name"):                # 15.12: тактика пользователя уже выбрана — свои ползунки не ставим
        fmapi.log({"type": "decision", "text": f"Тактика матча: {MA.USER_TACTIC['name']} (пользователя)",
                   "detail": "ползунки движка отключены"})
        return on, bench
    try:                                          # тактика держится только в пределах матча — ставить перед каждым
        import tactics
        tactics.session(wait=15)                  # экран тактики создаёт сессию не сразу после выхода на матч
        b = MA.scoreboard()
        opp = (b[1] if b[0] == MA.OUR else b[0]) if b else None
        sys.path.insert(0, str(HERE.parent / "engine"))
        import opponent
        op = opponent.plan(opp) if opp else {"plan": tactics.ATTACKING, "flags": tactics.ATTACKING_FLAGS, "why": ["нет табло"]}
        MA.BASE_PLAN.clear()
        MA.BASE_PLAN.update(op["plan"])
        MA.BASE_DIFF["ca"] = (op.get("diff") or {}).get("ca", 0.0)
        tactics.set_team(op["plan"], why=f"Тактика под соперника ({opp}): " + "; ".join(op["why"]), apply=False)
        tactics.set_flags(op["flags"], why=f"Флажки под соперника ({opp})")
    except Exception as e:
        fmapi.log({"type": "alert", "text": "Тактика перед матчем не выставлена", "detail": str(e)})
    return on, bench                              # список недоступных хранится с датой (травма 5 дн., не заявлен 30 дн.)


# Известные диалоги: фрагмент текста → (кнопка, причина решения). Неизвестные — стоп с записью в журнал.
KNOWN_DIALOGS = [("You have not selected any outfield players", "OK", "состав ещё не выбран (прогон перезапустили в день матча) → дальше его выберет match_day"),
                 ("to be treated by the", "Yes", "травма: лечит наш физиотерапевт (14.04.2007 — прогон остановился на этом вопросе)"),
    ("Accept contract offer from FC Baranovichi", "Yes", "контракт менеджера: условия приняли, остался вопрос (31.08.2006 — кнопки без подписи)"),
    ("to a specialist?", "Yes", "травма: специалист (26.01.2007 — прогон остановился на этом вопросе)"),
    ("Submit the current set of squad numbers", "Yes", "номера игроков нужно подать до начала сезона"),
    ("You have made tactical changes", "Yes", "изменения тактики/состава сделаны движком — сохранить и вернуться в матч"),
]


MONTHS_EN = {m: i for i, m in enumerate(("January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"), 1)}


def answer_friendly():
    """Приглашение на товарищеский («… have challenged Baranovichi to a friendly match at X on Sunday 18th March 2007») держит Continue (05.02.2007).
    Соглашаемся вне сезона (нет матчей лиги в ±4 дня и другой игры в ±2 дня): физическая форма и деньги за билеты; иначе — отказ."""
    import re
    from datetime import date
    b = {x["text"]: x["addr"] for x in U.buttons(["ACTION_BUTTON"]) if x["abs"] != (0, 0) and x.get("text") in ("Accept Invitation", "Reject Invitation")}
    if len(b) != 2:
        return False
    tx = " ".join(t[3] for t in U.screen_texts(("TEXT",)) if "friendly" in t[3])
    m = re.search(r"on \w+ (\d+)\w\w (\w+) (\d{4})", tx)
    ok, why = True, "дата не прочитана"
    if m and m[2] in MONTHS_EN:
        d = date(int(m[3]), MONTHS_EN[m[2]], int(m[1]))
        try:
            sys.path.insert(0, str(HERE.parent / "engine"))
            import fixtures
            fx = [f for f in fixtures.fixtures() if not f.get("score")]
            near = [f for f in fx if abs((date.fromisoformat(f["date"]) - d).days) <= (2 if "FRIENDLY" in f["comp"] else 4)]
            # 02.03.2012: «Береза» позвала 05.02 на 06.03 — день был свободен, а жребий потом поставил «Палермо» на 08.03. Пока мы в еврокубке,
            # после последнего известного евроматча возможен следующий круг, дат которого ещё нет, → так далеко не соглашаемся
            euro = [f for f in fx if "EUR" in f["comp"]]
            if not near and euro and d > date.fromisoformat(max(f["date"] for f in euro)):
                near = [{"date": "после " + max(f["date"] for f in euro), "opponent": "возможен следующий круг еврокубка"}]
        except Exception as e:
            near, why = [], repr(e)[:80]
        ok, why = not near, (f"{d}: рядом " + ", ".join(f"{f['date']} {f['opponent']}" for f in near)) if near else f"{d}: день свободен, нужна форма"
    U.press_addr(b["Accept Invitation" if ok else "Reject Invitation"], None, "Товарищеский матч: " + ("согласие" if ok else "отказ"))
    time.sleep(2)
    fmapi.log({"type": "decision", "text": "Товарищеский матч: " + ("соглашаемся" if ok else "отказываемся"), "detail": f"{tx[:150]} | {why}"})
    return True


def accept_departure(texts):
    """«The loan move of Baranovichi's Pavel Pyuzyna to Kommunalnik Slonim can now be completed»: уход нашего игрока ждёт Accept
    (24.12.2007: прогон 9 минут жал Continue). Лишний или выставленный → Accept, нужный составу → Cancel."""
    import re
    tx = next((t for t in texts if "Baranovichi's" in t and ("can now be completed" in t or "is set to be completed" in t)), None)
    # 03.07.2009: «The transfer of Baranovichi's Vyacheslav Goncharuk to Kryvbas is set to be completed» (Cancel/Accept/Delay) — игра стояла
    m = tx and re.search(r"Baranovichi's (.+?) to (.+?) (?:can now be|is set to be) completed", tx)      # и «The $1,000 deal taking Baranovichi's X to Y…» (продажа, 01.04.2008: прогон стоял 3 минуты)
    if not m:
        return False
    sys.path.insert(0, str(HERE.parent / "engine"))
    import rating as R
    import squad_plan as S
    from offers import _listed
    gd, pl = R.squad(mode="fast", reserves=True)
    go = (_listed(m[1]) or m[1] in S.plan(pl, gd)["extra"]) and m[1] not in __import__("transfer_list").talents(pl, gd)     # 18.12.2026: талантов не продаём
    # 05.02.2011: ставку «Динамо» Москва за Иванова ($425 000 при оценке $252 тыс.) сами приняли 02.02, а здесь правило талантов сделку отменило; так же
    # сорвались два ухода Мусави. Решение принимается один раз — когда отвечаем на ставку (offers.handle); здесь его только исполняем
    why = "лишний или выставлен" if go else ""
    try:
        import offers as O
        if not go and any(x["answer"] == 0 for x in O.letters(m[1], days=90)):
            go, why = True, "ставку мы приняли сами"
    except Exception as e:
        fmapi.log({"type": "alert", "text": f"Уход {m[1]}: принятая ставка не прочитана", "detail": repr(e)[:150]})
    want = "Accept" if go else "Cancel"
    b = [b for b in U.buttons(["ACTION_BUTTON"]) if b.get("text") == want and b["abs"] != (0, 0)]
    if len(b) != 1:
        return False
    U.press_addr(b[0]["addr"], None, f"{want}: уход {m[1]}")
    time.sleep(2)
    if U.current_dialogs():                          # «Are you sure…» — по умолчанию Yes
        yes = [x for x in U.buttons(["ACTION_BUTTON"]) if x.get("text") == "Yes" and x["abs"] != (0, 0)]
        if len(yes) == 1:
            U.press_addr(yes[0]["addr"], None, f"{want}: уход {m[1]} — Yes")
            time.sleep(1.5)
    fmapi.log({"type": "decision", "text": f"{m[1]} уходит в {m[2]}" if go else f"Уход {m[1]} отменён: нужен составу", "detail": f"{why} | {tx[:200]}" if why else tx[:200]})
    return True


def _loan_over_cap(head):
    """Арендуемый из data/loans_sent.json, чья доля зарплаты уже не помещается под потолок совета. → причина или None."""
    try:
        sys.path.insert(0, str(HERE.parent / "engine"))
        import transfer_list as TL
        p = HERE.parent / "data" / "loans_sent.json"
        sent = json.load(open(p, encoding="utf-8")) if p.exists() else {}
        v = next((v for v in sent.values() if v.get("sent") and (v["name"].split()[-1] in head or head.split(" set to sign")[0].strip() in v["name"].split())), None)
        if not v:
            return None
        paid, cap = TL.budget()
        if paid + (v.get("pay_usd") or 0) > cap:
            return f"платим ${paid:,}, его доля ${v.get('pay_usd'):,}, потолок ${cap:,}"
    except Exception as e:
        fmapi.log({"type": "alert", "text": "Потолок для аренды не проверен", "detail": repr(e)[:150]})
    return None


def accept_own_signing(chain=True):
    """Новость «X set to sign for Baranovichi» (наше предложение контракта согласовано) с кнопками Accept/Delay/Cancel
    блокирует Continue (29.05: прогон 2 мин жал Continue без движения). Правило: наше же предложение → Accept."""
    if "NEWS_SCREEN" not in U.current_screens():
        return False
    texts = [t[3] for t in U.screen_texts(("TEXT",))]
    poor = next((t for t in texts if "enough funds to complete the transfer" in t and "Delay" in t), None)
    if poor:                                         # 27.02.2007, Demidchik: бюджет в окне обновляется на следующий день → выделить и отложить на неделю
        yes = [b for b in U.buttons(["ACTION_BUTTON"]) if b.get("text") == "Yes" and b["abs"] != (0, 0)]
        if len(yes) == 1:
            sys.path.insert(0, str(HERE.parent / "engine"))
            # 22.12.2026 (сорванное: Васко, 08 и 15.07.2016 — «not enough funds», дважды отложили, клуб отказал): здесь звали allow(0) —
            # при нуле allow сразу отвечает «хватает» и бюджет не выделяет. Выделяем сумму сделки: из записи покупки, иначе цена клуба
            fee = 0
            try:
                import re as _re
                import transfers as _T
                who = _re.search(r"complete the transfer for (.+?)\.", poor)
                sent = json.load(open(_T.SENT, encoding="utf-8")) if _T.SENT.exists() else {}
                uid, rec = next(((u, v) for u, v in sent.items() if who and who[1].strip() in str(v.get("name"))), (None, {}))
                fee = max(rec.get("agreed_usd") or 0, rec.get("usd") or 0, (_T.club_price_usd(uid) or 0) if uid else 0)
                ok = _T.allow(fee, rec.get("gain") or 0, going=True)
                fmapi.log({"type": "decision" if ok else "alert", "text": f"Переход: выделяем ${fee:,} на {who[1] if who else '?'}" + ("" if ok else " — не вышло"),
                           "detail": "allow с суммой сделки (раньше allow(0) ничего не выделял)"})
            except Exception as e:
                fmapi.log({"type": "alert", "text": "Переход: бюджет на сделку не выделен", "detail": repr(e)[:150]})
            U.press_addr(yes[0]["addr"], None, "Переход: денег не хватает — отложить на неделю")
            fmapi.log({"type": "decision", "text": "Переход отложен на неделю, бюджет выделен", "detail": poor[:150]})
            time.sleep(2)
            return True
    if accept_departure(texts):
        return True
    arrive = next((t for t in texts if "to Baranovichi can now be completed" in t), None)      # аренда к нам: «The loan move of Pinsk's X to Baranovichi can now be completed»
    if not arrive and not any("set to sign for Baranovichi" in t or "contract offer to" in t and "from Baranovichi" in t for t in texts):
        return False
    acc = [b for b in U.buttons(["ACTION_BUTTON"]) if b.get("text") == "Accept" and b["abs"] != (0, 0)]
    if not acc:
        return False
    head = next((t for t in texts if "set to sign" in t), None) or (arrive or "подписание")[:120]
    try:                                             # 23.09: передумали (лишний в составе из 20) → Cancel вместо Accept
        wf = HERE.parent / "data" / "willing_sent.json"
        # в заголовке только фамилия: «Shalai set to sign for Baranovichi»; отмена действует 60 дней с предложения
        drop = [v["name"].split()[-1] for v in json.load(open(wf, encoding="utf-8")).values()
                if v.get("cancel") and 0 <= (game_date() - date.fromisoformat(v["date"])).days <= 60]
        hit = next((n for n in drop if head.startswith(n + " ") or f" {n} set to sign" in head), None)
        no = [b for b in U.buttons(["ACTION_BUTTON"]) if b.get("text") == "Cancel" and b["abs"] != (0, 0)]
        if hit and no:
            U.press_addr(no[0]["addr"], None, f"Cancel: {hit}")
            fmapi.log({"type": "decision", "text": f"Подписание отменено: {hit}", "detail": "в списке отмен: не нужен или слишком дорог"})
            time.sleep(2)
            return True
        if hit:                                      # кнопки Cancel не нашли — не принимать ни в коем случае
            fmapi.log({"type": "alert", "text": f"Отменить подписание не удалось: {hit}", "detail": "нет кнопки Cancel"})
            return False
    except FileNotFoundError:
        pass
    try:                                              # 30.03.2011: белорус под квоту за $212 тыс., а заявке от него 0,18 пункта
        import transfers as _T
        bad = _T.quota_regret(head) or _T.regret(head)      # 22.12.2012: и дорогая покупка ради основы, которая не окупится
        no = [b for b in U.buttons(["ACTION_BUTTON"]) if b.get("text") == "Cancel" and b["abs"] != (0, 0)] if bad else []
        if no:
            U.press_addr(no[0]["addr"], None, f"Cancel: {bad[0]}")
            fmapi.log({"type": "decision", "text": f"Подписание отменено: {bad[0]} не окупится", "detail": bad[1]})
            time.sleep(2)
            return True
    except Exception as e:
        fmapi.log({"type": "alert", "text": "Белорус под квоту: польза не посчитана", "detail": repr(e)[:150]})
    over = _loan_over_cap(head)
    if over:                                         # 17.03.2006: двое в аренду на одно и то же место под потолком → второго отменяем
        no = [b for b in U.buttons(["ACTION_BUTTON"]) if b.get("text") == "Cancel" and b["abs"] != (0, 0)]
        if no:
            U.press_addr(no[0]["addr"], None, f"Cancel: {head}")
            fmapi.log({"type": "decision", "text": f"Аренда отменена: {head}", "detail": over})
            time.sleep(2)
            return True
    hold = next((n for n in held_names() if n in head), None)
    if hold:                                         # ждёт решения пользователя: Delay, сами не принимаем
        _HELD[hold] = game_date()
        # 25.09: Delay НЕ нажимать — «Ljubljana have rejected the offer of a delay … transfer has now been cancelled»
        fmapi.log({"type": "alert", "text": f"Ждёт решения пользователя: {head}", "detail": "не принято и не отложено, игра стоит"})
        raise SystemExit(f"ждёт решения пользователя: {head}")
    U.press_addr(acc[0]["addr"], None, f"Accept: {head}")
    fmapi.log({"type": "decision", "text": f"Подписание подтверждено: {head}", "detail": "наше предложение контракта согласовано"})
    time.sleep(2)
    if not chain:
        return True
    try:                                             # 11.09: Херцег и Ярюхин подряд — следующее письмо открыть сразу
        import press
        press.open_next_response()
    except Exception:
        pass
    return True


_HELD = {}                    # фамилия → день, когда отложили (второй раз за день письмо не открываем)


def held_names():
    """data/hold.json: {фамилия: причина} — подписания, которые решает пользователь (23.09: Дзаферович)."""
    p = HERE.parent / "data" / "hold.json"
    return list(json.load(open(p, encoding="utf-8"))) if p.exists() else []


OPEN_NEWS = 0x517240          # NEWS_SCREEN::открыть новость(новость, 1)


def pending_confirmations():
    """Согласованные нами контракты без ответа «Accept»: TRANSFER_OFFER_CONFIRMATION_NEWS, +0x20 == FFFF (не отвечено),
    +0x41 != 2 (не отменено советом). → [адрес новости]. Только память (20.09: Новик, Лекич, Джорджевич пролежали 6 дней)."""
    sys.path.insert(0, str(HERE.parent / "engine"))
    import inbox_mem as I
    out = []
    for it in I.items()[-60:]:
        if it["type"] == "TRANSFER_OFFER_CONFIRMATION_NEWS":
            b = M.mem(int(it["addr"], 16), 0x44)
            if b[0x20:0x22] == b"\xff\xff" and b[0x41] != 2:
                out.append(int(it["addr"], 16))
    return out


def accept_pending():
    """Открыть каждое ждущее письмо напрямую (без «Next Response») и нажать Accept."""
    todo = pending_confirmations()
    if not todo or U.current_dialogs():
        return False
    if _HELD and len(todo) <= sum(d == game_date() for d in _HELD.values()):
        return False                                 # остались только отложенные сегодня
    if "NEWS_SCREEN" not in U.current_screens():
        nb = [b for b in U.buttons(["ACTION_BUTTON"]) if any(p.get("evid") == "NEWS" for _, p in U.action_fields(b["addr"], span=0xF0))]
        if not nb:
            return False
        U.press_addr(nb[0]["addr"], None, "Входящие")
        time.sleep(2)
    done = False
    for a in todo:
        name, scr = U.screen_root()
        if name != "NEWS_SCREEN":
            break
        M.get("/call", fn=hex(OPEN_NEWS), this=hex(scr), args=f"{a:#x},1")
        time.sleep(1.5)
        done = accept_own_signing(chain=False) or done
    return done


def answer_known_dialog():
    if not U.current_dialogs():
        return False
    text = " ".join(t[3] for t in U.screen_texts() if t[2] == "TEXT")
    for frag, button, why in KNOWN_DIALOGS:
        if frag in text:
            b = [x for x in U.buttons(["ACTION_BUTTON"]) if x.get("text") == button and U.action_fields(x["addr"], span=0xF0)]
            if b:
                U.press_addr(b[0]["addr"], None, f"Диалог «{frag}…» → {button}")
            else:
                M.get("/key", vk="0x0D")
            fmapi.log({"type": "decision", "text": f"Ответ на «{frag}…»: {button}", "detail": why})
            time.sleep(2)
            return True
    return False


_LAST_REFRESH = {"date": None}
_REFRESH_FILE = HERE.parent / "data" / "last_refresh.json"


def _load_refresh():
    """16.12: после перезапуска прогона полное обновление (2–3 минуты) начиналось заново в тот же игровой день. Откат на старый сейв — даты из будущего не берём."""
    try:
        d0 = __import__("datetime").date.fromisoformat
        v = {k: d0(x) if isinstance(x, str) else x for k, x in json.load(open(_REFRESH_FILE, encoding="utf-8")).items()}
        if v.get("date") and v["date"] <= game_date():
            _LAST_REFRESH.update(v)
    except (OSError, ValueError):
        pass


FREED = ((7, 1), (12, 1))      # на следующий день после массового конца контрактов


def _freed(last, d):
    """Прошёл ли с последнего раза день, когда по миру разом кончаются контракты. 25.03.2010: до 30 июня освобождаются 1 656 игроков уровня 118+,
    среди них малоизвестные 140–149; пока у них клуб крупнее нашего, отказ жёсткий (−200000), у свободных его нет — звать надо в первый день."""
    import datetime
    return bool(last) and any(last < datetime.date(d.year, *x) <= d for x in FREED)


def _refresh_gap(d):
    """16.12: полное обновление — 3 минуты. В сезоне раз в 3 игровых дня, в межсезонье (нет матча ближайшие 3 недели) раз в 7; с 28.12 по 12.01 и
    вокруг 30.11 у белорусов кончаются контракты — снова раз в 3."""
    if _freed(_LAST_REFRESH.get("date"), d) or __import__("search_window").wave(d) or search_time(d) and __import__("euro_pull").fresh(d):      # волна кончающихся контрактов: сильных разбирают за два дня
        return 1
    if (d.month, d.day) >= (12, 28) or (d.month, d.day) <= (1, 12) or (d.month, d.day) in ((11, 30), (12, 1), (12, 2), (12, 3)):
        return 3
    try:
        L = json.load(open(HERE.parent / "data" / "fixtures.json", encoding="utf-8"))
        L = L if isinstance(L, list) else L.get("fixtures", [])
        near = [x for x in L if str(d) <= x["date"] <= str(d + timedelta(days=21))]
        return 3 if near else 7
    except Exception:
        return 3


# 18.05.2007: обновление занимало 5 минут — поиски по всей базе шли каждые 3 дня. Раз в столько игровых дней (остальные — при каждом обновлении):
EVERY_DAYS = {"Карточка клуба": 7, "Вторая позиция": 7, "Разгрузка зарплат": 7, "Продление персонала": 14, "Свободные без клуба": 28, "Рейтинги стран": 7, "Юниоры под наблюдением": 7, "Без будущего — отпустить": 14, "Нужных — с продажи": 7, "Физиотерапевт и скаут": 14, "Обмен зарплат": 7, "Выкуп арендованных": 14, "Полные контракты лучшим": 7, "Травмы против лиги": 28, "Усиление слабых позиций": 7, "Точный нападающий": 14, "Покупка на вырост": 7, "Набор тренеров": 28, "Увольнение слабых": 28, "Снимок лиги": 14,
              "Покупка белорусов": 7, "Аренда белорусов": 7, "Карточка дубля": 5, "Скауты по целям": 7, "Увольнение дорогих": 7}
_JOB_LAST = HERE.parent / "data" / "job_last.json"


BUYING = {"Покупка белорусов", "Усиление слабых позиций", "Точный нападающий", "Покупка на вырост"}


# 24.06.2007: игроков ищем только перед окнами и в окна (engine/search_window.py)
SEARCHING = BUYING | {"Аренда белорусов", "Обмен зарплат"}


def search_time(d):
    return __import__("search_window").is_open(d)


def search_next(d):
    return str(__import__("search_window").next_open(d))


def _no_wage_room(d):
    """06.06.2007: зарплаты выше бюджета совета → контракт новичку срежут до ~$75, он откажет и выпадет на 60 дней. Покупки ждут, пока место не освободится."""
    if _WAGE.get("d") != d:
        _WAGE["d"] = d
        paid, cap = __import__("transfer_list").budget()
        _WAGE["no"] = paid > cap - __import__("transfer_list").scaled(700, 0.03)
        if _WAGE["no"]:
            fmapi.log({"type": "review", "text": "Покупки ждут: нет места в зарплатах", "detail": f"игрокам платим ${paid:,} в месяц, совет разрешает ${cap:,}; сначала уходят лишние"})
    return _WAGE["no"]


_WAGE = {}


def _room_after_pending():
    """Есть ли место хотя бы на одного молодого после тех, кому контракт уже предложен."""
    import transfers as T
    sent = json.load(open(T.SENT, encoding="utf-8")) if T.SENT.exists() else {}
    return T.free_room(sent) >= T.pay("prospect")


def _due(name, d):
    """Пора ли запускать работу name; в трансферное окно (январь–март, июль–август) вдвое чаще."""
    import datetime
    gap = EVERY_DAYS.get(name)
    if not gap:
        return True
    last = json.load(open(_JOB_LAST, encoding="utf-8")) if _JOB_LAST.exists() else {}
    gap = max(3, gap // 2) if d.month in (1, 2, 3, 7, 8) and gap < 28 else gap      # 28.07.2007: тренеров искали раз в 3 дня по 1,5 минуты и всегда «0»
    if name in ("Набор тренеров", "Увольнение слабых") and not search_time(d):
        gap = 28                                  # 24.06.2007: полторы минуты в неделю, а слабых мест в штабе нет
    if name in BUYING and name in last and _freed(datetime.date.fromisoformat(last[name]), d):
        gap = 0
    if name in ("Усиление слабых позиций", "Покупка на вырост") and __import__("search_window").wave(d):
        gap = 1
    if name in ("Усиление слабых позиций", "Покупка на вырост", "Полные контракты лучшим") and __import__("euro_pull").fresh(d):      # только что попали в еврокубок — европейцы согласны чаще
        gap = 1
    if name in last and 0 <= (d - datetime.date.fromisoformat(last[name])).days < gap:
        return False
    last[name] = str(d)
    __import__("safe_json").dump(last, _JOB_LAST)
    return True


def _undue(name):
    """Сорвавшееся дело — снять отметку «сделано сегодня», чтобы _due пустил его на следующий день."""
    last = json.load(open(_JOB_LAST, encoding="utf-8")) if _JOB_LAST.exists() else {}
    if last.pop(name, None) is not None:
        __import__("safe_json").dump(last, _JOB_LAST)


def _job_time(name, d, sec):
    with open(HERE.parent / "data" / "job_times.jsonl", "a", encoding="utf-8") as f:
        f.write(json.dumps({"date": str(d), "job": name, "sec": round(sec, 1)}, ensure_ascii=False) + "\n")


def refresh_engine(force=False):
    """Обновление движка; гости дубля на это время считаются основой (rating.VISITS)."""
    import rating as R
    R.VISITS["on"] = True
    try:
        return _refresh_engine(force)
    finally:
        R.VISITS["on"] = False


def _refresh_engine(force=False):
    """Пересчёт решений движка для пульта (оценки, план, действия менеджера, топ-10 улучшений) — без ИИ:
    после матча (force) и раз в 3 игровых дня."""
    d = game_date()
    last = _LAST_REFRESH["date"]
    force = force or _LAST_REFRESH.pop("pending", False)
    if not force and last and (d - last).days < _refresh_gap(d):
        return
    # 17.08 и 25.08.2008: сразу после матча игра ещё на тактике (вопрос о сохранении тактики) — нет меню Manager и
    # входящих, дела клуба падали. Ждём выхода из матча: обновление на следующем круге
    if not [b for b in U.buttons(["POPUP_BUTTON"]) if b.get("text") == "Manager"] or U.current_dialogs():
        if _LAST_REFRESH.get("wait_menu", 0) < 20:
            _LAST_REFRESH["wait_menu"] = _LAST_REFRESH.get("wait_menu", 0) + 1
            _LAST_REFRESH["pending"] = force
            return
    _LAST_REFRESH["wait_menu"] = 0
    _LAST_REFRESH["date"] = d
    try:
        enable_mods()                             # моды хука (M3) — на случай перезапуска игры без load_last
        sys.path.insert(0, str(HERE.parent / "engine"))
        t_ = time.time()
        import manager
        manager.main()
        _job_time("· менеджер", d, time.time() - t_)
        t_ = time.time()
        import export_state
        try:                                      # 15.12: сбой таблицы не отменяет подписания, разгрузку и разговоры
            export_state.export("FC Baranovichi")     # таблица лиги → state.json (нужна карте состава)
        except Exception as e:
            fmapi.log({"type": "alert", "text": "Таблица лиги не прочитана", "detail": str(e)[:200]})
        import pitch
        pitch.main()
        try:                                      # 15.12: календарь для выбора тактики пользователя (дома/в гостях)
            import fixtures
            fixtures.main() if hasattr(fixtures, "main") else fixtures.fixtures()
        except Exception as e:
            fmapi.log({"type": "alert", "text": "Календарь не обновлён", "detail": str(e)[:150]})                              # карта первого состава на поле → data/pitch.json
        _job_time("· таблица, карта, календарь", d, time.time() - t_)
        t_ = time.time()
        import training
        n = training.ensure_v3_typed()            # v3: свои расписания по позиции и типу контракта, штатно попапами
        if len(training.coach_assignments()) > 1:  # 2+ тренера → лучшие по атрибуту на каждую категорию
            training.plan_coaches(dry=False)
        _job_time("· тренировки", d, time.time() - t_)
        import player_plan
        player_plan.build()                       # индивидуальный план по каждому игроку → data/player_plan.json
        if training.monthly() is not None:        # раз в 28 дней: снимок атрибутов + рост по линиям → development.json
            import contracts                      # и в тот же день — полные контракты перспективным (правило 14.12)
            contracts.auto()
            import player_concerns                # 15.12: мысли игроков (Personal) → data/concerns.json
            player_concerns.main()
            import board_requests                 # 15.12: базы — хватает ли денег просить совет → data/facilities.json
            board_requests.check()
        if n:
            fmapi.log({"type": "system" if n <= 3 else "alert", "text": f"Тренировки: поставлены на своё расписание — {n}",
                       "detail": "новичок или новый контракт" if n <= 3 else "игра сбросила расписания?"})
        last_sign = _LAST_REFRESH.get("signing")
        # 15.12: подписание — раз в 3 дня, до 4 предложений за раз; 04.11: прошлый поиск пуст → через 7 дней (по 30 с впустую)
        try:                                          # 16.12: у кого из белорусов кончился контракт — зовём в первые же дни (Бага, БАТЭ, 01.01.2007)
            fresh = __import__("expiring").free_now(d)
        except Exception as e:
            fresh = []
            fmapi.log({"type": "alert", "text": "Список кончающихся контрактов не построен", "detail": repr(e)[:150]})
        if not search_time(d):
            if _LAST_REFRESH.get("search_off") != d.month:      # одна строка в месяц, чтобы было видно, почему не ищем
                _LAST_REFRESH["search_off"] = d.month
                fmapi.log({"type": "review", "text": f"Новых игроков не ищем до {search_next(d)}: окно закрыто",
                           "detail": "работаем с тактикой, тренировками и своим составом"})
        elif not last_sign or (d - last_sign).days >= (1 if fresh or _freed(last_sign, d) else 7 if _LAST_REFRESH.get("signing_empty") else 3):
            _LAST_REFRESH["signing"], _LAST_REFRESH["signing_empty"] = d, True
            import scout
            import signing
            scout.main()
            for _ in range(4):                        # signing.auto отправляет одно предложение за вызов
                if not any("ПРЕДЛОЖЕНИЕ" in x for x in (signing.auto() or [])):
                    break
                _LAST_REFRESH["signing_empty"] = False
        # 23.09: вторая позиция каждому (пользователь); назначает только тем, кому нужно
        for name, job in (("Вторая позиция", lambda: __import__("positions").run()),
                          ("Срочный вратарь", lambda: __import__("willing").keeper()),
                          ("Срочно на пустую позицию", lambda: __import__("willing").urgent()),      # 21.07.2007: остались без правого полузащитника
                          ("Разгрузка зарплат", lambda: __import__("contracts").offload()),      # не чаще 30 дней на игрока
                          ("Снимок морали", lambda: __import__("player_talk").morale_snapshot()),
                          ("Дубль", lambda: __import__("reserves").run()),                                # 16.12: вне состава — в дубль
                          ("Нужных — с продажи", lambda: __import__("transfer_list").keepers()),      # 18.12.2026: Гончарук 8 раз доходил до перехода
                          ("Цена и польза игроков", lambda: __import__("value_audit").run()),            # 28.07.2010: раз в год, после последнего тура лиги
                          ("Лишние на трансфер", lambda: (__import__("transfer_list").recall(), __import__("transfer_list").run())),              # 03.04.2007: по 4 в неделю
                          ("Потолок зарплат", lambda: __import__("board_requests").ask_wages()),
                          ("Умения игроков", lambda: __import__("abilities").squad_report()),
                          ("Разбор матчей сезона", lambda: __import__("match_audit").build()),
                          ("Номера игроков", lambda: __import__("numbers_audit").run()),       # 22.12.2026: без номера — не заявить (особенно ЛЧ)     # 21.12.2026: каждый матч и итог сезона;       # 21.12.2026: профиль умений → data/abilities.json             # 06.05.2006: раз в 20 дней, пока просить больше не о чем
                          ("Продление персонала", lambda: __import__("staff_renew").run()),               # 23.12.2026: все сотрудники, хороших — заранее
                          ("Расписание сезона", lambda: __import__("schedule").build()),                   # 22.12.2026: вкладка «Расписание»
                          ("Очки УЕФА сезона", lambda: __import__("world_ratings").uefa_live()),          # 22.12.2026: живые очки сезона → вкладка «Рейтинги»
                          ("Рейтинги стран", lambda: __import__("world_ratings").run()),                   # 22.12.2026: вкладка «Рейтинги» — страны и высшие лиги
                          ("Юниоры под наблюдением", lambda: __import__("prospects_watch").build()),      # 20.12.2026: рост, готовность, ETA → data/prospects_watch.json
                          ("Карточка состава", lambda: __import__("prospects_watch").squad_view()),        # 20.12.2026: пульт, вкладка «Состав» → data/squad_view.json
                          ("Предложения без ответа", lambda: __import__("offers").pending()),                # 09.12.2007: аренда Пюзины ждала ответа 4 дня
                          ("Без срока контракта", lambda: __import__("transfer_list").no_term()),
                          ("Увольнение дорогих", lambda: __import__("transfer_list").pay_off()),             # 30.05.2007: только пока зарплаты выше бюджета совета
                          ("В аренду лишних", lambda: __import__("transfer_list").loan_out()),               # 11.07.2007: по 2 в неделю в окно
                          ("Расторжение по согласию", lambda: __import__("transfer_list").terminate()),
                          ("Без будущего — отпустить", lambda: __import__("swap_wages").youths()),           # 18.12.2026: Кононов (26/26) висел годами       # 24.04.2007: дубль стоит $12 500 в месяц
                          ("Товарищеские", lambda: __import__("friendlies").run()),                       # 26.03.2007: предсезонка, матч каждые 4 дня
                          ("Зарплаты выше потолка", lambda: __import__("swap_wages").trim()),
                          ("Обмен зарплат", lambda: __import__("swap_wages").run()),                       # 28.10.2006: сначала освободить, потом нанимать
                          ("Покупка белорусов", lambda: __import__("transfers").run()),                   # 16.12: в окна; сильнее наших за $0–9 тыс.
                          ("Усиление слабых позиций", lambda: __import__("market").run()),                  # 18.04.2007: весь мир, цель — между серединой и лучшим клубом лиги
                          ("Точный нападающий", lambda: __import__("striker").run()),                      # 16.12: у наших точность 8–10 из 20
                          ("Наставники молодым", lambda: __import__("mentor").run()),                        # 16.12: Player Interaction → «ideal role model»
                          ("Мод: приёмы", lambda: __import__("mod_moves").run()),                              # 17.12.2026: раз в игровой месяц, все клубы лиги
                          ("Покупка на вырост", lambda: __import__("prospects").run()),                    # 16.12: по прогнозу роста у нас
                          ("Аренда белорусов", lambda: __import__("loans").run()),                        # 16.12: легионеров на поле 4, усиление — только свои
                          ("Развитие клуба", lambda: (__import__("board_requests").start_now(), __import__("develop").run())),   # скрипт решает сам
                          ("Снимок лиги", lambda: __import__("league_track").track()),
                          ("Статус клуба", lambda: __import__("pro_status").run()),                         # 06.05.2010: профи — втрое больше согласных игроков
                          ("Аудит времени", lambda: __import__("time_audit").run()),                       # раз в 14 игровых дней
                          ("Рост к цели", lambda: __import__("growth").record()),                          # data/growth.json, смотрит auto/check.py
                          ("Карточка клуба", lambda: __import__("club_card").build()),                      # пульт, вкладка «Клуб»
                          ("Карточка менеджера", lambda: __import__("manager_card").build()),               # пульт, вкладка «Менеджер»
                          ("Карточка дубля", lambda: __import__("reserve_team").build()),                   # пульт, вкладка «Состав»
                          ("Травмы против лиги", lambda: __import__("injury_compare").run()),                # раз в 28 дней: помогают ли программы тренировок
                          ("Снимок мира", lambda: __import__("world_snapshot").take()),                     # раз в 60 дней: настоящий рост навыков на 220 тысячах игроков
                          ("Топ-10 улучшений", lambda: __import__("improve").build()),                     # пульт, вкладка «Улучшения»
                          ("Свободные без клуба", lambda: __import__("free_watch").run()),                # 21.12.2026: не застревают ли сильные игроки без клуба
                          ("Рейтинг лиг", lambda: __import__("league_rating").apply()),                  # мод M1, раз в год после 1 июля
                          ("Память: новости", lambda: __import__("memory_db").sync()),                    # data/memory.db
                          ("Набор тренеров", lambda: _recruit(d)),                # без лимита (пользователь 12.09)
                          ("Карточки тренеров и стройки", lambda: (__import__("coach_search").board(), __import__("board_requests").check())),
                          ("Увольнение слабых", lambda: (__import__("staff_fire").run(), __import__("staff_fire").mutual())),                  # сначала сильный пришёл
                          ("Скауты по целям", lambda: __import__("scouting").run()),                      # свободный скаут — сразу в дело
                          ("Выкуп арендованных", lambda: __import__("keep_loans").run()),                  # 12.09.2006: Сорочинский наш только до 01.12
                          ("Физиотерапевт и скаут", lambda: __import__("staff_special").ensure()),      # раз в 14 дней: раньше — раз в 28, и сбой стоил месяца
                          ("Проверка увольнений", lambda: __import__("transfer_list").check_released()),
                          ("Взрослый контракт юниору", lambda: __import__("contracts").youth_first()),      # 20.10.2007: Хлебосолов и Дашюк за $40 — могли забрать
                          ("Последние недели контрактов", lambda: __import__("contracts").last_call()),      # 28.11.2012: согласие меняется за дни
                          ("Полные контракты лучшим", lambda: __import__("contracts").upgrade()),          # 02.09.2006: потолок вырос вдвое, а ждали бы месяц
                          ("Прибавка недовольным", lambda: __import__("contracts").raise_unhappy()),      # 60 дней на игрока
                          ("Похвала/критика игроков", lambda: __import__("player_talk").run())):  # 21 день на игрока
            t_job = time.time()
            if name in SEARCHING and not search_time(d):
                continue
            if name in BUYING:
                try:
                    if _no_wage_room(d) or not _room_after_pending():
                        continue
                except Exception as e:
                    fmapi.log({"type": "alert", "text": "Бюджет зарплат не прочитан", "detail": repr(e)[:150]})
            if name in ("Усиление слабых позиций", "Точный нападающий"):      # 03.04.2006: сначала дешёвые белорусы, рынок — когда есть место под зарплату
                try:
                    if __import__("transfers").tight_wages(share=0.045):      # 23.03.2007: с разовой выплатой хватает и $650 — было 10 % потолка
                        continue
                except Exception as e:
                    fmapi.log({"type": "alert", "text": "Место под зарплату не посчитано", "detail": repr(e)[:150]})
            if not _due(name, d):
                continue
            try:
                __import__("prof").call("jobs", job)
            except Exception as e:
                import traceback                      # 21.10.2006: «list index out of range» без места — не найти причину
                at = " ← ".join(f"{Path(f.filename).name}:{f.lineno}" for f in reversed(traceback.extract_tb(e.__traceback__)[-4:]))
                fmapi.log({"type": "alert", "text": f"{name}: не выполнено", "detail": f"{str(e)[:200]} | {at}"})
                _undue(name)                          # 17.08.2008: после матча игра ещё стояла на тактике («нет меню Manager») — сорвавшееся дело повторяем завтра, а не через свой срок
            _job_time(name, d, time.time() - t_job)
            if time.time() - t_job > 60:                  # 23.09: зависания видно сразу, а не со слов пользователя
                fmapi.log({"type": "alert", "text": f"Медленно: «{name}» — {time.time() - t_job:.0f} с", "detail": ""})
        try:                                          # 15.12: работа над ошибками после каждого обновления (diagnose.py)
            import diagnose
            diagnose.diagnose()
        except Exception as e:
            fmapi.log({"type": "alert", "text": "Работа над ошибками не собрана", "detail": str(e)[:200]})
        fmapi.log({"type": "system", "text": f"Движок: пульт обновлён ({d})", "detail": "оценки, план, действия, топ-10 улучшений"})
        json.dump({k: v if isinstance(v, bool) or v is None else str(v) for k, v in _LAST_REFRESH.items()}, open(_REFRESH_FILE, "w", encoding="utf-8"))
    except Exception as e:
        import traceback                          # 15.12: место ошибки — в журнал (было только «list index out of range»)
        tb = traceback.extract_tb(e.__traceback__)
        where = " ← ".join(f"{Path(f.filename).name}:{f.lineno} {f.name}" for f in reversed(tb[-4:]))
        fmapi.log({"type": "alert", "text": "Движок: пульт не обновлён", "detail": f"{e} | {where}"})
        _LAST_REFRESH["date"] = d - __import__("datetime").timedelta(days=2)   # повтор на следующий игровой день


_ENDED = {"d": None, "n": 0}
_ENDED_FILE = HERE.parent / "data" / "match_ended.json"
try:                                                  # 23.03.2008: скрипт подменили сразу после матча — он разобрал БАТЭ второй раз и второй раз поговорил с командой
    _ENDED.update(json.load(open(_ENDED_FILE, encoding="utf-8")))
except (OSError, ValueError):
    pass


def _confirm_talk():
    """Подтвердить разговор с командой (меню слева: Confirm / Undo Last / Cancel). 03.09.2007, «Белшина»: без этого Continue возвращал
    с обзора матча на тот же разговор, и скрипт полторы минуты ходил по кругу (заметил пользователь)."""
    if "TACTIC_SCREEN" not in U.current_screens():
        return False
    try:
        ok = U.confirm_screen("TACTIC_SCREEN", "Confirm")
        time.sleep(1.5)
        return ok
    except (LookupError, RuntimeError):               # менять нечего — пункт выключен
        return False


def _leave_tactics(MA):
    """После свистка открыт экран тактики — Continue с него не уводит: сначала «Back To Match». 21.09.2011 («Белшина»): экраны TACTIC и NOTES
    сразу, shown_screen не знает, какой сверху → 13 нажатий Continue, полторы минуты. Поэтому смотрим и на саму кнопку."""
    if U.shown_screen()[0] != "TACTIC_SCREEN" and not ("TACTIC_SCREEN" in U.current_screens() and MA._button_ev("CONT", "Back To Match")):
        return
    try:
        MA.confirm_tactics()
    except Exception as e:
        fmapi.log({"type": "alert", "text": "После матча экран тактики не закрыт", "detail": repr(e)[:150]})


def finish_match(fresh=False):
    """Старт (если ещё не идёт) → до конца → Continue с послематчевого экрана. fresh — только что вышли на матч: стартуем, что бы ни показывало табло
    (18.03.2007, Нафтан: в углу осталось «90:00» с прошлого экрана → решили, что матч идёт, и пропустили разведку, указания и разговор)."""
    import match as MA
    MA.load_user_tactic(game_date())
    if not fresh:
        MA.close_keep_dialog()
    if not fresh and "OK_DIALOG" in U.current_dialogs() and any("not selected a goalkeeper" in t[3] for t in U.screen_texts(("TEXT",))):
        import lineup as L                        # 11.08.2007: подхватили матч, где вратарь удалён, — сначала ворота, иначе «старт матча» по кругу
        MA.handle_no_keeper(L.first_team())
    b = MA.scoreboard()
    for _ in range(6):                            # подхват идущего матча: табло на миг пустое → не начинать предматчевую подготовку заново
        if b or fresh or "MATCH_SCREEN" not in U.current_screens():
            break
        time.sleep(1)
        b = MA.scoreboard()
    # 20.12.2026 (пользователь): 22.02.2014 разговор после 6:0 — трижды:
    # каждый новый круг выхода из матча сбрасывал TALKED, и run_to_end говорил снова. Тот же матч (сегодня уже кончался) — не сбрасываем
    if _ENDED.get("d") != str(game_date()):
        MA.TALKED["final"] = False
    else:                                         # 21.12.2026 (03.03.2015): после перезапуска прогона тот же матч — разговор уже был (файл _ENDED),
        MA.TALKED["final"] = True                 # а новый процесс не помнил и говорил второй раз
    if fresh and "TACTIC_SCREEN" in U.current_screens() or not b or b[4] in ("00:00", "0:00"):
        MA.start_match()
    res, _ = MA.run_to_end()
    if _ENDED.get("d") == str(game_date()) and res[4] >= "90:00":      # тот же матч по второму кругу — только выйти, без нового разбора
        _ENDED["n"] += 1
        for _ in range(4):
            _confirm_talk()
            # 22.12.2026 (31.08.2015, 26.02.2016: «Из матча не выйти, круг 2–4», экраны TACTIC_SCREEN): после свистка открыт экран
            # тактики — Continue с него не уводит. Сначала «Back To Match» (с «keep these changes»), потом Continue
            _leave_tactics(MA)
            MA.wait_busy("после матча")
            press_continue()
            time.sleep(3)
            if not {"MATCH_SCREEN", "TACTIC_SCREEN"} & set(U.current_screens()):
                break
        else:
            fmapi.log({"type": "alert", "text": f"Из матча не выйти, круг {_ENDED['n']}", "detail": f"экраны {U.current_screens()}, сверху {U.shown_screen()[0]}, окна {U.current_dialogs()}, кнопки "
                       + ", ".join(sorted({b.get("text") or "" for b in U.buttons(["TEXT_BUTTON", "ACTION_BUTTON"]) if b["abs"] != (0, 0)}))[:300]})
        return res
    _ENDED.update(d=str(game_date()), n=1)
    json.dump(_ENDED, open(_ENDED_FILE, "w", encoding="utf-8"))
    try:                                          # 15.12: табло снято до гола в добавленное время (Верас 2:0 → 3:0)
        import fixtures as FX                     # → итог из календаря игры (FIXTURE, сыгранный матч сегодня)
        f = next((x for x in FX.fixtures() if x["date"] == str(game_date()) and x.get("score")), None)
        if f:
            hg, ag = map(int, f["score"].split("-"))
            if hg >= res[2] and ag >= res[3]:          # 04.10.2007, ответный матч: календарь держал 1-3 первого матча вместо 3:0 — голы меньше табло не бывают
                res = (res[0], res[1], hg, ag) + tuple(res[4:])
    except Exception as e:
        fmapi.log({"type": "alert", "text": "Итог матча из календаря не прочитан", "detail": str(e)[:150]})
    fmapi.log({"type": "result", "text": f"Матч окончен: {res[0]} {res[2]}:{res[3]} {res[1]}"})
    try:
        sys.path.insert(0, str(HERE.parent / "engine"))
        import match_brain
        match_brain.final(res[0], res[1], res[2], res[3], game_date())
        us_home = res[0] == MA.OUR
        __import__("loss_review").after(str(game_date()), res[2] if us_home else res[3], res[3] if us_home else res[2])
    except Exception as e:
        fmapi.log({"type": "alert", "text": "Итог на пульте не записан", "detail": repr(e)[:150]})
    try:
        __import__("euro_review").after(str(game_date()))
    except Exception as e:
        fmapi.log({"type": "alert", "text": "Разбор заявки после матча не вышел", "detail": repr(e)[:150]})
    time.sleep(2)
    talked = MA.TALKED["final"]                   # разговор мог пройти уже в run_to_end (Нафтан: поговорили дважды)
    for k in range(5):                            # послематчевый Team Talk, затем ещё раз экран матча с 90:00 (06.05:
        sc = U.current_screens()                  # без этого цикл advance вызывал finish_match повторно → двойной журнал)
        if "TACTIC_SCREEN" in sc and not talked:  # 04.11 (пользователь): Continue пролистывал разговор — с 30.09 его не было
            talked = True
            try:
                MA.halftime_talk((res[0], res[1], res[2], res[3], "90:00"), final=True)
            except Exception as e:
                fmapi.log({"type": "alert", "text": "Разговор после матча не выполнен", "detail": repr(e)[:150]})
        _confirm_talk()
        if k:                                     # первое Continue не увело — открыт экран тактики
            _leave_tactics(MA)
        MA.wait_busy("после матча")
        press_continue()
        if k == 2:                                # 16.02.2012 («Рома»): 10 нажатий на двух кругах, на тех же матчах, где и старт зависал
            MA.note_stuck("после матча не выйти", 3)
        else:
            time.sleep(3)
        sc = U.current_screens()
        if "MATCH_SCREEN" not in sc and "TACTIC_SCREEN" not in sc:
            break
    out = not {"MATCH_SCREEN", "TACTIC_SCREEN"} & set(U.current_screens())
    if not talked:
        fmapi.log({"type": "alert", "text": "Разговор после матча: экран не появился", "detail": ""})
    try:
        sys.path.insert(0, str(HERE.parent / "engine"))
        import match_report
        match_report.after(res)                   # оценки и голы за матч = разница сезонной статистики
    except Exception as e:
        fmapi.log({"type": "alert", "text": "Отчёт матча не собран", "detail": str(e)})
    if out:                                       # 16.02.2012: из матча не вышли, а расстановка тренировок пошла — «не встал на CENTRE BACKS»; обновит следующий шаг
        refresh_engine(force=True)
    else:
        _LAST_REFRESH["pending"] = True
    try:
        save_game()                               # после каждого матча (14.12: падение без сохранения = минус месяц)
        _SAVED["d"] = game_date()
    except Exception as e:
        _SAVED["due"] = True                      # сохранимся, как только игра разрешит (главный цикл)
        fmapi.log({"type": "system" if "не даёт" in str(e) else "alert", "text": "Сохранение после матча отложено до следующего шага", "detail": str(e)})
    return res


SLOT_MIN = 8.0      # сила в роли ниже — место «дыра» (полевой в воротах ≈ 0,6; нормальный игрок основы 12–17)


def _na_readable(name):
    """Окна сборной игрока читаются из памяти (тогда решает national_away, а не письмо)."""
    try:
        import national_away as NA
        import rating as _R
        p = next((q for q in _R.squad(mode="fast", reserves=True)[1] if q["name"] == name), None)
        # 05.09.2009: Токала (141, сильнейший) — у его сборной окон в памяти нет (0), матч уже сыгран, а по письму от 30.08 он ещё 10 дней
        # числился в сборной и не попал даже в запас. Сборная читается → решают её окна и календарь матчей; ошибёмся — игра покажет окно
        return bool(p and NA._nt(p["ptr"]))
    except Exception:
        return False


def _keeper_guard(unav):
    """21.12.2026 (пользователь): корень — план основы (reserves.plan) считал доступными вызванных в
    сборную и дисквалифицированных. Исправлен там; здесь только пересчитываем план основы в день матча (после обновления недоступных),
    чтобы подмена из дубля была в основе ДО выбора состава."""
    r = __import__("reserves").run()
    return r


def _back_to_match():
    """Матч начат, но открыт другой экран (новости, профиль): видна «Back To Match» и табло с нашей командой → вернуться в матч-центр."""
    import match as MA
    bt = [b for b in U.buttons(["ACTION_BUTTON", "TEXT_BUTTON"]) if b.get("text") == "Back To Match" and b["abs"] != (0, 0)]
    b = MA.scoreboard()
    if not bt or not b or MA.OUR not in (b[0], b[1]):
        return False
    U.press_addr(bt[0]["addr"], None, "Back To Match: матч стоял за другим экраном")
    for _ in range(8):
        time.sleep(1.5)
        if {"MATCH_SCREEN", "TACTIC_SCREEN"} & set(U.current_screens()):
            break
    ok = bool({"MATCH_SCREEN", "TACTIC_SCREEN"} & set(U.current_screens()))
    fmapi.log({"type": "action" if ok else "alert", "text": "Матч стоял за другим экраном — " + ("вернулись в матч" if ok else "вернуться не вышло"),
               "detail": f"{b[0]} – {b[1]} {b[4]}; экраны {U.current_screens()}"})
    return ok


def play_match():
    match_day()
    return finish_match(fresh=True)


_STUCK = {"n": 0}
_FX_TODAY = {"d": None, "v": False}


def _fixture_today():
    """17.06.2008: утром дня матча игра идёт часами внутри того же дня — Continue не двигает дату 10–15 раз (≈1 мин), и это не застревание:
    «Next Response» жали 6–8 раз за утро впустую (11.06.2008). Матч сегодня по календарю в памяти → застреванием не считаем."""
    d = str(game_date())
    if _FX_TODAY["d"] != d:
        try:
            import fixtures as _F
            v = any(str(f["date"])[:10] == d and not f.get("score") for f in _F.fixtures())
        except Exception:
            v = False
        _FX_TODAY.update(d=d, v=v)
    if not _FX_TODAY["v"]:
        return False
    _FX_TODAY.setdefault("t0", {})
    t0 = _FX_TODAY["t0"].setdefault(d, time.time())
    return time.time() - t0 < 120                    # дольше 2 мин — уже не утро матча, а настоящее застревание (вопрос прессы и т. п.)
_BOARD_DAY = {"d": None}
_SAVED, SAVE_EVERY = {"d": None, "due": False}, 5                         # 06.06.2007: падение унесло 9 дней; сейв — 20 с


PAUSE_FLAG, PAUSE_STATE = HERE.parent / "data" / "user_pause", HERE.parent / "data" / "pause_state.json"


def _user_pause():
    """Пауза по кнопке на пульте (пользователь 13.06.2007): между днями отпускаем игру, пока не нажмут. → сколько секунд стояли."""
    if not PAUSE_FLAG.exists():
        return 0
    t0 = time.time()
    json.dump({"state": "paused", "date": str(game_date())}, open(PAUSE_STATE, "w", encoding="utf-8"))
    fmapi.log({"type": "system", "text": "Пауза: игра свободна, можно смотреть", "detail": "продолжить — кнопкой на пульте"})
    while PAUSE_FLAG.exists():
        time.sleep(1)
    PAUSE_STATE.unlink(missing_ok=True)
    fmapi.log({"type": "system", "text": f"Продолжаем после паузы {round(time.time() - t0)} с"})
    anchor()
    return time.time() - t0


SAFE_CLOSE = ("Cancel", "No", "Close", "Back", "Done", "OK")      # закрыть, ничего не подтвердив


EURO_REG = 45                                         # 20.07.2011: «не заявлен» на еврокубок держим до новой заявки (этап ~ 1,5 месяца)
EURO_SOON, REST_COND = 4, 95                          # еврокубок через столько дней — считаем отдых (rest_for); свежий — силы не ниже REST_COND


LAST_SHARP, LAST_DAYS = 95, 8      # товарищеский не раньше чем за столько дней до официального: практику добирают все, у кого она ниже


def _euro_barred(pl):
    """Наши, кому в ближайшем еврокубковом матче играть нельзя: дисквалификация УЕФА или не в заявке."""
    import bans
    import squad_register as Q
    listed = Q.entered(pl)
    return {p["name"] for p in pl if bans.left(p["ptr"], True) or len(listed) >= 11 and p["name"] not in listed}


# 21.10.2010, 646 матчей обеих карьер (probe/fatigue.py): сыграв ≥60′ три дня назад, игрок выходит с силами 96,0 % против 98,6 % у отдохнувшего,
# оценка та же (−0,02), команда теряет 0,010 гола на такого игрока (90 %: −0,039…+0,020); 1 % перевеса состава — 0,035 гола. Прежние правила
# (r067–r071: самых нужных до 7–8 человек) стоили больше, чем давали: 19.10 Gomel 0:1 без семерых. Отдых — только если замена почти даром
# 07.11.2010: 1 % перевеса — 0,038 гола в стране (0,029…0,047; 568 матчей) и 0,096 в еврокубках (0,070…0,118; 59) — probe/slope_fit.py
GOAL_PER_PCT, GOAL_PER_PCT_EUR, FAT = 0.038, 0.096, {1: 0.03, 2: 0.02, 3: 0.01, 4: 0.005}     # 1 и 2 дня — оценка: таких матчей у нас почти не было
UEFA_WORTH, CUP_WORTH = 1 / 3, 0.1                    # выход в Кубке УЕФА и кубок страны против пути в ЛЧ (титул, сама ЛЧ = 1) — наша оценка
REST, RATIO_BEHIND = {"later": set()}, 2      # кого бережём к матчу важнее сегодняшнего больше чем вдвое: выход на полматча стоит ему до 0,03 гола в следующем,
                                              # а замена сильнее на 2 пункта, когда проигрываем, даёт сегодня около 0,06
FIRST_WORTH = 0.2                                     # первое место в группе против самого выхода (соперник 1/16 слабее) — наша оценка
# 24.12.2026 (07.04.2014): кубок страны 0,05 против четвертьфинала 0,53 — отношение 10,6 срезали до 4, и Мэйтленд с Бат-Эрдене играли, а не отдыхали:
# обе травмы — за три дня до ответного с «Левски» (вылет 1:2). Теперь отношение как есть, 20 — только от деления на почти ноль
SWING_LEAGUE, SWING_TIE, RATIO_MAX = 0.15, 0.5, 20     # цена исхода, когда её не посчитать: лига вначале сезона, матч на вылет


def _leg_before(x, today):
    """Первый матч пары для матча x (он может быть и через несколько дней): запись нашей игры с тем же клубом на другом поле не старше 45 дней.
    → (наши голы, их голы) или None. Групповой турнир отсекает тот, кто зовёт."""
    same = lambda a, b: bool(a and b) and (a.startswith(b) or b.startswith(a))
    for k in range(1, 46):
        f = HERE.parent / "data" / "match_live" / f"{today - timedelta(days=k)}.json"
        if not f.exists():
            continue
        m = json.load(open(f, encoding="utf-8"))
        us = m["us"]
        if "FRIENDLY" in str(m.get("comp")) or m.get("comp") != x["comp"] or (us == 0) == bool(x["home"]):
            continue
        if same(m["away"] if us == 0 else m["home"], x["opponent"]) and m.get("frames") and m["frames"][-1]["min"] >= 85:
            sc = m["frames"][-1]["score"]
            return sc[us], sc[1 - us]
    return None


def _tie_swing(x, today):
    """Цена ответного матча: шанс пройти пару при победе − при поражении сегодня. 05.04.2012: «Кайсериспор» дома 1:3 (пройти — 7 %), а матч в
    гостях по-прежнему стоил SWING_TIE и ради него отдыхали в Кубке. Нет первого матча или уровня соперника → SWING_TIE."""
    leg = _leg_before(x, today)
    if not leg:
        return SWING_TIE
    import opponent as OP
    import rating as R
    them = OP.team_ca(int(x["opp_team"], 16)) if x.get("opp_team") else OP.their_ca(x["opponent"])
    if not them:
        return SWING_TIE
    xi = R.pick_442(R.squad(mode="fast")[1])[0]
    return tie_chance(leg, x["home"], sum(p["ca"] for p in xi) / max(1, len(xi)), them, swing=True)


# 04.05.2013: репутацию клуба двигают почти только трофеи (четверть пути к рейтингу турнира × 500, проигранный финал — десятая часть; сверено с нашими
# титулами 2009 и 2011), а ниже ≈5 000 звёзды не продлевают. При 3 515: титул лиги +246, финал Кубка УЕФА +448, сам Кубок УЕФА +1 121, ЛЧ +1 621.
# Все раунды стоили одинаково. Теперь к цене раунда прибавляется шанс дойти до трофея; Кубок УЕФА = титул лиги — наша оценка
TROPHY = {"UEFA": (0.4, 0.6), "CHAMPIONS": (0.58, 0.87)}      # выход в финал и победа в нём
PASS = 0.45                                           # шанс пройти один следующий раунд: соперники не слабее нас — оценка


def rounds_after(day):
    """Плей-офф еврокубка: сколько раундов останется после этого (0 — финал). По календарю: февраль — 1/16, март — 1/8, до 18.04 — четвертьфинал."""
    md = (day.month, day.day)
    return 4 if md < (3, 1) else 3 if md < (4, 1) else 2 if md <= (4, 18) else 1 if md <= (5, 8) else 0


def trophy_worth(comp, day):
    """Прибавка к цене прохода пары: шанс дойти до финала и взять трофей."""
    a = next((v for k, v in TROPHY.items() if k in comp), None)
    if not a or not 2 <= day.month <= 5:
        return 0.0
    n = min(rounds_after(day), 3 if "CHAMPIONS" in comp else 4)      # плей-офф ЛЧ начинается с 1/8
    return a[1] if n == 0 else a[0] * PASS ** (n - 1) + a[1] * PASS ** n


def _importance(x, today):
    """Цена исхода матча для пути в ЛЧ: шанс при победе − шанс при поражении, × ценность цели."""
    import prep
    import stakes
    if "EUR" in x["comp"]:
        worth = 1 if "CHAMPIONS" in x["comp"] else UEFA_WORTH
        if not prep.same_group(str(today), x.get("opp_team")):
            when = date.fromisoformat(str(x["date"])[:10])
            final = when.month == 5 and rounds_after(when) == 0      # один матч: исход решает всё
            return (worth + trophy_worth(x["comp"], when)) * (1.0 if final else _tie_swing(x, today))
        k = stakes.group_need(x["date"])
        return worth * (FIRST_WORTH if k and k["goal"] == 1 else 1) * ((k["win"] - k["lose"]) if k else SWING_TIE)
    if "CUP" in x["comp"]:
        return CUP_WORTH * _tie_swing(x, today)
    # 02.10.2011: титул решён (51 очко против 34), а матч лиги стоил 0,15 — почти как еврокубковый: основа играла, ушибы у Хорнби и Ренатуса
    stakes.SETTLED["v"] = False
    k = stakes.need(x["date"], todo=stakes.left(x["comp"], str(today)))
    if not k and stakes.SETTLED["v"]:
        return DONE_WORTH
    return (k["win"] - k["lose"]) * (1 if k["goal"] == 1 else UEFA_WORTH) if k else SWING_LEAGUE


def rest_for(pl, unav, now, nxt, today):
    """Кому сегодня (матч now) отдых ради матча nxt: замена сегодня стоит меньше голов, чем даёт свежесть в следующем, с учётом важности обоих.
    По одному, начиная с самой дешёвой замены; вратарь не в счёт. → ([имена], пояснение)"""
    import opponent as OP
    import rating as R
    days = (date.fromisoformat(nxt["date"]) - today).days
    theirs = OP.team_ca(int(now["opp_team"], 16)) if now.get("opp_team") else OP.their_ca(now["opponent"])
    fat = FAT.get(days, 0)
    if not theirs or not fat:
        return [], "нечего считать"
    a, z = _importance(now, today), _importance(nxt, today)
    ratio = min(RATIO_MAX, z / a) if a > 0 else RATIO_MAX
    later = {p["name"] for p in R.pick_442(pl, exclude=list(unav) + (list(_euro_barred(pl)) if "EUR" in nxt["comp"] else []))[0][1:]}
    if z <= DONE_WORTH:                               # следующий ничего не решает — беречь не для чего
        return [], "следующий матч ничего не решает"
    # 20.10.2011, «Лилль»: считали без сил — свежих Хачаторяна и Карчаву «заменили без потерь» Ренатус и Хорнби с силами 85 %. Теперь — с силами
    ready = lambda p: R.fitness_factor(p)
    level = lambda t: sum((p.get("ca") or 0) * ready(p) for p in t) / 11
    fit = lambda t: sum((p.get("scores_ca") or p["scores"]).get(R.SLOTS_442[i], 0) * ready(p) for i, p in enumerate(t))
    out, cur = [], R.pick_442(pl, exclude=list(unav))[0]
    # травма сегодня = следующий матч без него: шанс (RISK, probe/knock_risk.py) × сколько голов стоит его замена там
    gone = list(unav) + (list(_euro_barred(pl)) if "EUR" in nxt["comp"] else [])
    best_next = R.pick_442(pl, exclude=gone)[0]
    per_next = GOAL_PER_PCT_EUR if "EUR" in nxt["comp"] else GOAL_PER_PCT
    pure = lambda t: sum((p.get("scores_ca") or p["scores"]).get(R.SLOTS_442[i], 0) for i, p in enumerate(t))
    need = {}
    for p in best_next[1:] if len(best_next) == 11 else []:
        t = R.pick_442(pl, exclude=gone + [p["name"]])[0]
        need[p["name"]] = max(0, 100 * (pure(best_next) - pure(t)) / pure(best_next)) * per_next if len(t) == 11 else per_next * 5
    risk = lambda p: (0.043 if (p.get("condition") or 100) < RISKY else 0.014) * need.get(p["name"], 0)
    # уставший раньше (силы ниже 98) устанет сильнее: до ×3 — оценка
    gain = lambda p: ratio * (fat * min(3, 1 + max(0, 98 - (p.get("condition") or 100)) / 5) + risk(p))
    while len(cur) == 11:
        best = None
        for p in cur[1:]:
            if p["name"] not in later:
                continue
            new = R.pick_442(pl, exclude=list(unav) + out + [p["name"]])[0]
            if len(new) != 11 or any((q.get("scores") or {}).get(R.SLOTS_442[i], 0) < SLOT_MIN for i, q in enumerate(new)):
                continue
            lost = max(100 * (level(cur) - level(new)) / theirs, 100 * (fit(cur) - fit(new)) / fit(cur)) * (GOAL_PER_PCT_EUR if "EUR" in now["comp"] else GOAL_PER_PCT)
            if lost <= gain(p) and (best is None or lost - gain(p) < best[0]):
                best = (lost - gain(p), p["name"], new)
        if not best:
            break
        out.append(best[1])
        cur = best[2]
    if ratio > RATIO_BEHIND:
        REST["later"] |= set(out)
    return out, f"важность сегодня {a:.2f}, {nxt['opponent']} ({nxt['date']}) {z:.2f}"


def _rest_log(pl, names, nxt, why, title):
    if not names:
        return {}
    cond = {p["name"]: p.get("condition") or 100 for p in pl}
    out = {n: f"бережём к {nxt['opponent']} ({nxt['date']}), силы {cond[n]:.0f}%" for n in names}
    fmapi.log({"type": "decision", "text": f"{title}: отдыхают {len(out)}", "detail": f"замена почти без потерь; {why}; " + "; ".join(f"{n}: {w}" for n, w in out.items())})
    return out


def euro_rest(pl, unav, today):
    """Еврокубковый матч в ближайшие EURO_SOON дней, а сегодня — нет: отдых тем, кого замена заменяет почти без потерь (rest_for). → {имя: почему}"""
    import fixtures as FX
    fx = FX.fixtures()
    now = next((x for x in fx if x["date"] == str(today)), None)
    soon = [x for x in fx if "EUR" in x["comp"] and 0 < (date.fromisoformat(x["date"]) - today).days <= EURO_SOON]
    if not now or "EUR" in now["comp"] or not soon:
        return {}
    try:
        return _rest_log(pl, *_with(rest_for(pl, unav, now, soon[0], today), soon[0]), "Ротация к еврокубку")
    except Exception as e:
        fmapi.log({"type": "alert", "text": "Отдых перед еврокубком не посчитан", "detail": repr(e)[:150]})
        return {}


def _with(r, nxt):
    return r[0], nxt, r[1]


TITLE_DAYS = 4                                        # матч лиги через столько дней после еврокубка


def title_rest(pl, unav, today):
    """Сегодня Кубок УЕФА (не ЛЧ), а через ≤TITLE_DAYS дня матч лиги: отдых тем, кого замена заменяет почти без потерь (rest_for). → {имя: почему}"""
    import fixtures as FX
    fx = FX.fixtures()
    now = next((x for x in fx if x["date"] == str(today)), None)
    if not now or "EUR" not in now["comp"] or "CHAMPIONS" in now["comp"]:
        return {}
    nxt = next((x for x in sorted(fx, key=lambda x: x["date"]) if x["date"] > str(today) and "BLR" in x["comp"] and "CUP" not in x["comp"]), None)
    if not nxt or (date.fromisoformat(nxt["date"]) - today).days > TITLE_DAYS:
        return {}
    try:
        return _rest_log(pl, *_with(rest_for(pl, unav, now, nxt, today), nxt), "Ротация к матчу лиги")
    except Exception as e:
        fmapi.log({"type": "alert", "text": "Отдых перед лигой не посчитан", "detail": repr(e)[:150]})
        return {}


ROLE_MIN = 0.8                                        # 25.07.2013, «Астана»: отдыхали оба полузащитника центра, и там вышел защитник Флорес с силой 8,8 из 14,5


def foreign_role(new, base):
    """Из-за отдыха кто-то встал не на своё место: сила в роли ниже ROLE_MIN его лучшей (и в составе без отдыха он там не стоял)."""
    import rating as R
    was = {(i, p["name"]) for i, p in enumerate(base)}
    s = lambda p, i: (p.get("scores") or {}).get(R.SLOTS_442[i], 0)
    return any((i, p["name"]) not in was and s(p, i) < ROLE_MIN * max(p["scores"].values()) for i, p in enumerate(new) if p.get("scores"))


def role_level(xi):
    """Средний уровень состава с поправкой на место: защитник в полузащите считается не целиком."""
    import rating as R
    k = lambda p, i: min(1.0, p["scores"].get(R.SLOTS_442[i], 0) / max(0.1, max(p["scores"].values()))) if p.get("scores") else 1.0
    return sum((p.get("ca") or 0) * k(p, i) for i, p in enumerate(xi)) / max(1, len(xi))


LEAD_SURE, LEAD_OVER = 0.995, 10                      # шанс пройти пару, ниже которого не рискуем; состав без отдыхающих сильнее соперника хотя бы на столько %


def tie_chance(leg, home, us, them, swing=False):
    """Шанс пройти пару в ответном матче: leg — (наши, их) голы первого, us и them — средний уровень составов. Голы — Пуассон с числами
    forecast_fit; при равной сумме — голы на выезде, дальше поровну. swing — вместо шанса: шанс при победе сегодня − при поражении."""
    import math
    par = json.load(open(HERE.parent / "data" / "forecast_fit.json", encoding="utf-8"))["par"]
    d = par["slope"] * (us - them) / 10 + par["home"] * (1 if home else -1)
    pois = lambda m: [math.exp(-m) * m ** k / math.factorial(k) for k in range(12)]
    p, q = pois(max(0.15, (par["total"] + d) / 2)), pois(max(0.15, (par["total"] - d) / 2))
    out, by = 0.0, {1: [0.0, 1e-9], 0: [0.0, 1e-9], -1: [0.0, 1e-9]}      # исход сегодня → [прошли, всего]
    for s in range(12):
        for c in range(12):
            a, b = leg[0] + s, leg[1] + c
            ours, theirs = (leg[0], c) if home else (s, leg[1])      # голы на выезде
            win = 1.0 if (a, ours) > (b, theirs) else 0.5 if (a, ours) == (b, theirs) else 0.0
            out += p[s] * q[c] * win
            day = by[(s > c) - (s < c)]
            day[0], day[1] = day[0] + p[s] * q[c] * win, day[1] + p[s] * q[c]
    return by[1][0] / by[1][1] - by[-1][0] / by[-1][1] if swing else out


RISKY = 95      # силы на старте 90–94 % — травма в 4,3 ± 1,2 % выходов, от 95 % — 1,4 ± 0,2 % (3 795 выходов, data/probe/knock_risk.py). 06.10.2011: Ренатус
                # после ушиба четырьмя днями раньше вышел в решённой кубковой паре (2:0) с силами ниже 95 % — травма до 19.10, за день до «Лилля»


def long_gap(today):
    """До следующего официального матча больше DONE_NEXT дней: основе лучше сыграть. Практика без игр падает (Ренатус: 100 → 81 за 12 дней
    травмы; здоровые за 9 дней без матчей — 97–100, точнее скажет data/sharp_track.json), а каждый её процент — 0,3 % силы игрока (0xA8DAA0). 06.10.2011: Кубок после 2:0, следующий матч — через две недели."""
    import fixtures as FX
    nxt = min((str(x["date"]) for x in FX.fixtures() if str(x["date"]) > str(today) and "FRIENDLY" not in x["comp"]), default=None)
    return bool(nxt) and (date.fromisoformat(nxt) - today).days > DONE_NEXT


def lead_rest(pl, unav, rest, today):
    """Ответный матч кубковой или еврокубковой пары, а запас уже решает (18.07.2010: 5:0, и в первом матче травмированы Ренатус и Карчава):
    сильнейшие отдыхают, пока состав без них проходит с шансом не ниже LEAD_SURE и сильнее соперника на LEAD_OVER %. Вратаря не трогаем.
    → {имя: почему}"""
    import fixtures as FX
    import opponent as OP
    import prep
    import rating as R
    now = next((x for x in FX.fixtures() if x["date"] == str(today)), None)
    if not now or not ("EUR" in now["comp"] or "CUP" in now["comp"]):
        return {}
    leg = prep.first_leg(now["opponent"], now["home"])
    if not leg or leg[0] - leg[1] < 2:
        return {}
    gap = long_gap(today)
    theirs = OP.team_ca(int(now["opp_team"], 16)) if now.get("opp_team") else OP.their_ca(now["opponent"])
    if not theirs:
        return {}
    level = role_level
    out = {}
    xi, _ = R.pick_442(pl, exclude=list(unav) + list(rest))
    for p in sorted(xi[1:], key=lambda p: -(p.get("ca") or 0)):
        if gap and (p.get("condition") or 100) >= RISKY:
            continue
        new, _ = R.pick_442(pl, exclude=list(unav) + list(rest) + list(out) + [p["name"]])
        if len(new) < 11 or foreign_role(new, xi) or any((q.get("scores") or {}).get(R.SLOTS_442[i], 0) < SLOT_MIN for i, q in enumerate(new)):
            continue
        t = tie_chance(leg, now["home"], level(new), theirs)
        if t >= LEAD_SURE and level(new) >= theirs * (1 + LEAD_OVER / 100):
            out[p["name"]] = f"первый матч {leg[0]}:{leg[1]}, без него проходим с шансом {t:.1%}"
    if out:
        fmapi.log({"type": "decision", "text": f"Ротация в решённой паре: отдыхают {len(out)}", "detail": f"{now['opponent']}, первый матч {leg[0]}:{leg[1]}; "
                   + "; ".join(f"{n}: {w}" for n, w in out.items())})
    return out


EASY = 60                                             # % перевеса состава: 60–99 % — 9 побед из 10, голы 2,8:0,3 (все карьеры, 09.08.2009)

EASY_EUR = 100                                        # Кубок УЕФА и Интертото: 04.07.2011, андоррцы (уровень 58 против наших 150) за три дня до БАТЭ — отдыхал
                                                      # один. Порог выше: +100 % и больше — 2 победы из 2, 7:0; от +60 % — 7 из 7. В Лиге чемпионов — сильнейшие
DONE_WORTH = 0.01                                     # матч лиги, который уже ничего не решает
DONE_OVER, DONE_NEXT = 15, 8                          # такой матч: основа отдыхает, пока состав без неё сильнее соперника на 15 % (проигрывать — терять мораль);
                                                      # следующий матч позже чем через 8 дней — основа играет (long_gap)
EASY_MAX = 8                                          # 14.08.2010, Кубок: +104 %, отдыхали четверо (осталось +91 %), а Ортис, Галан, Джурински, Аветисян, Кёртис
                                                      # играли через три дня после «Рейнджерс». Предел 4 здесь лишний: хватает условий EASY и SLOT_MIN


def easy_rest(pl, unav, rest, today):
    """Соперник намного слабее (не Лига чемпионов, не товарищеский): сильнейшие отдыхают, пока состав без них сильнее соперника хотя бы на EASY %.
    Травма или карточка основного дороже, чем разница между +100 % и +60 %; запасные и молодые получают игру. Сначала уставшие, затем
    самые сильные; вместе с ротацией к еврокубку — не больше EASY_MAX. Вратаря не трогаем. → {имя: почему}"""
    import fixtures as FX
    import opponent as OP
    import rating as R
    now = next((x for x in FX.fixtures() if x["date"] == str(today)), None)
    if not now or "CHAMPIONS" in now["comp"] or "FRIENDLY" in now["comp"]:
        return {}
    easy = EASY_EUR if "EUR" in now["comp"] else EASY
    if "EUR" in now["comp"]:
        import prep
        leg = prep.first_leg(now["opponent"], now["home"])
        if leg and leg[0] < leg[1]:                   # первый матч проиграли — не до отдыха
            return {}
    done = False
    try:
        import stakes
        done = stakes.settled(today)
    except Exception as e:
        fmapi.log({"type": "alert", "text": "Решён ли исход лиги, не посчитано", "detail": repr(e)[:150]})
    gap = long_gap(today)
    if done:
        easy = DONE_OVER
    theirs = OP.team_ca(int(now["opp_team"], 16)) if now.get("opp_team") else OP.their_ca(now["opponent"])
    if not theirs:
        return {}
    over = lambda xi: 100 * (role_level(xi) - theirs) / theirs
    out = {}
    xi, _ = R.pick_442(pl, exclude=list(unav) + list(rest))
    if over(xi) < easy:
        return {}
    tired = lambda p: (p.get("condition") or 100) >= REST_COND
    for p in sorted(xi[1:], key=lambda p: (tired(p), -(p.get("ca") or 0))):
        if len(rest) + len(out) >= EASY_MAX:
            break
        if gap and (p.get("condition") or 100) >= RISKY:
            continue
        new, _ = R.pick_442(pl, exclude=list(unav) + list(rest) + list(out) + [p["name"]])
        if len(new) == 11 and over(new) >= easy and not foreign_role(new, xi) and all((q.get("scores") or {}).get(R.SLOTS_442[i], 0) >= SLOT_MIN for i, q in enumerate(new)):
            out[p["name"]] = f"{'матч ничего не решает' if done else 'соперник намного слабее'}: без него перевес {over(new):.0f}%"
    if out:
        fmapi.log({"type": "decision", "text": f"Ротация против слабого: отдыхают {len(out)}", "detail": f"{now['opponent']}, перевес основы {over(xi):.0f}%; "
                   + "; ".join(f"{n}: {w}" for n, w in out.items())})
    return out


def anchor(tries=8):
    """После паузы — в «якорь»: экран тактик клуба, без окон (пользователь 18.12.2026). Начатое пользователем
    не подтверждаем: окна закрываем отменой (Cancel/No/Close…), модальные экраны — их пунктом Cancel/Back или Esc.
    Живой матч не трогаем — его ведёт match.py."""
    if "MATCH_SCREEN" in U.current_screens() and not U.current_dialogs():
        return True
    steps = []
    for _ in range(tries):
        dlg = U.current_dialogs()
        menu = [b for b in U.buttons(["POPUP_BUTTON"]) if b.get("text") == "Manager" and b["abs"] != (0, 0)]
        if not dlg and menu:
            break
        hit = None
        for t in SAFE_CLOSE:
            b = [x for x in U.buttons(["ACTION_BUTTON", "TEXT_BUTTON"]) if x.get("text") == t and x["abs"] != (0, 0)]
            if b:
                hit = t
                U.press_addr(b[0]["addr"], None, f"Якорь: {t}")
                break
        if not hit and not dlg:
            for t in ("Cancel", "Back", "Close"):
                if U.modal_menu_of(t):
                    hit = t
                    U.choose_modal(t, why=f"Якорь: {t} (меню экрана)")
                    break
        if not hit:
            hit = "Esc"
            M.get("/key", vk=0x1B)
        steps.append(f"{U.screen_root()[0]}: {hit}")
        time.sleep(1.2)
    try:
        if not U.current_dialogs():
            U.open_menu_link("Manager", "Baranovichi Tactics")
            time.sleep(1.5)
    except Exception as e:
        fmapi.log({"type": "alert", "text": "После паузы якорь не открылся", "detail": f"{repr(e)[:120]} | {'; '.join(steps)[:200]}"})
        return False
    if steps:
        fmapi.log({"type": "system", "text": "После паузы вернулись к якорю (тактики клуба)", "detail": "; ".join(steps)[:300]})
    return True


HUNG = HERE.parent / "data" / "hung.json"      # причина для присмотра (revive.py)


def processing():
    """Игра считает день: вместо «Continue» наверху написано «Processing»."""
    return any((b.get("text") or "").startswith("Processing") for b in U.buttons(["TEXT_BUTTON"]))


def guard_native():
    """Игра показала окно Windows (ошибка файла и т. п.) и ждёт ответа: записать его текст и отдать присмотру — починит файлы и перезапустит."""
    import settings_guard as G
    t = G.native_dialog(M._pid)
    if t and t.startswith("Warning"):
        # 19.12.2026 (пользователь): 17.04.2013 на 84′ (2:0) не закрылось с первого OK → SystemExit → присмотр перезапустил игру и загрузил сейв, матч пропал. Предупреждение —
        # не поломка: закрываем, сколько нужно, и НИКОГДА не перезапускаем из-за него
        ok = False
        for _ in range(6):
            ok = G.press_ok(M._pid)
            if ok or not G.native_dialog(M._pid):
                break
            time.sleep(1)
        fmapi.log({"type": "alert", "text": "Предупреждение игры закрыто" if ok else "Предупреждение игры не закрылось — играем дальше, без перезапуска", "detail": t[:250]})
        return
    if t:
        json.dump({"why": f"окно Windows «{t[:150]}»", "at": time.time()}, open(HUNG, "w", encoding="utf-8"), ensure_ascii=False)
        raise SystemExit("игра показала окно Windows: " + t[:150])


def wait_processing(idle_limit=60):
    """Пока игра считает — ничего не нажимать. 31.08.2006: скрипт стал быстрее, отсчитал свои попытки за полторы минуты и жал кнопки поверх
    «Processing»; игра при этом замерла (0 с процессора). Замерла на idle_limit секунд → записать причину и отдать присмотру на перезапуск."""
    t0, cpu, still = time.time(), None, time.time()
    while processing():
        guard_native()
        now = M.cpu_seconds()
        if cpu is None or now is None or now - cpu > 0.5:
            cpu, still = now, time.time()
        if time.time() - still > idle_limit:
            json.dump({"why": f"игра замерла на обработке дня {game_date()}", "at": time.time()}, open(HUNG, "w", encoding="utf-8"), ensure_ascii=False)
            raise SystemExit("игра замерла на обработке дня")
        time.sleep(0.5)
    return time.time() - t0


def _settle(day):
    """После «Continue»: не глухие 2 с, а до первого события — сменился день, пришло письмо, открылось окно; иначе игра ещё считает, ждём до 2 с."""
    import inbox
    import inbox_mem as I
    try:
        count = lambda: M.u32(I.human() + 0x3C) & 0xFFFF
        n, t0 = count(), time.time()
        while time.time() - t0 < 2:
            time.sleep(0.1)
            if game_date() != day or count() != n:
                time.sleep(0.3)                                 # дорисовать экран
                return
    except Exception:
        time.sleep(2)


_LAPS = {"t": None, "sum": {}, "n": 0, "d": None}


def _lap(name):
    """16.12: где цикл теряет время — сумма секунд по шагам за игровой день → data/loop_times.jsonl."""
    now = time.time()
    if _LAPS["t"]:
        _LAPS["sum"][name] = round(_LAPS["sum"].get(name, 0) + now - _LAPS["t"], 2)
    _LAPS["t"] = now
    if name == "Continue":
        _LAPS["n"] += 1
        d = str(game_date())
        if _LAPS["d"] != d:
            with open(HERE.parent / "data" / "loop_times.jsonl", "a", encoding="utf-8") as f:
                f.write(json.dumps({"date": _LAPS["d"], "presses": _LAPS["n"], "total": round(sum(_LAPS["sum"].values())), **_LAPS["sum"]}, ensure_ascii=False) + "\n")
            _LAPS.update(sum={}, n=0, d=d)


def advance(days=1, save_name="Baranovichi Fair", timeout=3600):
    start = game_date()
    target = start + timedelta(days=days)
    _load_refresh()
    try:
        answer_known_dialog()                     # 31.08.2006: прогон встал на известном вопросе — сперва ответить
    except Exception as e:
        fmapi.log({"type": "alert", "text": "Вопрос с прошлого прогона не разобран", "detail": repr(e)[:150]})
    try:                                          # 12.11: прогон остановили на окне контракта — потом ни одно новое окно не открывалось
        if U.shown_screen()[0] == "CONTRACT_OFFER_SCREEN":
            U.open_menu_link("Manager", "Baranovichi Tactics")
            time.sleep(2)
    except Exception as e:
        fmapi.log({"type": "alert", "text": "Окно контракта с прошлого прогона не закрыто", "detail": repr(e)[:150]})
    t0 = time.time()
    while game_date() < target and time.time() - t0 < timeout:
        U.BRIEF[0] = False
        t0 += _user_pause()
        guard_native()
        wait_processing()
        if handle_save_dialog(save_name):
            continue
        import match as MA
        if MA.pending_confirm():                                         # недоподтверждённый выход на матч
            # 20.12.2026 (разбор: 18.03 и 18.04.2012 — матч без выбора состава и подготовки, оба проиграны): окно выхода на матч
            # открылось от Continue, а состав сегодня не выбирали → «No» и обычная подготовка дня матча
            if LINEUP_DAY["d"] != str(game_date()):
                no = [b for b in U.buttons(["ACTION_BUTTON"]) if b.get("text") in ("No", "Cancel") and b["abs"] != (0, 0)]
                if no:
                    U.press_addr(no[0]["addr"], None, "Выход на матч без состава → No")
                    # 25.01.2008: в межсезонье у товарищеских кнопки «Go To Match» до Continue нет (04.01, 18.01.2008) — это обычный путь, не поломка
                    try:
                        import fixtures as _F
                        friendly = any("FRIENDLY" in f["comp"] and str(f["date"])[:10] == str(game_date()) for f in _F.fixtures())
                    except Exception:
                        friendly = False
                    fmapi.log({"type": "review" if friendly else "alert",
                               "text": "Товарищеский: выход на матч открыл Continue — отказались, готовим день матча" if friendly else
                               "Матч чуть не начался без выбора состава — отказались, готовим день матча",
                               "detail": f"окно выхода на матч открыл Continue; перед ним видели: {_GO['seen'] if _GO['d'] == str(game_date()) else 'не ждали'}"})
                    time.sleep(1.5)
                    if is_match_day():
                        U.BRIEF[0] = False
                        play_match()
                        continue
            MA.go_to_match()
            n, on, _ = MA.check_eleven(__import__("lineup").first_team())
            if n != 11:
                raise RuntimeError(f"на поле {n}: {on}")
            finish_match()
            continue
        if "MATCH_SCREEN" in U.current_screens() or "TACTIC_SCREEN" in U.current_screens():
            finish_match()                                               # матч уже идёт/закончен
            continue
        # 20.12.2026 (18.05.2014, финал кубка с Нафтаном): после разговора перед матчем открылся PERSON_SCREEN, матч-центра нет — прогон
        # упал, а после перезапуска 4 минуты жал Continue/«Next Response» на NEWS_SCREEN: матч стоял на 00:00 с кнопкой «Back To Match»
        if _back_to_match():
            finish_match()
            continue
        _lap("матч/экраны")
        U.BRIEF[0] = True                                                # между днями окна сами не меняются — ищем их раз в 0,4 с
        if answer_known_dialog():
            continue
        if (HERE.parent / "data" / "pre_match_stats.json").exists():   # отчёт матча, когда статистика обновится
            try:
                import match_report
                match_report.after()
            except Exception as e:
                fmapi.log({"type": "alert", "text": "Отчёт матча не собран", "detail": str(e)})
        if "TACTIC_LIST_DIALOG" in U.current_dialogs():      # 20.06.2007: прогон остановили посреди импорта тактики — список остался открытым
            __import__("user_tactics").close_ok()
            time.sleep(1)
        import match as _MA
        if _MA.to_numbers():                          # 27.05.2006: прогон перезапустился на вопросе о номерах
            _MA.submit_numbers_if_needed()
            continue
        if "TRANSFER_REASON_DIALOG" in U.current_dialogs():      # 03.07.2006: остался вопрос о сделке с прошлого прогона → «No», письмо разберём заново
            no = [b for b in U.buttons(["ACTION_BUTTON"]) if b.get("text") == "No" and b["abs"] != (0, 0)]
            if len(no) == 1:
                U.press_addr(no[0]["addr"], None, "Незакрытый вопрос о сделке: No")
                fmapi.log({"type": "system", "text": "Закрыт вопрос о сделке, оставшийся с прошлого прогона"})
                time.sleep(2)
                continue
        sys.path.insert(0, str(HERE.parent / "engine")) if str(HERE.parent / "engine") not in sys.path else None
        if __import__("info_box").close():                       # 30.03.2007: сообщение с одной кнопкой OK держало Continue
            continue
        if U.current_dialogs():
            fmapi.log({"type": "system", "text": f"Continue остановлен: открыт диалог {U.current_dialogs()}"})
            return game_date()
        _lap("диалоги")
        if is_match_day():
            flag = HERE.parent / "data" / "pause_before_match"
            if flag.exists():                     # отладка: остановиться в день матча (экран свободен для опыта)
                flag.unlink()
                fmapi.log({"type": "system", "text": "Пауза перед матчем (флаг pause_before_match) — прогон остановлен"})
                return game_date()
            U.BRIEF[0] = False
            play_match()
            continue
        _lap("день матча?")
        try:                                                             # 16.12: один разборщик всех писем (auto/inbox.py); ниже — запасные проверки
            if __import__("inbox").sweep(stuck=_STUCK["n"] == 5):
                continue
        except SystemExit:
            raise
        except Exception as e:
            fmapi.log({"type": "alert", "text": "Разбор писем не удался", "detail": repr(e)[:200]})
        _lap("письма")
        import offers
        if offers.handle():                                              # предложение блокирует Continue
            continue
        _lap("предложения")
        import press                                                     # 15.12: вопрос прессы блокирует Continue
        if press.answer():
            continue
        _lap("пресса")
        if answer_friendly():                                            # 05.02.2007: приглашение держит Continue
            continue
        if answer_manager_contract() is True:                                    # 01.09: контракт самому менеджеру
            continue
        _lap("контракт менеджера")
        try:                                                             # 23.09: «X rejects contract» + Negotiate ждёт нашего ответа
            sys.path.insert(0, str(HERE.parent / "engine"))
            import staff_hire
            if staff_hire.negotiate():
                continue
        except Exception as e:
            fmapi.log({"type": "alert", "text": "Переговоры не удались", "detail": repr(e)[:200]})
        _lap("переговоры")
        try:
            if accept_pending():                                         # 20.09: все ждущие «Accept», где бы они ни лежали
                continue
        except Exception as e:
            fmapi.log({"type": "alert", "text": "Ждущие контракты не проверены", "detail": str(e)[:150]})
        _lap("ждущие Accept")
        if accept_own_signing():                                         # согласованный контракт блокирует Continue
            continue
        _lap("свои подписания")
        refresh_engine()
        try:                                                             # 29.05.2010: молодые запасные основы — на матч дубля и назавтра обратно
            if not U.current_dialogs() and any(b.get("text") == "Manager" for b in U.buttons(["POPUP_BUTTON"])):
                import reserves
                reserves.visit(str(game_date()))
        except Exception as e:
            fmapi.log({"type": "alert", "text": "Молодых на матч дубля не отправили", "detail": repr(e)[:200]})
        _lap("обновление движка")
        d_before = game_date()
        if _SAVED["due"] and can_save()[0]:                              # после матча игра не дала сохраниться — сохраняемся при первой возможности
            try:
                save_game()
                _SAVED.update(d=d_before, due=False)
            except Exception as e:
                fmapi.log({"type": "alert", "text": "Отложенное сохранение не удалось", "detail": repr(e)[:150]})
        if _BOARD_DAY["d"] != d_before:                                  # персонал на пульте — раз в игровой день
            _BOARD_DAY["d"] = d_before
            try:                                                         # 16.12: зимой матчей нет, а сохраняли только после них
                _SAVED["d"] = _SAVED["d"] or d_before
                if (d_before - _SAVED["d"]).days >= SAVE_EVERY:
                    save_game()
                    _SAVED["d"] = d_before
            except Exception as e:
                fmapi.log({"type": "alert", "text": "Плановое сохранение не удалось", "detail": repr(e)[:150]})
            try:
                sys.path.insert(0, str(HERE.parent / "engine"))
                import coach_search
                import export_state as ES                                # 16.12: 13 с в день впустую → когда состав штаба сменился, иначе раз в 3 дня (refresh)
                t0_ = M.u32(M.u32(ES.find_club("FC Baranovichi") + 0x68))
                now_ = (M.mem(t0_ + 0xA8, 1)[0], M.mem(t0_ + 0x8C, 1)[0])     # тренеры, физио
                if _BOARD_DAY.get("staff") != now_:
                    _BOARD_DAY["staff"] = now_
                    coach_search.board()
            except Exception:
                pass
            try:
                __import__("honest").charge_month(d_before)              # честная игра: полное содержание баз, раз в месяц
                if not _BOARD_DAY.get("money") or (d_before - _BOARD_DAY["money"]).days >= 7:
                    _BOARD_DAY["money"] = d_before
                    __import__("money_plan").check()                     # хватит ли денег до весны (зимой домашних матчей нет)
            except Exception as e:
                fmapi.log({"type": "alert", "text": "Прогноз денег не построен", "detail": repr(e)[:150]})
            try:                                                         # 30.09: каждый день, а не раз в три: кого игра сбросила в General
                import rating
                import training
                _, sq = rating.squad(mode="fast")
                if any(training.player_schedule(p["ptr"]) < (6 if rating.familiarity(p["position_raw"], "GK") < 0.7 else 1) for p in sq):       # 0–5 — стандартные расписания, у нас все на своих
                    training.ensure_v3_typed()
            except Exception as e:
                fmapi.log({"type": "alert", "text": "Расписания не проверены", "detail": repr(e)[:150]})
            try:                                                         # 26.01: клуб согласился или назвал цену → контракт игроку / принять условия
                __import__("transfers").rejected()                       # отказы клубов — сразу освобождаем место
                __import__("transfers").answers()
                __import__("transfers").decisions()                      # 06.05.2007: отказы игроков → причина и один повтор
                __import__("transfers").retry()
            except Exception as e:
                fmapi.log({"type": "alert", "text": "Письма о покупках не разобраны", "detail": repr(e)[:200]})
        _lap("раз в день")
        # 23.12.2026 (06.01 и 14.01.2017: «Матч чуть не начался без выбора состава»): день матча проверяли в начале круга, а кнопка
        # «Go To Match» появлялась, пока шли работы дня; Continue открывал выход на матч. Перед Continue — проверка ещё раз
        if LINEUP_DAY["d"] != str(game_date()) and _go_ready(d_before):
            continue
        press_continue()
        _settle(d_before)
        _lap("Continue")
        # 15.12: Continue не двигает дату (24.05: вопрос прессы во входящих, не на экране) → 5 раз подряд →
        # открыть входящие, «Next Response», ответить (press.answer)
        _STUCK["n"] = _STUCK["n"] + 1 if game_date() == d_before and not _fixture_today() else 0
        if _STUCK["n"] == 0:
            _STUCK["since"] = time.time()
        if _STUCK["n"] in (2, 8):                     # 26.01: игра держала Continue из-за письма «можно говорить о контракте»
            try:
                if __import__("transfers").answers():
                    continue
            except Exception as e:
                fmapi.log({"type": "alert", "text": "Письма о покупках не разобраны", "detail": repr(e)[:200]})
        if _STUCK["n"] in (1, 3, 6, 9):               # 30.08: Шалай ждал «Accept» — «Next Response» активна, значит, ждут нас
            m = U.modal_menu_of("Next Response")
            if m and not (U.item_props(m[1]).get("disa") or 0) & 1:
                press.open_next_response()
                try:                               # 24.04.2007: «has agreed to terminate his contract for a fee of…»
                    __import__("transfer_list").answer_letter()
                except Exception as e:
                    fmapi.log({"type": "alert", "text": "Письмо о расторжении не разобрано", "detail": repr(e)[:200]})
                continue                           # наверху цикла: offers / press / accept_own_signing
        if _STUCK["n"] >= 4:                       # 04.11.2006: было 12 — по 35 с впустую, долгую обработку дня теперь ждёт wait_processing. 15.12: обработка дня в паузу ЧМ ~60 с — 5 было мало
            _STUCK["n"] = 0
            try:
                import press
                press.open_next_response()
                if not press.answer():
                    key = str(game_date())
                    if time.time() - _STUCK.get("last", 0) > 90:      # 24.03.2007: утренние письма и вечер после матча складывались в одно «игра стоит»
                        _STUCK.pop(key, None)
                        _STUCK.pop("first " + key, None)
                    _STUCK["last"] = time.time()
                    late = time.time() - _STUCK.get("first " + str(game_date()), time.time()) > 60      # 14.12.2006: письма подряд — обычное дело, тревога — когда правда долго
                    fmapi.log({"type": "alert" if late else "system", "text": "Continue не двигает дату, вопроса прессы нет",
                               "detail": f"экраны {U.current_screens()}, диалоги {U.current_dialogs()}"})
                    # 24.12.2007: письмо об аренде Пюзины ждало Accept, прогон 9 минут молча жал Continue → на третий раз остановка с текстом письма
                    _STUCK[str(game_date())] = _STUCK.get(str(game_date()), 0) + 1
                    _STUCK.setdefault("first " + str(game_date()), time.time())      # 14.02.2007: считали с начала дня вместе с покупками — сдались через полминуты
                    if _STUCK[str(game_date())] >= 3 and time.time() - _STUCK["first " + str(game_date())] > 180:
                        tx = " | ".join(t[3][:160] for t in U.screen_texts(("TEXT",)) if len(t[3]) > 25)[:500]
                        bt = [b.get("text") for b in U.buttons(["ACTION_BUTTON"]) if b["abs"] != (0, 0) and b.get("text")]
                        fmapi.log({"type": "alert", "text": "Игра стоит: это письмо скрипт не умеет", "detail": f"{tx}; кнопки {bt}"})
                        raise SystemExit("игра стоит: письмо без правила")
            except Exception as e:
                # 19.06 и 30.06.2009: игра сама считала день дольше обычного (конец месяца, контракты) и не отвечала — ждём, это не поломка
                busy = "main thread timeout" in str(e)
                fmapi.log({"type": "system" if busy else "alert",
                           "text": "Игра считает день дольше обычного — ждём" if busy else "Застревание Continue: разбор не удался", "detail": str(e)[:200]})
    fmapi.log({"type": "action", "text": f"Игра продвинута: {start} → {game_date()}"})
    return game_date()


M3_MIN_UNITS = 227       # запасное значение ≈ $1 700/мес (лимит совета для игрока на 15.12)
M3_USD_PER_UNIT = 7.5    # 400 ед. ≈ $3 000/мес (MODS.md M3, шаг 6)


def m3_units():
    """15.12 (пользователь): лимит зарплаты персонала = лимиту совета для ИГРОКА (не выше лимита команды, но и не
    $140 у тренера при $1 000–1 700 у игроков). Берём максимум wage_limit из последних проверок signing (data/signing.json)."""
    try:
        d = json.load(open(HERE.parent / "data" / "signing.json", encoding="utf-8"))
        lim = max((c.get("wage_limit") or 0) for c in d.get("checked", []))
        sent = json.load(open(HERE.parent / "data" / "contracts_sent.json", encoding="utf-8"))      # 22.09: совет поднял до $2 000
        lim = max([lim] + [(v.get("result") or {}).get("limit") or 0 for v in sent.values()])
        if lim > 0:
            return round(lim / M3_USD_PER_UNIT)
    except Exception:
        pass
    return M3_MIN_UNITS


def enable_mods():
    """Включить моды хука для нашего клуба (после загрузки сейва и при каждом обновлении движка; идемпотентно).
    M3 v2 (14.12, баг лимита зарплаты персонала — решение пользователя): обёртка CLUB_FINANCE::vfunc+0x28."""
    try:
        sys.path.insert(0, str(HERE.parent / "engine"))
        import rating as R
        fin = M.u32(R.ES.find_club("FC Baranovichi") + 0x118)
        r = M.get("/m3", fin=hex(fin), min=str(m3_units()))
        if not __import__("honest").on():
            stadium_limit()
        staff_veto_off()
        __import__("mod_m8").install()                # порог совета на базы = цена работ · 1.3
        __import__("mod_m5").install()                # телеправа белорусских лиг — от рейтинга лиги
        __import__("mod_m11").install()               # лимит легионеров в Беларуси снят
        __import__("mod_m13").install()               # требования игроков к клубу — по новым рейтингам лиг
        if not __import__("honest").on():             # в честной игре срок самой игры, 90–180 дней, и потолок стадиона тоже её
            __import__("mod_m12").install()           # базы по нашей просьбе — за 30–45 дней
        __import__("mod_m9").install()                # базы остальных клубов: порог £3,5 млн → £750 000
        __import__("mod_m2").install()                # спонсоры: рейтинг дивизиона за рейтингом страны, рост клуба → новый контракт
        return r
    except Exception as e:
        fmapi.log({"type": "alert", "text": "Мод M3 не включён", "detail": str(e)})
        return None


STADIUM_LIMIT = 125_000      # предел самой игры (0x1E848 в 0x765DD0)


def stadium_limit():
    """Мод M6 (пользователь 15.12) игра пишет, когда прибавка = STADIUM+0x44 (потолок из базы) − +0x38 (вместимость) < 1000 (0x765DD0).
    Поднимаем потолок стадиона нашего клуба. Было 12 000 при вместимости 3 000. → (было, стало)."""
    import rating as R
    club = R.ES.find_club("FC Baranovichi")
    st = M.u32(M.u32(M.u32(club + 0x68)) + 0x68)
    if M.rtti(st) != ".?AVSTADIUM@@":
        raise RuntimeError("стадион клуба не прочитан")
    cap, lim = M.u32(st + 0x38), M.u32(st + 0x44)
    if not 0 < cap <= STADIUM_LIMIT or lim > 200_000:
        raise RuntimeError(f"странные данные стадиона: {cap}/{lim}")
    if lim < STADIUM_LIMIT:
        M.write(st + 0x44, struct.pack("<I", STADIUM_LIMIT))
        fmapi.log({"type": "system", "text": f"Мод M6: потолок стадиона {lim} → {STADIUM_LIMIT}", "detail": f"вместимость {cap}"})
    return lim, M.u32(st + 0x44)


STAFF_VETO, STAFF_VETO_OLD, STAFF_VETO_NEW = 0x872AA0, bytes.fromhex("83ec0c538b"), bytes.fromhex("31c0c21000")


def staff_veto_off():
    """Мод M7 (пользователь 12.09): совет отменяет согласованный контракт, если
    тренеров ≥ рекомендация + 5 (физио/скаутов ≥ рекомендация + 1) — 0x872AA0, единственный вызов 0x8891EC, только для клуба
    под управлением человека. Функция сразу возвращает 0 («можно»): xor eax,eax; ret 10h. Только память процесса."""
    now = M.mem(STAFF_VETO, 5)
    if now == STAFF_VETO_NEW:
        return "уже стоит"
    if now != STAFF_VETO_OLD:
        raise RuntimeError(f"M7: неожиданные байты {now.hex()} — не трогаю")
    M.write(STAFF_VETO, STAFF_VETO_NEW)
    if M.mem(STAFF_VETO, 5) != STAFF_VETO_NEW:
        raise RuntimeError("M7: запись не прошла")
    fmapi.log({"type": "system", "text": "Мод M7: запрет совета на новых тренеров, физио и скаутов снят", "detail": "0x872AA0 → return 0"})
    return "поставлен"


def prefer_wages():
    """В новом контракте менеджера совет даёт пары «бюджет зарплат — трансферный бюджет» (панель budget negotiation: списки wbuw / tbuw, выбор одного
    меняет другой, 0x5B28D0). Берём наибольший бюджет зарплат (пользователь 17.12.2026; 2007/08: покупки $0–16 тыс. при трансферном бюджете $112 тыс., потолок зарплат выбран до доллара).
    Не трогаем, если трансферов на это не останется на уже обещанные покупки. → строка для журнала"""
    import re
    sys.path.insert(0, str(HERE.parent / "engine"))
    import transfers as T

    def money(t):                                        # «$75.5K p/m» → 75 500 (до 13.11.2010 точку выбрасывали: 755 000 — больше, чем «$98K»)
        m = re.search(r"\$\s*([\d,]+(?:\.\d+)?)\s*([KM]?)", t or "")
        return float(m.group(1).replace(",", "")) * {"K": 1e3, "M": 1e6}.get(m.group(2), 1) if m else 0
    lists = []
    for b in U.buttons(["POPUP_BUTTON"]):
        if b["abs"] == (0, 0):
            continue
        items = U.popup_items(b["addr"])
        if len(items) >= 2 and all("$" in t for t, _, _ in items):
            lists.append((b, items))
    if len(lists) < 2:
        return "бюджеты: выбора нет"
    # 13.11.2010: порядок списков на экране разный — 01.09.2008 и 01.09.2010 первым шёл трансферный, и вместо зарплат взяли наибольший
    # трансферный ($1,5 млн): потолок зарплат упал с ≈$92 тыс. до $61 тыс. в месяц. Зарплатный узнаём по «p/m» в строках
    monthly = [x for x in lists if all("p/" in t for t, _, _ in x[1])]
    yearly = [x for x in lists if not any("p/" in t for t, _, _ in x[1])]
    if len(monthly) != 1 or len(yearly) != 1:
        fmapi.log({"type": "alert", "text": "Контракт менеджера: не понял, где бюджет зарплат, — оставил как предложил совет", "detail": str([[t for t, _, _ in x[1]] for x in lists])[:300]})
        return "бюджеты не меняли"
    wage, transfer = monthly[0], yearly[0]
    best = max(wage[1], key=lambda x: money(x[0]))
    need = T.pending_usd()
    U.choose(wage[0]["addr"], best[0], "Контракт менеджера: бюджет зарплат — наибольший")
    time.sleep(1)
    now = next((b.get("text") for b in U.buttons(["POPUP_BUTTON"]) if b["addr"] == transfer[0]["addr"]), "?")
    if money(now or "0") < need:                         # обещанные покупки важнее: шаг назад
        U.choose(wage[0]["addr"], wage[0].get("text") or wage[1][0][0], "Контракт менеджера: бюджет зарплат как был — трансферов не хватит")
        return f"бюджет зарплат не меняли: трансферный {now} меньше обещанного ${need:,.0f}"
    return f"бюджет зарплат {best[0]} (из {[t for t, _, _ in wage[1]]}), трансферный {now}"


def answer_manager_contract():
    """Новость «… offer <фамилия> new contract» держит Continue (01.09.2006): View Offer → Accept Offer → Yes."""
    surname = json.load(open(HERE / "new_game.json", encoding="utf-8"))["manager"]["last_name"]
    b = [x for x in U.buttons(["ACTION_BUTTON"]) if x.get("text") == "View Offer" and x["abs"] != (0, 0)]
    if not b or not any(f"offer {surname}" in t[3] or f"{surname} new contract" in t[3] for t in U.screen_texts(("TEXT",))):
        return False
    U.press_addr(b[0]["addr"], "Контракт менеджера: View Offer")
    time.sleep(3)
    terms = [t[3] for t in U.screen_texts(("TEXT",)) if t[3].startswith("- ")]
    if not any("Baranovichi have offered you" in t for t in terms):      # 07.08.2011: контракт принимаем только от своего клуба
        fmapi.log({"type": "alert" if not terms else "decision", "text": "Контракт менеджера не от Барановичей — не принимаем", "detail": " ".join(terms)[:300]})
        U.open_menu_link("Manager", "Baranovichi Tactics")
        return "чужой" if terms else False
    try:
        terms.append(prefer_wages())
    except Exception as e:
        fmapi.log({"type": "alert", "text": "Контракт менеджера: бюджеты не выбраны — как предложил совет", "detail": repr(e)[:200]})
    U.confirm_screen("CONTRACT_OFFER_SCREEN", "Accept Offer")
    time.sleep(3)
    y = [x for x in U.buttons(["ACTION_BUTTON"]) if x.get("text") == "Yes" and x["abs"] != (0, 0)]
    if U.screen_root()[0] != "YES_NO_DIALOG" or len(y) != 1:
        fmapi.log({"type": "alert", "text": "Контракт менеджера: нет окна подтверждения", "detail": U.screen_root()[0]})
        return False
    U.press_addr(y[0]["addr"], "Контракт менеджера: Accept — Yes")
    time.sleep(3)
    fmapi.log({"type": "decision", "text": "Контракт менеджера принят", "detail": " ".join(terms)[:400]})
    return True


LOAD_DIALOG, FILE_DLG_HANDLER = 0x004F0080, 0xE6E140   # 15.12: «Please select a saved game to load» (cdecl) / обработчик


def load_game(name="Baranovichi Fair", timeout=300):
    """Загрузка выбранного сейва прямо из игры (без главного меню): диалог 0x4F0080 → список файлов диалога
    (+0x204 массив, get = vfunc+0x2C; +0x20C число; элемент: +0xC длина, +0x12 имя UTF-16) → выбранный номер +0x214
    → событие 'doub' (как двойной клик: для файла — загрузка). Только чтение файла; защищённые сейвы загружать можно
    (не пишем), но по умолчанию — тестовый. Проверено 15.12: «Baranovichi API» загружен за ~11 с."""
    import struct
    M.get("/call", fn=hex(LOAD_DIALOG), conv="cdecl", args="")
    t0 = time.time()
    while "FILE_SELECT_DIALOG" not in U.current_dialogs() and time.time() - t0 < 15:
        time.sleep(0.5)
    sc, o = U.screen_root()
    if sc != "FILE_SELECT_DIALOG":
        raise RuntimeError("диалог загрузки не открылся")
    lst, n = o + 0x204, M.u32(o + 0x20C)
    get = M.u32(M.u32(lst) + 0x2C)
    idx = None
    for i in range(n):
        e = int(M.get("/call", fn=hex(get), this=hex(lst), args=str(i))["ret"], 16)
        if M.mem(e + 0x12, M.u32(e + 0xC) * 2).decode("utf-16-le", "replace") == name:
            idx = i
            break
    if idx is None:
        c = [b for b in U.buttons(["ACTION_BUTTON"]) if b.get("text") == "Cancel" and b["abs"] != (0, 0)]
        if c:
            U.press_addr(c[0]["addr"], None, "Cancel")
        raise LookupError(f"сейв «{name}» не найден")
    M.write(o + 0x214, struct.pack("<I", idx))
    M.get("/call", fn=hex(FILE_DLG_HANDLER), this=hex(o), args=f"{int.from_bytes(b'doub', 'big'):#x},{U._empty_props():#x}")
    while time.time() - t0 < timeout:
        time.sleep(2)
        sc = U.current_screens()
        if not U.current_dialogs() and any(x in sc[:1] for x in ("GAME_STATUS_SCREEN", "PERSON_SCREEN", "TEAM_SCREEN", "INBOX_SCREEN")):
            M._KEPT.clear()                           # адреса прежней партии (fmmem.fixed)
            fmapi.log({"type": "system", "text": f"Сейв «{name}» загружен из игры, дата {game_date()}"})
            enable_mods()
            try:                                      # письма помним по «дата:номер», а после загрузки номера повторяются — забыть всё, что позже сейва (13.02.2008)
                p = HERE.parent / "data" / "transfers_letters.json"
                keep = [k for k in json.load(open(p, encoding="utf-8")) if k.split(":")[0] <= str(game_date())]
                json.dump(keep, open(p, "w", encoding="utf-8"), ensure_ascii=False)
            except (OSError, ValueError):
                pass
            return game_date()
    raise TimeoutError("сейв не загрузился")


def load_last(timeout=300):
    """Главное меню → «Load Last Game» (событием): загружает последний сохранённый сейв.
    Ожидание — по памяти: появился игровой экран. Проверено 14.12.2026 (Baranovichi API, 27 с)."""
    if "INTRO_SCREEN" not in U.current_screens():
        raise RuntimeError("нужно главное меню")
    U.press("load last game/button", "Главное меню → Load Last Game")
    t0 = time.time()
    while time.time() - t0 < timeout:
        time.sleep(2)
        sc = U.current_screens()
        if any(x in sc for x in ("GAME_STATUS_SCREEN", "PERSON_SCREEN", "TEAM_SCREEN")):
            fmapi.log({"type": "system", "text": f"Сейв загружен, дата игры {game_date()}"})
            enable_mods()
            return game_date()
    raise TimeoutError("сейв не загрузился")


def advance_safe(days, tries=4):
    """16.12 (ночной прогон): разовая ошибка хука или остановка на незнакомом окне не заканчивает прогон — повтор до tries раз на один игровой день."""
    import traceback
    target, last, fails = game_date() + timedelta(days=days), None, 0
    while game_date() < target:
        d, err = game_date(), None
        try:
            advance((target - d).days)
        except Exception as e:
            tb = traceback.extract_tb(e.__traceback__)
            err = f"{e!r} | " + " ← ".join(f"{Path(f.filename).name}:{f.lineno}" for f in reversed(tb[-4:]))
        if game_date() >= target:
            break
        fails = fails + 1 if game_date() == last or last is None and err else 0
        last = game_date()
        moved = not err and game_date() > d                # 03.07.2012: отрезок просто кончился, дни шли — это не тревога
        fmapi.log({"type": "system" if moved else "alert", "text": "Отрезок прогона пройден — продолжаем" if moved else f"Прогон прервался, повтор {fails}", "detail": (err or f"остановился сам; диалоги {U.current_dialogs()}")[:400]})
        if fails >= tries:
            raise RuntimeError(f"прогон стоит на {last}: {err}")
        time.sleep(5)
    return game_date()


def main():
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    cmd = sys.argv[1] if len(sys.argv) > 1 else "continue"
    if cmd == "continue":                             # присмотр: игра упала → перезапуск и рабочий сейв (revive.py)
        import revive
        sys.exit(revive.run(sys.argv[2:]))
    elif cmd == "continue-child":
        days = int(sys.argv[sys.argv.index("--days") + 1]) if "--days" in sys.argv else 1
        n, bad = __import__("preload").load()             # 28.07.2010: правка на диске при идущем прогоне смешала старый и новый код перед матчем
        fmapi.log({"type": "alert" if bad else "system", "text": f"Код прогона загружен целиком: модулей {n}" + (f", не загрузились {len(bad)}" if bad else ""), "detail": str(bad or "правки на диске видит только следующий запуск")[:300]})
        print("дата:", advance_safe(days))
    elif cmd == "load":
        print("дата:", load_game(sys.argv[2] if len(sys.argv) > 2 else "Baranovichi Fair"))
    elif cmd == "load-last":
        print("дата:", load_last())
    elif cmd == "save":
        print(save_game(sys.argv[2] if len(sys.argv) > 2 else "Baranovichi Fair"))
    else:
        raise SystemExit(__doc__)


if __name__ == "__main__":
    main()
