"""Карта первого состава на поле — детерминированно, без ИИ.

  python -I pitch.py        → data/pitch.json (пульт: карточка «Состав на поле»)

Для каждой позиции схемы (4-4-2, rating.SLOTS_442; основа — rating.pick_442, оптимальное назначение):
  сила       — сила основного в роли (rating.role_score) против уровня лиги по этой позиции:
               среднее лучших XI всех команд лиги и лидера таблицы (кэш data/league_xi.json, раз в игровой день)
  покрытие   — запасные на эту роль (без основы и недоступных) и их сила; «дыра», если замены нет или она слабее
               основного на 3+ или ниже среднего лиги
  тактика    — соответствие нашему стилю (tactics.ATTACKING: высокая линия, прессинг, ширина, быстрый темп):
               среднее ключевых атрибутов роли (1..20)
  цвет       — разница с лигой: ≥ +1 зелёный, −1..+1 жёлтый, < −1 красный; кольцо — покрытие
Соперник по ближайшему матчу — когда будет чтение расписания (TODO), пока ориентир — лидер и среднее лиги.
"""
import json
import struct
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "fmhook"))
import fmmem as M  # noqa: E402
import rating as R  # noqa: E402

DATA = HERE.parent / "data"

# координаты на поле: x 0..100 слева направо, y 0..100 от своих ворот (0) к чужим (100)
POS_XY = {0: (50, 9), 1: (86, 25), 2: (14, 25), 3: (64, 20), 4: (36, 20),
          5: (86, 54), 6: (14, 54), 7: (64, 48), 8: (36, 48), 9: (68, 78), 10: (32, 78)}

STYLE_ATTRS = {   # открытый атакующий футбол: высокая линия, прессинг, ширина, быстрый темп
    "GK": ["RushingOut", "OneOnOnes", "Kicking"],
    "DC": ["Pace", "Acceleration", "Anticipation", "Positioning"],
    "DR": ["Pace", "Stamina", "Crossing", "WorkRate"],
    "DL": ["Pace", "Stamina", "Crossing", "WorkRate"],
    "MR": ["Crossing", "Pace", "Dribbling", "Stamina"],
    "ML": ["Crossing", "Pace", "Dribbling", "Stamina"],
    "MC": ["Stamina", "WorkRate", "Passing", "Teamwork"],
    "FC": ["OffTheBall", "Finishing", "Pace", "WorkRate"],
}


def style_fit(p, role):
    a = p.get("attrs") or {}
    keys = STYLE_ATTRS.get(role, [])
    vals = [a.get(k) for k in keys if a.get(k)]
    return round(sum(vals) / len(vals), 1) if vals else None


def league_xi(game_date):
    """Лучший XI 4-4-2 каждой команды лиги по слотам — кэш на игровой день."""
    cache = DATA / "league_xi.json"
    if cache.exists():
        c = json.load(open(cache, encoding="utf-8"))
        if c.get("date") == game_date:
            return c
    import export_state as ES
    import formation as F
    import match_analysis as A
    st = json.load(open(DATA / "state.json", encoding="utf-8"))
    rows = (st.get("table") or {}).get("rows") if isinstance(st.get("table"), dict) else st.get("table")
    teams = {}
    for r in rows or []:
        if r.get("me"):
            continue
        club = A.find_club_by_short(r["club"])
        if not club:
            continue
        n, team = A._main_team(club)
        if n < 11:
            continue
        pl = []
        for ptr in M.team_players(team):
            try:
                p = ES.read_player(ptr, game_date)
            except Exception:
                continue
            if any(not 0 <= v <= 20 for v in (p.get("attrs") or {}).values()):
                continue                          # 14.12: у «Ведрича» вратарь с силой 123 — мусорные атрибуты
            p["scores"] = {k: R.role_score(p, k) for k in R.ROLE_POS}
            pl.append(p)
        if len(pl) < 11:
            continue
        _, xi = F.best_xi(pl, R.SLOTS_442)
        teams[r["club"]] = {"pos": r["pos"], "slots": [round(v, 2) for _, _, v in xi]}
    out = {"date": game_date, "teams": teams}
    __import__("safe_json").dump(out, cache)
    return out


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    gd, pl = R.squad()
    unav = R.unavailable()
    xi, _ = R.pick_442(pl, exclude=list(unav))
    lg = league_xi(gd)
    teams = lg["teams"]
    leader = min(teams.values(), key=lambda t: t["pos"]) if teams else None
    starters = {p["name"] for p in xi}
    slots = []
    for i, p in enumerate(xi):
        role = R.SLOTS_442[i]
        have = round(p["scores"][role], 2)
        vals = [t["slots"][i] for t in teams.values()]
        avg = round(sum(vals) / len(vals), 2) if vals else None
        top = round(leader["slots"][i], 2) if leader else None
        bench = sorted(((q["scores"][role], q) for q in pl if q["name"] not in starters and q["name"] not in unav),
                       key=lambda x: -x[0])[:3]
        backup = round(bench[0][0], 2) if bench else None
        diff = round(have - avg, 2) if avg is not None else None
        color = "green" if diff is not None and diff >= 1 else "red" if diff is not None and diff < -1 else "yellow"
        hole = backup is None or backup < have - 3 or (avg is not None and backup < avg - 1)
        coverage = "нет замены" if backup is None else "дыра" if hole else "покрыта"
        slots.append({"slot": i, "role": role, "xy": POS_XY[i], "name": p["name"], "age": p["age"], "score": have,
                      "best_role": p["best_role"], "best": p["best"], "out_of_position": p["best"] - have >= 1.5,
                      "league_avg": avg, "leader": top, "diff": diff, "color": color,
                      "style_fit": style_fit(p, role), "style_attrs": STYLE_ATTRS.get(role),
                      "backups": [{"name": q["name"], "score": round(s, 2), "style_fit": style_fit(q, role)} for s, q in bench],
                      "coverage": coverage, "unavailable": [n for n in unav]})
    out = {"date": gd, "formation": "4-4-2", "style": "открытый атакующий футбол",
           "leader": next((k for k, v in teams.items() if leader and v is leader), None),
           "xi_total": round(sum(s["score"] for s in slots), 1),
           "league_avg_total": round(sum(s["league_avg"] for s in slots if s["league_avg"]), 1),
           "leader_total": round(sum(s["leader"] for s in slots if s["leader"]), 1),
           "slots": slots, "unavailable": unav}
    __import__("safe_json").dump(out, DATA / "pitch.json")
    return out


if __name__ == "__main__":
    o = main()
    print(o["date"], "XI", o["xi_total"], "лига", o["league_avg_total"], "лидер", o["leader"], o["leader_total"])
    for s in o["slots"]:
        print(f"{s['role']:3} {s['name'][:22]:22} {s['score']:5} лига {s['league_avg']} лидер {s['leader']} "
              f"{s['color']:6} стиль {s['style_fit']} {s['coverage']} запас {[b['name'].split()[-1] + ' ' + str(b['score']) for b in s['backups']]}")
