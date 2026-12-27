"""Перевод между основой и дублем без открытия профиля (13.05.2007, пользователь).
Обработчику игры 0x5384F0 ( → 'mvsq') нужны только сам игрок (PERSON_ACTIONS +8), клуб (Ttea) и номер состава (type: 0 основа, 1 дубль):
создаём такой объект конструктором игры 0x530E30 и передаём ту же команду. Проверка — по команде игрока в памяти."""
import struct
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "fmhook")]
import fmmem as M            # noqa: E402

CTOR, HANDLER, TYPES, SIZE = 0x530E30, 0x5384F0, 0x183F60C, 0x800


def _actions():
    """Временный объект действий; после вызова его метку стираем — иначе остальной код примет его за открытый профиль."""
    a = int(M.get("/alloc", size=SIZE)["addr"], 16)
    M.get("/call", fn=hex(CTOR), this=hex(a), args="")
    if M.u32(a) != 0x1093590:
        raise RuntimeError("объект действий не создан")
    return a


def _props(items):
    import fmui as U
    base = int(M.get("/alloc", size=64 + 16 * len(items))["addr"], 16)
    nodes = []
    for k, (key, v, tr) in enumerate(items):
        a = base + 64 + 12 * k
        M.write(a, struct.pack("<3I", v, tr, int.from_bytes(key.encode("latin-1"), "big")))
        nodes.append(a)
    M.write(base + 16, struct.pack(f"<{len(nodes)}I", *nodes))
    M.write(base, struct.pack("<4I", U.PVL_VPTR, base + 16, len(nodes), len(nodes)))
    return base


def team_of(ptr, teams):
    """В чьём списке игрок (TEAM +0x94). Поле игрока +0x38 — команда по контракту, при переводе не меняется."""
    return next((t for t in teams if ptr in M.team_players(t)), None)



def move(ptr, reserve, wait=3.0):
    """Игрок ptr → дубль (reserve=True) или основа. → True, если он там оказался."""
    import rating as R
    c = R.ES.find_club("FC Baranovichi")
    arr = M.u32(c + 0x68)
    senior, res = M.u32(arr), M.u32(arr + 4)
    want = res if reserve else senior
    if team_of(ptr, (senior, res)) == want:
        return True
    if team_of(ptr, (senior, res)) is None:
        raise RuntimeError("игрок не нашей команды")
    a, t = _actions(), M.u32(TYPES)
    M.write(a + 8, struct.pack("<I", ptr + 0xD4))
    lst = int(M.get("/alloc", size=64)["addr"], 16)        # список выбранных людей (+0x1C: таблица, данные, число, вместимость) — по нему игра и переводит
    M.write(lst, struct.pack("<I", ptr + 0xD4))
    M.write(a + 0x20, struct.pack("<3I", lst, 1, 0x10))
    import fmui as U
    M.write(a + 0x14, struct.pack("<I", U.screen_root()[1]))      # 01.08.2007: от чьего имени команда — любой показанный экран (0xDEDCF0 зовёт его vfunc +0x94); с нулём вызов падал
    M.write(a + 0x10, M.mem(0x1620E50, 4))                  # «кто распоряжается» — общий указатель игры (0x4EED60)
    ev = _props([("Ttea", c, t + 8), ("type", int(reserve), t + 0x10)])      # Ttea — КЛУБ (образец 05.06.2007), с командой вызов падал
    try:
        M.get("/call", fn=hex(HANDLER), this=hex(a), args=f"{int.from_bytes(b'mvsq', 'big'):#x},{ev:#x}")
    finally:
        M.write(a + 0x20, struct.pack("<3I", 0, 0, 0))
        M.write(a, struct.pack("<I", 0))
    end = time.time() + wait
    while time.time() < end:
        if team_of(ptr, (senior, res)) == want:
            return True
        time.sleep(0.1)
    return False
