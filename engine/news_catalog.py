"""Полный каталог писем игры: какие бывают и какие кнопки на них (пользователь 16.12).
  python news_catalog.py → data/news_catalog.json

Класс новости (RTTI …NEWS…) → таблица методов; один и тот же слот строит кнопки (найден по CONTRACT_TERMINATION_OFFER_NEWS = 0x5F0330).
Тексты — строки, которые метод передаёт игре; номер ответа уходит событием 'nwsr' со свойством 'nrsp'."""
import json
import re
import struct
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "fmhook")]
import fmmem as M            # noqa: E402

OUT = HERE.parent / "data" / "news_catalog.json"
T0, T1, D0, D1 = 0x401000, 0xFFE000, 0xFFE000, 0x1850000
KNOWN = ("CONTRACT_TERMINATION_OFFER_NEWS", 0x5F0330)


def block(a, b):
    out = bytearray()
    while a < b:
        n = min(0x40000, b - a)
        x = M.try_mem(a, n)
        if x is None:                                    # не выделенный хвост — по страницам
            for p in range(a, a + n, 0x1000):
                out += M.try_mem(p, 0x1000) or b"\0" * 0x1000
        else:
            out += x
        a += n
    return bytes(out)


def main():
    M.attach()
    text, data = block(T0, T1), block(D0, D1)
    td = {D0 + m.start() - 8: m.group(1).decode() for m in re.finditer(rb"\.\?AV([A-Z0-9_]*NEWS[A-Z0-9_]*)@@\0", data)}
    words = struct.unpack(f"<{len(data) // 4}I", data[:len(data) // 4 * 4])
    col = {}
    for i, w in enumerate(words):
        if w in td and i >= 3 and words[i - 3] == 0:      # COL: 0, offset, cdOffset, TD, …
            col[D0 + 4 * (i - 3)] = (td[w], words[i - 2])
    vt = {}
    for i, w in enumerate(words[:-1]):
        if w in col and T0 <= words[i + 1] < T1 and col[w][1] == 0:
            vt.setdefault(col[w][0], D0 + 4 * (i + 1))
    v = vt[KNOWN[0]]
    slots = [struct.unpack_from("<I", data, v - D0 + 4 * k)[0] for k in range(60)]
    slot = slots.index(KNOWN[1])
    print("классов писем", len(td), "с таблицей методов", len(vt), "слот кнопок", slot)
    starts = sorted({struct.unpack_from("<I", data, a - D0 + 4 * k)[0] for a in vt.values() for k in range(40)} & set(range(T0, T1)))

    def body(f):
        o = f - T0
        e = text.find(b"\xcc\xcc\xcc", o)                  # функции разделены int3
        return text[o:min(e if e > 0 else o + 0x3000, o + 0x6000)]

    def strings(f):
        out = []
        for m in re.finditer(rb"\x68(....)", body(f), re.S):
            p = struct.unpack("<I", m.group(1))[0]
            if D0 <= p < D1 - 8:
                s = data[p - D0:p - D0 + 300].split(b"\0")[0]
                if 3 <= len(s) and all(32 <= c < 127 or c in (10, 13) or c > 160 for c in s):
                    t = re.sub(r"[<\[]COMMENT.*", "", s.decode("latin1"), flags=re.S | re.I).strip()
                    if t and t not in out:
                        out.append(t)
        return out
    res = {}
    for n, a in sorted(vt.items()):
        f = struct.unpack_from("<I", data, a - D0 + 4 * slot)[0]
        if not T0 <= f < T1:
            continue
        s = strings(f)
        res[n] = {"fn": hex(f), "buttons": s, "nwsr": b"\x68rswn" in body(f)}
    common = max(({r["fn"] for r in res.values()}), key=lambda f: sum(r["fn"] == f for r in res.values()))
    live = {n: r for n, r in res.items() if r["fn"] != common and (r["buttons"] or r["nwsr"])}
    __import__("safe_json").dump(live, OUT)
    print("писем с кнопками", len(live), "| без кнопок (общий метод", common + ")", sum(r["fn"] == common for r in res.values()))
    by = {}
    for n, r in live.items():
        by.setdefault((tuple(r["buttons"]), r["fn"]), []).append(n)
    for (b, f), ns in sorted(by.items(), key=lambda t: -len(t[1])):
        print(f, list(b)[:8], "←", len(ns), ns[:7])


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
