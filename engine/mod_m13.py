"""Мод M13: требования игроков к клубу — в той же пропорции, в какой опустились рейтинги лиг (пользователь 21.12.2026). Для всех клубов и игроков мира одинаково.

  python mod_m13.py show | on | off

Почему: титул поднимает репутацию клуба не выше «рейтинг лиги · 500». Высшая лига Беларуси была 9 (4500), в честной карьере 5 (2500), а числа
в коде игры остались от старых рейтингов:
1. Согласие 0x9960F0: игрок, не знающий языка страны, жёстко отказывает (−20003), если репутация клуба с поправкой на страну ниже 2750, и
   получает штраф ниже 3750. При стране 5 это репутация ≈ 4060 — с пределом 2500 недостижимо никогда (отказывают ~90 % свободных).
2. Репутация игрока без клуба падает каждый день до пола 25·CA (в стране и текущая) и 10·CA (мировая) — 0x7E8CE0.
Стало: пороги 1400 и 1400, пол 14·CA и 6·CA (× 5/9). Замер самой игрой на паузе 01.06.2006, БАТЭ, 519 свободных, доля согласных по уровням
60+/80+/100+/120+: было при репутации 4500 — 48/41/11/7 %; при 2500 без мода — 6/3/2/2 %; при 2500 с модом — 45/36/7/2 %.
Репутация ≈ 2250 (Высшая лига) всё равно нужна: с нашими 1756 отказ остаётся.

Время без клуба (пользователь 21.12.2026). Дни — от даты ухода из клуба (q+0x80), у свободных на старте карьеры — от 06.03.2006. С HALF до YEAR дней
порог 1400 плавно опускается до LEAST своей величины, к интересу прибавляется PER_DAY в день; дальше не растёт. Выше уровня TOP поблажка
убывает, с NEVER её нет. Прочие отказы игры (уходит из футбола, бывший клуб, есть договорённость) не трогаем, зарплату игрок просит сам.
Замер самой игрой 21.06.2006, согласны по уровням 60+/80+/100+, гипотетический 160: БАТЭ с репутацией 2500 — сразу 31/20/5/2 %, через 200 дней
58/45/13/2 %, через год 61/61/34/2 %; наш клуб с 1756 — 5/4/0/0 %, через год 48/39/8/1 %; клуб с репутацией 800 через год — 30/20/4/0 %."""
import struct
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "fmhook")]
import fmmem as M  # noqa: E402

TODAY = 0x16325B4                                # export_state.CURRENT_DATE: день (16 бит) и год (16 бит)
CAVE, ROOM = 0x1007B00, 0x200                    # свободный хвост .text; дальше, с 0x1007D00, — вставки других модулей
GATE, SOFT, SOFT_NEXT, EXIT, EXIT_NEXT = 0x998842, 0x998848, 0x998867, 0x99BDEA, 0x99BDF1
LIMIT, HALF, YEAR, PER_DAY, LEAST = 1400, 60, 365, 40, 0.3
TOP, NEVER = 120, 150

ZERO = round(HALF + (YEAR - HALF) / (1 - LEAST))     # день, когда порог дошёл бы до нуля; падение останавливаем в YEAR


def _asm(parts):
    """Куски: байты, ("метка", имя), ("j", код, имя) — короткий прыжок, ("call", адрес), ("jmp", адрес). → байты с адреса CAVE."""
    def size(x):
        return len(x) if isinstance(x, bytes) else 0 if x[0] == "метка" else 2 if x[0] == "j" else 5
    at, pos = CAVE, {}
    for x in parts:
        if not isinstance(x, bytes) and x[0] == "метка":
            pos[x[1]] = at
        at += size(x)
    out = b""
    for x in parts:
        here = CAVE + len(out)
        if isinstance(x, bytes):
            out += x
        elif x[0] == "j":
            out += bytes([x[1]]) + struct.pack("b", pos[x[2]] - here - 2)
        elif x[0] in ("call", "jmp"):
            to = pos[x[1]] if isinstance(x[1], str) else x[1]
            out += (b"\xe8" if x[0] == "call" else b"\xe9") + struct.pack("<i", to - here - 5)
    return out, pos


def cave():
    h, i = bytes.fromhex, lambda v: struct.pack("<i", v)
    return _asm([
        # eax = дней без клуба (0 — в клубе или дата не годится); esi — игрок; остальные регистры целы
        ("метка", "days"), h("5152" "8b4604" "8b4004" "8d440604" "2b40fc" "83787400"), ("j", 0x75, "zero"),
        h("8b8880000000" "a1") + struct.pack("<I", TODAY) + h("8bd0" "c1ea10" "0fb7c0" "51" "c1e910" "2bd1" "59" "0fb7c9" "2bc1" "83fa28"), ("j", 0x7F, "zero"),
        h("69d2") + i(365) + h("03c2"), ("j", 0x78, "zero"),
        # сильным поблажка меньше: выше TOP уровня дни уменьшаются, с NEVER — ноль
        h("0fbf4e14" "83f9") + bytes([TOP]), ("j", 0x7E, "ok"), h("ba") + i(NEVER) + h("2bd1"), ("j", 0x7E, "zero"), h("0fafc2" "99" "b9") + i(NEVER - TOP) + h("f7f9"), ("j", 0xEB, "ok"),
        ("метка", "zero"), h("33c0"), ("метка", "ok"), h("5a59c3"),
        # порог: вход eax — добавка игры за уровень, выход edx — порог
        ("метка", "gate"), h("5051"), ("call", "days"), h("3d") + i(HALF), ("j", 0x7E, "full"), h("3d") + i(YEAR), ("j", 0x7C, "part"),
        h("b8") + i(YEAR), ("метка", "part"), h("b9") + i(ZERO) + h("2bc8" "8b442404" "05") + i(LIMIT) + h("0fafc1" "99" "b9") + i(ZERO - HALF) + h("f7f9" "8bd0"), ("j", 0xEB, "gdone"),
        ("метка", "full"), h("8b542404" "81c2") + i(LIMIT), ("метка", "gdone"), h("5958"), ("jmp", SOFT),
        # выход функции: eax — интерес
        ("метка", "exit"), h("50"), ("call", "days"), h("8bc8" "58" "81f9") + i(HALF), ("j", 0x7E, "out"),
        h("8d90") + i(10002) + h("83fa02"), ("j", 0x76, "out"), h("8d90") + i(20010) + h("83fa0a"), ("j", 0x76, "out"), h("3d") + i(-200000), ("j", 0x74, "out"),
        h("81f9") + i(YEAR), ("j", 0x7C, "less"), h("b9") + i(YEAR),
        ("метка", "less"), h("8d91") + i(-HALF) + h("69d2") + i(PER_DAY) + h("03c2"),
        ("метка", "out"), h("8b8c24c8000000"), ("jmp", EXIT_NEXT)])


def _jump(at, to, size):
    return b"\xe9" + struct.pack("<i", to - at - 5) + b"\x90" * (size - 5)


CODE, POS = cave()
# (адрес, как в игре, прежний вид мода, как в моде, что это)
SITES = [(GATE, bytes.fromhex("8d90be0a0000"), b"\x8d\x90" + struct.pack("<I", 1400), _jump(GATE, POS["gate"], 6), "порог жёсткого отказа 2750 → 1400, после полугода без клуба падает, через год снят"),
         (0x99884A, bytes.fromhex("7d0a"), None, bytes.fromhex("7d1b"), "второй порог (штраф ниже 3750) снят: совпал с первым"),
         (0x998856, bytes.fromhex("05a60e0000"), b"\x05" + struct.pack("<I", 1400), bytes.fromhex("05a60e0000"), "как в игре (не используется)"),
         (EXIT, bytes.fromhex("8b8c24c8000000"), None, _jump(EXIT, POS["exit"], 7), "интерес растёт с полугода без клуба, через год — согласен говорить с любым"),
         (0x7E8E39, bytes.fromhex("8d1c80"), None, bytes.fromhex("8d1c40"), "пол мировой репутации 10·CA → 6·CA (сравнение)"),
         (0x7E8E50, bytes.fromhex("8d0c80"), None, bytes.fromhex("8d0c40"), "то же (запись)"),
         (0x7E8EBE, bytes.fromhex("6bdb19"), None, bytes.fromhex("6bdb0e"), "пол репутации в стране 25·CA → 14·CA (сравнение)"),
         (0x7E8ED3, bytes.fromhex("6bc019"), None, bytes.fromhex("6bc00e"), "то же (запись)"),
         (0x7E8F27, bytes.fromhex("6bff19"), None, bytes.fromhex("6bff0e"), "пол текущей репутации 25·CA → 14·CA (сравнение)"),
         (0x7E8F3C, bytes.fromhex("6bc019"), None, bytes.fromhex("6bc00e"), "то же (запись)")]


def show():
    look = lambda a, o, v, n: (lambda b: "мод" if b == n else "игра" if b == o else "мод v1" if b == v else b.hex())(M.mem(a, len(o)))
    return {hex(a): look(a, o, v, n) for a, o, v, n, _ in SITES}


def install(off=False):
    if any(M.mem(a, len(o)) not in (o, v, n) for a, o, v, n, _ in SITES):         # сначала сверяем всё, потом пишем
        raise RuntimeError(f"M13: неожиданные байты {show()} — не трогаю")
    todo = [(a, o if off else n) for a, o, v, n, _ in SITES if M.mem(a, len(o)) != (o if off else n)]
    if not todo:
        return "уже стоит"
    if not off:                                   # вставка — до прыжков на неё
        old = M.mem(CAVE, ROOM)
        if old[:len(CODE)] != CODE:
            if any(old):
                raise RuntimeError("M13: место под вставку занято — не трогаю")
            M.write(CAVE, CODE)
            if M.mem(CAVE, len(CODE)) != CODE:
                raise RuntimeError("M13: вставка не прочиталась обратно")
    for a, b in todo:
        M.write(a, b)
    if any(M.mem(a, len(b)) != b for a, b in todo):
        raise RuntimeError("M13: запись не прочиталась обратно")
    import fmapi
    fmapi.log({"type": "system", "text": "Мод M13: требования игроков к клубу " + ("как в игре" if off else "по новым рейтингам лиг и времени без клуба"),
               "detail": "; ".join(w for *_, w in SITES)})
    return f"изменено мест: {len(todo)}"


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    M.attach()
    cmd = sys.argv[1] if len(sys.argv) > 1 else "show"
    print(show() if cmd == "show" else install(off=cmd == "off"))
