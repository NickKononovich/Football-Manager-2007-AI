"""Вкладка «Менеджер» (пользователь 16.12).
Всё — из памяти игры и собственных записей скрипта, экраны не открываем (пользователь 17.12). → data/manager_card.json
  python manager_card.py"""
import json
import struct
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "fmhook"), str(HERE.parent / "auto")]
import fmmem as M  # noqa: E402

OUT = HERE.parent / "data" / "manager_card.json"
TRACK = HERE.parent / "data" / "manager_track.json"
TRAITS = [("Squad Discipline", "Дисциплина"), ("Tactical Consistency", "Верность тактике"), ("Financial Control", "Контроль денег"),
          ("Hands-On Approach", "Сам вникает в дела"), ("Club Player Loyalty", "Верность клубу и игрокам"), ("Domestic Player Bias", "Упор на своих игроков")]


def _day(b, off):
    """Дата внутри структуры: день года с нуля и год."""
    import datetime
    d, y = struct.unpack_from("<2H", b, off)
    return datetime.date(y, 1, 1) + datetime.timedelta(days=d) if 1900 < y < 2200 and d < 366 else None


def honours(today):
    """Достижения по своим записям: матчи Кубка (календарь + «Матч окончен») и место в лиге, когда сезон доигран. → data/honours.json"""
    p = HERE.parent / "data" / "honours.json"
    h = json.load(open(p, encoding="utf-8")) if p.exists() else {"cup": {"2006-07-05": {"opponent": "Spartak Shklov", "score": None}}, "league": {}}
    read = lambda n: json.load(open(HERE.parent / "data" / n, encoding="utf-8"))
    L = read("fixtures.json")
    for f in L if isinstance(L, list) else L.get("fixtures", []):
        if f["comp"] == "BLR_CUP":
            h["cup"].setdefault(f["date"], {"opponent": f["opponent"], "score": None})
    need = {d for d, v in h["cup"].items() if not v["score"] and d <= today}
    if need:
        for line in open(HERE.parent / "data" / "events.jsonl", encoding="utf-8"):
            if "Матч окончен: " in line:
                e = json.loads(line)
                if e.get("game_date") in need:
                    h["cup"][e["game_date"]]["score"] = e["text"].split("Матч окончен: ")[1]
    try:                                          # 22.12.2026 (пользователь): победитель
        import fixtures as F                      # финала — запись COMP_HISTORY последнего розыгрыша (+0x1C турнир, +0x20 год, +0x24
        cup = M.fixed("BLR_CUP")[0][0]          # победитель TEAM, +0x28 финалист). Игра хранит у турниров Беларуси только последний год,
        for o in M.steady("COMP_HISTORY")[0]:    # поэтому записываем себе после каждого финала
            b = M.try_mem(o, 0x2C)
            if b and struct.unpack_from("<I", b, 0x1C)[0] == cup:
                y, win, lose = struct.unpack_from("<3I", b, 0x20)
                if 1990 <= y <= 2100:                 # 23.12.2026: у части записей истории другой формат — по году отсекаем мусор
                    h.setdefault("cup_final", {})[str(y)] = {"winner": F.team_name(win), "runner_up": F.team_name(lose)}
    except Exception:
        pass
    rows = read("state.json")["table"]["rows"]
    us = next((k for k, r in enumerate(rows) if r["club"] == "Baranovichi"), None)
    if us is not None and rows and all(r["p"] >= 2 * (len(rows) - 1) for r in rows):
        # 22.12.2026: таблица прошлого сезона висит до старта нового (весна) — в январе–марте записывали её как текущий год
        # («2016: 4-е место» при первом месте в 2016). Сезон Беларуси — календарный: до апреля доигранная таблица — прошлогодняя
        h["league"][str(int(today[:4]) - 1) if int(today[5:7]) < 4 else today[:4]] = us + 1
    __import__("safe_json").dump(h, p)
    out = [f"{y}: {n}-е место в лиге" for y, n in sorted(h["league"].items())]
    ahead = any(f["comp"] == "BLR_CUP" and f["date"] > today for f in (L if isinstance(L, list) else L.get("fixtures", [])))
    cups = cup_summary(h["cup"], ahead, h.get("cup_final", {}))
    out += cups
    return out, sum(n == 1 for n in h["league"].values()) + sum("победа в Кубке" in c for c in cups)     # трофеи: чемпионства + Кубки


CUP_STAGE = {7: "1/32 финала", 8: "1/16 финала", 9: "1/8 финала", 10: "1/8 финала", 5: "финал", 6: "финал"}


def cup_summary(cup, ahead=False, finals=None):
    """22.12.2026 (пользователь).
    Розыгрыш Кубка Беларуси — с июля по май: 1/32 (июль), 1/16 (август), 1/8 (сентябрь–октябрь), 1/4 и 1/2 (апрель, по порядку), финал (май).
    Раунд — подряд идущие матчи с одним соперником; итог раунда — по сумме двух матчей. → ["Кубок Беларуси 2015/16: …"]"""
    import re
    seasons = {}
    for d, v in sorted(cup.items()):
        if not v.get("score"):
            continue
        y = int(d[:4])
        seasons.setdefault(f"{y}/{(y + 1) % 100:02d}" if int(d[5:7]) >= 7 else f"{y - 1}/{y % 100:02d}", []).append((d, v))
    out = []
    for i, (key, ms) in enumerate(sorted(seasons.items())):
        rounds = []
        for d, v in ms:
            if rounds and rounds[-1]["opp"] == v["opponent"]:
                rounds[-1]["games"].append((d, v["score"]))
            else:
                rounds.append({"opp": v["opponent"], "games": [(d, v["score"])]})
        april = 0
        for r in rounds:
            m = int(r["games"][0][0][5:7])
            if m in (3, 4):
                r["stage"] = ("1/4 финала", "1/2 финала")[min(april, 1)]
                april += 1
            else:
                r["stage"] = CUP_STAGE.get(m, "раунд")
            gf = ga = 0
            for _, sc in r["games"]:
                x = re.match(r"(.+?) (\d+):(\d+) (.+)", sc or "")
                if x:
                    a, b = int(x.group(2)), int(x.group(3))
                    gf, ga = (gf + a, ga + b) if x.group(1) == "Baranovichi" else (gf + b, ga + a)
            r["sum"] = (gf, ga)
        last = rounds[-1]
        gf, ga = last["sum"]
        two = len(last["games"]) > 1
        what = f"{last['opp']} {gf}:{ga}" + (" по сумме" if two else "")
        live = ahead and i == len(seasons) - 1
        if live:
            res = f"идём, {last['stage']} ({what})"
        elif last["stage"] == "финал":
            w = (finals or {}).get(last["games"][-1][0][:4], {}).get("winner")
            if gf == ga and w:                    # ничья в финале — исход серии пенальти по истории турнира
                res = f"победа в Кубке (финал: {what}, по пенальти)" if w == "Baranovichi" else f"финал, проиграли по пенальти ({what})"
            else:
                res = f"победа в Кубке (финал: {what})" if gf > ga else f"финал, проиграли ({what})" if gf < ga else \
                    f"финал ({what}, пенальти; кто выиграл — игра не сохранила)"
        else:
            res = f"{last['stage']} ({what})"
        out.append(f"Кубок Беларуси {key}: {res}")
    return out


def join_date(start, known, today):
    """Когда пришли в клуб. 05.08.2006 (пользователь): считали от начала контракта,
    а при продлении оно новое (01.10.2017 → 149 дней вместо 12 лет). Берём самое раннее начало контракта из виденных; откат на старый сейв и
    новая карьера (файл в архиве) начинают заново."""
    import datetime
    known = datetime.date.fromisoformat(known) if known else None
    if known and known > today:
        known = None
    return min(x for x in (start, known) if x) if start or known else None


def build():
    """Всё из памяти, без единого экрана (22.07.2006, пользователь).
    h = TEAM+0x70: репутация +0x08/+0x0C, статистика *(+0x18)+0x160, контракт **(+0x2F4), рождение +0x2A4;
    доверие совета и болельщиков — *(TEAM+0x100) CLUB_MANAGER_DETAILS +0x24 и +0x3C, шкала 0..10000 (пары на экране: 10000 = «delighted»)."""
    import datetime
    import export_state as E
    import lineup as L
    import manager_attrs as A
    M.attach()
    old = json.load(open(OUT, encoding="utf-8")) if OUT.exists() else {}
    team = L.first_team()
    h = M.u32(team + 0x70)
    rep, home, world = struct.unpack("<3h", M.mem(h + 0x08, 6))       # +0x0A читает сама игра (vfunc +0x10)
    att = A.human_attrs()
    date = E.fm_date_to_iso(M.u32(E.CURRENT_DATE))
    today = datetime.date.fromisoformat(date)
    b = M.mem(M.u32(h + 0x18) + 0x160, 0x20)
    played, won, drawn, lost, scored, conceded, awards, bought, sold, released = struct.unpack_from("<4H2I4H", b, 0)
    spent = struct.unpack_from("<I", b, 0x18)[0]
    earned = struct.unpack_from("<I", M.mem(M.u32(h + 0x18) + 0x180, 4), 0)[0]      # 19.12.2026: +0x180 — выручка от продаж, £ (114 842 при 5 проданных)
    st = {"played": played, "won": won, "drawn": drawn, "lost": lost, "scored": scored, "conceded": conceded,
          "awards": awards, "bought": bought, "sold": sold, "released": released}
    if played != won + drawn + lost or scored > 20 * max(played, 1):
        raise ValueError(f"статистика менеджера не сошлась: {st}")
    q = M.u32(M.u32(h + 0x2F4))
    c = M.mem(q, 0x24) if M.rtti(q) == ".?AVFULL_CONTRACT@@" else None
    start, end = (_day(c, 0x18), _day(c, 0x20)) if c else (None, None)
    wage = round(struct.unpack_from("<I", c, 0x10)[0] * 52 / 12 * 1.9 / 50) * 50 if c else None
    d = M.u32(team + 0x100)
    ok = M.rtti(d) == ".?AVCLUB_MANAGER_DETAILS@@"
    trust = {k: round(struct.unpack("<H", M.mem(d + o, 2))[0] / 100) if ok else None for k, o in (("board", 0x24), ("fans", 0x3C))}
    ach, cups = honours(date)
    dm = lambda x: f"{x.day}.{x.month}.{x.year}" if x else None
    joined = join_date(start, old.get("joined"), today)
    born = _day(M.mem(h + 0x2A4, 4), 0)
    res = {"date": date, "name": old.get("name") or "Manager", "born": dm(born),
           "reputation": {"now": home, "current": rep, "world": world, "word": None},
           "traits": [{"name": ru, "value": att.get(en)} for en, ru in TRAITS],
           "contract": {"wage": f"${wage:,}" if wage else None, "start": dm(start), "end": dm(end)},
           "stats": st, "joined": str(joined) if joined else None, "days": str((today - joined).days) if joined else "", "spent": f"${round(spent * 1.9, -3):,.0f}", "earned": f"${round(earned * 1.9, -3):,.0f}",
           "achievements": ach, "trophies": cups, "trust": trust}
    tr = json.load(open(TRACK, encoding="utf-8")) if TRACK.exists() else {}
    tr[date] = {"rep": home, "world": world, "board": trust["board"], "fans": trust["fans"]}
    json.dump(tr, open(TRACK, "w", encoding="utf-8"), ensure_ascii=False)
    res["track"] = [{"date": x, **tr[x]} for x in sorted(tr)][-40:]
    __import__("safe_json").dump(res, OUT)
    return res


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    print(json.dumps(build(), ensure_ascii=False, indent=1))
