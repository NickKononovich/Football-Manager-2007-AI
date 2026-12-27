"""Кто дисквалифицирован — из памяти, до выбора состава (пользователь 03.11.2007).  python bans.py

Игрок +0x30 → запись, +0x14 массив PLAYER_BAN, +0x18 число. PLAYER_BAN: +0x09 матчей всего (0xFF — срок по дате), +0x0A отбыто, +0x18 день, +0x1A год (21.12.2026: было записано +0x16).
Сверено на Сечаке: красная 30.09.2007, всего 6, отбыто 3 к 03.11 (кубок 04.10, лига 20.10 и 28.10) — и 03.11 игра его не пустила."""
import struct
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "fmhook")]
import fmmem as M            # noqa: E402


# 16.08.2009: Карчава, красная 18.07 в Интертото на 3 матча — скрипт держал его вне состава шесть матчей лиги и кубка (22.07–16.08), а в Кубке УЕФА
# 06.08, наоборот, поставил («уже отбыл»). Код +0x08 — чья дисквалификация (весь мир, data/probe/ban_link.py): 0x0B — УЕФА (49 записей из 49 — после
# матчей ЛЧ, Кубка УЕФА, Интертото), 0x0D — Беларусь (12 из 12). УЕФА отбывают только в еврокубках, белорусскую — только дома
UEFA, HOME = 0x0B, 0x0D
_NOW = {"day": None, "euro": None}


def euro_now():
    """Сегодняшний (нет — ближайший) наш матч — еврокубок? None — календарь не прочитан."""
    import export_state as E
    import fixtures as FX
    day = E.fm_date_to_iso(M.u32(E.CURRENT_DATE))
    if _NOW["day"] != day:
        nxt = next((x for x in FX.fixtures() if x["date"] >= day and "FRIENDLY" not in x["comp"]), None)
        _NOW.update(day=day, euro=("EUR_" in nxt["comp"]) if nxt else None)
    return _NOW["euro"]


def left(ptr, euro=None):
    """Сколько матчей ещё пропустит (0 — может играть). Нечитаемая запись — 0: последнее слово всё равно за проверкой игры."""
    rec = M.u32(ptr + 0x30)
    if not rec:
        return 0
    head = M.try_mem(rec + 0x14, 8)
    if not head:
        return 0
    data, n = struct.unpack("<IB", head[:5])
    arr = M.try_mem(data, 4 * n) if data and 0 < n < 12 else None
    out = 0
    if arr and euro is None:
        try:
            euro = euro_now()
        except Exception:
            euro = None
    for o in struct.unpack(f"<{n}I", arr) if arr else ():
        b = M.try_mem(o, 0x1C) if o else None      # 21.12.2026: до +0x1A (год) — было 0x18, дата не читалась
        if not b or M.rtti(o) != ".?AVPLAYER_BAN@@":
            continue
        total, served = b[9], b[10]
        # 25.07.2012: Эль-Гериби «ещё 5–6» с 27.06 — семь наших матчей мимо состава, а срок списали один раз. Код 0 — запреты сборных (весь мир,
        # data/probe/ban_zero.py: Месси, Колоччини, Маркес; даты — отборы к чемпионату мира). Нас касаются только УЕФА и Беларусь
        if b[8] not in (UEFA, HOME):
            continue
        if euro is not None and b[8] in (UEFA, HOME) and (b[8] == UEFA) != euro:       # другого ведомства — к этому матчу не относится
            continue
        if total != 0xFF and total > served:
            if euro and b[8] == UEFA:                 # еврокубковая в еврокубке действует, пока не отбыта — без догадок по числу матчей
                out += total - served
                continue
            if _other_comp(b, total - served):
                continue
            out += total - served
    return out


STALE_DAYS, EXTRA = 0, 1     # 21.12.2026 (разбор 2015): Кола «ещё 1» с 07.06 по 15.08 — 12 наших матчей, срок не уменьшился ни разу; при 60 днях
                             # и +3 он вернулся бы только в августе (пропустил 6 матчей без победы). Не отбыто ни одного, а мы с её даты
                             # сыграли больше её срока — значит, она другого турнира. Ошибёмся — игра не пустит его, состав пересоберётся


def _counts(day, code):
    """Наш матч этого дня списывает дисквалификацию ведомства code? 09.04.2011: красная Ортиса 07.11.2010 (лига, 1 матч) «сгорела» за девять зимних
    товарищеских, и о ней узнали из окна игры при выходе на кубок. Турнир — из записи матча; записи нет — считаем, что списывает (как раньше)."""
    import json
    try:
        comp = str(json.load(open(HERE.parent / "data" / "match_live" / f"{day}.json", encoding="utf-8")).get("comp"))
    except (OSError, ValueError):
        return True
    if "FRIENDLY" in comp:
        return False
    return ("EUR_" in comp) == (code == UEFA) if code in (UEFA, HOME) else True


def _other_comp(b, left):
    """20.12.2026 (разбор матчей): О. Тун (потолок 175) пропустил ~60 матчей с 22.10.2011 по 24.07.2013 — красная в Кубке УЕФА
    29.09.2011 списывается только матчами ЛЧ/УЕФА, а bans.left суммировал все записи. Код турнира в PLAYER_BAN (+0x08) пока не
    расшифрован → правило: запись старше STALE_DAYS, а с её даты мы сыграли больше матчей, чем ей осталось (+EXTRA), —
    дисквалификация другого турнира, к этому матчу не относится. Ошибёмся — игра не пустит игрока при выходе на матч (advance
    пересоберёт состав по её списку)."""
    import datetime
    try:
        import export_state as E
        import fixtures as FX
        # 21.12.2026: дата — день +0x18, год +0x1A (было +0x16/+0x18: «год 316» → правило не срабатывало никогда). Бака — запись другого
        # турнира от 12.11.2013 («ещё 2» навсегда) — пропускал матчи лиги ~1,5 года. И «сыграно» считали по fixtures.json, где счёта нет
        # (всегда 0), а «начало сезона» — по будущим матчам. Сыгранные — по data/matches.jsonl (дата каждого нашего матча)
        if b[10] > 0:                      # 21.12.2026: уже отбывает (Васкес 5 → 4 → 3) — значит, действует в наших матчах
            return False
        day, year = struct.unpack_from("<HH", b, 0x18)
        if not 2000 < year < 2100:
            return False
        since = datetime.date(year, 1, 1) + datetime.timedelta(days=day)
        today = datetime.date.fromisoformat(E.fm_date_to_iso(M.u32(E.CURRENT_DATE)))
        if (today - since).days < STALE_DAYS:
            return False
        import json as _j
        mp = HERE.parent / "data" / "matches.jsonl"
        played = set()
        for ln in open(mp, encoding="utf-8") if mp.exists() else ():
            d = (_j.loads(ln).get("date") or "") if ln.strip().startswith("{") else ""
            if str(since) < d < str(today) and _counts(d, b[8]):
                played.add(d)
        return len(played) >= left + EXTRA
    except Exception:
        return False


def ours(players):
    """{имя: матчей осталось} — только те, кому нельзя."""
    out = {}
    for p in players:
        try:
            k = left(p["ptr"])
        except (IOError, OSError):
            continue
        if k:
            out[p["name"]] = k
    return out


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    import rating as R
    M.attach()
    gd, pl = R.squad(reserves=True)
    print(gd, ours(pl) or "дисквалифицированных нет")
    import opponent as O
    for n in ("Dinamo Minsk", "BATE", "FC Gomel", "Neman Grodno", "MTZ-Ripo"):
        try:
            t = [(M.person_name(p), left(p)) for p in M.team_players(O.any_team(n))]
            print(n, [x for x in t if x[1]])
        except Exception as e:
            print(n, repr(e)[:80])
