"""Мод M9: клубы под управлением игры сами улучшают базы (пользователь 15.12).

  python mod_m9.py / show / off

Игра (0x765DD0, раз в год на клуб): клуб без менеджера-человека улучшает основную и молодёжную базы, если уровень ниже положенного
по репутации, на счету больше £3 500 000 (CMP EAX, imm по 0x766B91) и председатель согласен (черта > random(40)). Работы стоят
((молодёжная·50 000 + 75 000) + (основная·50 000 + 75 000)) / 2 — при белорусских уровнях 8 и 9 это £500 000, но у самого богатого
клуба страны £1,09 млн (23.09.2006): порог недостижим, базы не росли бы никогда.
Порог → £750 000: цена работ в Беларуси · 1,5. Правило общее для всех клубов игры, отдельного для страны в коде нет: бедные клубы других
стран тоже начнут строить, богатым порог и раньше не мешал. Только память процесса.

Жребий (27.11.2007, пользователь): вызов random(40) по 0x766BB4 идёт через вставку:
клуб (ESI) из Беларуси → −1, черта председателя всегда больше → согласен; клубы других стран бросают жребий как раньше."""
import struct
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "fmhook")]
import fmmem as M  # noqa: E402

CMP, OLD, NEW = 0x766B91, 3_500_000, 750_000


def value():
    b = M.mem(CMP, 5)
    if b[0] != 0x3D:
        raise RuntimeError(f"M9: неожиданные байты {b.hex()} — не трогаю")
    return struct.unpack("<i", b[1:])[0]


CALL, RAND, BELARUS, BACK = 0x766BB4, 0xDCB0E0, 758, 0x200      # место вызова, random, NATION +0x14, отступ вставки от конца .text


def _cave():
    """→ адрес вставки: нули в последней странице .text (0x80 и 0x180 от конца заняты staff_interest и scouting)."""
    pe = 0x400000 + M.u32(0x40003C)
    opt = struct.unpack("<H", M.mem(pe + 0x14, 2))[0]
    vsize, va = struct.unpack("<2I", M.mem(pe + 0x18 + opt + 8, 8))
    end = 0x400000 + va + vsize
    at = ((end + 0xFFF) & ~0xFFF) - BACK
    if at < end:
        raise RuntimeError("M9: в конце .text нет места")
    return at


def _code(at):
    body = bytes.fromhex("8b86dc000000" "85c0" "740f" "817814") + struct.pack("<I", BELARUS) + bytes.fromhex("7506" "83c8ff" "c20400")
    return body + b"\xe9" + struct.pack("<i", RAND - (at + len(body) + 5))


def target():
    b = M.mem(CALL, 5)
    if b[0] != 0xE8:
        raise RuntimeError(f"M9: неожиданные байты {b.hex()} — не трогаю")
    return CALL + 5 + struct.unpack("<i", b[1:])[0]


def lottery(off=False):
    """Жребий председателя: off=False — белорусским клубам без жребия; True — как в игре."""
    at, now = _cave(), target()
    if now not in (RAND, at):
        raise RuntimeError(f"M9: вызов ведёт в {hex(now)} — не трогаю")
    goal = RAND if off else at
    if now == goal:
        return "жребий: уже " + ("как в игре" if off else "снят для Беларуси")
    if not off:
        code, have = _code(at), M.mem(at, 0x40)
        if have[:len(code)] != code:
            if any(have):
                raise RuntimeError("M9: место под вставку занято")
            M.write(at, code)
            if M.mem(at, len(code)) != code:
                raise RuntimeError("M9: вставка не записалась")
    M.write(CALL + 1, struct.pack("<i", goal - (CALL + 5)))
    if target() != goal:
        raise RuntimeError("M9: вызов не переключился")
    import fmapi
    fmapi.log({"type": "system", "text": "Мод M9: жребий на улучшение баз " + ("возвращён" if off else "снят для белорусских клубов"), "detail": "0x766BB4"})
    return "жребий " + ("возвращён" if off else "снят для Беларуси")


def ready():
    """Белорусские клубы, которые при следующем годовом пересчёте начнут строить: [(клуб, основная, молодёжная, счёт £, цена £)]."""
    import json
    t = json.load(open(HERE.parent / "data" / "league_track.json", encoding="utf-8"))[-1]["clubs"]
    out = []
    for n, c in t.items():
        cap, price = int(c["rep"] * 0.002) + 8, (c["base"] + c["youth"]) * 25_000 + 75_000
        if "Baranovichi" not in n and c["balance"] > max(value(), price) and (c["base"] < cap or c["youth"] < cap) and min(c["base"], c["youth"]) < 20:
            out.append((n, c["base"], c["youth"], c["balance"], price))
    return sorted(out, key=lambda x: -x[3])


def install(new=NEW):
    lottery(off=new == OLD)
    now = value()
    if now == new:
        return "уже стоит"
    if now not in (OLD, NEW):
        raise RuntimeError(f"M9: неожиданный порог {now} — не трогаю")
    M.write(CMP + 1, struct.pack("<i", new))
    if value() != new:
        raise RuntimeError("M9: запись не прошла")
    import fmapi
    fmapi.log({"type": "system", "text": f"Мод M9: клубы улучшают базы при £{new:,} на счету (было £{now:,})", "detail": "0x766B91"})
    return f"£{now:,} → £{new:,}"


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    cmd = sys.argv[1] if len(sys.argv) > 1 else "on"
    print(f"порог £{value():,}, жребий {'как в игре' if target() == RAND else 'снят для Беларуси'}; начнут строить: {ready()}" if cmd == "show" else install(OLD) if cmd == "off" else install())
