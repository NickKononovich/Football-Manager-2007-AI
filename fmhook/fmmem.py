"""Клиент к fmhook для исследования памяти FM2007 (только чтение)."""
import json
import socket
import struct
import time
import urllib.parse

BASE = "http://127.0.0.1:8706"


def fetch(target, timeout=120, port=8706):
    """GET к хуку → (код, тело). 13.07.2013: urlopen с таймаутом тратил на одно соединение 8–15 мс (Windows ждёт его через select), а на вопрос к игре
    уходит 0,4 мс; за опрос клубов — 37 с из 52. Соединяемся без таймаута, ставим его уже на ответ."""
    with socket.socket() as s:
        s.connect(("127.0.0.1", port))
        s.settimeout(timeout)
        s.sendall(f"GET {target} HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\nConnection: close\r\n\r\n".encode("ascii"))
        parts = []
        while d := s.recv(1 << 20):
            parts.append(d)
    head, _, body = b"".join(parts).partition(b"\r\n\r\n")
    lines = head.decode("latin-1").split("\r\n")
    size = next((int(x.split(":")[1]) for x in lines[1:] if x.lower().startswith("content-length:")), None)
    if not lines[0].startswith("HTTP/") or size is not None and len(body) < size:
        raise IOError(f"хук {target[:60]}: ответ оборван, {len(body)} из {size} байт")
    return int(lines[0].split()[1]), body


ACTS = [0]      # сколько раз вмешались в игру (вызов, клавиша, ввод): по этому счётчику стареет память о показанных окнах (fmui._brief)


_ARENA = {"pid": None, "at": 0, "end": 0}
ARENA = 0x10000


def alloc(size):
    """Обнулённый буфер в памяти игры. 24.12.2026 (01.02.2014): хук отвечал на каждый /alloc через VirtualAlloc, а Windows отмеряет адреса кусками по
    64 КБ: 16 байт на одно нажатие съедали 64 КБ навсегда. За двое суток у 32-битной игры кончились адреса. Берём кусок 64 КБ один раз и нарезаем сами."""
    size = max(16, (int(size) + 15) & ~15)
    if size > ARENA // 4:
        return _alloc(size)
    if _ARENA["pid"] != _pid or _ARENA["at"] + size > _ARENA["end"]:
        a = _alloc(ARENA)
        _ARENA.update(pid=_pid, at=a, end=a + ARENA)
    a = _ARENA["at"]
    _ARENA["at"] += size
    return a


def _alloc(size):
    a = int(get("/alloc", _raw=True, size=size)["addr"], 16)
    if not a:
        raise IOError("хук /alloc: у игры кончились свободные адреса — нужен перезапуск")
    return a


def get(path, _try=0, ro=0, _raw=False, **params):
    """ro=1 — вопрос к игре, который ничего не меняет (согласие, цена, контракт): память об окнах и календаре от него не стареет.
    06.03.2013: из-за таких вопросов календарь и таблицу искали заново 18 раз за одно обновление (25 с из 116)."""
    if path == "/alloc" and not _raw:
        return {"addr": hex(alloc(params.get("size", 256)))}
    if not ro and path not in ("/census", "/objects", "/ping", "/scan", "/m", "/alloc"):
        ACTS[0] += 1
    q = urllib.parse.urlencode(params, safe=",:")
    try:
        code, body = fetch(f"{path}?{q}")
    except OSError as e:                             # 16.12: порт на миг занят — запрос не ушёл, повторить безопасно
        # 19.09.2007: WinError 10060 — соединение не установилось, запрос тоже не ушёл → повторить безопасно
        if not (isinstance(e, ConnectionRefusedError) or getattr(e, "winerror", 0) == 10060) or _try >= 5:
            raise
        time.sleep(0.4 * (_try + 1))
        return get(path, _try + 1, ro=ro, **params)
    if code >= 400:                                  # 20.02.2007: «400 Bad Request» без причины уронил ночной прогон — показать ответ хука
        raise IOError(f"хук {path} {params.get('fn', '')}: {code} {body.decode('utf-8', 'replace')[:200]}")
    return json.loads(body)


def safe_ask(fn, this=0, args=(), size=None):
    """safe_call для вопроса, который ничего в игре не меняет."""
    return safe_call(fn, this, args, size, ro=1)


def safe_call(fn, this=0, args=(), size=None, ro=0):
    """Проба незнакомой функции игры (thiscall): сначала сверить число аргументов с «ret N» в её коде.
    16.12: лишний аргумент у [клуб]+0x60 испортил стек → главный поток завис, игра упала. Пробы — только через эту функцию."""
    import re
    code = mem(fn, 0x3000)
    m = re.search(rb"(?:\xc2(..)|\xc3)(?=\xcc|\x90)", code, re.S)      # последний возврат перед выравниванием
    need = struct.unpack("<H", m.group(1))[0] // 4 if m and m.group(1) else 0 if m else None
    if size:                                          # 24.02.2009: 0xBA4630 (9 КБ) — внутри встретились байты, похожие на «ret» → размер из Ghidra
        end = mem(fn + size - 3, 3)
        need = struct.unpack("<H", end[1:])[0] // 4 if end[0] == 0xC2 else 0 if end[2] == 0xC3 else None
    if need is None or need != len(args):
        raise ValueError(f"{fn:#x}: функция ждёт аргументов {need}, передано {len(args)} — не вызываю")
    if len(args) > 8:                                 # 24.12: хук берёт первые 8 и молча роняет остальные — 0x9CBDA0 (14) сбил стек, главный поток молчал 15 с
        raise ValueError(f"{fn:#x}: {len(args)} аргументов, хук передаёт не больше 8 — не вызываю")
    return int(get("/call", ro=ro, fn=hex(fn), this=hex(this), args=",".join(hex(a) for a in args))["ret"], 16)


import ctypes
from ctypes import wintypes

_k32 = ctypes.WinDLL("kernel32", use_last_error=True)
_k32.OpenProcess.restype = wintypes.HANDLE
_k32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
_k32.ReadProcessMemory.argtypes = [wintypes.HANDLE, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_size_t,
                                   ctypes.POINTER(ctypes.c_size_t)]
_proc = _pid = None


def attach(pid=None):
    """Открыть процесс игры на чтение (PROCESS_VM_READ | QUERY_LIMITED_INFORMATION)."""
    global _proc, _pid
    if pid is None:
        pid = get("/ping")["pid"]
    if _proc and _pid == pid:                        # уже открыт: каждая работа открывала его заново и не закрывала
        return pid
    h = _k32.OpenProcess(0x0010 | 0x1000, False, pid)
    if not h:
        raise OSError(f"OpenProcess({pid}) failed: {ctypes.get_last_error()}")
    _proc, _pid = h, pid
    return pid


def mem(addr, n):
    """Прямое чтение памяти игры через ReadProcessMemory (быстро, без HTTP)."""
    if _proc is None:
        attach()
    buf = ctypes.create_string_buffer(n)
    got = ctypes.c_size_t()
    if not _k32.ReadProcessMemory(_proc, ctypes.c_void_p(addr), buf, n, ctypes.byref(got)) or got.value != n:
        raise IOError(f"read {hex(addr)}+{n} failed")
    return buf.raw


def try_mem(addr, n):
    try:
        return mem(addr, n)
    except (IOError, OSError):
        return None


def u32(addr):
    return struct.unpack("<I", mem(addr, 4))[0]


def u16(addr):
    return struct.unpack("<H", mem(addr, 2))[0]


# секции fm.exe (imagebase 0x400000), см. 70_mod/ROADMAP.md
RDATA = (0x1008000, 0x1008000 + 0x5775CE)
DATA = (0x1580000, 0x1580000 + 0x387098)
_rtti_cache = {}


def rtti(addr):
    """Имя класса объекта по RTTI, локально: obj -> vftable -> COL -> TypeDescriptor."""
    vt = try_mem(addr, 4)
    if not vt:
        return None
    vt = struct.unpack("<I", vt)[0]
    if vt in _rtti_cache:
        return _rtti_cache[vt]
    name = None
    if RDATA[0] <= vt < RDATA[1]:
        b = try_mem(vt - 4, 4)
        col = struct.unpack("<I", b)[0] if b else 0
        if RDATA[0] <= col < RDATA[1]:
            c = mem(col, 16)
            sig, _, _, td = struct.unpack("<IIII", c)
            if sig == 0 and DATA[0] <= td < DATA[1]:
                nm = mem(td + 8, 120).split(b"\0", 1)[0]
                if nm.startswith(b".?A"):
                    name = nm.decode("ascii", errors="replace")
    _rtti_cache[vt] = name
    return name


def objects(cls, limit=100000, all=False):
    d = get("/objects", **{"class": cls, "limit": limit, **({"all": 1} if all else {})})
    return [int(a, 16) for a in d["objects"]], d


_KEPT = {}
GAME_DATE = 0x016325B4


def _kept(kind, cls, limit, ok, life):
    k = (kind, cls, limit)
    now = (_pid, u32(GAME_DATE), ACTS[0])
    h = _KEPT.get(k)
    if h and h[0][0] == now[0] and time.time() - h[1] < life and ok(h[0], now) and all(rtti(a) == n for a, n in h[3]):
        return list(h[2]), None
    objs, d = objects(cls, limit)
    if objs:
        _KEPT[k] = (now, time.time(), tuple(objs), [(a, rtti(a)) for a in {objs[0], objs[-1]}])
    return objs, d


def fixed(cls, limit=100000):
    """objects() для того, что живёт всю партию: турниры, клубы, таблицы базы. Помним 15 минут, пока дата не пошла назад (загрузка сейва).
    09.04.2013: треть времени работ клуба (47 с из 129) — повторные обходы всей памяти ради одних и тех же адресов."""
    return _kept("fixed", cls, limit, lambda was, now: now[1] >= was[1], 900)


def steady(cls, limit=100000):
    """objects() для списков, которые меняет только ход игры: тот же день, в игру не вмешивались, не старше минуты.
    Не для ожидания в цикле — там список обязан быть свежим."""
    return _kept("steady", cls, limit, lambda was, now: now[1:] == was[1:], 60)


def scan(s=None, hex_=None, enc="ascii", limit=100):
    if hex_ is not None:
        d = get("/scan", hex=hex_, limit=limit)
    else:
        d = get("/scan", str=s, enc=enc, limit=limit)
    return [int(a, 16) for a in d["hits"]], d


def wstr(addr, maxlen=200):
    b = try_mem(addr, maxlen * 2)
    if not b:
        return None
    s = b.decode("utf-16-le", errors="replace")
    return s.split("\0", 1)[0]


def astr(addr, maxlen=200, enc="cp1252"):
    b = try_mem(addr, maxlen)
    if not b:
        return None
    return b.split(b"\0", 1)[0].decode(enc, errors="replace")


def describe_dword(v):
    """Короткое описание значения: указатель на объект с RTTI, на строку или число."""
    if 0x10000 <= v < 0xFFFE0000:
        c = rtti(v)
        if c:
            return f"-> obj {c}"
        b = try_mem(v, 32)
        if b:
            if len(b) >= 4 and b[1] == 0 and b[3] == 0 and 32 <= b[0] < 127:
                return f'-> u16 "{wstr(v, 40)}"'
            if all(32 <= x < 127 for x in b[:4]):
                return f'-> str "{astr(v, 40)}"'
            return "-> ptr"
    return ""


def dump(addr, n=256):
    b = mem(addr, n)
    for off in range(0, n, 4):
        v = struct.unpack_from("<I", b, off)[0]
        print(f"+{off:#05x}  {v:08x}  {v:>11}  {describe_dword(v)}")


def fm_string(str_obj_addr):
    """Объект STRING игры: [vptr][vptr][rec*]; rec = {u16, u16 flags, u16 len, u16 cap, wchar* text}."""
    rb = try_mem(str_obj_addr + 8, 4)                 # 21–26.11.2009: имя по битому указателю (0xa0c30) валило прогон и разбор писем
    if not rb:
        return None
    rec = struct.unpack("<I", rb)[0]
    if not rec:
        return ""
    b = try_mem(rec, 12)
    if not b:
        return None
    ln = struct.unpack_from("<H", b, 4)[0]
    txt = struct.unpack_from("<I", b, 8)[0]
    if not txt or ln > 500:
        return None
    t = try_mem(txt, ln * 2)
    return t.decode("utf-16-le", errors="replace") if t else None


def cpu_seconds():
    """Сколько процессорного времени потратила игра — по нему видно, считает она или замерла."""
    t = [wintypes.FILETIME() for _ in range(4)]
    if not _k32.GetProcessTimes(wintypes.HANDLE(_proc), *[ctypes.byref(x) for x in t]):
        return None
    return sum((x.dwHighDateTime << 32 | x.dwLowDateTime) for x in t[2:]) / 1e7


def club_table():
    """Все клубы из DATABASE_TABLE<CLUB> (через DEL_STEP_ARRAY<CLUB*>). Адрес таблицы помним 15 минут (22.07.2006: поиск
    таблицы по всей памяти — 0,35 с, а за одну работу её искали до 16 раз)."""
    if _TAB["t"] and _TAB["proc"] == _proc and time.time() - _TAB["at"] < 900:
        objs = [_TAB["t"]] if "VCLUB@@" in (rtti(_TAB["t"]) or "") else objects("?$DATABASE_TABLE@VCLUB@@")[0]
    else:
        objs, _ = objects("?$DATABASE_TABLE@VCLUB@@")
        _TAB.update(t=None, at=time.time(), proc=_proc)
    for t in objs:
        arr = u32(t + 4)
        if rtti(arr) and "CLUB" in rtti(arr):
            data, n = u32(arr + 4), u32(arr + 8)
            _TAB["t"] = t
            return list(struct.unpack(f"<{n}I", mem(data, n * 4)))
    _TAB["t"] = None
    return []


_TAB = {"t": None, "at": 0.0, "proc": None}
_CLUB = {}


def club_by_name(name):
    """Клуб по полному имени. Помним его место в таблице клубов и каждый раз сверяем имя — не перебираем все клубы мира."""
    tab = club_table()
    i = _CLUB.get(name)
    if i is not None and i < len(tab) and fm_string(tab[i] + 0x20) == name:
        return tab[i]
    for i, c in enumerate(tab):
        if fm_string(c + 0x20) == name:
            _CLUB[name] = i
            return c
    raise LookupError(name)


def person_name(person_sub):
    """ACTUAL_PLAYER/NON_PLAYER (указатель из списков команды): +0x100 имя, +0x104 фамилия (PERSON_NAME)."""
    f = fm_string(u32(person_sub + 0x100) + 0x1C) or ""
    l = fm_string(u32(person_sub + 0x104) + 0x1C) or ""
    return f"{f} {l}".strip()


def fm_date(packed):
    """DATE: u16 день года (0..365), u16 год."""
    day, year = packed & 0xFFFF, packed >> 16
    return year, day


def team_players(team):
    p, n = u32(team + 0x94), u32(team + 0x98) & 0xFF      # 15.12: байт, старшие — мусор (0x01000012 → 18)
    pl = struct.unpack(f"<{n}I", mem(p, 4 * n)) if n else ()
    return [x for x in pl if rtti(x) != ".?AVVIRTUAL_PLAYER@@"]      # 08.03.2007: дубль не набирал состав, игра дописала в него временного
    # «безымянного» игрока: имени у него нет, и вся работа клуба вставала на чтении состава


_proc_w = None
_k32.WriteProcessMemory.argtypes = [wintypes.HANDLE, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_size_t,
                                    ctypes.POINTER(ctypes.c_size_t)]


def write(addr, data):
    """Запись в память игры (PROCESS_VM_WRITE | VM_OPERATION). Только для проверенных полей настроек."""
    global _proc_w
    if _proc_w is None:
        pid = get("/ping")["pid"]
        _proc_w = _k32.OpenProcess(0x0020 | 0x0008 | 0x0010, False, pid)
        if not _proc_w:
            raise OSError(f"OpenProcess(write) failed: {ctypes.get_last_error()}")
    buf = ctypes.create_string_buffer(bytes(data), len(data))
    done = ctypes.c_size_t()
    if not _k32.WriteProcessMemory(_proc_w, ctypes.c_void_p(addr), buf, len(data), ctypes.byref(done)) \
            or done.value != len(data):
        raise IOError(f"write {hex(addr)}+{len(data)} failed")
