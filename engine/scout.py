"""Скаут по всей базе — детерминированно, без ИИ: кто усилит состав прямо сейчас.

  python -I scout.py            → data/scout.json + журнал

Найдено 14.12.2026: DATABASE_TABLE<PERSON> (318 тыс.) → объекты ACTUAL_PLAYER (vt 0x01339514, ~75%), «игровая» часть
со знакомыми полями (fmlayout.PLAYER: +0x38 команда, +0xB4 игровые данные, имя, дата рождения) — по адресу +0x110.
Свободный агент: нет FULL_CONTRACT/LOAN_CONTRACT на этого игрока (контракт: +4 персона, +8 клуб).

Правило v1: для каждого слота нашего оптимального XI (rating.pick_442) — свободные агенты, чья сила в роли этого слота
выше нашего игрока в слоте на ≥ 1.0; возраст 17..32. Сортировка по приросту силы. Зарплатные запросы и лимит
иностранцев — ещё не читаются (следующий шаг), поэтому это список кандидатов, а не решения о подписании.
"""
import json
import struct
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "fmhook"))
import fmapi  # noqa: E402
import fmmem as M  # noqa: E402
import rating as R  # noqa: E402

DATA = HERE.parent / "data"
ACTUAL_PLAYER_VT = 0x01339514
PLAYER_VIEW = 0x110
MIN_GAIN = 1.0
REGION = {"Belarus", "Russia", "Ukraine", "Lithuania", "Latvia", "Estonia", "Moldova", "Poland", "Kazakhstan",
          "Georgia", "Armenia", "Azerbaijan", "Uzbekistan", "Serbia", "Bulgaria", "Romania"}
# 14.12: согласились Корчагин (Россия), Котюк (Украина), Линкявичюс (Литва); южноамериканцы, сербы, болгары — отказ
NEAR = {"Belarus", "Russia", "Ukraine", "Lithuania", "Latvia", "Estonia", "Moldova"}


def tier(nation):
    """Порядок проверки интереса: 0 — ближний круг, 1 — остальной регион, 2 — прочие."""
    return 0 if nation in NEAR else 1 if nation in REGION else 2


_ALL = {"key": None, "rows": {}}


def index():
    """Все игроки мира одним списком на игровой день: {адрес: (id, уровень, потолок, команда, страна)}. 12.08.2006: покупки и аренда за одно
    обновление читали мир 8 раз по нескольку запросов на человека — 55 с."""
    tb = _ALL.get("tb")
    if not tb or "DATABASE_TABLE@VPERSON" not in (M.rtti(tb) or "") or _ALL.get("proc") != M._pid:
        tb = M.fixed("?$DATABASE_TABLE@VPERSON@@")[0][0]
    arr = M.u32(tb + 4)
    data, n = M.u32(arr + 4), M.u32(arr + 8)
    key = (M._pid, M.u32(0x016325B4), data, n)                       # 0x016325B4 — игровая дата
    if _ALL["key"] != key:
        rows, at = {}, PLAYER_VIEW
        for p in struct.unpack(f"<{n}I", M.mem(data, n * 4)):
            b = M.try_mem(p, at + 0x12C)
            if b and struct.unpack_from("<I", b)[0] == ACTUAL_PLAYER_VT:
                ca, pa = struct.unpack_from("<2h", b, at + 0x14)
                rows[p + at] = (struct.unpack_from("<i", b, at + 0xEC)[0], ca, pa, struct.unpack_from("<I", b, at + 0x38)[0], struct.unpack_from("<I", b, at + 0x128)[0])
        # 20.02.2009: в таблице персон нет 31 тыс. живых игроков (Буффон, Роналду, 16 наших, 624 свободных) — они лежат в отдельном списке.
        # Поиски усиления и свободных их не видели с начала карьеры. Берём по классу ACTUAL_PLAYER из памяти (0,5 с на 208 тыс. объектов)
        for v in M.steady("ACTUAL_PLAYER", limit=500000)[0]:
            if v in rows:
                continue
            # 06.01.2013: требовали, чтобы на v − PLAYER_VIEW стоял тот же класс, а у отдельных записей там чужая память → не видели 3 750 живых
            # игроков (Торрес, Де Росси, наш Алас); из 250 проверенных 247 числятся в составе своей команды (probe/index_gap.py)
            b = M.try_mem(v, 0x12C)
            if b:
                uid, (ca, pa) = struct.unpack_from("<i", b, 0xEC)[0], struct.unpack_from("<2h", b, 0x14)
                if uid > 0 and 1 <= ca <= 200 and struct.unpack_from("<I", b, 0xE8)[0] != 0xFFFFFFFF:
                    rows[v] = (uid, ca, pa, struct.unpack_from("<I", b, 0x38)[0], struct.unpack_from("<I", b, 0x128)[0])
        _ALL.update(key=key, rows=rows, tb=tb, proc=M._pid)
    return _ALL["rows"]


_REAL = {"rows": None, "list": []}


def all_players():
    """Игроки, которые есть в игре. 20.02.2009: 82 % «свободных агентов» (27 тыс. из 33 тыс.) — записи без живого человека: ссылка на
    профиль ничего не открывает, подписать нельзя («профиль N не открылся», 24 срыва с 2008 года), а опрос ставил их в начало списка.
    Признак: +0xE8 = −1. Проверка: 12 из 12 с номером открылись, 0 из 27 без номера; у наших 41 из 41 номер есть."""
    rows = index()
    if _REAL["rows"] is not rows:
        _REAL.update(rows=rows, list=[pv for pv in rows if M.u32(pv + 0xE8) != 0xFFFFFFFF])
    return iter(list(_REAL["list"]))


def by_uid(uid):
    """Адрес игрока по id или None."""
    return next((pv for pv, r in index().items() if r[0] == int(uid)), None)


def of_nation(nation):
    """[(адрес, (id, уровень, потолок, команда, страна))] — игроки страны, у которых есть команда."""
    rows = index()
    same = {}
    for pv, r in rows.items():
        if r[4] not in same:
            try:
                same[r[4]] = r[4] > 0x10000 and M.fm_string(r[4] + 0x20) == nation
            except Exception:
                same[r[4]] = False
    return [(pv, r) for pv, r in rows.items() if same[r[4]] and r[3]]


CONTRACT_PERSON, CONTRACT_CLUB, CONTRACT_WAGE = 0x04, 0x08, 0x10   # FULL_CONTRACT / LOAN_CONTRACT (14.12)


def contracted_persons():
    """Все персоны с контрактом: FULL_CONTRACT (214 тыс.: +4 персона, +8 клуб, +0x10 зарплата?) и LOAN_CONTRACT."""
    out = set()
    for cls in ("FULL_CONTRACT", "LOAN_CONTRACT"):
        for o in M.steady(cls, limit=500000)[0]:
            r = M.try_mem(o, 0x0C)
            if r:
                out.add(struct.unpack_from("<I", r, CONTRACT_PERSON)[0])
    return out


_ROLLS = {}


def _left(pv):
    """Ушёл ли игрок из клуба, на который указывает +0x38: в командах клуба его нет (клуб загружен — в списках от 14 человек)."""
    t = M.u32(pv + 0x38)
    key = (M._pid, M.u32(0x016325B4))
    if _ROLLS.get("key") != key:
        _ROLLS.clear()
        _ROLLS["key"] = key
    if t not in _ROLLS:
        s = set()
        try:
            if M.rtti(t) == ".?AVTEAM@@":
                c = M.u32(t + 0x38)
                arr, n = M.u32(c + 0x68), M.u32(c + 0x6C) & 0xFF
                for i in range(min(n, 8)):
                    x = M.u32(arr + 4 * i)
                    if M.rtti(x) == ".?AVTEAM@@":
                        s |= set(M.team_players(x))
        except OSError:
            s = set()
        _ROLLS[t] = s
    return len(_ROLLS[t]) >= 14 and pv not in _ROLLS[t]


_FREE = {"key": None, "list": []}
_PD, _POS = R.ES.L.PLAYER["playing_data"], R.ES.L.POSITIONS_OFF


def plays(pv, roles, level=0.9):
    """Родная ли игроку хоть одна из позиций roles — одним чтением, без имени и навыков (04.08.2007: аренда читала целиком 35 тысяч человек ради двух позиций)."""
    try:
        pos = M.mem(M.u32(pv + _PD) + _POS, 25)
    except OSError:
        return False
    return any(R.familiarity(pos, r) >= level for r in roles)


def free_agents():
    """Список свободных на игровой день: строится 4–5 с, а просят его до восьми работ подряд."""
    key = (M._pid, M.u32(0x016325B4))
    if _FREE["key"] != key:
        _FREE.update(list=_free_agents(), key=key)
    return list(_FREE["list"])


PRE_DAYS = 183                       # с этого срока до конца контракта игрока зовут напрямую, без платы клубу (0xC4D690)
_SOON = {"key": None, "list": []}


def pre_contract(pv, today):
    """Можно ли звать игрока чужого клуба напрямую: контракт кончается не позже чем через PRE_DAYS и о следующем он ещё не договорился (offers_to).
    04.08.2013 проверено на девяти профилях: «Approach To Sign» есть при 58–181 дне до конца, нет при 301 и 331."""
    import datetime
    arr, size = struct.unpack("<2I", M.mem(pv + 0x16C, 8))
    if not arr or size & 0xFF != 1:                  # +0x170 — байт, дальше мусор
        return False
    c = M.u32(arr)
    if M.rtti(c) != ".?AVFULL_CONTRACT@@":
        return False
    d, y = struct.unpack("<2H", M.mem(c + 0x20, 4))
    if y == 1900:                                    # 04.02.2014: контракт без срока (конец — 1900 год) — «Approach To Sign» есть у девяти из девяти, клубу не платим.
        return not any(x["state"] == OFFER_AGREED for x in offers_to(pv))      # Так «Сатурн» даром забрал нашего Мартинеса; в мире таких 832 с уровнем или потолком 140+
    if not 2000 < y < 2100 or d > 366:
        return False
    if not 0 < (datetime.date(y, 1, 1) + datetime.timedelta(d) - today).days <= PRE_DAYS:
        return False
    return not any(x["state"] == OFFER_AGREED for x in offers_to(pv))      # уже договорился с кем-то (или продлил)


def leaving_soon(min_ca=60):
    """Игроки чужих клубов, которых можно позвать даром уже сейчас (придут, когда кончится контракт). Раз в игровой день."""
    import datetime
    key = (M._pid, M.u32(0x016325B4))
    if _SOON["key"] != key:
        import export_state as ES
        import rating as R
        today = datetime.date.fromisoformat(ES.fm_date_to_iso(M.u32(0x016325B4)))
        ours, out = {p["ptr"] for p in R.squad(mode="fast", reserves=True)[1]}, []
        for pv in all_players():
            try:
                if pv not in ours and min_ca <= struct.unpack("<h", M.mem(pv + 0x14, 2))[0] <= 200 and pre_contract(pv, today):
                    out.append(pv)
            except Exception:
                continue
        _SOON.update(list=out, key=key)
    return list(_SOON["list"])


OFFER_WAIT, OFFER_AGREED, OFFER_REFUSED = 1, 2, 3


def offers_to(pv):
    """Все контрактные предложения игроку, от любых клубов: [{"club", "state", "wage" (единицы), "start", "end"}].
    25.08.2013 (7 162 предложения мира): список игрок+0x174 (узел: +0 CONTRACT_OFFER, +4 следующий), число +0x180. CONTRACT_OFFER +4 — будущий
    контракт (клуб +8, зарплата +0x10, начало +0x18, конец +0x20), байт +0x2A: 1 — думает, 2 — согласился, 3 — отказал."""
    import datetime
    node, _, _, n = struct.unpack("<4I", M.mem(pv + 0x174, 16))
    n &= 0xFF                                  # число — один байт, выше мусор (12.09.2013: у Эмбоки 1912629505 = 1)
    day = lambda b, o: (lambda d, y: (datetime.date(y, 1, 1) + datetime.timedelta(d)).isoformat() if 2000 < y < 2100 and d < 366 else None)(*struct.unpack_from("<2H", b, o))
    out = []
    for _ in range(n):
        if not node:
            break
        o, node = struct.unpack("<2I", M.mem(node, 8))
        if M.rtti(o) != ".?AVCONTRACT_OFFER@@":
            break
        c = M.u32(o + 4)
        if not c:                              # 10.09.2013, Сёке: игрок уже приехал, предложение исполнено
            continue
        c = M.mem(c, 0x40)
        out.append({"club": struct.unpack_from("<I", c, 8)[0], "state": M.mem(o + 0x2A, 1)[0], "wage": struct.unpack_from("<i", c, 0x10)[0], "start": day(c, 0x18), "end": day(c, 0x20)})
    return out


def signed_ahead(uid, club):
    """Согласился перейти в этот клуб и ещё не пришёл (придёт, когда кончится нынешний контракт)."""
    pv = by_uid(int(uid))
    return bool(pv) and any(o["club"] == club and o["state"] == OFFER_AGREED for o in offers_to(pv))


def free_or_leaving():
    """Кого можно взять без платы клубу: свободные и те, у кого кончается контракт."""
    try:
        return set(free_agents()) | set(leaving_soon())
    except Exception as e:
        __import__("fmapi").log({"type": "alert", "text": "Чужие с кончающимся контрактом не прочитаны", "detail": repr(e)[:150]})
        return set(free_agents())


def _free_agents():
    """Свободный агент = игрок (ACTUAL_PLAYER), на которого нет ни одного контракта.
    v0 (+0x38 = 0) и v1 (нет TEAM в +0x38/+0x148) ошибались: у игроков незагруженных лиг команды в игроке нет
    (Хейдук, Хорхе Рибейру) — клуб есть только в контракте."""
    have = contracted_persons()
    out = []
    for pv in all_players():
        if not M.u32(pv + 0xEC):                     # 01.10.2008: 5 137 из 26 119 «свободных» — пустые записи (номер 0, всё нулями, ничего не читается)
            continue
        if pv + 0xD4 in have:                        # 26.05.2007: было pv − 0x110 — это сосед по памяти (размер записи 0x1E4), а не сам игрок
            continue
        # v2 (только контракты) считал свободными Джеррарда/Оуэна/Терри: их контракты не находятся как FULL_CONTRACT,
        # но команда записана в игроке (+0x38 / +0x148) → нужны оба признака
        if M.u32(pv + 0x38):
            # 26.05.2007 (Свирков): у уволенного поле +0x38 продолжает указывать на бывший клуб → 482 свободных игрока были не видны.
            # Контракта нет и ни в одной команде этого клуба он не числится — свободен
            if not _left(pv):
                continue
            out.append(pv)
            continue
        t = M.u32(pv + 0x148)
        if t and M.rtti(t) == ".?AVTEAM@@":
            continue
        out.append(pv)
    return out


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    t0 = time.time()
    gd, squad = R.squad()
    unav = R.unavailable()
    xi, _ = R.pick_442(squad, exclude=list(unav))
    # 15.12 (работа над ошибками): сравнение по CA игры × знание позиции (rating.ca_score), а не по role_score —
    # модель весов ставила нас 14-ми из 14, по CA мы 7-е (= прогноз игры). Шкала CA/10: прирост 1.0 = +10 CA.
    ours = [(R.SLOTS_442[i], p["name"], p["scores_ca"][R.SLOTS_442[i]]) for i, p in enumerate(xi)]
    fas = free_agents()
    t_scan = time.time() - t0
    cands = []
    for pv in fas:
        try:
            p = R.ES.read_player(pv, gd)
        except Exception:
            continue
        age = p.get("age") or 0
        try:
            p["nation"] = M.fm_string(M.u32(pv + 0x128) + 0x20)     # гражданство (у наших — Belarus)
        except Exception:
            p["nation"] = None
        if not 17 <= age <= 32:
            continue
        p["ca"], p["pa"] = struct.unpack("<hh", M.mem(pv + 0x14, 4))
        if not 1 <= p["ca"] <= 200:
            continue
        scores = {r: round(R.ca_score(p, r), 2) for r in R.ROLE_POS}
        gains = []
        for slot, who, have in ours:
            g = scores[slot] - have
            if g >= MIN_GAIN:
                gains.append((round(g, 2), slot, who, round(have, 2)))
        if gains:
            g = max(gains)
            cands.append({"name": p["name"], "age": age, "nation": p.get("nation"), "best_role": max(scores, key=scores.get),
                          "best": max(scores.values()), "slot": g[1], "replaces": g[2], "ours": g[3], "score": round(g[3] + g[0], 2),
                          "gain": g[0], "ca": p.get("ca"), "pa": p.get("pa"), "addr": hex(pv),
                          # 14.12: стоимость (ptr+0x24, £) — ориентир запросов/цены; прирост на £1000 стоимости
                          "value_gbp": (v := M.i32(pv + 0x24) if hasattr(M, "i32") else struct.unpack("<i", M.mem(pv + 0x24, 4))[0]),
                          "gain_per_k": round(g[0] / max(v, 500) * 1000, 2)})
    cands.sort(key=lambda c: -c["gain"])
    by_slot = {}
    for c in cands:
        by_slot.setdefault(c["slot"], []).append(c)
    # «достижимые»: звёзды не идут во 2-ю лигу Беларуси (14.12: 6 из 6 отказали) → прирост 1..5, регион — первыми
    reach = [c for c in cands if c["gain"] <= 5]
    reach.sort(key=lambda c: (tier(c.get("nation")), -c["gain"], c.get("value_gbp", 0)))   # 14.12: при равном — дешевле
    reach_by_slot = {}
    for c in reach:
        reach_by_slot.setdefault(c["slot"], []).append(c)
    out = {"date": gd, "free_agents": len(fas), "candidates": len(cands), "scan_seconds": round(t_scan, 1),
           "our_xi": [{"slot": s, "name": n, "score": round(v, 2)} for s, n, v in ours],
           "by_slot": {s: v[:5] for s, v in by_slot.items()}, "top": cands[:25],
           "reachable_by_slot": {s: v[:30] for s, v in reach_by_slot.items()}}
    __import__("safe_json").dump(out, DATA / "scout.json")
    fmapi.log({"type": "review", "text": f"Скаут: свободных агентов {len(fas)}, усиливают XI ≥{MIN_GAIN}: {len(cands)}",
               "detail": "; ".join(f"{c['slot']} {c['name']} ({c['age']}) {c['score']} вместо {c['replaces'].split()[-1]} {c['ours']}"
                                   for c in cands[:10])})
    return out


if __name__ == "__main__":
    o = main()
    print("свободных агентов:", o["free_agents"], "кандидатов:", o["candidates"], "скан", o["scan_seconds"], "с")
    for c in o["top"]:
        print(f"  {c['slot']:3} {c['name'][:24]:24} {c['age']:2} {c.get('nation')} сила {c['score']:5} (+{c['gain']}) вместо {c['replaces']} {c['ours']}")
