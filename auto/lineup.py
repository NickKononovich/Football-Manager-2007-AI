"""Состав на ближайший матч — через сессию выбора игры (без мыши, без скриншотов).

Хранение (см. 70_mod/MEMORY_MAP.md «Выбор состава»):
  TEAM+0x70 → менеджер (HUMAN_NON_PLAYER); менеджер +0x60 → массив TEAM_SELECTION_EDIT_SESSION* (+0x64 u16 count)
  сессия +0x08 основа, +0x10 турнир матча, +0x20 — 23 слота i32 id игрока или −1:
    0..10 — позиции схемы (4-4-2: GK, DR, DL, DC, DC, MR, ML, MC, MC, FC, FC), 11..22 — запасные S1…S12
  id игрока — ACTUAL_PLAYER+0xEC.
Применение — КОМАНДОЙ ИГРЫ (клиент/сервер): отложенное изменение TEAM_SCREEN (+0x15A8 id, +0x15AC −1,
+0x15B0 позиция) и вызов 0x570620 — так делает меню «Pkd». Прямая запись слотов сессии НЕ применяет состав
(14.12.2026: на матч вышел один вратарь). Проверка — по строкам экрана после перестроения из данных.
Игра сама отклоняет недопустимых (например, 15-летних в основе) — set_lineup возвращает список отклонённых.

  python -I lineup.py                     — показать текущий выбор
  python -I lineup.py set lineup.json     — поставить состав {"xi": [11 имён по слотам], "subs": [...]}
                                           (нужен открытый экран состава — событие GCMS)

Сессия берётся или создаётся функцией игры 0x5658E0(менеджер, команда, 1) (cdecl), проверено 14.12.2026.
"""
import json
import struct
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "fmhook"))
import fmapi  # noqa: E402
import fmmem as M  # noqa: E402

SLOTS = 23
SLOT_NAMES_442 = ["GK", "DR", "DL", "DC", "DC", "MR", "ML", "MC", "MC", "FC", "FC"] + [f"S{i}" for i in range(1, 13)]


def first_team(club_name="FC Baranovichi"):
    club = M.club_by_name(club_name)
    return struct.unpack("<I", M.mem(M.u32(club + 0x68), 4))[0]


def players(team):
    return {M.person_name(p): M.u32(p + 0xEC) for p in M.team_players(team)}


GET_OR_CREATE_SESSION = 0x005658E0   # cdecl (менеджер, команда, создать) -> TEAM_SELECTION_EDIT_SESSION*


def session(team, create=True):
    """Сессия выбора состава — функцией игры (найти или создать)."""
    mgr = M.u32(team + 0x70)
    r = M.get("/call", fn=hex(GET_OR_CREATE_SESSION), conv="cdecl", args=f"{hex(mgr)},{hex(team)},{1 if create else 0}")
    s = int(r["ret"], 16)
    if s and M.rtti(s) == ".?AVTEAM_SELECTION_EDIT_SESSION@@":
        return s
    return None


def current(team):
    s = session(team)
    if not s:
        return None
    by_id = {v: k for k, v in players(team).items()}
    ids = struct.unpack(f"<{SLOTS}i", M.mem(s + 0x20, 4 * SLOTS))
    return [(SLOT_NAMES_442[i], by_id.get(x, None if x == -1 else x)) for i, x in enumerate(ids)]


APPLY_PENDING = 0x00570620   # TEAM_SCREEN vfunc +0x170: упаковать отложенное изменение в команду и отправить


def _team_screen():
    import fmui as U
    name, top = U.screen_root()                       # 09.04.2007: в памяти остаются закрытые экраны состава; первый попавшийся показывал старую
    objs = [top] if name == "TEAM_SCREEN" else [o for o in M.objects("TEAM_SCREEN")[0] if M.rtti(o) == ".?AVTEAM_SCREEN@@" and U._live_widget(o)]
    if not objs:                                      # расстановку («игра не приняла часть состава», 11.03) и терял команды
        raise RuntimeError("нужен экран состава (событие GCMS)")
    ts = objs[0]
    page = M.u32(ts + 0x1F0)
    if struct.pack(">I", page)[:2] not in (b"0s", b"1s", b"2s", b"3s", b"0t", b"1t", b"2t", b"3t"):
        raise RuntimeError(f"экран состава не на странице выбора: {struct.pack('>I', page)}")
    return ts


def screen_positions(team):
    """Позиции из строк экрана состава (строки перестраиваются из данных игры)."""
    ts = _team_screen()
    data, n = M.u32(ts + 0x150C + 4), M.u16(ts + 0x1514)
    name_of = {p + 0xD4: M.person_name(p) for p in M.team_players(team)}
    out = {}
    for i in range(n):
        row = M.u32(data + 4 * i)
        out[name_of.get(M.u32(row))] = struct.unpack("<h", M.mem(row + 0xE8, 2))[0]
    return out


def place(team, name, slot, pause=1.0):
    """Один игрок на позицию slot (0..10 схема, 11..22 запасные) — командой игры, как меню «Pkd»."""
    import time
    ts = _team_screen()
    pid = players(team)[name]
    # отложенное изменение (кто, откуда, куда) пишется в том же кадре главного потока, что и отправка:
    # запись из другого потока игра успевала сбросить (отказы вперемешку, 14.12.2026)
    pre = f"{hex(ts + 0x15A8)}:{struct.pack('<iib', pid, -1, slot).hex()}"
    M.get("/call", fn=hex(APPLY_PENDING), this=hex(ts), pre=pre)
    time.sleep(pause)


def _press_evid(ev):
    import fmui as U
    for b in U.buttons(["ACTION_BUTTON"]):
        f = U.action_fields(b["addr"], span=0xF0)
        if f and f[0][1].get("evid") == ev:
            U.press_addr(b["addr"], None, ev)
            return True
    return False


def open_squad(tries=5):
    """Открыть экран состава (событие GCMS) и дождаться страницы выбора."""
    import time
    for _ in range(tries):
        try:
            return _team_screen()
        except RuntimeError:
            _press_evid("GCMS")
            time.sleep(1.5)
    return _team_screen()


def unavailable():
    """Недоступные по проверке игры (заполняется ответом при Go To Match): TEAM_SCREEN+0x1350,
    дисквалифицированные +0x4C (счёт +0x54), травмированные +0x5C (счёт +0x64); data[i] → ACTUAL_PLAYER."""
    ts = _team_screen()
    c = ts + 0x1350
    team = first_team()
    names = {p + 0xD4: M.person_name(p) for p in M.team_players(team)}
    names.update({p: M.person_name(p) for p in M.team_players(team)})
    out = {}
    for kind, lst, cnt in (("не заявлен на турнир", 0x3C, 0x44), ("дисквалификация", 0x4C, 0x54), ("травма", 0x5C, 0x64)):
        n, data = M.mem(c + cnt, 1)[0], M.u32(c + lst + 4)
        for i in range(n if data else 0):
            out[names.get(M.u32(data + 4 * i), hex(M.u32(data + 4 * i)))] = kind
    return out


def refresh_screen():
    """Перестроить строки экрана из данных: уйти на главную (GCMH) и вернуться (GCMS)."""
    import time
    import fmui as U
    _press_evid("GCMH")
    U.wait(lambda: U.screen_root()[0] != "TEAM_SCREEN", 1.5, settle=0.2)
    _press_evid("GCMS")

    def ready():
        ts = _team_screen()
        return U.screen_root()[0] == "TEAM_SCREEN" and M.u16(ts + 0x1514) > 0
    U.wait(ready, 2, settle=0.3)


PAUSE = 0.1


def quick(team, ids, want):
    """Расставить, не трогая тех, кто уже на месте, и не дожидаясь лишнего: сессия выбора показывает новое место сразу.
    09.04.2007: 18 игроков по секунде паузы — 18 с перед каждым матчем."""
    import time
    ts, ses = _team_screen(), session(team)
    for n, i in want.items():
        here = lambda: struct.unpack("<i", M.mem(ses + 0x20 + 4 * i, 4))[0] == ids[n]
        if ses and here():
            continue
        M.get("/call", fn=hex(APPLY_PENDING), this=hex(ts), pre=f"{hex(ts + 0x15A8)}:{struct.pack('<iib', ids[n], -1, i).hex()}")
        end = time.time() + 1.0
        while time.time() < end and not (ses and here()):
            time.sleep(0.03)
        time.sleep(PAUSE)


def set_lineup(team, xi, subs, why="Состав на матч"):
    """Поставить состав командами игры и проверить по данным. Возвращает {игрок: причина} для не вставших."""
    if len(xi) != 11:
        raise ValueError("нужно 11 игроков")
    ids = players(team)
    missing = [n for n in xi + subs if n not in ids]
    if missing:
        raise LookupError(f"нет в составе: {missing}")
    want = {n: i for i, n in enumerate(xi + subs[:12])}
    quick(team, ids, want)
    refresh_screen()
    got = screen_positions(team)
    late = {n: i for n, i in want.items() if got.get(n) != i}
    if late:                                          # быстрый способ не дотянул — эти по-старому, с паузой
        fmapi.log({"type": "system", "text": f"Состав: {len(late)} ставим второй раз", "detail": ", ".join(late)})
        for n, i in late.items():
            place(team, n, i)
        refresh_screen()
        got = screen_positions(team)
    # Лишние из старого выбора (травма/не заявлен) остаются в запасных слотах — вытеснить: поставить туда нашего
    # запасного (игра освобождает занятый слот; «снять с позиции» −1 не работает). Проверено 15.04.2006.
    stale = sorted(v for n, v in got.items() if v >= 11 and n not in want)
    movable = [n for n in reversed(subs[:12]) if n in want]
    for slot in stale:
        if not movable:
            break
        place(team, movable.pop(0), slot)
    if stale:
        refresh_screen()
        got = screen_positions(team)
        want = {n: got.get(n) for n in want}
    stale_left = [n for n, v in got.items() if v is not None and v >= 0 and n not in want]
    rejected = {n: f"игра не поставила на {SLOT_NAMES_442[i] if i is not None and i < 11 else i}" for n, i in want.items()
                if i is None or got.get(n) != i}
    rejected.update({n: "остался в выборе (лишний)" for n in stale_left})
    fmapi.log({"type": "action", "text": why,
               "detail": "XI: " + ", ".join(f"{SLOT_NAMES_442[i]} {n}" for i, n in enumerate(xi)) +
                         "; запасные: " + ", ".join(subs) +
                         (f"; ОТКЛОНЕНО игрой: {rejected}" if rejected else "")})
    return rejected


def main():
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    team = first_team()
    if len(sys.argv) > 2 and sys.argv[1] == "set":
        cfg = json.loads(Path(sys.argv[2]).read_text(encoding="utf-8"))
        rej = set_lineup(team, cfg["xi"], cfg.get("subs", []))
        if rej:
            print("отклонено игрой:", rej)
    cur = current(team)
    if cur is None:
        print("сессии выбора нет")
    else:
        for slot, name in cur:
            if name is not None:
                print(f"{slot:4s} {name}")


if __name__ == "__main__":
    main()
