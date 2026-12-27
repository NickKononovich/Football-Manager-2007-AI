"""Наставники молодым (пользователь 16.12).
  python mentor.py plan | run

Игра: профиль молодого → Player Interaction → три варианта (RADIO_BUTTON), наставник выбирается во всплывающем списке рядом:
  «State that you think X can learn from Y»                        — учится играть;
  «State that you think X would benefit by adopting Y's approach…» — перенимает характер;
  «State that you see Y as the ideal role model for X»             — и то и другое.
Игра сама предлагает наставников той же линии, старше и заметнее в команде. Что именно передаётся, меряем сами: снимок до и после (data/mentors.json).

Кому: до AGE лет, потолок от PA, в основе или дубле. Кого в наставники: решительность, хладнокровие, трудолюбие, командная игра — выше, чем у ученика;
слабее характером — не ставим никого. Вариант: характер сильнее и тот же пост → «ideal role model», иначе — только то, в чём наставник лучше."""
import datetime
import json
import struct
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "fmhook"), str(HERE.parent / "auto")]
import fmmem as M            # noqa: E402
import rating as R           # noqa: E402

BOOK = HERE.parent / "data" / "mentors.json"
AGE, PA, EVERY, PER_RUN = 21, 80, 120, 2
MIND = {"Determination": 3, "Composure": 1, "Concentration": 1, "WorkRate": 2, "Teamwork": 1, "Decisions": 1, "Bravery": 1}      # характер и голова
KEYS = ("can learn from", "approach to the game", "ideal role model")
PPM = 0xB8                   # маска приёмов у игрока (engine/moves.py)


def mind(p):
    return round(sum(p["attrs"].get(k, 0) * w for k, w in MIND.items()) / sum(MIND.values()), 2)


def snap(p):
    return {"character": __import__("character").of(p["ptr"]), "attrs": dict(p["attrs"]), "ca": p["ca"], "ppm": M.mem(p["ptr"] + PPM, 8).hex() if PPM else None}


def book():
    return json.load(open(BOOK, encoding="utf-8")) if BOOK.exists() else {}


def taught():
    """Кого сейчас учат: указатели учеников (+0xD4) из списка игры. Запись: +4 наставник, +8 ученик, +0x14 начало, +0x1C конец — ровно 180 дней, потом
    игра её убирает (19.04.2011)."""
    import talks_mem
    return {struct.unpack_from("<I", r, 8)[0] for r in talks_mem.rows() if r[0x22] == 0x1F}


TERM, BROKE = 180, 30        # срок пары и пауза до новой, если она распалась раньше


def refused(b, n, gd, now):
    """Наставники, от которых ученик отказался: назначен, а на другой день в списке игры пары нет (22.04.2011: Макгинли ← Хачаторян появился, Монтейро ← Бака —
    нет, второй раз из двух). Окно при этом пишет «принято», письма не бывает."""
    v = b.get(n) or {}
    out = list(v.get("refused") or [])
    days = (datetime.date.fromisoformat(gd) - datetime.date.fromisoformat(v["date"])).days if v.get("date") else 0
    if v.get("mentor") and not v.get("started") and not now and 1 <= days < TERM and v["mentor"] not in out:
        out.append(v["mentor"])
    return out


def pupils():
    gd, pl = R.squad(reserves=True)
    today = datetime.date.fromisoformat(gd)
    b = book()
    # 22.12.2026 (пользователь — экран общения Савицкого, 06.05.2016): у него наставник Васкес с 14.10.2015, а через
    # EVERY дней скрипт открывал разговор искать нового и затирал запись. Ученик с живым наставником (наставник ещё в клубе) — не трогаем
    # 19.04.2011: «наставник ещё в клубе» держало ученика занятым навсегда — Макгинли (потолок 183), Монтейро (185), Медрано, Симеонов год без наставника.
    # Занят тот, кого учат по списку самой игры; у Савицкого срок (180 дней) к 06.05.2016 тоже уже вышел
    now = taught()
    wait = lambda n: EVERY if not (b.get(n) or {}).get("mentor") else 1 if refused(b, n, gd, False) else BROKE
    out = [p for p in pl if (p.get("age") or 99) <= AGE and p["pa"] >= PA and p["pa"] - p["ca"] >= 10 and p["ptr"] + 0xD4 not in now
           and not (p["name"] in b and 0 <= (today - datetime.date.fromisoformat(b[p["name"]]["date"])).days < wait(p["name"]))]
    return gd, pl, sorted(out, key=lambda p: -p["pa"])


def talk(p):
    """Открыть общение с игроком → [(адрес варианта, текст)], всплывающий список наставников [(имя, id)], его адрес."""
    import fmui as U
    import player_talk as P
    try:
        if not P.open_talk(p["ptr"]):
            return [], [], None
    except (LookupError, RuntimeError):               # 19.12.2026: «пункта Player Interaction нет» (в аренде и т. п.) валил всю работу ×4 —
        return [], [], None                           # пропускаем игрока, книга запомнит «не предлагает» на EVERY дней
    opts = [(a, t) for a, t in P.options() if any(k in t for k in KEYS)]
    for b in U.buttons(["POPUP_BUTTON"]):
        if b["abs"] != (0, 0) and 150 < b["abs"][1] < 720 and b.get("text"):
            items = U.popup_items(b["addr"])
            if items and any(b["text"] == t for t, _, _ in items) and not any(t in ("Baranovichi Tactics", "Transfers") for t, _, _ in items):
                return opts, [t for t, _, _ in items], b["addr"]
    return opts, [], None


def choose(pupil, names, by, no=()):
    """Лучший наставник из предложенных игрой и что у него перенимать. no — от кого ученик уже отказался."""
    can = [by[n] for n in names if n in by and n not in no and by[n]["name"] != pupil["name"]]
    # 18.04.2007: рост ускоряют профессионализм и устойчивость, а не решительность (character.py); выгода невелика (до +0,5 уровня в год),
    # поэтому наставник нужен заметно лучше. Что именно перенимают, покажут снимки характера до и после (BOOK)
    G = __import__("character").growth
    can = [m for m in can if G(m["ptr"]) >= G(pupil["ptr"]) + 0.15 and not_worse(m, pupil)]
    if not can:
        return None, None
    best = max(can, key=lambda m: 10 * G(m["ptr"]) + AMB_W * trait(m, "честолюбие") + m["ca"] / 40 + (1.5 if m["best_role"] == pupil["best_role"] else 0))
    return best, "ideal role model" if best["ca"] >= pupil["ca"] else "approach to the game"


# 20.12.2026 (пользователь): Жук получил
# в наставники N'Diaye (честолюбие 2) — у Жука честолюбие упало (−1). Наставник не должен быть хуже ученика ни в одной из этих черт
# больше чем на SLACK; честолюбию при выборе — вес AMB_W (замер 2007: +0,009 уровня/год за пункт, пользователь по опыту считает больше)
TRAITS, SLACK, AMB_W = ("профессионализм", "честолюбие", "давление"), 1, 0.15
CA_SLACK = 15          # 20.12.2026: «наставник не слабее» — наше допущение; игра выбирает старших и заметных → пробуем и чуть слабее


def trait(p, k):
    return (__import__("character").of(p["ptr"]) or {}).get(k, 10)


def not_worse(m, pupil):
    return all(trait(m, k) >= trait(pupil, k) - SLACK for k in TRAITS)


MIND_KEYS = ("Determination", "WorkRate", "Teamwork", "Influence", "Bravery", "Aggression", "Composure", "Concentration", "Decisions", "Flair")


def watch(gd, pl, b):
    """Что ученик перенял: характер, душевные навыки и приёмы против дня, когда дали наставника → data/mentors.json, «seen»; перемены — в журнал."""
    import fmapi
    by, C = {p["name"]: p for p in pl}, __import__("character")
    for n, v in b.items():
        if not v.get("mentor") or not v.get("before") or n not in by:
            continue
        p, was = by[n], v["before"]
        # 07.04.2013: у Медрано со сломанной ногой почти все навыки на 2–4 ниже при том же CA 130 — это травма, а не наставник
        if p.get("injured"):
            continue
        if not was.get("character"):                  # наставник дан до 18.04.2007 — характер начинаем помнить с этого дня
            was["character"], v["character_from"] = C.of(p["ptr"]), gd
        now = C.of(p["ptr"])
        d = {k: now[k] - x for k, x in was["character"].items() if k in now and now[k] != x}
        d.update({k: p["attrs"][k] - was["attrs"][k] for k in MIND_KEYS if k in p["attrs"] and k in was["attrs"] and p["attrs"][k] != was["attrs"][k]})
        if M.mem(p["ptr"] + PPM, 8).hex() != (was.get("ppm") or M.mem(p["ptr"] + PPM, 8).hex()):
            d["приёмы"] = 1
        if d != (v.get("seen") or {}).get("diff"):
            v["seen"] = {"date": gd, "diff": d}
            fmapi.log({"type": "check", "text": f"Наставник {v['mentor']} → {n}: что изменилось", "detail": f"с {v['date']}: {d or 'ничего'}"})


def possible(pupil, pl, no=()):
    """Есть ли смысл открывать разговор: в клубе найдётся старший, той же линии, сильнее или равный, свободный от учеников и заметно лучше характером.
    Всё из памяти (08.05.2007: профили открывали, только чтобы узнать, что наставника нет)."""
    import talks_mem
    G = __import__("character").growth
    busy = {struct.unpack_from("<I", r, o)[0] for r in talks_mem.rows() if r[0x22] == 0x1F for o in (4, 8)}
    if pupil["ptr"] + 0xD4 in busy:
        return False
    line = lambda p: {"GK": "G", "DR": "D", "DL": "D", "DC": "D", "WBR": "D", "WBL": "D", "FC": "F"}.get(p["best_role"], "M")
    need = G(pupil["ptr"]) + 0.15
    return any(m is not pupil and m["name"] not in no and (m.get("age") or 0) >= (pupil.get("age") or 0) + 3 and line(m) == line(pupil) and m["ca"] >= pupil["ca"] - CA_SLACK and m["ptr"] + 0xD4 not in busy
               and G(m["ptr"]) >= need and not_worse(m, pupil) for m in pl)


def run(send=True):
    import fmapi
    import fmui as U
    gd, pl, todo = pupils()
    by = {p["name"]: p for p in pl}
    b, done, opened = book(), [], False
    if send:
        watch(gd, pl, b)
        now = taught()
        for p in pl:                                  # пара появилась в списке игры — наставник принят
            if p["ptr"] + 0xD4 in now and (b.get(p["name"]) or {}).get("mentor"):
                b[p["name"]]["started"] = True
    nope = {p["name"]: refused(b, p["name"], gd, False) for p in todo}
    for n, v in nope.items():
        if v and v != (b[n].get("refused") or []):
            fmapi.log({"type": "decision", "text": f"Наставник не принят: {n} ← {v[-1]}", "detail": "пары нет в списке игры; ищем другого"})
            b[n]["refused"] = v
    for p in [p for p in todo if possible(p, pl, nope[p["name"]])][:PER_RUN * 2]:
        if len(done) >= PER_RUN:
            break
        opened = True
        opts, names, popup = talk(p)
        no = nope[p["name"]]
        if not opts or not names:
            b[p["name"]] = {"date": gd, "refused": no, "mentor": None, "why": "игра не предлагает наставника"}
            continue
        m, kind = choose(p, names, by, no)
        if not m:
            b[p["name"]] = {"date": gd, "refused": no, "mentor": None, "why": "характером никто не лучше: " + ", ".join(names)}
            continue
        if not send:
            print(p["name"], mind(p), "←", m["name"], mind(m), kind, "из", [(n, mind(by[n])) for n in names if n in by])
            continue
        U.choose(popup, m["name"])
        time.sleep(1)
        import player_talk as P
        hit = [(a, t) for a, t in P.options() if kind in t and m["name"].split()[-1] in t]         # после выбора тексты вариантов меняются на нового наставника
        if len(hit) != 1:
            fmapi.log({"type": "alert", "text": f"Наставник для {p['name']}: вариант не встал", "detail": str([t for _, t in P.options()])[:300]})
            continue
        U.press_addr(hit[0][0], None, None)
        time.sleep(0.8)
        ok = U.confirm_screen("OWN_PLAYER_INT_SCREEN")
        time.sleep(1.2)
        fmapi.log({"type": "decision" if ok else "alert", "text": f"Наставник: {m['name']} → {p['name']} ({p['age']}, потолок {p['pa']})",
                   "detail": f"{hit[0][1]}; характер {mind(m)} против {mind(p)}; {'принято' if ok else 'ОТКЛОНЕНО'}"})
        if ok:
            b[p["name"]] = {"date": gd, "refused": no, "mentor": m["name"], "kind": kind, "before": snap(p), "mentor_was": snap(m)}
            done.append((p["name"], m["name"]))
    __import__("safe_json").dump(b, BOOK)
    if opened:                                        # 18.12.2026: 100 переходов на тактики за 6 ч — при пустом обходе экран не трогаем
        U.open_menu_link("Manager", "Baranovichi Tactics")
    return done


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    M.attach()
    if sys.argv[1:2] == ["run"]:
        print(run())
    else:
        g, _, t = pupils()
        print(g, [(p["name"], p["age"], p["ca"], p["pa"], mind(p)) for p in t])
