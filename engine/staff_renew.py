"""Продление контрактов всего персонала заранее (пользователь 23.12.2026).

Раз в две недели (работа прогона): все наши сотрудники — тренеры (TEAM+0xA4, рабочая часть) и остальные
(staff_special.club_people: физио, скауты); контракт — как у игроков (contracts.read_memory): виртуальная база, vfunc +0xFC → команда,
vfunc +0x174(команда) → контракт, конец — +0x20 (день s16, год s16). Истекает в пределах RENEW_DAYS и не в списке слабых
(staff_fire.plan — без него штаб почти не теряет / есть заметно лучший на ту же работу) → staff_hire.renew (его запрос в пределах лимита
совета, 2,5 года). Остальным истекающим — не продлеваем (уйдут сами; замену ищет coach_search). Всё — в data/staff_contracts.json и журнал.
Вызовы функций игры — только внутри прогона (правило fm2007-safe-calls)."""
import datetime
import json
import struct
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "fmhook"), str(HERE.parent / "auto")]
import fmmem as M  # noqa: E402

DATA = HERE.parent / "data"
OUT = DATA / "staff_contracts.json"
RENEW_DAYS = 180              # за полгода до конца — продлеваем
NO_CONTRACT_OK = set()       # председатель, директор, генменеджер — контракта нет (не персонал тренерского штаба)
RETRY_DAYS = 30               # отказ/ошибка — повтор не раньше


def _contract_end(p):
    """23.12.2026 (data/probe/formula_staff_contract.json, по vfunc +0x174 = 0xB798C0): персона P = рабочая часть + 0x34 (= p + 0x144 для p
    из staff()); клуб = [[P+0x74]+0x38]; контракты — массив [P+0x98], число байт P+0x9C; наш — где [c+8] == клуб. FULL_CONTRACT: +0x10
    зарплата (ед.), +0x20 день s16 / +0x22 год. Конец «1 янв 1900» — бессрочный (не истекает). Только чтение памяти, без вызовов.
    → (конец ISO / "бессрочный" / None, зарплата в единицах или None)"""
    P = p + 0x144
    team = M.u32(P + 0x74)
    club = M.u32(team + 0x38) if team else 0
    data, n = M.u32(P + 0x98), M.mem(P + 0x9C, 1)[0]
    for i in range(min(n, 8)):
        c = M.u32(data + 4 * i)
        if not c or M.u32(c + 8) != club:
            continue
        b = M.mem(c, 0x24)
        day, year = struct.unpack_from("<2H", b, 0x20)
        wage = struct.unpack_from("<i", b, 0x10)[0]
        if year == 1900:
            return "бессрочный", wage
        end = (datetime.date(year, 1, 1) + datetime.timedelta(days=day)).isoformat() if 2000 < year < 2100 and day < 366 else None
        return end, wage
    return ("нет контракта" if n == 0 else None), None      # председатель, директор, генменеджер — контрактов у них нет


def staff():
    """[(имя, uid, p)] всех наших сотрудников."""
    import export_state as E
    import staff_special as SS
    out = []
    club = E.find_club("FC Baranovichi")
    t = M.u32(M.u32(club + 0x68))
    n = M.u32(t + 0xA8) & 0xFF
    for w in struct.unpack(f"<{n}I", M.mem(M.u32(t + 0xA4), 4 * n)) if n else ():
        try:
            out.append((SS.name_of(w), M.u32(w + 0x4C), w - 0x110))
        except Exception:
            continue
    SS.club_people()
    for p in SS._OURS["rows"] or []:
        try:
            out.append((SS.name_of(p + 0x110), M.u32(p + 0x110 + 0x4C), p))
        except Exception:
            continue
    return out


def run(send=True):
    import export_state as E
    import fmapi
    today = datetime.date.fromisoformat(E.fm_date_to_iso(M.u32(E.CURRENT_DATE)))
    try:
        import staff_fire
        weak = {x["name"] for x in staff_fire.plan()}
    except Exception as e:
        weak = set()
        fmapi.log({"type": "alert", "text": "Продление персонала: список слабых не посчитан", "detail": repr(e)[:150]})
    old = json.load(open(OUT, encoding="utf-8")) if OUT.exists() else {}
    rows, done, skip, failed = [], [], [], []
    for name, uid, p in staff():
        try:
            end, wage = _contract_end(p)
        except Exception:
            end, wage = None, None
        left = (datetime.date.fromisoformat(end) - today).days if end and end[0].isdigit() else None
        row = {"name": name, "uid": uid, "end": end, "days_left": left, "weak": name in weak}
        rows.append(row)
        if left is None or left > RENEW_DAYS:
            continue
        if name in weak:
            skip.append(f"{name} (слабый, до {end})")
            continue
        last = (old.get("tried") or {}).get(name)
        if last and (today - datetime.date.fromisoformat(last)).days < RETRY_DAYS:
            continue
        if send:
            import staff_hire as SH
            try:
                r = SH.renew(name, why=f"Продление персонала (контракт до {end})", uid=uid)
            except Exception as e:
                r = {"error": repr(e)[:120]}
            old.setdefault("tried", {})[name] = str(today)
            (done if not r.get("error") else failed).append(f"{name}: " + ("предложено" if not r.get("error") else r["error"]))
    res = {"date": str(today), "rows": sorted(rows, key=lambda r: r["days_left"] if r["days_left"] is not None else 99999),
           "tried": old.get("tried", {})}
    __import__("safe_json").dump(res, OUT)
    soon = [r for r in rows if r["days_left"] is not None and r["days_left"] <= RENEW_DAYS]
    unread = [r["name"] for r in rows if r["end"] is None and r["name"] not in NO_CONTRACT_OK]
    if unread:                                    # 23.12.2026: первый запуск — у всех 22 конец не прочитан, а журнал писал «все дольше полугода»
        fmapi.log({"type": "alert", "text": f"Продление персонала: срок контракта не прочитан у {len(unread)} из {len(rows)}",
                   "detail": ", ".join(unread)[:300] + " — способ чтения контракта сотрудника не подходит"})
    fmapi.log({"type": "alert" if failed else "decision" if done else "review",
               "text": f"Продление персонала: истекает у {len(soon)} из {len(rows)}" + (f", предложено {len(done)}" if done else "") + (f", не вышло {len(failed)}" if failed else ""),
               "detail": "; ".join(done + failed + ([f"не продлеваем: {', '.join(skip)}"] if skip else []))[:600] or "все контракты дольше полугода"})
    return res


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    M.attach()
    print(json.dumps(run(send=False), ensure_ascii=False, indent=1)[:3000])
