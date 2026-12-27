"""Разведка соперника до матча (пользователь 12.11.2006).
  python opp_scout.py "Kommunalnik Slonim"   → data/opp_scout.json

Кто выйдет: самые игравшие в лиге на своих позициях (матчи сезона), уровень — при равенстве. Опасность = голы и передачи за матч, средняя оценка,
уровень относительно состава. Край опасен, если его игроки дают заметно больше, чем другой край."""
import json
import struct
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "fmhook"), str(HERE.parent / "auto")]
import export_state as E     # noqa: E402
import fmmem as M            # noqa: E402
import rating as R           # noqa: E402

DATA = HERE.parent / "data"
ATTACK = {"FC": 1.0, "ML": 0.8, "MR": 0.8, "MC": 0.7}


def squad(short):
    import opponent
    team = opponent.any_team(short)               # основа из таблицы лиги; match_analysis._main_team у Слонима давал резерв (12.11)
    if not team:
        return []
    gd, out = E.fm_date_to_iso(M.u32(E.CURRENT_DATE)), []
    for ptr in M.team_players(team):
        try:
            p = E.read_player(ptr, gd)
            p["ca"] = struct.unpack("<h", M.mem(ptr + 0x14, 2))[0]
            p["season"] = R.season_stats(ptr) or {}
        except Exception:
            continue
        p["uid"] = struct.unpack("<i", M.mem(ptr + 0xEC, 4))[0]
        out.append(p)
    return out


def games(p):
    return (p["season"].get("league") or {}).get("games") or 0


def eleven(pl):
    """Вероятный состав 4-4-2: позиция родная, чаще играл — вероятнее выйдет."""
    import formation
    val = [[(games(p) + p["ca"] / 25) * R.familiarity(p["position_raw"], r) for p in pl] for r in R.SLOTS_442]
    a = formation.hungarian([[-x for x in row] for row in val])
    return [(R.SLOTS_442[k], pl[a[k]]) for k in range(11)]


def report(short, actual=None):
    """actual — uid одиннадцати из заявки (место → uid): перед свистком она уже известна, гадать не нужно (17.06.2007, Шахтёр)."""
    pl = squad(short)
    if len(pl) < 11:
        return None
    by = {p["uid"]: p for p in pl}
    if actual and sum(u in by for u in actual.values()) >= 10:
        xi = [(R.SLOTS_442[k], by[u]) for k, u in sorted(actual.items()) if u in by]
    else:
        xi = eleven(pl)
    mid = sorted(p["ca"] for _, p in xi)[5]
    rows = []
    for k, (role, p) in enumerate(xi):
        s, g = p["season"], max(1, games(p))
        goals, avg = (s.get("league") or {}).get("goals") or 0, (s.get("league") or {}).get("avg") or 0
        danger = 10 * goals / max(g, 5) + max(0, avg - 6.8) * 3 + max(0, p["ca"] - mid) / (10 if games(p) >= 5 else 4) + ATTACK.get(role, 0)      # начало сезона: игр нет — верим уровню
        h = p.get("hidden") or {}
        rows.append({"slot": k, "role": role, "name": p["name"], "uid": p["uid"], "ca": p["ca"], "games": round(g, 1), "goals": goals,
                     "avg": avg, "left": h.get("LeftFoot"), "right": h.get("RightFoot"), "danger": round(danger, 1),
                     "pace": p["attrs"].get("Pace") or 0, "jump": p["attrs"].get("Jumping") or 0})
    side = {n: round(sum(r["danger"] for r in rows if r["role"] in roles), 1) for n, roles in
            (("их левый край", ("DL", "ML")), ("их правый край", ("DR", "MR")), ("центр", ("MC",)), ("нападение", ("FC",)))}
    top = sorted((r for r in rows if r["role"] in ATTACK), key=lambda r: -r["danger"])[:3]
    out = {"club": short, "xi": rows, "zones": side, "top": [r["name"] for r in top],
           "text": f"опаснее всех {', '.join(f'''{r['name']} ({r['role']}, голов {r['goals']}, ср. {r['avg']})''' for r in top)}; "
                   + ", ".join(f"{k} {v}" for k, v in side.items())}
    __import__("safe_json").dump(out, DATA / "opp_scout.json")
    return out


def orders(r):
    """{uid: (флаги, имя, что, почему)} — до трёх опасных; флаги — auto/tactics.OPP (слабая нога 0x200, прессинг 8, опека 2)."""
    out = {}
    # 17.06.2007 (Шахтёр 1:2): Коваленок был четвёртым по опасности, остался без указания и забил, и отдал → оба форварда всегда, потом двое самых опасных из остальных
    for x in sorted((x for x in r["xi"] if x["role"] in ATTACK), key=lambda x: (x["role"] != "FC", -x["danger"]))[:4]:
        flags, what = 0, []
        if x["left"] is not None and x["right"] is not None and min(x["left"], x["right"]) <= 10:
            flags, what = flags | 0x200, what + ["на слабую ногу"]
        if x["danger"] >= 3 or x["role"] == "FC" and x.get("pace", 0) >= 16:
            flags, what = flags | 8, what + ["прессинг"]
        if x["role"] == "FC" and (x["danger"] >= 5 or x.get("jump", 0) >= 14):             # высокий форвард выиграл 11 верховых из 13
            flags, what = flags | 2, what + ["плотная опека"]
        if flags & (8 | 2):                           # 18.12.2026: прессинг и опека — с мягким отбором (tackle_easy 0x20): прямые красные 36–39′
            flags, what = flags | 0x20, what + ["мягкий отбор"]
        if flags:
            out[x["uid"]] = (flags, x["name"], ", ".join(what), f"{x['role']}: голов {x['goals']} за {x['games']:.0f} игр, средняя {x['avg']}")
    return out


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    r = report(sys.argv[1] if len(sys.argv) > 1 else "Kommunalnik Slonim")
    for x in r["xi"]:
        print(f"{x['role']:3} {x['name']:24} ур {x['ca']:3} игр {x['games']:5} голов {x['goals']:2} ср. {x['avg']} ноги {x['left']}/{x['right']} опасность {x['danger']}")
    print(r["text"])
