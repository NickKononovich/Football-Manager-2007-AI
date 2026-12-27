"""Травмы наших игроков: что за травма, когда получена, сколько дней, дата возвращения. Только чтение памяти.
ACTUAL_PLAYER +0x30 → список: +0x08 PLAYER_INJURY*[], +0x0C число (байт).
PLAYER_INJURY: +0x08 INJURY* (+0x24 название), +0x10 / +0x12 дни, +0x28 день года и год начала."""
import datetime
import json
import struct
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "fmhook")]
import fmmem as M  # noqa: E402


def _name(inj):
    """Строка игры: +0x24 → {u16, u16, u16 длина, u16 место, UTF-16*}."""
    try:
        q = M.u32(inj + 0x24)
        n = struct.unpack("<H", M.mem(q + 4, 2))[0]
        return M.mem(M.u32(q + 8), min(n, 60) * 2).decode("utf-16-le").split("\0")[0]
    except Exception:
        return ""


def of(ptr):
    """[{name, start, d1, d2, raw}] — все текущие травмы игрока."""
    lst = M.u32(ptr + 0x30)
    if not lst:
        return []
    n, data, out = M.mem(lst + 0x0C, 1)[0], M.u32(lst + 0x08), []
    for i in range(min(n, 6)):
        a = M.u32(data + 4 * i)
        b = M.mem(a, 0x30)
        d1, d2 = struct.unpack_from("<2H", b, 0x10)
        sd, sy = struct.unpack_from("<2H", b, 0x28)
        start = datetime.date(sy, 1, 1) + datetime.timedelta(days=sd & 0x1FF) if 1990 < sy < 2100 else None
        out.append({"name": _name(struct.unpack_from("<I", b, 8)[0]), "start": str(start) if start else None,
                    "d1": d1, "d2": d2, "raw": b[8:].hex()})
    return out


CACHE = HERE.parent / "data" / "injury_dates.json"


def _book():
    try:
        return json.loads(CACHE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


DATE_VT = 0x013CBA04                     # SI_SHORT_DATE: +0 vptr, +4 день года, +6 год


def planned(ptr):
    """(раньше, позже) — даты возвращения, которые назначила сама игра (25.07.2007). Запись очереди выздоровлений (0x782330): +0x08 и +0x10 —
    SI_SHORT_DATE (раннее и позднее), +0x18 id игрока, +0x1C номер травмы. Есть и у травм второй стадии, где даты начала нет."""
    uid = struct.unpack("<I", M.mem(ptr + 0xEC, 4))[0]
    r = M.scan(hex_=struct.pack("<I", uid).hex(), limit=600)
    out = []
    for a in (int(x, 16) if isinstance(x, str) else x for x in (r[0] if isinstance(r, tuple) else r)):
        b = M.try_mem(a - 0x10, 0x18)
        if not b:
            continue
        v1, d1, y1, v2, d2, y2, _, k = struct.unpack("<IHHIHHII", b)
        if v1 == v2 == DATE_VT and 2000 < y1 <= y2 < 2100 and d1 <= 366 and d2 <= 366 and k & 0xFF < 6:
            day = lambda d, y: datetime.date(y, 1, 1) + datetime.timedelta(days=d)
            out.append((str(day(d1, y1)), str(day(d2, y2))))
    return max(out) if out else None


def until(ptr, gd):
    """(название, дата возвращения ISO — позднейшая) или None."""
    t = of(ptr)
    if not t:
        return None
    today = str(gd)[:10]
    key = f"{struct.unpack('<I', M.mem(ptr + 0xEC, 4))[0]} {t[0]['raw'][:8]} {t[0]['d1']} {t[0]['start']}"      # игрок + вид травмы
    book = _book()
    got = book.get(key)
    if not got or got[1] < today:                     # поиск по памяти — ~1 с на игрока, состав читают часто → один раз на травму
        when = planned(ptr)
        got = list(when) if when and when[1] >= today else [today, str(datetime.date.fromisoformat(today) + datetime.timedelta(days=3)), "уточнить"]
        book[key] = got
        fresh = {k: v for k, v in book.items() if v[1] >= today}
        CACHE.write_text(json.dumps(fresh, ensure_ascii=False, indent=1), encoding="utf-8")
    if len(got) == 2:
        return t[0]["name"], got[1]
    d = datetime.date.fromisoformat(t[0]["start"] or str(gd)[:10]) + datetime.timedelta(days=t[0]["d2"])
    return t[0]["name"], str(d)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    import rating as R
    M.attach()
    gd, pl = R.squad(mode="fast", reserves=True)
    print("дата", gd)
    for p in pl:
        for t in of(p["ptr"]):
            print(p["name"], "|", t["name"], "| силы", p["condition"], "| вернётся", planned(p["ptr"]))
