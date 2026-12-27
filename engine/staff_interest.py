"""Кто из свободных тренеров вообще согласен — одним вызовом, без окон (пользователь 15.12). Ту же функцию игры (0x985650: персона, клуб, роль, -1, -1, 0, 0, 0 → интерес) вызывает окно
контракта для каждой роли; по её числу пишется текст отказа (0x4E0C60).

  ≤ −20000 «роль не интересует»;  < −2000 «не хочет к вам» / «только за большой контракт»;  ≥ −2000 — обсуждает условия.

/call передаёт не больше 6 аргументов, нужно 7 → вставка в свободный хвост секции .text (только память процесса)."""
import struct
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "fmhook")]
import fmmem as M  # noqa: E402

FN = 0x985650
ROLES = {"Coach": 2, "Assistant Manager": 0x14, "Physio": 0x0C, "Scout": 0x0E}      # физио и скаут — 23.09, по 30 известным людям
PLAYER_FN, STATUS_FN = 0x9960F0, 0xB76990     # интерес игрока (клуб, 0, статус 1–6, 0, 0, 0, статус); ожидаемый статус игрока в клубе
_stub = None
_pstub = None
_rstub = None


def _player_code(fixed=False):
    """Как окно контракта (0x591590): статус = 0xB76990(игрок, клуб), интерес = 0x9960F0(...).
    this = {массив, count, клуб, роль, результаты}. fixed — вместо ожидаемого статуса обещаем роль из +0x0C (1 Key Player … 4 Backup)."""
    head = bytes.fromhex("5356578bd933f6")
    body = (bytes.fromhex("8b03" "8b3cb0" "ff7308" "8bcf") + b"\xb8" + struct.pack("<I", STATUS_FN) + bytes.fromhex("ffd0" + ("8b430c" if fixed else "0fb6c0") +
            "50" "6a00" "6a00" "6a00" "50" "6a00" "ff7308" "8bcf") + b"\xb8" + struct.pack("<I", PLAYER_FN) +
            bytes.fromhex("ffd0" "8b5310" "8904b2" "46"))
    cmp_ = bytes.fromhex("3b7304")
    loop = cmp_ + b"\x7d" + bytes([len(body) + 2]) + body
    return head + loop + b"\xeb" + struct.pack("b", -(len(loop) + 2)) + bytes.fromhex("8bc65f5e5bc3")


def _code():
    head = bytes.fromhex("5356578bd933f6")                                   # push ebx,esi,edi; ebx = this; esi = 0
    body = bytes.fromhex("8b038b0cb0" "6a006a006a006aff6aff" "ff730cff7308") + b"\xb8" + struct.pack("<I", FN) + \
        bytes.fromhex("ffd0" "8b5310" "8904b2" "46")
    cmp_ = bytes.fromhex("3b7304")
    loop = cmp_ + b"\x7d" + bytes([len(body) + 2]) + body
    return head + loop + b"\xeb" + struct.pack("b", -(len(loop) + 2)) + bytes.fromhex("8bc65f5e5bc3")


def _door(at, start, end):
    """Хук вызывает только адреса внутри кода (хвост секции — «not in .text») → jmp на вставку в промежутке CC между функциями."""
    import re
    for a in range(start + 0x100000, end - 0x1000, 0x1000):
        b = M.mem(a, 0x1000)
        for m in re.finditer(rb"(?<=\xc3)\xcc{9,15}|(?<=\xc3)\xe9....\xcc{4,10}", b, re.S):
            jmp = b"\xe9" + struct.pack("<i", at - (a + m.start() + 5))
            if m.group()[:5] == jmp:
                return a + m.start()
            if m.group()[0] == 0xCC:
                M.write(a + m.start(), jmp)
                if M.mem(a + m.start(), 5) != jmp:
                    raise RuntimeError("переход не записался")
                return a + m.start()
    raise RuntimeError("промежуток для перехода не найден")


def _install(code=None, back=0x80):
    """Место под вставку: нули в конце .text (между концом кода и концом последней страницы секции)."""
    code, base = code or _code(), 0x400000
    pe = base + M.u32(base + 0x3C)
    n, opt = M.mem(pe + 6, 1)[0], struct.unpack("<H", M.mem(pe + 0x14, 2))[0]
    for i in range(n):
        s = M.mem(pe + 0x18 + opt + 40 * i, 40)
        vsize, va = struct.unpack_from("<2I", s, 8)
        if s[:5] == b".text":
            end = base + va + vsize
            page = (end + 0xFFF) & ~0xFFF
            at = page - back
            have = M.mem(at, 0x80)
            if have[:len(code)] == code:
                return _door(at, base + va, end)
            if at < end or any(have):
                raise RuntimeError(f"в конце .text нет места: {hex(end)}..{hex(page)}")
            M.write(at, code)
            if M.mem(at, len(code)) != code:
                raise RuntimeError("вставка не записалась")
            return _door(at, base + va, end)
    raise RuntimeError(".text не найдена")


def _run(stub, people, club, role=0):
    import export_state as E
    c, out = club if isinstance(club, int) else E.find_club(club), []      # клуб — имя или адрес
    for k in range(0, len(people), 200):
        part = people[k:k + 200]
        buf = int(M.get("/alloc", size=32 + 8 * len(part))["addr"], 16)
        arr, res = buf + 32, buf + 32 + 4 * len(part)
        M.write(buf, struct.pack("<5I", arr, len(part), c, role, res))
        M.write(arr, struct.pack(f"<{len(part)}I", *part))
        r = M.get("/call", ro=1, fn=hex(stub), this=hex(buf), args="", wait="60000")
        if int(r["ret"], 16) != len(part):
            raise RuntimeError(f"проверено {r['ret']} из {len(part)}")
        out += struct.unpack(f"<{len(part)}i", M.mem(res, 4 * len(part)))
    return out


def interest(people, role="Coach", club="FC Baranovichi"):
    """people — указатели ACTUAL_NON_PLAYER → список чисел интереса (см. шкалу в описании)."""
    global _stub
    _stub = _stub or _install()
    return _run(_stub, people, club, ROLES[role])


def player_interest_as(people, status, club="FC Baranovichi"):
    """То же, но с обещанной ролью: 1 Key Player, 2 First Team, 3 Rotation, 4 Backup (05.12.2009: окно контракта даёт выбрать её)."""
    global _rstub
    _rstub = _rstub or _install(_player_code(True), 0x380)
    return _run(_rstub, people, club, status)


def player_interest(people, club="FC Baranovichi"):
    """people — рабочие указатели ACTUAL_PLAYER (pv) → интерес к нашему клубу; ≥ −2000 обсуждает условия (порог 0x4E1F87)."""
    global _pstub
    _pstub = _pstub or _install(_player_code(), 0x100)
    return _run(_pstub, people, club)
