"""Профессиональный статус клуба (06.05.2010, код 0xB9A100, 0xC18B90, 0x9960F0).

CLUB +0xEA: 1 — профессиональный, 2 — полупрофессиональный (мы), 3 — любительский. Полупрофессионалу игрок с амбициями или репутацией отвечает
жёстким отказом −200000, даже свободный. Замер на паузе (data/probe/pro_ask.py): из 4 588 игроков уровня 118+ согласны 143, со статусом 1 — 468, основу
усилили бы ещё 27. Статус игра пересматривает раз в год, в день настройки сезона лиги (Беларусь — 14 февраля): нужны репутация выше порога лиги
(COMP +0x14C → +6, Высшая 3 500; наверняка — выше 5 449) и больше £1 000 000 на счету; либо £5 000 000 при любой репутации.
Правило: когда репутации хватает, с сентября до 14 февраля держим на счету этот миллион — разовая трата, которая его съест, ждёт.
Путь через деньги (11.05.2010, код 0xCBCDD0, 0xCBD240): выход в группу ЛЧ даёт £3,03 млн сразу и ~£1,1 млн доли ТВ в декабре, победа в группе — £414 тыс.
Со своими £1,3 млн это больше £5 млн → статус при любой репутации. Поэтому, когда на счету от £4 млн, до 14 февраля держим £5 млн.
Тренировочные базы не задерживаем (решение пользователя: базы первыми, ноябрь–январь).

  python pro_status.py"""
import datetime
import struct
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "fmhook"), str(HERE.parent / "auto")]
import export_state as E  # noqa: E402
import fmmem as M  # noqa: E402

RICH_GBP, NEED_GBP, SURE_REP = 5_000_000, 1_000_000, 5449
USD, SPARE = 1.9, 1.03                       # запас 3 %: зарплаты и счета последних дней
FROM_MONTH, SMALL_USD = 9, 10_000            # с сентября; мелочь не задерживаем
RICH_MONTH, NEAR = 8, 0.8                    # деньги ЛЧ приходят в день жеребьёвки групп, конец августа; ближе 80 % — есть что беречь
_LEAGUE = {}


def _league(club):
    """Высшая лига страны → (порог «профи», порог «полупрофи», день пересмотра)."""
    if not _LEAGUE:
        o = M.fixed("BLR_HIGHEST")[0][0]
        _, pro, semi = struct.unpack("<ihh", M.mem(M.u32(o + 0x14C), 8))
        day = struct.unpack("<h", M.mem(M.u32(M.u32(o + 0x9C) + 0x28) + 0xE, 2))[0]
        _LEAGUE.update(pro=pro, semi=semi, day=day)
    return _LEAGUE


BAR = 2500                                   # одна планка «профи» для всех лиг, вверх и вниз
BLR_LEAGUES = ("BLR_HIGHEST", "BLR_FIRST")


def fair_bar(write=True):
    """Мод M14 (пользователь 23.12.2026). Из 500 лиг мира свои пороги стоят только у двух белорусских: Высшая — получить 3 500 (ровно потолок лиги с рейтингом 7,
    недостижимо), потерять 2 500; Первая — 2 250 и 1 500. Теперь везде BAR. Статус по-прежнему меняет сама игра 14 февраля (0xB9A100): дать —
    репутация выше и больше £1 млн на счету; снять — репутация ниже и долг больше £250 тыс. → [что изменено]"""
    out = []
    for cls in BLR_LEAGUES:
        for o in M.fixed(cls)[0][:1]:
            q = M.u32(o + 0x14C)
            base, pro, semi = struct.unpack("<ihh", M.mem(q, 8))
            if not (0 < base < 20000 and 0 < pro < 10000 and 0 < semi < 10000):
                raise ValueError(f"{cls}: порог не похож на себя: {base}, {pro}, {semi}")
            if (pro, semi) != (BAR, BAR):
                if write:
                    M.write(q + 4, struct.pack("<hh", BAR, BAR))
                out.append(f"{cls}: потерять {pro}→{BAR}, получить {semi}→{BAR}")
    _LEAGUE.clear()
    return out


def state(name="FC Baranovichi"):
    club = E.find_club(name)
    today = datetime.date.fromisoformat(E.fm_date_to_iso(M.u32(E.CURRENT_DATE)))
    lg = _league(club)
    rep = struct.unpack("<h", M.mem(M.u32(M.u32(club + 0x68)) + 0x6C, 2))[0]
    bal = struct.unpack("<i", M.mem(M.u32(club + 0x118) + 4, 4))[0]
    when = datetime.date(today.year, 1, 1) + datetime.timedelta(days=lg["day"])
    when = when if when >= today else datetime.date(today.year + 1, 1, 1) + datetime.timedelta(days=lg["day"])
    st = M.mem(club + 0xEA, 1)[0]
    return {"date": str(today), "status": st, "rep": rep, "need_rep": lg["semi"], "balance_gbp": bal, "need_gbp": NEED_GBP, "when": str(when),
            "rep_ok": st != 1 and rep > lg["semi"], "ready": st != 1 and (bal >= RICH_GBP or rep > lg["semi"] and bal > NEED_GBP)}


def wait(cost_usd):
    """Причина отложить трату до пересмотра статуса или None."""
    if cost_usd < SMALL_USD:
        return None
    try:
        s = state()
    except Exception as e:
        print("pro_status:", e)
        return None
    if s["status"] == 1:
        return None
    month, soon = int(s["date"][5:7]), s["date"][:4] == s["when"][:4] and int(s["date"][5:7]) <= 2
    need, start = (NEED_GBP, FROM_MONTH) if s["rep_ok"] else (RICH_GBP, RICH_MONTH)
    if not (month >= start or soon):
        return None
    keep = need * USD * SPARE
    left = s["balance_gbp"] * USD - cost_usd
    if left >= keep or s["balance_gbp"] * USD < keep * NEAR:     # и так далеко от нужной суммы — копить нечего, живём как обычно
        return None
    return f"до {s['when']} держим ${keep:,.0f} на счету: клуб станет профессиональным (репутация {s['rep']} из {s['need_rep']}), после траты осталось бы ${left:,.0f}"


def run():
    """Из refresh_engine: раз в месяц — строка в журнал; сразу — если статус сменился. data/pro_status.json"""
    import json
    import fmapi
    path = HERE.parent / "data" / "pro_status.json"
    old = json.load(open(path, encoding="utf-8")) if path.exists() else {}
    try:
        ch = fair_bar()
        if ch:
            fmapi.log({"type": "system", "text": "Мод M14: порог профессионального статуса", "detail": "; ".join(ch)})
    except Exception as e:
        fmapi.log({"type": "alert", "text": "Мод M14: порог профессионального статуса не выставлен", "detail": repr(e)[:200]})
    s = state()
    __import__("safe_json").dump(s, path)
    if old.get("status") not in (None, s["status"]):
        fmapi.log({"type": "decision", "text": "Клуб стал профессиональным" if s["status"] == 1 else f"Статус клуба: {old['status']} → {s['status']}", "detail": str(s)})
    elif s["status"] != 1 and old.get("date", "")[:7] != s["date"][:7]:
        fmapi.log({"type": "review", "text": f"Профессиональный статус: репутация {s['rep']} из {s['need_rep']}, на счету ${s['balance_gbp'] * USD:,.0f} из ${(NEED_GBP if s['rep_ok'] else RICH_GBP) * USD:,.0f}",
                   "detail": f"игра решает {s['when']}; без статуса сильные игроки отказывают (−200000)"})
    return s


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    M.attach()
    print(state())
