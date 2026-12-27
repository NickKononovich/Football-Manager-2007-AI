"""Тянет ли к нам игроков еврокубок. 24.12.2026 (22.04.2014, probe/fade267.py, euro267.py): за три недели интерес европейцев упал на 3–8 тысяч (Кресич 8 640 → 2 401,
Ковачевич 2 405 → −3 088, порог −2 000), у латиноамериканцев не изменился. В 0x9960F0 клуб с турниром в TEAM+0xC4 или +0xBC получает прибавку
((честолюбие × 500 + репутация) / 40 + 100) × рейтинг турнира (COMP+0x6C); 10.04 мы вылетели из Кубка УЕФА — поле опустело. Подмена на паузе вернула прибавку.
Поле заполнилось → FRESH дней ищем каждый день и заново зовём своих к продлению, пока турнир наш."""
import datetime
import json
import struct
from pathlib import Path

import fmmem as M

STATE = Path(__file__).resolve().parent.parent / "data" / "euro_pull.json"
FRESH = 3
WAIT = ((6, 21), (7, 20))                        # ждём входа в турнир: поле заполняется около заявки на отбор (03.07.2013, 19.07.2012); после 20.07 — зовём и так
SURE = 10_000                                    # интерес выше — прибавка запрос зарплаты уже не снижает (Кудрявцев 22 302: $9 606 и с ЛЧ, и без)
_day = {}


def read(club="FC Baranovichi"):
    """(имя турнира, его рейтинг) или None — клуб сейчас не в еврокубке."""
    import export_state as E
    team = M.u32(M.u32(E.find_club(club) + 0x68))
    for o in (0xBC, 0xC4):                          # +0xBC — кубки УЕФА (22.04.2014: по 4 полуфиналиста, ЛЧ 20, Кубок УЕФА 16), +0xC4 — прочие континенты
        c = M.u32(team + o)
        if c and str(M.rtti(c) or "").startswith(".?AV"):
            return M.fm_string(c + 0x24) or "?", struct.unpack("<h", M.mem(c + 0x6C, 2))[0]
    return None


def wait(uid, interest, d):
    """Звать сейчас или подождать входа в еврокубок? → True — ждать. 24.12.2026 (27.04.2014, probe/cl268.py, pred268.py): с ЛЧ Кресич просит $25 855 вместо $49 088,
    Ковачевич $59 037 вместо $124 176, Немет $74 921 вместо $122 634; живой след — Аланис: 14.07.2012 $36 594, 21.07.2012 $18 909 (заявка 19.07).
    Прибавка — только игрокам европейских клубов."""
    if not WAIT[0] <= (d.month, d.day) <= WAIT[1] or (interest or 0) >= SURE or read():
        return False
    import export_state as E
    import scout as SC
    import squad_register as S
    if not S.europe_ahead():
        return False
    try:
        t = SC.index()[SC.by_uid(int(uid))][3]
        land = lambda club: M.u32(M.u32(club + 0xDC) + 0xC8)      # NATION+0xC8 — конфедерация
        return M.rtti(t) == ".?AVTEAM@@" and land(M.u32(t + 0x38)) == land(E.find_club("FC Baranovichi"))
    except Exception:                                # клуба нет — прибавку он не получит, ждать нечего
        return False


def fresh(d):
    """Прошло не больше FRESH дней, как клуб попал в еврокубок. Смена записывается в data/euro_pull.json и журнал; читаем раз в день."""
    d = d if isinstance(d, datetime.date) else datetime.date.fromisoformat(str(d)[:10])
    if _day.get("d") != d:
        import fmapi
        try:
            now = read()
            st = json.load(open(STATE, encoding="utf-8")) if STATE.exists() else {}
            if list(now or ()) != (st.get("comp") or []) or not st:
                if st:
                    fmapi.log({"type": "review", "text": f"Еврокубок и согласие игроков: {'мы в турнире ' + now[0] if now else 'мы не в турнире'}",
                               "detail": f"раньше: {(st.get('comp') or ['нет'])[0]} (с {st.get('since') or 'начала учёта'}), рейтинг турнира {now[1] if now else 0}: " + ("европейцы идут к нам охотнее — ищем каждый день" if now else "европейцы соглашаются реже")})
                st = {"since": str(d) if st else None, "comp": list(now or ())}
                __import__("safe_json").dump(st, STATE)
            _day.update(d=d, ok=bool(now) and bool(st.get("since")) and 0 <= (d - datetime.date.fromisoformat(st["since"])).days <= FRESH)
        except Exception as e:
            _day.update(d=d, ok=False)
            fmapi.log({"type": "alert", "text": "Участие в еврокубке не прочитано", "detail": repr(e)[:150]})
    return _day["ok"]


if __name__ == "__main__":
    print(read())
