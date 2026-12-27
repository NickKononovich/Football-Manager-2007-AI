"""Насколько мягче судить об умениях в нашей лиге. 16.07.2006: пороги «часто / иногда / редко» (tac_build) настроены по матчам 2013–2017, где
полевые соперники бьют, навешивают и ведут мяч в среднем на 10 из 20. В Первой лиге средний соперник умеет на 6–7, и почти всем нашим выходило
«редко»: 11 матчей — ключевых передач 12,7:9,5, а ударов 7,8:7,1 и голов 1,0. Движок сравнивает игрока с соперником, а не со шкалой.
→ прибавка к оценке умения = REF − медиана соперников (одиннадцать сильнейших полевых каждого клуба нашей лиги), не меньше нуля; в еврокубке — ноль.
  python skill_ref.py — только чтение памяти → data/skill_ref.json (раз в EVERY дней)"""
import datetime
import json
import struct
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "fmhook"), str(HERE.parent / "auto")]
import fmmem as M            # noqa: E402

OUT = HERE.parent / "data" / "skill_ref.json"
REF = {"навес": 10.0, "ведение": 10.0, "пас вразрез": 10.0, "удар издали": 10.5}
EVERY = 28


def measure():
    import abilities as AB
    import diagnose as D
    import export_state as ES
    import fmlayout as L
    import next_league as N
    import rating as R
    import tac_build as TB
    gd = ES.fm_date_to_iso(M.u32(ES.CURRENT_DATE))
    mine = M.u32(D.club_teams(ES.find_club("FC Baranovichi"))[0] + L.TEAM["comp"])
    vals = {k: [] for k in REF}
    for _, t in N.top_clubs().get(mine, []):
        pl = []
        for p in M.team_players(t):
            try:
                q = ES.read_player(p, gd)
            except OSError:                       # у части игроков чужих клубов нет строки имени
                continue
            if R.familiarity(q["position_raw"], "GK") < 0.7:
                pl.append((struct.unpack("<h", M.mem(p + 0x14, 2))[0], q["attrs"]))
        for _, a in sorted(pl, key=lambda x: -x[0])[:11]:
            for k in vals:
                vals[k].append(TB.shot_from_range(a) if k == "удар издали" else AB.score(a, k))
    if min(map(len, vals.values())) < 60:
        raise RuntimeError(f"мало соперников для сравнения: {len(vals['навес'])}")
    mid = {k: round(sorted(v)[len(v) // 2], 2) for k, v in vals.items()}
    out = {"date": gd, "comp": M.rtti(mine), "players": len(vals["навес"]), "median": mid, "shift": {k: round(max(0.0, REF[k] - m), 2) for k, m in mid.items()}}
    __import__("safe_json").dump(out, OUT)
    return out


def shifts():
    """{умение: прибавка}. Еврокубковый матч сегодня — нули; сравнить не вышло — тоже нули (как раньше)."""
    try:
        import export_state as ES
        import fixtures as F
        gd = ES.fm_date_to_iso(M.u32(ES.CURRENT_DATE))
        if any(str(f["date"]) == gd and str(f.get("comp")).startswith("EUR") for f in F.fixtures()):
            return {}
        d = json.load(open(OUT, encoding="utf-8")) if OUT.exists() else {}
        if not d or not 0 <= (datetime.date.fromisoformat(gd) - datetime.date.fromisoformat(d["date"])).days < EVERY:
            d = measure()
        return d["shift"]
    except Exception as e:
        __import__("fmapi").log({"type": "alert", "text": "Умения соперников не посчитаны", "detail": repr(e)[:150]})
        return {}


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    M.attach()
    print(measure())
