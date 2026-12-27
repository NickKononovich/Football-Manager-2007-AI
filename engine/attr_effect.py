"""Как качества игрока влияют на его оценку за матч — измерение по самой игре (пользователь 16.12).
  python attr_effect.py → data/attr_effect.json

Берём всех футболистов мира, сыгравших от GAMES матчей в этом сезоне: средняя оценка и голы за матч. Игроки разных клубов несравнимы напрямую
(сильный клуб поднимает оценки всем), поэтому сравниваем каждого с партнёрами по команде той же линии: на сколько он лучше их по качеству — на сколько выше оценка.
Итог: прибавка оценки на +5 пунктов качества. Это связь в данных, а не строка из кода движка матча.
Оценка слепа к скорости у ВСЕХ ролей (и у форвардов, и у фланга), хотя движок её считает (0xA66610, 0xA922D0) → ноль здесь ≠ «навык не нужен»."""
import json
import struct
import sys
from collections import defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "fmhook")]
import fmmem as M            # noqa: E402
import rating as R           # noqa: E402
import scout as SC           # noqa: E402

OUT = HERE.parent / "data" / "attr_effect.json"
GAMES, LINES = 12, {"GK": "вратарь", "DC": "центральный защитник", "DR": "крайний защитник", "DL": "крайний защитник", "DMC": "центр поля", "MC": "центр поля", "AMC": "центр поля",
                    "MR": "фланг", "ML": "фланг", "FC": "нападение"}                      # 16.12: центральные и крайние защитники порознь — вместе скорость «пропадала»


def collect():
    gd = R.ES.fm_date_to_iso(M.u32(R.ES.CURRENT_DATE))
    out = []
    for pv in SC.all_players():
        team = M.u32(pv + 0x38)                               # клуб/команда; нет — свободный агент
        ca = struct.unpack("<h", M.mem(pv + 0x14, 2))[0]
        if not team or ca < 40:
            continue
        try:
            s = R.season_stats(pv)
        except Exception:
            continue
        g = (s.get("starts") or 0) + (s.get("subs") or 0) if s else 0
        if g < GAMES or not s.get("avg_rating"):
            continue
        try:
            p = R.ES.read_player(pv, gd)
        except Exception:
            continue
        role = max(R.ROLE_POS, key=lambda r: R.familiarity(p["position_raw"], r))
        out.append({"team": team, "line": LINES.get(role, "центр поля"), "avg": s["avg_rating"], "goals": (s.get("goals") or 0) / g, "attrs": p["attrs"], "ca": ca})
    return gd, out


def effect(rows, key, what):
    """Наклон what по качеству key внутри одной команды и линии."""
    g = defaultdict(list)
    for r in rows:
        g[(r["team"], r["line"])].append(r)
    sxy = sxx = syy = n = 0.0
    for rs in g.values():
        if len(rs) < 2:
            continue
        mx, my = sum(r["attrs"].get(key, 0) for r in rs) / len(rs), sum(r[what] for r in rs) / len(rs)
        for r in rs:
            dx, dy = r["attrs"].get(key, 0) - mx, r[what] - my
            sxy, sxx, syy, n = sxy + dx * dy, sxx + dx * dx, syy + dy * dy, n + 1
    if n < 60 or not sxx or not syy:
        return None
    b, c = sxy / sxx, sxy / (sxx * syy) ** 0.5
    return {"per5": round(5 * b, 3), "corr": round(c, 3), "n": int(n), "sure": abs(c) > 2.6 / n ** 0.5}


def build():
    M.attach()
    gd, rows = collect()
    res = {"date": gd, "players": len(rows), "lines": {}}
    keys = sorted({k for r in rows[:50] for k in r["attrs"]})
    for line in dict.fromkeys(LINES.values()):
        rs = [r for r in rows if r["line"] == line]
        e = {k: effect(rs, k, "avg") for k in keys}
        res["lines"][line] = {"n": len(rs), "all": {k: v for k, v in e.items() if v}, "rating": sorted(([k, v] for k, v in e.items() if v and v["sure"]), key=lambda x: -x[1]["corr"])}
        if line == "нападение":
            e = {k: effect(rs, k, "goals") for k in keys}
            res["lines"][line]["goals"] = sorted(([k, v] for k, v in e.items() if v and v["sure"]), key=lambda x: -x[1]["corr"])
    __import__("safe_json").dump(res, OUT)
    return res


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    r = build()
    print(r["date"], "игроков", r["players"])
    for k, v in r["lines"].items():
        print(k, v["n"], "ОЦЕНКА:", ", ".join(f"{a} {e['per5']:+.2f}({e['corr']:+.2f})" for a, e in v["rating"][:12]), "| минусы:", ", ".join(f"{a} {e['per5']:+.2f}" for a, e in v["rating"][-4:] if e["corr"] < 0))
        if v.get("goals"):
            print("   ГОЛЫ за матч:", ", ".join(f"{a} {e['per5']:+.3f}({e['corr']:+.2f})" for a, e in v["goals"][:10]))
