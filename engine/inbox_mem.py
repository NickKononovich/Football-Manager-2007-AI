"""Входящие менеджера из памяти (15.12): HUMAN_NON_PLAYER (наш менеджер, TRAINING_HUMAN_INFO+8 → объект таблицы)
+0x34 массив новостей (+0x38 данные, +0x3C число). Тип новости — RTTI-класс (…_NEWS, …_NEWS_ITEM).
NEWS_MANAGER — глобальный 0x01629B9C (+0x0C HUMAN_NON_PLAYER_MANAGER, +0x10 ждущие ответа пары {новость, человек}).
CLI: python -I inbox_mem.py  → data/inbox.json
"""
import json, sys
from collections import Counter
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "fmhook"), str(HERE.parent)]
import fmmem as M

NEWS_MANAGER = 0x01629B9C
ATTENTION = ("OFFER", "CONTRACT", "REQUEST", "QUESTION", "UNHAPPY", "COMPLAIN", "BID", "INTEREST", "APPROACH")


_INFO = {}


def human():
    """Объект менеджера-человека. Его TRAINING_HUMAN_INFO ищем один раз (0,6 с) и каждый раз проверяем, что он на месте."""
    import training as T
    o = _INFO.get("o")
    if not o or M.rtti(o) != ".?AVTRAINING_HUMAN_INFO@@" or M.u32(o + 0x0C) != _INFO["club"]:
        o = T.schedule_list() - 0x20
        _INFO.update(o=o, club=M.u32(o + 0x0C))
    h = M.u32(o + 8)
    return (h - M.u32(h - 4) - 0x25C) & 0xFFFFFFFF          # см. manager_attrs.py: подобъект → объект таблицы


def items():
    h = human()
    data, n = M.u32(h + 0x38), M.u32(h + 0x3C) & 0xFFFF
    out = []
    for i in range(n):
        p = M.u32(data + 4 * i)
        r = (M.rtti(p) or "?").replace(".?AV", "").rstrip("@")
        out.append({"i": i, "addr": hex(p), "type": r})
    return out


def pending_addr():
    """Адреса писем, которые ждёт игра (пары {письмо, человек}): пока их не открыли и не ответили, Continue не идёт."""
    data, n = M.u32(NEWS_MANAGER + 0x14), M.u32(NEWS_MANAGER + 0x18)
    out = []
    for i in range(min(n, 200)):
        p = M.u32(data + 4 * i)
        if "NEWS" in (M.rtti(p) or ""):
            out.append(p)
        else:                                            # элемент — указатель на пару
            q = M.try_mem(p, 4)
            q = int.from_bytes(q, "little") if q else 0
            if q and "NEWS" in (M.rtti(q) or ""):
                out.append(q)
    return out


def pending():
    """Новости, ждущие ответа человека (NEWS_MANAGER+0x10: пары {новость, человек})."""
    data, n = M.u32(NEWS_MANAGER + 0x14), M.u32(NEWS_MANAGER + 0x18)
    ptrs = [M.u32(data + 4 * i) for i in range(min(n, 200))]
    return [(M.rtti(p) or "?").replace(".?AV", "").rstrip("@") for p in ptrs if "NEWS" in (M.rtti(p) or "")]


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    it = items()
    att = [x for x in it if any(k in x["type"] for k in ATTENTION)]
    res = {"count": len(it), "types": Counter(x["type"] for x in it).most_common(), "attention": att[-15:],
           "pending": pending(), "last": it[-10:]}
    __import__("safe_json").dump(res, HERE.parent / "data" / "inbox.json")
    print(f"новостей {len(it)}; ждут ответа: {res['pending']}")
    for t, c in res["types"][:15]:
        print(f"  {c:3d} {t}")
