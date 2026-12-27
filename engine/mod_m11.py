"""Мод M11: в лигах Беларуси нет лимита легионеров (пользователь 16.12).

  python mod_m11.py / show / off

Игра: blr_setup_fixture_rules 0xCE6040 создаёт правило типа 4 («The match squad must have no more than N foreign players») для разделов 0, 1, 3
(Высшая, Первая, Кубок) с N = 4, для раздела 2 — N = 1. Живые правила: COMP+0x9C → +0x28 → массив FIXTURE_RULES (+0x48, число +0x4C),
у каждого +0x1C список {байт типа, -1, .., +4 предел}. Мод пишет NO_LIMIT и туда, и в код (на случай загрузки сейва).
Действует на все клубы Беларуси, другие страны не затронуты. Только память процесса."""
import struct
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "fmhook")]
import fmmem as M  # noqa: E402

FN, FOREIGN, NO_LIMIT = 0xCE6040, 4, 99
OLD = {0: 4, 1: 4, 2: 1, 3: 4}                       # раздел → предел игры


def code():
    """Адреса констант: PUSH 1; JMP … и PUSH 4; MOV ECX,ESI."""
    b = M.mem(FN, 90)
    one, four = b.index(b"\xeb\x06\x6a\x00\x6a\xff\x6a") - 1, b.index(b"\x8b\xce\x6a\x04\xe8") - 1
    if b[one - 1] != 0x6A or b[four - 1] != 0x6A:
        raise RuntimeError(f"M11: неожиданные байты {b.hex()} — не трогаю")
    return (FN + one, 1), (FN + four, 4)


def rules():
    """{раздел: адрес предела} живых правил лиг Беларуси."""
    import mod_m2
    out = {}
    for p in mod_m2.comps().values():
        q = M.u32(M.u32(p + 0x9C) + 0x28)
        arr, n = M.u32(q + 0x48), M.mem(q + 0x4C, 1)[0]
        for i in range(min(n, 16)):
            r = M.u32(arr + 4 * i)
            lst = M.u32(r + 0x1C)
            if lst < 0x10000:
                continue
            for j in range(M.mem(lst + 8, 1)[0]):
                e = M.u32(M.u32(lst + 4) + 4 * j)
                if M.mem(e, 2) == bytes((FOREIGN, 0xFF)):
                    out[M.mem(r, 1)[0]] = e + 4
        break                                        # список общий для страны
    return out


def limit():
    """Предел легионеров в заявке Высшей лиги, который действует сейчас."""
    r = rules()
    return M.u32(r[0]) if 0 in r else NO_LIMIT


def install(off=False):
    note = []
    for (a, old) in code():
        want = old if off else NO_LIMIT
        if M.mem(a, 1)[0] != want:
            M.write(a, bytes([want]))
            note.append("код")
    for k, a in rules().items():
        want = OLD.get(k, 4) if off else NO_LIMIT
        now = M.u32(a)
        if now != want:
            if now not in (OLD.get(k, 4), NO_LIMIT):
                raise RuntimeError(f"M11: неожиданный предел {now} в разделе {k} — не трогаю")
            M.write(a, struct.pack("<I", want))
            note.append(f"раздел {k}: {now} → {want}")
    if not note:
        return "уже стоит"
    import fmapi
    fmapi.log({"type": "system", "text": "Мод M11: лимит легионеров в Беларуси " + ("возвращён" if off else "снят"), "detail": "; ".join(note)})
    return "; ".join(note)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    M.attach()
    cmd = sys.argv[1] if len(sys.argv) > 1 else "on"
    print({k: M.u32(a) for k, a in rules().items()} if cmd == "show" else install(off=cmd == "off"))
