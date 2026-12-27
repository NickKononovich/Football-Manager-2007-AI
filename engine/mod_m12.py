"""Мод M12: базы строятся за 30–45 дней вместо 90–180 (пользователь 16.12).

  python mod_m12.py / show / off

Игра (0x765DD0, ветка, 0x767CC8): PUSH 180; PUSH 90; … random → срок; уровень +2.
Было бы 4 → 20 за три с лишним года. Только просьбы менеджера, клубы под управлением игры строят прежним путём.
Идущие стройки — массив FACILITY_UPGRADE (0x1629230+0x20): +4 клуб, +0xC день года (с нуля), +0xE год, +0x10 молодёжная +N, +0x11 основная +N."""
import datetime
import struct
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "fmhook")]
import fmmem as M  # noqa: E402

START, SPAN, OLD, NEW = 0x767C70, 0xD0, (90, 180), (30, 45)
WORKS = 0x1629230


def _at():
    b = M.mem(START, SPAN)
    for i in range(len(b) - 12):
        if b[i] == 0x68 and b[i + 5] == 0x6A and b[i + 7] == 0xB9 and b[i + 12] == 0xE8:
            return START + i, (b[i + 6], struct.unpack_from("<I", b, i + 1)[0])
    raise RuntimeError("M12: место срока стройки не найдено — не трогаю")


def install(new=NEW):
    a, now = _at()
    if now == new:
        return "уже стоит"
    if now not in (OLD, NEW):
        raise RuntimeError(f"M12: неожиданный срок {now} — не трогаю")
    M.write(a + 1, struct.pack("<I", new[1]))
    M.write(a + 6, bytes([new[0]]))
    if _at()[1] != new:
        raise RuntimeError("M12: запись не прошла")
    import fmapi
    fmapi.log({"type": "system", "text": f"Мод M12: базы по нашей просьбе строятся {new[0]}–{new[1]} дней (было {now[0]}–{now[1]})", "detail": hex(a)})
    return f"{now} → {new}"


def building(club):
    """Что строится у клуба: [{'what': основная|молодёжная, 'ready': дата, 'plus': N}] — прямо из списка игры."""
    lst = M.u32(WORKS + 0x20)
    out = []
    for i in range(min(M.u32(lst + 8), 5000)):
        b = M.mem(M.u32(M.u32(lst + 4) + 4 * i), 0x14)
        if struct.unpack_from("<I", b, 4)[0] != club:
            continue
        day, year = struct.unpack_from("<2H", b, 0xC)
        ready = (datetime.date(year, 1, 1) + datetime.timedelta(days=day)).isoformat()
        out += [{"what": w, "ready": ready, "plus": b[o]} for w, o in (("молодёжная", 0x10), ("основная", 0x11)) if 0 < b[o] <= 20]
    return out


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    M.attach()
    cmd = sys.argv[1] if len(sys.argv) > 1 else "on"
    if cmd == "show":
        import export_state as E
        print(_at(), building(E.find_club("FC Baranovichi")))
    else:
        print(install(OLD if cmd == "off" else NEW))
