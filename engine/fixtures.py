"""Календарь матчей клуба из памяти (15.12): объекты FIXTURE (~1000 в базе):
+0x08 турнир (класс, напр. BLR_FIRST), +0x10 STADIUM, +0x1C TEAM хозяев, +0x20 голы хозяев (байт, 0xFF — не сыгран),
+0x28 TEAM гостей, +0x2C голы гостей, +0x3C дата (u16 день года от 1 янв., u16 год).
Сыгранные матчи в FIXTURE не остаются (вероятно, FIXTURE_RECORD) — здесь только предстоящие.
CLI: python -I fixtures.py → data/fixtures.json (все матчи основы, по дате)
"""
import json, struct, sys
from datetime import date, timedelta
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "fmhook"), str(HERE.parent)]
import fmmem as M
import rating as R


def team_name(t):
    try:
        return M.fm_string(M.u32(t + 0x38) + 0x30)
    except Exception:
        return "?"


_MEMO = {}


def fixtures(club_name="FC Baranovichi"):
    """Календарь (см. _fixtures); ответ помним до первого действия в игре, но не дольше 90 с."""
    import time
    key = (M._pid, M.u32(0x016325B4), M.ACTS[0])
    hit = _MEMO.get(club_name)
    if not hit or hit[0] != key or time.time() - hit[1] > 90:
        hit = _MEMO[club_name] = (key, time.time(), _fixtures(club_name))
    return [dict(f) for f in hit[2]]


LEGS = HERE.parent / "data" / "first_legs.json"


def first_legs(out, today, path=LEGS):
    """Ответный кубковый матч держит в календаре счёт ПЕРВОГО матча, пока сам не сыгран (04.10.2007, БАТЭ: «3-3» за две недели до игры) →
    скрипт считал его сыгранным и просил товарищеский на следующий день. Счёт будущей игры — это первый матч: → поле first_leg, score = None.
    Запоминаем его, чтобы и в день игры не принять за итог."""
    try:
        legs = json.load(open(path, encoding="utf-8"))
    except (OSError, ValueError):
        legs = {}
    before = dict(legs)
    for f in out:
        key = f"{f['date']}|{f['opponent']}"
        if f["score"] and f["date"] > today:
            legs[key] = f["score"]
        if f["score"] and f["date"] >= today and legs.get(key) == f["score"]:
            f["first_leg"], f["score"] = f["score"], None
    if legs != before:
        __import__("safe_json").dump(legs, path)
    return out


TEAM_COPY, MOVED_DAYS = 0x148, 14


def _fixtures(club_name="FC Baranovichi"):
    team = M.u32(M.u32(R.ES.find_club(club_name) + 0x68))
    tb = struct.pack("<I", team)
    out = []
    for o in M.steady("FIXTURE", limit=300000)[0]:
        if M.rtti(o) != ".?AVFIXTURE@@":
            continue
        d = M.mem(o, 0x44)
        if tb not in d[0x1C:0x2C + 4]:
            continue
        home, hg, away, ag = struct.unpack_from("<I", d, 0x1C)[0], d[0x20], struct.unpack_from("<I", d, 0x28)[0], d[0x2C]
        day, year = struct.unpack_from("<HH", d, 0x3C)
        when = date(year, 1, 1) + timedelta(days=day)
        comp = (M.rtti(struct.unpack_from("<I", d, 8)[0]) or "?").replace(".?AV", "").rstrip("@")
        at_home = home == team
        opp = away if at_home else home
        played = hg != 0xFF and ag != 0xFF
        out.append({"date": when.isoformat(), "comp": comp, "home": at_home, "opponent": team_name(opp), "opp_team": hex(opp),
                    "score": f"{hg}-{ag}" if played else None, "addr": hex(o)})
    seen, uniq = set(), []                 # 15.12: у одного матча бывает 2 объекта FIXTURE
    for f in sorted(out, key=lambda x: x["date"]):
        k = (f["date"], f["opponent"], f["home"])
        if k not in seen:
            seen.add(k)
            uniq.append(f)
    # 16.03.2012: кубок с Неманом перенесли с 07.04 на 08.04, а копия матча у команды (TEAM +0x148) осталась со старой датой → в календаре два матча.
    # Настоящий — в списке турнира; копию с другой датой не берём
    copy = hex(M.u32(team + TEAM_COPY))
    for f in [x for x in uniq if x["addr"] == copy]:
        twin = [x for x in uniq if x is not f and (x["comp"], x["opponent"], x["home"]) == (f["comp"], f["opponent"], f["home"])
                and abs((date.fromisoformat(x["date"]) - date.fromisoformat(f["date"])).days) <= MOVED_DAYS]
        if twin:
            uniq.remove(f)
    return first_legs(uniq, R.ES.fm_date_to_iso(M.u32(R.ES.CURRENT_DATE)))


def main():
    """15.12: записать календарь (все турниры, в т.ч. кубок) в data/fixtures.json — вызывается из refresh_engine."""
    fx = fixtures()
    today = R.ES.fm_date_to_iso(M.u32(R.ES.CURRENT_DATE))
    json.dump({"date": today, "fixtures": fx}, open(HERE.parent / "data" / "fixtures.json", "w", encoding="utf-8"),
              ensure_ascii=False, indent=1)
    return fx


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
    nxt = [f for f in fx if f["date"] >= today and not f["score"]][:6]
    print(f"матчей {len(fx)}, сыграно {sum(1 for f in fx if f['score'])}; ближайшие:")
    for f in nxt:
        print(f"  {f['date']} {'дома ' if f['home'] else 'в гостях'} {f['opponent']:22s} {f['comp']}")
