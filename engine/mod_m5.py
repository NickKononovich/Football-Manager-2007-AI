"""Мод M5: телеправа и призовые белорусских лиг зависят от рейтинга лиги (пользователь 15.12; касается всех клубов лиги).

  python mod_m5.py        — поставить / обновить под текущий рейтинг
  python mod_m5.py show   — сколько получает клуб сейчас и сколько будет при других рейтингах
  python mod_m5.py off    — вернуть код игры

В игре сумма вшита в код каждой лиги (метод +0x11C класса турнира) и ни от чего не зависит: ENG_PRM £13 700 000, BEL_FIRST
£250 000, AUT_PREM 375 000, BLR_HIGHEST £40 000 (больше — только при репутации клуба ≥ 9000), BLR_FIRST £50 000. Платит
0xC1B300 каждому клубу в начале сезона (CLUB_FINANCE, слот 41 «TV Revenue»).
Шкала с 04.11.2006: £100 000 при рейтинге 6 (исправлено: в игре 40 000, меньше Первой лиги) и £13 700 000 при 18 (Англия) → ×1.507 за пункт;
Первая — половина Высшей при любом рейтинге.

Призовые за место — метод +0x150(место, команд) тех же классов, тоже вшиты: BLR_HIGHEST — таблица £100 000, 80 000, 75 000 … 10 000
(0xCE5510, 16 констант); BLR_FIRST — £2 500 · (команд − место) (0xCE5650); ENG_PRM — £595 000 за ступень, чемпиону £11,9 млн.
Шкала: чемпион £100 000 при 6 и £11 900 000 при 18 → ×1.489 за пункт; вся таблица умножается одинаково."""
import struct
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "fmhook")]
import fmmem as M  # noqa: E402

HIGHEST, FIRST = 0xCE54B0, 0xCF8630                 # BLR_HIGHEST / BLR_FIRST, метод «телеправа клубу»: thiscall(команда), ret 4
# 04.11.2006: в игре Высшая лига получает МЕНЬШЕ Первой (40 против 50 тыс.) — выход наверх отнимал деньги. Пользователь 15.12 → Высшей 100 тыс. (вдвое больше Первой) при рейтинге 6; при 18 по-прежнему £13,7 млн, как в Англии.
BASE, BASE_FIRST, AT = 100_000, 50_000, 6
FACTOR, FACTOR_FIRST = (13_700_000 / BASE) ** (1 / 12), (6_850_000 / BASE_FIRST) ** (1 / 12)
PRIZES = (100, 80, 75, 70, 65, 60, 55, 50, 45, 40, 35, 30, 25, 20, 15, 10)      # тыс. £, места 1..16
PRIZE_TABLE, PRIZE_STEP, STEP, PRIZE_FACTOR = 0xCE5510 + 0x15, 0xCE5650 + 20, 2_500, (11_900_000 / 100_000) ** (1 / 12)
ORIG = {HIGHEST: None, FIRST: b"\xb8" + struct.pack("<I", 50_000) + b"\xc2\x04\x00"}
SAVE = HERE.parent / "data" / "m5_original.bin"


def amount(rating, base=BASE):
    return int(round(base * (FACTOR if base == BASE else FACTOR_FIRST) ** (rating - AT), -3))


def code(value):
    return b"\xb8" + struct.pack("<I", value) + b"\xc2\x04\x00"          # mov eax, сумма; ret 4


def rating():
    import league_rating as L
    return L.nations()["Belarus"]["rating"]


def ours(b):
    return b[:1] == b"\xb8" and b[5:8] == b"\xc2\x04\x00"


def prize(value, r):
    return int(round(value * PRIZE_FACTOR ** (r - AT), -2))


def install_prizes(r):
    """Переписать 16 сумм таблицы и шаг Первой лиги; код вокруг (mov eax, сумма; ret 0Ch) сверяется."""
    changed = False
    for i, k in enumerate(PRIZES):
        a = PRIZE_TABLE + 8 * i
        b = M.mem(a, 8)
        if b[0] != 0xB8 or b[5:8] != b"\xc2\x0c\x00":
            raise RuntimeError(f"M5 (призовые): неожиданные байты {hex(a)}: {b.hex()} — не трогаю")
        new = struct.pack("<I", prize(k * 1000, r))
        if b[1:5] != new:
            M.write(a + 1, new)
            changed = True
    if M.mem(PRIZE_STEP - 4, 4) != b"\xc7\x44\x24\x04":
        raise RuntimeError("M5 (призовые Первой лиги): неожиданные байты — не трогаю")
    new = struct.pack("<I", prize(STEP, r))
    if M.mem(PRIZE_STEP, 4) != new:
        M.write(PRIZE_STEP, new)
        changed = True
    return changed


def install():
    r = rating()
    if install_prizes(r):
        import fmapi
        fmapi.log({"type": "system", "text": f"Мод M5: призовые чемпиону Высшей лиги £{prize(100_000, r):,}, Первой £{prize(STEP, r) * 14:,}",
                   "detail": f"рейтинг лиги Беларуси {r}"})
    want = {HIGHEST: code(amount(r)), FIRST: code(amount(r, BASE_FIRST))}
    changed = []
    for a, new in want.items():
        now = M.mem(a, 8)
        if now == new:
            continue
        if not ours(now):                             # первый раз на BLR_HIGHEST: запомнить код игры, чтобы вернуть
            if a != HIGHEST or (SAVE.exists() and SAVE.read_bytes() != now):
                raise RuntimeError(f"M5: неожиданные байты {hex(a)}: {now.hex()} — не трогаю")
            SAVE.write_bytes(now)
        M.write(a, new)
        if M.mem(a, 8) != new:
            raise RuntimeError(f"M5: запись в {hex(a)} не прошла")
        changed.append(a)
    if changed:
        import fmapi
        fmapi.log({"type": "system", "text": f"Мод M5: телеправа клубу Высшей лиги £{amount(r):,}, Первой £{amount(r, BASE_FIRST):,}",
                   "detail": f"рейтинг лиги Беларуси {r}"})
    return f"рейтинг {r}: Высшая £{amount(r):,}, Первая £{amount(r, BASE_FIRST):,}" + ("" if changed else " (уже стоит)")


def uninstall():
    if SAVE.exists():
        M.write(HIGHEST, SAVE.read_bytes())
    M.write(FIRST, ORIG[FIRST])
    install_prizes(AT)                                # при рейтинге 6 суммы равны исходным
    return M.mem(FIRST, 8) == ORIG[FIRST]


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    cmd = sys.argv[1] if len(sys.argv) > 1 else "on"
    if cmd == "show":
        print("сейчас в коде:", [struct.unpack("<I", M.mem(a + 1, 4))[0] if ours(M.mem(a, 8)) else M.mem(a, 8).hex() for a in (HIGHEST, FIRST)])
        for r in (6, 7, 8, 10, 12, 14, 18, 20):
            print(r, f"телеправа £{amount(r):,}; чемпиону £{prize(100_000, r):,}, 8-му месту £{prize(50_000, r):,}; чемпиону Первой £{prize(STEP, r) * 14:,}")
    else:
        print(uninstall() if cmd == "off" else install())
