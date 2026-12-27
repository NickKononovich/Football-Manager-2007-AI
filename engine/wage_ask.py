"""Сколько игрок попросит у нас — расчётом самой игры, до любых предложений (17.12.2026; Гаши: ждали $1 054, попросил $2 700).

Игра строит желаемый контракт функцией 0x9B9100(игрок, клуб, 1, −1, 1, 0, 0, 0), this — пустой CONTRACT (0x58C3B0, 0xB69480(−1, 0)).
Зарплата — +0x10 в единицах по $7,6; +0x25 — роль, +0x3A — вид (0 частичный, 1 полный). Нужен хук от 0.8.1 (восемь аргументов).
  python wage_ask.py — сверка с известными запросами"""
import json
import struct
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "fmhook"), str(HERE.parent / "auto")]
import fmmem as M            # noqa: E402

CTOR, ROLE, TERMS, UNIT = 0x58C3B0, 0xB69480, 0x9B9100, 7.6
_BUF = {}


def terms(pv, club=None, mode=1, interest=0xFFFFFFFF, job=1, role=0xFFFFFFFF):
    """Желаемые условия игрока pv (адрес, как в scout) у клуба: {wage, role, kind} — $ в месяц."""
    import export_state as E
    club = club or E.find_club("FC Baranovichi")
    if _BUF.get("pid") != M._pid:
        _BUF.update(pid=M._pid, a=int(M.get("/alloc", size=0x200)["addr"], 16))
    a = _BUF["a"]
    M.write(a, b"\0" * 0x100)
    M.get("/call", ro=1, fn=hex(CTOR), this=hex(a), args="")
    M.get("/call", ro=1, fn=hex(ROLE), this=hex(a), args=f"{role:#x},0")
    M.get("/call", ro=1, fn=hex(TERMS), this=hex(a), args=f"{pv:#x},{club:#x},{mode},{interest:#x},{job:#x},0,0,0")
    b = M.mem(a, 0x70)
    return {"wage": round(struct.unpack_from("<i", b, 0x10)[0] * UNIT), "role": b[0x25], "kind": b[0x3A], "raw": b.hex()}


def ask(pv):
    """Запрос зарплаты, $ в месяц, или None, если хук старый или расчёт не вышел. Сверено 28.07.2007 на 13 игроках: расхождение до 4 % — округление окна."""
    try:
        w = terms(pv)["wage"]
        return w if 30 <= w <= 2_000_000 else None
    except Exception:
        return None


def end(pv):
    """До какого дня игрок хочет контракт у нас — дата игры (+0x1C объекта: день года +0x20, год +0x22) или None."""
    import datetime
    try:
        d, y = struct.unpack_from("<2H", bytes.fromhex(terms(pv)["raw"]), 0x20)
        return datetime.date(y, 1, 1) + datetime.timedelta(d) if 2000 < y < 2100 and d < 366 else None
    except Exception:
        return None


if __name__ == "__main__":
    import scout as SC
    import transfers as T
    sys.stdout.reconfigure(encoding="utf-8")
    M.attach()
    for u, v in json.load(open(T.ASKS, encoding="utf-8")).items():
        pv = SC.by_uid(int(u))
        print(f"{v['name']:26} {v['date']} просил ${v['want']:5} расчёт игры ${ask(pv) if pv else '—'}")
