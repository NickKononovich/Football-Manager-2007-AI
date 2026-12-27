"""Мод M8 (пользователь 15.12).
Совет соглашался улучшить базу только при балансе в 7–9 раз больше цены работ (уровень 4: нужно £750 000, работы £100 000).
Теперь порог = цена работ (до 18.10 — цена · 1.3). (23.09: «цена» — столько платит новый владелец клуба за ту же работу; после согласия совета игра
денег не списывает, поэтому порог — просто признак здорового счёта.) Меняется только сравнение в 0x410E40 (основная база) и 0x4113B0
(молодёжная); остальные условия совета прежние. Только память процесса, fm.exe не меняется.

  python mod_m8.py        — поставить    python mod_m8.py off — вернуть исходные байты
"""
import struct
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "fmhook")]
import fmmem as M  # noqa: E402

CAP = 150_000          # £: больше держать на счету ради бесплатной базы незачем (пользователь 16.12)
RESERVE = 1.0          # 18.10: было 1.3 «на всякий случай» — нехватка £17 тыс. откладывала бесплатное улучшение на три месяца
# mov ecx,[esp+60h]; <расчёт порога> → mov ecx,[esp+60h]; mov ecx,[ecx*4+таблица]; nop…
CMP = {0x41102B: bytes.fromhex("8b4c246083c10269c948e80100"), 0x4115A8: bytes.fromhex("8b4c246069c9e093040081c190d00300")}
LOOKUP = b"\x8b\x0c\x8d"


def work_price(lv):
    """Цена улучшения по уровню, £ — ступени игры (0x7648F0 и 0x764A50 одинаковы)."""
    return 50_000 if lv < 4 else 100_000 if lv < 6 else 250_000 if lv < 10 else 500_000 if lv < 15 else 1_000_000


# Стадион (пользователь 22.09): 0x411940 требует £2 500 000 на
# счету при вместимости ≤ 15 000 (CMP EAX, imm по 0x411CD8), хотя 1000 стоячих мест в Беларуси стоят £75 000, 2000 — £125 000
# (0x765DD0: (мест/1000+1)·50 000/k + мест·50/k, k = NATION+0xE4 = 2). Условие спроса не тронуто. Порог — £125 000: исполнитель тратит
# не больше 20 % счёта по 50/k за место и отменяет стройку меньше 1000 мест, при меньшем счёте согласие пропало бы зря.
STADIUM_CMP, STADIUM_OLD, STADIUM_NEED = 0x411CD8, 2_500_000, 125_000
STADIUM_BEFORE = 97_500          # первая версия этого мода (17:41): порог ниже, чем нужно исполнителю


def stadium_threshold():
    return struct.unpack("<i", M.mem(STADIUM_CMP + 1, 4))[0]


def install_stadium():
    b = M.mem(STADIUM_CMP, 5)
    if b == b"\x3d" + struct.pack("<i", STADIUM_NEED):
        return "уже стоит"
    if b not in (b"\x3d" + struct.pack("<i", STADIUM_OLD), b"\x3d" + struct.pack("<i", STADIUM_BEFORE)):
        raise RuntimeError(f"M8 (стадион): неожиданные байты {b.hex()} — не трогаю")
    M.write(STADIUM_CMP + 1, struct.pack("<i", STADIUM_NEED))
    if stadium_threshold() != STADIUM_NEED:
        raise RuntimeError("M8 (стадион): запись не прошла")
    import fmapi
    fmapi.log({"type": "system", "text": f"Мод M8: расширение стадиона — порог совета £{STADIUM_OLD:,} → £{STADIUM_NEED:,}", "detail": "0x411CD8"})
    return "поставлен"


def installed():
    return all(M.mem(a + 4, 3) == LOOKUP for a in CMP)


def threshold(code, lv):
    """Порог баланса, который реально действует в игре, £ (code 1 — основная, 2 — молодёжная)."""
    if installed():
        return M.u32(M.u32((0x41102B if code == 1 else 0x4115A8) + 7) + 4 * lv)
    return (lv + 2) * 125_000 if code == 1 else lv * 300_000 + 250_000


# 18.10: денег хватало, а совет отказал — последняя проверка случайная: random(20) ≤ черта председателя − уровень + 10 (у нас 50 %).
# Пользователь → JGE (согласен) становится JMP. Деньги проверяются раньше.
DICE = {0x411291: (b"\x7d\x26", b"\xeb\x26"), 0x4117E9: (b"\x7d\x26", b"\xeb\x26")}


def install_no_dice():
    done = False
    for a, (old, new) in DICE.items():
        b = M.mem(a, 2)
        if b == new:
            continue
        if b != old:
            raise RuntimeError(f"M8 (случай): неожиданные байты {hex(a)}: {b.hex()} — не трогаю")
        M.write(a, new)
        if M.mem(a, 2) != new:
            raise RuntimeError(f"M8 (случай): запись в {hex(a)} не прошла")
        done = True
    if done:
        import fmapi
        fmapi.log({"type": "system", "text": "Мод M8: совет не отказывает случайно, если денег хватает", "detail": "0x411291, 0x4117E9"})
    return "поставлен" if done else "уже стоит"


def install():
    install_no_dice()
    install_stadium()
    want = [min(CAP, round(work_price(lv) * RESERVE)) for lv in range(32)]      # 16.12: деньги не списываются → с 10-го уровня не ждём £500 тыс.
    if installed():                                   # таблица уже подключена — обновить числа, если запас поменялся
        changed = False
        for a in CMP:
            t = M.u32(a + 7)
            if list(struct.unpack("<32i", M.mem(t, 128))) != want:
                M.write(t, struct.pack("<32i", *want))
                changed = True
        if changed:
            import fmapi
            fmapi.log({"type": "system", "text": "Мод M8: совету хватает цены работ, без запаса", "detail": f"×{RESERVE}"})
        return "обновлён" if changed else "уже стоит"
    for a, old in CMP.items():
        if M.mem(a, len(old)) != old:
            raise RuntimeError(f"M8: неожиданные байты {hex(a)}: {M.mem(a, len(old)).hex()} — не трогаю")
    table = int(M.get("/alloc", size=256)["addr"], 16)
    M.write(table, struct.pack("<32i", *want))
    for a, old in CMP.items():
        new = old[:4] + LOOKUP + struct.pack("<I", table)
        new += b"\x90" * (len(old) - len(new))
        M.write(a, new)
        if M.mem(a, len(old)) != new:
            raise RuntimeError(f"M8: запись в {hex(a)} не прошла")
    import fmapi
    fmapi.log({"type": "system", "text": "Мод M8: совету хватает цены работ", "detail": f"таблица {hex(table)}"})
    return "поставлен"


def uninstall():
    for a, (old, _) in DICE.items():
        M.write(a, old)
    M.write(STADIUM_CMP + 1, struct.pack("<i", STADIUM_OLD))
    for a, old in CMP.items():
        M.write(a, old)
    return all(M.mem(a, len(old)) == old for a, old in CMP.items())


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    print(uninstall() if sys.argv[1:] == ["off"] else install())
