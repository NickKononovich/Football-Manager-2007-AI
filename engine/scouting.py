"""Назначение скаутов без мыши (пользователь 27.09).
  python scouting.py            — кто чем занят и какие цели даёт игра
  python scouting.py assign     — каждому свободному скауту цель из доступных

Экран Manager → Scouting. Строка списка: событие таблицы 'slsc' со slct {id, indx, item, rwpr}. Назначение — конечная функция панели
0x945400(панель; NATION*, REGION*, COMP*, следующий соперник 0/1, фильтр 0). Доступные цели: панель +0x1C0 страны, +0x1D0 регионы,
+0x1E0 турниры (POSSIBLE_SCOUTED_COMP, первое поле — COMP*)."""
import struct
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "fmhook")]
import fmmem as M  # noqa: E402
import fmui as U  # noqa: E402

ASSIGN = 0x945400
WANT = ["BLR_HIGHEST", "BLR_FIRST"]       # по важности: туда идём сами и оттуда берём игроков


def _live(cls):
    return next((o for o in M.objects(cls)[0] if M.rtti(o) == f".?AV{cls}@@" and U._live_widget(o)), None)


def open_screen():
    if not _live("SCOUT_ASSIGNMENTS_PANEL") or U.shown_screen()[0] != "TEAM_SCREEN":
        U.open_menu_link("Manager", "Scouting")
        time.sleep(2)
    return _live("SCOUT_ASSIGNMENTS_PANEL")


def rows():
    """Строки списка персонала: {uid: (номер, строка)}."""
    t = M.u32(_live("TEAM_SCOUTS_LIST_PANEL") + 0x80)
    h = M.u32(t + 0x8C)
    box, n = M.u32(h + 4), M.u32(h + 8)                    # строка 0 — заголовок; +0x2C номер, +0x34 уникальный id
    out = {}
    for k in range(1, min(n, 200)):
        it = M.u32(box + 4 * k)
        idx, uid = struct.unpack("<i", M.mem(it + 0x2C, 4))[0], M.u32(it + 0x34)
        out[uid] = (idx, it)
    return t, out


def select(uid):
    t, r = rows()
    if uid not in r:
        raise LookupError(f"{uid} нет в списке: {list(r)}")
    i, it = r[uid]
    off, p = next((o, p) for o, p in U.action_fields(t, span=0x200) if p.get("evid") == "slsc")
    s = dict(U.pvl(p["slct"]))
    row = U.clone_pvl(s["rwpr"], {"id  ": uid})
    ev = U.clone_pvl(M.u32(t + off), {"slct": U.clone_pvl(p["slct"], {"id  ": uid, "indx": i, "item": it, "rwpr": row})})
    U.fire_pvl(ev, t)
    time.sleep(1)


def shown():
    """Чьи задания показаны и какие: (имя, [(цель, состояние)])."""
    t = U.screen_texts(("TEXT",))
    name = next((x[3].split("'s Assignments")[0] for x in t if "Assignments" in x[3] and "'" in x[3]), None)
    by = {}
    for y, x, _, s in t:
        if 400 < y < 660 and y != 405:
            by.setdefault(y, []).append((x, s))
    return name, [tuple(s for _, s in sorted(v))[:3] for _, v in sorted(by.items())]


def targets(panel):
    n = struct.unpack("<h", M.mem(panel + 0x1E8, 2))[0]
    arr = M.u32(panel + 0x1E4)
    comps = [M.u32(M.u32(arr + 4 * i)) for i in range(max(n, 0))]
    return {(M.rtti(c) or "")[4:-2]: c for c in comps}, struct.unpack("<h", M.mem(panel + 0x1C8, 2))[0], struct.unpack("<h", M.mem(panel + 0x1D8, 2))[0]


def _send(panel, nation=0, region=0, comp=0, opposition=0, filt=0):
    """/call не передаёт 5 параметров → вставка в хвост .text: this = {панель, 5 параметров} → push ×5, вызов 0x945400."""
    import staff_interest as I
    code = (bytes.fromhex("8bc1" "ff7014" "ff7010" "ff700c" "ff7008" "ff7004" "8b08") + b"\xb8" + struct.pack("<I", ASSIGN) + bytes.fromhex("ffd0" "c3"))
    stub = I._install(code, 0x180)
    buf = int(M.get("/alloc", size=32)["addr"], 16)
    M.write(buf, struct.pack("<6I", panel, nation, region, comp, opposition, filt))
    M.get("/call", fn=hex(stub), this=hex(buf), args="", wait="20000")


def assign(uid, comp):
    """Назначить скауту uid турнир. Проверка — новая строка в таблице заданий."""
    panel = open_screen()
    select(uid)
    who, before = shown()
    t, _, _ = targets(panel)
    if comp not in t:
        return who, before, before
    _send(panel, comp=t[comp])
    time.sleep(1.5)
    who, after = shown()
    return who, before, after


BOOK = HERE.parent / "data" / "scouting.json"
# 02.05.2007 (пользователь): задания бессрочные (), менять их не нужно. Раньше экран открывали раз в
# неделю: оба доступных турнира уже стоят, выбирать не из чего, а в книгу это не записывали — и заходили снова. Теперь — один раз на нового скаута.


def run():
    """Каждому нашему скауту — своя цель из доступных; задание бессрочное, к назначенным не возвращаемся (пользователь 27.09)."""
    import datetime
    import json
    import export_state as E
    import fmapi
    import staff_special as P
    today = datetime.date.fromisoformat(E.fm_date_to_iso(M.u32(E.CURRENT_DATE)))
    book = json.load(open(BOOK, encoding="utf-8")) if BOOK.exists() else {}
    mine = [(n, u) for n, a, u in P.club_people() if a["ability"] >= 8 and P.role_of(u) in (None, "Scout")]
    roles = json.load(open(P.DATA / "staff_roles.json", encoding="utf-8"))
    mine = [(n, u) for n, u in mine if roles.get(str(u)) == "Scout"]          # руководство клуба тоже умеет оценивать — не наши скауты
    book = {u: b for u, b in book.items() if int(u) in {x for _, x in mine}}
    busy, done = [b["target"] for b in book.values()], []
    for n, u in mine:
        b = book.get(str(u))
        if b:
            continue
        panel = open_screen()
        select(u)                                     # 08.07.2006: список целей зависит от скаута — читали чужой и падали на «BLR_HIGHEST»
        time.sleep(0.8)
        have = [t for t in WANT if t in targets(panel)[0]]
        if not have:                                  # всё доступное уже назначено
            book[str(u)] = {"name": n, "target": "все доступные турниры", "date": str(today)}
            continue
        target = next((t for t in have if t not in busy and t != (b or {}).get("target")), have[0])
        _, before, after = assign(u, target)
        ok = len(after) > len(before)
        book[str(u)] = {"name": n, "target": target if ok else "не назначен: " + target, "date": str(today)}
        if ok:
            busy.append(target)
            done.append(f"{n} → {target}")
        fmapi.log({"type": "decision" if ok else "alert", "text": f"Скаут: {n} → {target}" + ("" if ok else " — не назначен"), "detail": str(after)[:200]})
    __import__("safe_json").dump(book, BOOK)
    return done


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    p = open_screen()
    print("цели (турниры, стран, регионов):", *targets(p))
    print("показан:", shown(), "| строки:", {u: i for u, (i, _) in rows()[1].items()})
