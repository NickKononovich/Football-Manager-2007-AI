"""Расписание сезона для вкладки пульта «Расписание» (пользователь 22.12.2026).

Сыгранные — data/match_live/<дата>.json (турнир, дома/в гостях, соперник) + счёт из data/matches.jsonl (табло); будущие — календарь
из памяти игры (fixtures.fixtures(), только чтение). Сезон — календарный год (чемпионат Беларуси весна–осень).
→ data/schedule.json {"date": сегодня, "season": год, "matches": [{date, comp, home, opponent, score, result, played}]}.
  python -I schedule.py — собрать и показать
"""
import glob
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "fmhook"), str(HERE.parent / "auto")]

DATA = HERE.parent / "data"
OUT = DATA / "schedule.json"
US = "Baranovichi"


def _boards(year):
    out = {}
    with open(DATA / "matches.jsonl", encoding="utf-8") as f:
        for ln in f:
            if not ln.startswith(f'{{"date": "{year}'):
                continue
            try:
                d = json.loads(ln)
            except ValueError:
                continue
            if d.get("board"):
                out[d["date"]] = d["board"]
    return out


def compute():
    """22.12.2026 (пользователь): пульт считает расписание сам при каждом запросе —
    только из файлов, которые прогон обновляет каждый день и после каждого матча (match_live, matches.jsonl, fixtures.json),
    без памяти игры и без ожидания ежедневной задачи."""
    fxd = json.load(open(DATA / "fixtures.json", encoding="utf-8"))
    return _rows(fxd["date"], fxd["fixtures"])


def build():
    import export_state as E
    import fixtures as F
    import fmmem as M
    out = _rows(E.fm_date_to_iso(M.u32(E.CURRENT_DATE)), F.fixtures())
    __import__("safe_json").dump(out, OUT)
    return len(out["matches"])


def _rows(today, fixtures):
    year = today[:4]
    boards = _boards(year)
    rows = []
    for p in sorted(glob.glob(str(DATA / "match_live" / f"{year}-??-??.json"))):
        try:
            d = json.load(open(p, encoding="utf-8"))
        except (OSError, ValueError):
            continue
        home = d.get("us", 0) == 0
        opp = d.get("away") if home else d.get("home")
        b = boards.get(d["date"])
        score = result = None
        if b and US in (b[0], b[1]):
            gf, ga = (b[2], b[3]) if b[0] == US else (b[3], b[2])
            score, result = f"{gf}:{ga}", "W" if gf > ga else "D" if gf == ga else "L"
        rows.append({"date": d["date"], "comp": d.get("comp"), "home": home, "opponent": opp, "score": score,
                     "result": result, "played": True})
    seen = {r["date"] for r in rows}
    last = max(seen) if seen else ""
    for f in fixtures:                            # сыгранный сегодня матч в календаре ещё со счётом — его уже взяли из match_live
        if f["date"][:4] != year or f["date"] in seen or f["date"] <= last:
            continue
        rows.append({"date": f["date"], "comp": f["comp"], "home": f["home"], "opponent": f["opponent"], "score": None,
                     "result": None, "played": False, "first_leg": f.get("first_leg")})
    rows.sort(key=lambda r: r["date"])
    return {"date": today, "season": int(year), "matches": rows}


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    __import__("fmmem").attach()
    print(build(), "матчей")
    for r in json.load(open(OUT, encoding="utf-8"))["matches"]:
        print(r["date"], r["comp"], "дома" if r["home"] else "в гостях", r["opponent"], r["score"] or "—")
