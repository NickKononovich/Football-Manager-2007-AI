"""Как играет дубль (пользователь 16.12): матчи, счёт, кто выходит и с какой оценкой.
  python reserve_team.py → data/reserve_team.json; только чтение памяти

У дубля свой турнир, матч раз в неделю (RESULT — сыгранные, FIXTURE — впереди; TEAM дубля = CLUB+0x68 [1])."""
import datetime
import json
import struct
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "fmhook")]
import export_state as E     # noqa: E402
import fixtures as F         # noqa: E402
import fmmem as M            # noqa: E402
import rating as R           # noqa: E402

OUT = HERE.parent / "data" / "reserve_team.json"


def build():
    M.attach()
    club = E.find_club("FC Baranovichi")
    team = struct.unpack("<2I", M.mem(M.u32(club + 0x68), 8))[1]
    gd = E.fm_date_to_iso(M.u32(E.CURRENT_DATE))
    year = gd[:4]
    games = {}
    for cls in ("RESULT", "FIXTURE"):
        for o in M.steady(cls, limit=300000)[0]:
            b = M.try_mem(o, 0x90)
            if not b:
                continue
            h, a = struct.unpack_from("<I", b, 0x1C)[0], struct.unpack_from("<I", b, 0x28)[0]
            if team not in (h, a):
                continue
            if cls == "RESULT":
                d, g = E.fm_date_to_iso(struct.unpack_from("<I", b, 0x3C)[0]), (b[0x88], b[0x8E])
                if max(g) > 20:
                    continue
            else:
                day, y = struct.unpack_from("<2H", b, 0x3C)
                d, g = (datetime.date(y, 1, 1) + datetime.timedelta(days=day)).isoformat(), None
            if d and d[:4] == year and (d not in games or g):
                games[d] = {"date": d, "opponent": F.team_name(a if h == team else h), "home": h == team, "score": (f"{g[0]}:{g[1]}" if h == team else f"{g[1]}:{g[0]}") if g else None}
    played = [games[d] for d in sorted(games) if games[d]["score"]]
    ahead = [games[d] for d in sorted(games) if not games[d]["score"] and d >= gd]
    _, pl = R.squad(mode="fast", reserves=True)
    rows = []
    for p in pl:
        s = p.get("season") or {}
        n = (s.get("starts") or 0) + (s.get("subs") or 0)
        if p["team"] == 1 and (n or p["ca"] >= 45):
            rows.append({"name": p["name"], "age": p["age"], "role": p["best_role"], "ca": p["ca"], "pa": p["pa"], "games": n, "goals": s.get("goals") or 0, "rating": s.get("avg_rating"),
                         "condition": round(p["condition"]), "injured": p["injured"]})
    rows.sort(key=lambda r: (-(r["rating"] or 0) if r["games"] >= 2 else 0, -r["games"], -r["ca"]))
    res = {"date": gd, "played": played, "next": ahead[:3], "players": rows}
    __import__("safe_json").dump(res, OUT)
    return res


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    r = build()
    print(r["date"], [(g["date"][5:], "дома" if g["home"] else "в гостях", g["opponent"], g["score"]) for g in r["played"]], "| дальше:", [(g["date"][5:], g["opponent"]) for g in r["next"]])
    for p in r["players"][:22]:
        print(f"{p['name']:24}{p['age']} {p['role']:4}{p['ca']}/{p['pa']} игр {p['games']} голов {p['goals']} средняя {p['rating']}")
