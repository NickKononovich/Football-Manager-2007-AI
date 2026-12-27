"""Вопросы прессы во входящих (новость с вариантами ответа + «Confirm») — блокируют Continue. Без ИИ.

  python -I press.py      — ответить на открытый вопрос

Найдено 15.12.2026 (24.05.2006, «New Baranovichi signing makes his debut»): варианты — RADIO_BUTTON с событием 'citm',
кнопка «Confirm» — ACTION_BUTTON 'nwsr'. Видимые (abs ≠ 0) — у открытой новости.
Правило ответа: похвала своему игроку (мораль) → иначе нейтрально; никогда — критика своих («dismal», «average»).
"""
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "fmhook"))
import fmapi  # noqa: E402
import fmmem as M  # noqa: E402
import fmui as U  # noqa: E402

POSITIVE = ("great to finally see", "excellent signing", "happy with", "can do well", "pleased", "delighted", "proud",
            "enjoying his football", "hope it continues", "fantastic", "superb", "outstanding", "excellent", "deserve",
            "key player", "important player", "in great form", "great form", "full of confidence", "believe in",
            # 15.12 (пользователь): 5 из 6 ответов были, хотя вера в команду
            # была среди вариантов; 10 из 30 игроков
            "first name on the team-sheet", "enjoying his football", "play to their full potential", "but we're in",
            "rise to the challenge", "guard against complacency", "shows we're", "couldn't have asked for much more", "very confident")
# 15.12: «No comment» выбиралось при наличии похвалы (Сорочинский 9 за матч, 26.07) — похвала своему игроку = мораль
NEUTRAL = ("never like to single out", "not got anything to say", "shouldn't pay much attention",
           "don't think the press should", "no comment")
NEGATIVE = ("unhappy", "except the officials", "dismal", "fairly average", "seen better", "not interested in talking", "disappointed", "expect anyone",
            "i'm sorry", "can't see us", "going to be tough", "struggle", "disgrace", "rubbish", "not good enough")


def _visible(evid, classes):
    out = []
    for b in U.buttons(classes):
        if b["abs"] == (0, 0):
            continue
        if any(p.get("evid") == evid for _, p in U.action_fields(b["addr"], span=0xF0)):
            out.append((b["addr"], U.widget_text(b["addr"]) or b.get("text") or ""))
    return out


def pending():
    """Открыт вопрос прессы: видна кнопка Confirm ('nwsr') и варианты ('citm')."""
    return bool(_visible("nwsr", ["ACTION_BUTTON"])) and bool(_visible("citm", ["RADIO_BUTTON"]))


def _wanted(text):
    """Зовём ли мы этого человека: есть живое предложение без отмены (willing_sent.json) или он в списке подписаний."""
    import json
    p = HERE.parent / "data" / "willing_sent.json"
    try:
        return any(v.get("sent") and not v.get("cancel") and v.get("full_name", v["name"]) in text
                   for v in json.load(open(p, encoding="utf-8")).values())
    except (OSError, ValueError):
        return False


def choose(options):
    low = [(a, t, t.lower()) for a, t in options]
    # 28.09 (пользователь, слух о Емельянчике): правила о слухах не было → брался первый вариант
    if any("speculation" in lt and "sign" in lt for _, _, lt in low):
        keys = ("great signing", "big fan of") if _wanted(" ".join(t for _, t, _ in low)) else ("no plans to sign",)
        for k in keys:
            for a, t, lt in low:
                if k in lt:
                    return a, t
    ref = any("referee" in lt or "official" in lt for _, _, lt in low)   # 15.12: о судье — только нейтрально (штраф)
    # 16.12 (пользователь 30.09): вопрос о повышении — снова, слов из списка не нашлось.
    # Отмалчиваемся только о судье; иначе сначала любой не отрицательный ответ
    for keys in ((NEUTRAL,) if ref else (POSITIVE, tuple(k for k in NEUTRAL if k != "no comment"))):
        for k in keys:
            for a, t, lt in low:
                if k in lt and not any(n in lt for n in NEGATIVE):
                    return a, t
    safe = [(a, t) for a, t, lt in low if not any(n in lt for n in NEGATIVE) and "no comment" not in lt]
    quiet = [(a, t) for a, t, lt in low if "no comment" in lt]
    return (safe or quiet or [low[0][:2]])[0]


def open_next_response():
    """Входящие (кнопка с событием 'NEWS') → боковое меню «Next Response» (сообщение, ждущее ответа)."""
    nb = [b for b in U.buttons(["ACTION_BUTTON"]) if any(p.get("evid") == "NEWS" for _, p in U.action_fields(b["addr"], span=0xF0))]
    if nb:
        U.press_addr(nb[0]["addr"], None, "Входящие")
        time.sleep(2)
    if U.modal_menu_of("Next Response"):
        U.choose_modal("Next Response", why="Входящие: Next Response")
        time.sleep(2)


_STUCK = {}


def answer():
    if not pending():
        return False
    opts = _visible("citm", ["RADIO_BUTTON"])
    a, t = choose(opts)
    # 08.03.2012, «Палермо»: у Хассана и Ренатуса мораль за день матча 18 → 8. По 161 матчу с ответом прессе падений на 6+ — 4,4 на 100 игроков,
    # по 110 матчам без вопроса — 1,8. Мерили только ответы через inbox → теперь и здесь: мораль до и после (data/press_morale.jsonl)
    try:
        import inbox as I
        was = I._morale()
    except Exception:
        was = {}
    U.press_addr(a, None, f"Пресса: ответ «{t[:60]}»", evid="citm")
    time.sleep(0.8)
    conf = _visible("nwsr", ["ACTION_BUTTON"])
    if conf:
        U.press_addr(conf[0][0], None, "Пресса: Confirm", evid="nwsr")
        time.sleep(1.5)
    if pending() and _visible("citm", ["RADIO_BUTTON"]) == opts:      # тот же вопрос остался — ответ не принят
        _STUCK[t] = _STUCK.get(t, 0) + 1
        if _STUCK[t] == 3:
            fmapi.log({"type": "alert", "text": "Пресса: ответ не принимается", "detail": t[:200]})
        if _STUCK[t] >= 3:
            return False
    fmapi.log({"type": "decision", "text": "Ответ прессе", "detail": t[:200],
               "alternatives": [o[1][:80] for o in opts]})
    if was:
        try:
            I._press_effect(t, "перед матчем", was, [o[1][:120] for o in opts])
        except Exception as e:
            fmapi.log({"type": "alert", "text": "Влияние ответа прессе не записано", "detail": repr(e)[:150]})
    return True


OPEN_NEWS = 0x517240                           # NEWS_SCREEN::открыть новость(новость, 1)
YELLOW, RED = 0xFFFD, 0xFFFE                   # новость +0x20: ответ желателен / обязателен; номер варианта — уже отвечено; 0xFFFF — нечего отвечать
LEARN = HERE.parent / "data" / "news_actions.json"      # какие письма с кнопками встречались: учимся, что ещё надо закрывать
DONE = set()


def _buttons_of_news():
    return [(b["addr"], b["text"]) for b in U.buttons(["ACTION_BUTTON"]) if b.get("text") and b["abs"][0] > 600 and b["abs"][1] > 620
            and b["abs"] != (0, 0) and b["text"] not in ("Browse", "Show Filters")]


def injury_choice(buttons, text):
    """Травма: куда отправить. Специалист лечит быстрее, но стоит денег → при долгой травме («month») он, иначе свой физиотерапевт."""
    low = [(a, t, t.lower()) for a, t in buttons]
    order = ("specialist", "physio", "rest") if "month" in text.lower() else ("physio", "specialist", "rest")
    return next(((a, t) for k in order for a, t, lt in low if k in lt), None)


def optional(limit=8):
    """Жёлтые письма (пользователь 30.09). → сколько закрыто.
    Незнакомые письма с кнопками не трогаем, а записываем в news_actions.json."""
    import json
    import struct
    sys.path.insert(0, str(HERE.parent / "engine"))
    import inbox_mem as I
    todo = []
    for it in I.items()[-60:]:
        a = int(it["addr"], 16)
        flag = struct.unpack("<H", M.mem(a + 0x20, 2))[0]
        if flag == YELLOW and (a, it["type"]) not in DONE:
            todo.append((a, it["type"]))
    if not todo:
        return 0
    if U.shown_screen()[0] != "NEWS_SCREEN":
        nb = [b for b in U.buttons(["ACTION_BUTTON"]) if any(p.get("evid") == "NEWS" for _, p in U.action_fields(b["addr"], span=0xF0))]
        if not nb:
            return 0
        U.press_addr(nb[0]["addr"], None, "Входящие")
        time.sleep(1.5)
    n = 0
    for a, kind in todo[-limit:]:
        name, scr = U.shown_screen()
        if name != "NEWS_SCREEN":
            break
        M.get("/call", fn=hex(OPEN_NEWS), this=hex(scr), args=f"{a:#x},1")
        time.sleep(0.8)
        DONE.add((a, kind))
        if answer():
            n += 1
            continue
        btn = _buttons_of_news()
        if not btn:
            continue
        text = " ".join(t[3] for t in U.screen_texts(("TEXT",)) if 300 < t[0] < 700 and t[0] != 405 and t[1] < 860)
        pick = injury_choice(btn, text) if "INJUR" in kind or "injur" in text.lower() else None
        if pick:
            U.press_addr(pick[0], None, f"Травма: {pick[1]}")
            time.sleep(0.8)
            fmapi.log({"type": "decision", "text": f"Травма: {pick[1]}", "detail": text[:200]})
            n += 1
            continue
        book = json.load(open(LEARN, encoding="utf-8")) if LEARN.exists() else {}
        if kind not in book:
            book[kind] = {"buttons": [t for _, t in btn], "text": text[:400]}
            __import__("safe_json").dump(book, LEARN)
    return n


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    n = 0
    while answer() and n < 10:
        n += 1
    print("ответов:", n)
