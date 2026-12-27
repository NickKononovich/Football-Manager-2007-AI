"""Кто в сборной на дату — из памяти, как решает сама игра (агент 22.12.2026, data/probe/formula_availability.json; проверка 0xC5ED10 →
метод игрока vt+0x54 = 0xC851D0). Пользователь 22.12.2026 — 10.05.2016 Метлицкий уехал в сборную без
письма, скрипт узнал из окна игры при выходе на матч и пересобирал состав ~45 с.
Человек = игрок + 0xD4; сборная = [человек + 0x64] (NATIONAL_TEAM); её окна матчей — массив указателей [сборная + 0xE0], число s16
[сборная + 0xE4], запись SI_SHORT_DATE-пара: начало (день s16 +4, год +6), конец (день +0xC, год +0xE), включительно.
Сверено в памяти 14.05.2016: Метлицкий (Беларусь) — окна 28–30.03 и 10–12.05.2016.
"""
import datetime
import struct
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "fmhook")]
import fmmem as M  # noqa: E402


def windows(ptr):
    """[(начало, конец)] окон сборной игрока (date) или []."""
    nt = M.u32(ptr + 0xD4 + 0x64)
    if not nt or M.rtti(nt) != ".?AVNATIONAL_TEAM@@":
        return []
    data, n = M.u32(nt + 0xE0), struct.unpack("<h", M.mem(nt + 0xE4, 2))[0]
    out = []
    for k in range(max(0, min(n, 64))):
        e = M.u32(data + 4 * k)
        b = M.try_mem(e, 0x10)
        if not b:
            continue
        sd, sy = struct.unpack_from("<hh", b, 4)
        ed, ey = struct.unpack_from("<hh", b, 0xC)
        try:
            out.append((datetime.date(sy, 1, 1) + datetime.timedelta(days=sd), datetime.date(ey, 1, 1) + datetime.timedelta(days=ed)))
        except (ValueError, OverflowError):
            continue
    return out


_NT_DAYS = {"key": None, "days": {}}


def nt_match_days(nts, d):
    """23.12.2026 (14.06.2017: Герра и Фигероа «have already been involved in another match today for a different team» — турнир
    сборных (окно 19.05–12.06) затянулся, окно его не покрыло; в воротах вышел полевой Хан): матчи сборных по календарю игры — FIXTURE с
    командой-хозяином/гостем = NATIONAL_TEAM (+0x1C / +0x28), дата +0x3C (день s16, год s16). → {сборная: {даты в ±3 дня}}"""
    key = (M._pid, str(d), tuple(sorted(nts)))
    if _NT_DAYS["key"] == key:
        return _NT_DAYS["days"]
    want = {struct.pack("<I", nt): nt for nt in nts}
    out = {nt: set() for nt in nts}
    for o in M.steady("FIXTURE", limit=300000)[0]:
        b = M.try_mem(o, 0x44)
        if not b:
            continue
        h, a = b[0x1C:0x20], b[0x28:0x2C]
        nt = want.get(h) or want.get(a)
        if not nt:
            continue
        day, year = struct.unpack_from("<hh", b, 0x3C)
        try:
            when = datetime.date(year, 1, 1) + datetime.timedelta(days=day)
        except (ValueError, OverflowError):
            continue
        if abs((when - d).days) <= 3:
            out[nt].add(when)
    _NT_DAYS.update(key=key, days=out)
    return out


def _nt(ptr):
    nt = M.u32(ptr + 0xD4 + 0x64)
    return nt if nt and M.rtti(nt) == ".?AVNATIONAL_TEAM@@" else None


def away(ptr, day):
    """В сборной в этот день (date или ISO-строка)? Окно сборной или матч сборной в календаре в этот день."""
    d = datetime.date.fromisoformat(str(day)[:10])
    if any(a <= d <= b for a, b in windows(ptr)):
        return True
    nt = _nt(ptr)
    return bool(nt) and d in nt_match_days([nt], d).get(nt, set())


def away_list(players, day):
    """{имя: конец окна} для тех, кто в этот день в сборной (по окну или по матчу сборной в календаре)."""
    d = datetime.date.fromisoformat(str(day)[:10])
    out = {}
    nts = {p["name"]: _nt(p["ptr"]) for p in players}
    days = nt_match_days([n for n in set(nts.values()) if n], d)
    for p in players:
        for a, b in windows(p["ptr"]):
            if a <= d <= b:
                out[p["name"]] = str(b)
        nt = nts.get(p["name"])
        if p["name"] not in out and nt and d in days.get(nt, set()):
            out[p["name"]] = str(d)
    return out


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    M.attach()
    sys.path.insert(0, str(HERE.parent / "auto"))
    import rating as R
    gd, pl = R.squad(mode="fast", reserves=True)
    day = sys.argv[1] if len(sys.argv) > 1 else gd
    print(day, away_list(pl, day))
