"""Тактики пользователя (.tac, Paul Collyer — с ними пользователь вышел в Высшую лигу): импорт в игру — без ИИ.

  python -I user_tactics.py list            — тактики в диалоге «Edit Tactics» и файлы в папке tactics
  python -I user_tactics.py import NAME...  — импортировать файлы (имя без .tac)

Как (найдено 15.12.2026): экран команды (Manager → «Baranovichi Tactics») → кнопка «Tactics» (POPUP_BUTTON, событие
'tctc') → пункт «Edit Tactics...» (событие 'tedl', источник — сама кнопка; от корня экрана не работает) →
TACTIC_LIST_DIALOG (Import 'timp', Export, Delete, Copy, Rename, Ok, Cancel) → Import → FILE_SELECT_DIALOG папки
tactics (список +0x204, число +0x20C, выбор +0x214, 'doub' — как load_game) → тактика в списке → Ok.
"""
import json
import re
import struct
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "fmhook"))
import fmapi  # noqa: E402
import fmmem as M  # noqa: E402
import fmui as U  # noqa: E402

FILE_DLG_HANDLER = 0xE6E140
TACTICS_DIR = (Path(__import__("os").environ.get("FM2007_DIR", r"C:\fm2007_mod")) / r"userdata\Sports Interactive\Football Manager 2007\tactics")
# Набор пользователя (июнь 2007 — последние версии): ключ правила → имя файла без .tac
SET = {"home_attack": "HOME Attack (Baranovichi, Jun 2007)", "home_balanced": "HOME Balanced (Baranovichi, May 2007)",
       "home_defence": "HOME Defence (Baranovichi, May 2007)", "away_attack": "AWAY Attack (Baranovichi, Jul 2007)",
       "away_balanced": "AWAY Balanced (Baranovichi, May 2007)", "away_counter": "AWAY Counter (Baranovichi, Jun 2007)"}


def _btn(text, cls="ACTION_BUTTON"):
    b = [x for x in U.buttons([cls]) if x.get("text") == text and x["abs"] != (0, 0)]
    return b[0]["addr"] if b else None


def open_edit_dialog():
    if "TACTIC_LIST_DIALOG" in U.current_dialogs():
        return True
    if not _btn("Tactics", "POPUP_BUTTON"):
        U.open_menu_link("Manager", "Baranovichi Tactics")
        time.sleep(2.5)
    src = _btn("Tactics", "POPUP_BUTTON")
    if not src:
        raise RuntimeError("нет кнопки Tactics на экране команды")
    U.press_menu_item("Edit Tactics...", "Тактики: Edit Tactics...", source=src)
    for _ in range(10):
        time.sleep(0.5)
        if "TACTIC_LIST_DIALOG" in U.current_dialogs():
            return True
    raise RuntimeError("диалог тактик не открылся")


def _file_dialog():
    return [o for o in M.objects("FILE_SELECT_DIALOG")[0] if U._live_widget(o)][-1]


def _files(o):
    lst, n = o + 0x204, M.u32(o + 0x20C)
    get = M.u32(M.u32(lst) + 0x2C)
    out = []
    for i in range(n):
        e = int(M.get("/call", fn=hex(get), this=hex(lst), args=str(i))["ret"], 16)
        out.append(M.mem(e + 0x12, M.u32(e + 0xC) * 2).decode("utf-16-le", "replace"))
    return out


def import_one(name):
    open_edit_dialog()
    U.press_addr(_btn("Import"), None, f"Тактики: Import «{name}»")
    for _ in range(10):
        time.sleep(0.5)
        if "FILE_SELECT_DIALOG" in U.current_dialogs():
            break
    o = _file_dialog()
    files = _files(o)
    hit = [i for i, f in enumerate(files) if f in (name, name + ".tac")]
    if not hit:
        U.press_addr(_btn("Cancel"), None, "Cancel")
        raise LookupError(f"нет файла «{name}»: {files}")
    M.write(o + 0x214, struct.pack("<I", hit[0]))
    M.get("/call", fn=hex(FILE_DLG_HANDLER), this=hex(o), args=f"{int.from_bytes(b'doub', 'big'):#x},{U._empty_props():#x}")
    time.sleep(2)
    fmapi.log({"type": "action", "text": f"Тактика пользователя импортирована: {name}", "detail": f"диалоги {U.current_dialogs()}"})
    return U.current_dialogs()


def close_ok():
    if "TACTIC_LIST_DIALOG" in U.current_dialogs() and _btn("Ok"):
        U.press_addr(_btn("Ok"), None, "Тактики: Ok")
        time.sleep(1.5)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    cmd = sys.argv[1] if len(sys.argv) > 1 else "list"
    if cmd == "import":
        for n in sys.argv[2:] or list(SET.values()):
            print(n, import_one(n))
        close_ok()
    else:
        open_edit_dialog()
        print([t[3] for t in U.screen_texts(("TEXT", "CLICKABLE_TEXT")) if 150 < t[0] < 540])
        print(sorted(p.stem for p in TACTICS_DIR.glob("*.tac")))


DATA = HERE.parent / "data"
VERSION_PATH = DATA / "tactic_version.json"     # {"version": "v2"|"v1", "since": дата}; v1 — тактики пользователя как есть
LOG_PATH = DATA / "tactic_log.jsonl"
V1_POINTS = 16 / 7                                # база: 7 матчей лиги 15.07–26.08.2006 на тактиках пользователя (5-1-1)
TRIAL, MIN_PPG = 5, 1.5


HOME_NOW = {}                                  # {"home": bool} — где матч, ставит pick()


def version():
    try:
        return json.load(open(VERSION_PATH, encoding="utf-8"))["version"]
    except (OSError, ValueError, KeyError):
        return "v1"


def with_version(name):
    """«HOME Attack» → «HOME Attack v2», если включена доработанная версия (engine/tac_build.py) и файл есть."""
    v = version()
    if name.startswith("AWAY") or not HOME_NOW.get("home", True):      # 30.09: в гостях v3 — 0 побед из 3, тактики пользователя — 3 из 3
        return name
    return f"{name} {v}" if v != "v1" and (TACTICS_DIR / f"{name} {v} (Baranovichi).tac").exists() else name


def record(date, name, opponent, home, dca):
    with open(LOG_PATH, "a", encoding="utf-8") as f:
        f.write(json.dumps({"date": str(date), "name": name, "opponent": opponent, "home": home, "dca": round(dca, 1)}, ensure_ascii=False) + "\n")


def results():
    """{дата: очки} — из журнала («Матч окончен: A 1:3 B», events.jsonl); кубок тоже, дата в журнале = день матча."""
    out = {}
    for line in open(DATA / "events.jsonl", encoding="utf-8"):
        if '"result"' not in line:
            continue
        e = json.loads(line)
        m = re.search(r": (.+) (\d+):(\d+) (.+)$", e.get("text", ""))
        if not m or not e.get("game_date"):
            continue
        h, a = int(m[2]), int(m[3])
        gf, ga = (h, a) if m[1].startswith("Baranovichi") else (a, h)
        out[e["game_date"]] = 3 if gf > ga else 1 if gf == ga else 0
    return out


def review():
    """После TRIAL матчей лиги на новой версии: меньше MIN_PPG очка за матч → вернуть тактики пользователя (v1)."""
    if version() == "v1" or not LOG_PATH.exists():
        return None
    res = results()
    pts = [res[r["date"]] for r in map(json.loads, open(LOG_PATH, encoding="utf-8"))
           if version() in r["name"].split() and r["date"] in res]
    if len(pts) >= TRIAL:
        ppg = sum(pts) / len(pts)
        fmapi.log({"type": "review", "text": f"Тактики {version()}: {ppg:.2f} очка за матч ({len(pts)} матчей), у оригиналов было {V1_POINTS:.2f}"})
        if ppg < MIN_PPG:
            json.dump({"version": "v1"}, open(VERSION_PATH, "w", encoding="utf-8"))
            fmapi.log({"type": "decision", "text": "Тактики: возврат к оригиналам пользователя (v2 хуже)"})
    return pts


def pick(home, ca_diff):
    """Правило (BACKLOG «Тактики пользователя»): дома — Attack, если не слабее на ≥8% CA, иначе Balanced; в гостях —
    Counter, если соперник сильнее на ≥5%, Attack, если мы сильнее на ≥15%, иначе Balanced."""
    HOME_NOW["home"] = bool(home)
    if home:                                      # 15.12: МТЗ-РИПО (высшая лига, CA 114 против 81) → Defence
        return "HOME Attack" if ca_diff > -8 else "HOME Balanced" if ca_diff > -20 else "HOME Defence"
    if ca_diff <= -5:
        return "AWAY Counter"
    # 30.09 (Берёза: уровень 80 против 56, а за 83′ 7 ударов, 1:1): AWAY Attack только называется атакой — линия 19 (у своих ворот),
    # творчество 5, затяжка 10; у HOME Attack линия 8, творчество 13, затяжка 4. Явно слабого давим ею и в гостях.
    return "HOME Attack" if ca_diff >= 15 else "AWAY Balanced"


def shown():
    """Заголовок «Positions (<имя>)» прямо из надписей экрана (CLICKABLE_TEXT, строка +4): 0,1 с вместо 1 с и без старых копий в памяти.
    29.04.2007: выбор встал, а проверка по старым копиям 21 с писала «failed»."""
    for o in M.objects("CLICKABLE_TEXT")[0]:
        t = M.fm_string(o + 4) if M.rtti(o) == ".?AVCLICKABLE_TEXT@@" else None
        if t and t.startswith("Positions (") and t.endswith(")") and "<" not in t:
            return t[len("Positions ("):-1]
    return None


def current():
    """Действующая тактика команды: заголовок вкладки Tactics «Positions (<имя>)» — строка в памяти (виджет не входит в
    buttons()). 30.07.2006: «Positions (AWAY Attack)» = выбранная на Верас. Несколько разных — последняя по адресу."""
    hits = M.get("/scan", hex="Positions (".encode("utf-16-le").hex(), limit="40").get("hits", [])
    names = []
    for a in hits:
        b = M.try_mem(int(a, 16), 120) or b""
        s = b.decode("utf-16-le", "replace").split("\x00")[0]
        if s.startswith("Positions (") and s.endswith(")"):
            names.append(s[len("Positions ("):-1])
    # 06.09.2006: живой заголовок лежит в памяти 3–4 раза подряд, старые — по одному-двум; последняя по адресу бывала старой
    # (ложное «failed» 26.08 и 06.09) → самая частая, при равенстве — первая.
    names = [n for n in names if "<" not in n]
    return max(names, key=lambda n: (names.count(n), -names.index(n))) if names else None


def answer_save_dialog():
    """«Do you want to save the current tactic first?» → No (06.09.2006; вероятная причина «failed» на Ведриче 26.08:
    окно оставалось открытым, новая тактика не включалась). Тактики хранятся в файлах .tac — сохранять нечего."""
    for _ in range(6):
        if U.current_dialogs():
            if any("save the current tactic" in t[3] for t in U.screen_texts(("TEXT",))):
                no = _btn("No")
                if no:
                    U.press_addr(no, "Тактики: сохранить текущую? → No")
                    time.sleep(2)
                    return True
            return False
        time.sleep(0.4)
    return False


def apply(name, why=""):
    """Выбрать тактику пользователя на экране команды: кнопка → пункт с именем (событие 'tres').
    Проверка — заголовок панели «Positions (<имя>)» (15.12: «Positions (HOME Attack)» после выбора)."""
    # 15.12: заголовок «Positions (<тактика>)» есть только на вкладке Tactics; после set_lineup открыта Players →
    # проверка всегда писала failed (кубок 05.07, Пинск 15.07). Сначала — вкладка Tactics.
    U.open_menu_link("Manager", "Baranovichi Tactics")
    U.wait(lambda: _btn("Tactics", "POPUP_BUTTON") and shown(), 4, settle=0.3)
    src = _btn("Tactics", "POPUP_BUTTON")
    if not any(t == name for t, _, _ in U.popup_items(src)):
        v2 = f"{name} (Baranovichi)"
        key = name.lower().replace(" ", "_")
        import_one(SET[key] if key in SET else v2)
        close_ok()
        src = _btn("Tactics", "POPUP_BUTTON")
    try:
        U.press_menu_item(name, f"Тактика пользователя: {name}", source=src)
    except LookupError:                               # 19.12.2026: 21.02, 01.03, 19.03.2013 «пункт меню не найден или выключен», хотя он в
        U.choose(src, name)                           # списке (последний найденный пункт — от старого меню) → выбираем прямо в списке
        fmapi.log({"type": "action", "text": f"Тактика пользователя: {name}", "detail": "выбрано в списке Tactics (U.choose)"})
    U.wait(lambda: U.current_dialogs() or shown() == name, 2.5, settle=0.2)
    if U.current_dialogs():
        answer_save_dialog()
    view = _btn("Instructions", "POPUP_BUTTON")       # справа может быть открыт другой вид — «Positions (<имя>)» тогда нет
    if view and not (shown() or current()):
        U.choose(view, "Positions")
        time.sleep(1.5)
    ok = False
    for _ in range(12):                           # 15.12: заголовок строится не сразу (05.08 — failed при выбранной)
        if (shown() or current()) == name:
            ok = True
            break
        time.sleep(0.4)
    fmapi.decision(f"Тактика пользователя: {name}", why or "правило user_tactics.pick",
                   status="executed" if ok else "failed")
    return ok
