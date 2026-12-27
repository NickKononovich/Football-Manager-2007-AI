"""Обзор сезона — все матчи, их разборы и повторяющиеся проблемы. Детерминированно, без ИИ.

  python -I season_review.py     → data/season_review.json (+ журнал)

Источники: data/matches.jsonl (отчёты: счёт, оценки, голы), data/analyses.jsonl (разборы: сила, хорошо/плохо/улучшить).
Вывод:
  итоги     — В/Н/П, мячи, очки, отдельно лига (с 15.04.2006) и товарищеские
  ожидание  — результат против силы составов (фаворит/равные/аутсайдер): играем выше или ниже своей силы
  игроки    — средняя оценка, голы, число матчей; кто стабильно проваливается
  проблемы  — какие пункты «плохо/улучшить» повторяются из матча в матч (по типу) → приоритеты
"""
import collections
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "fmhook"))
import fmapi  # noqa: E402

DATA = HERE.parent / "data"
OUR = "Baranovichi"
LEAGUE_START = "2006-04-15"

ISSUE_TYPES = [   # (тип, регулярка по тексту пункта «плохо»/«улучшить»)
    ("соперник сильнее по составу", r"соперник сильнее"),
    ("игроки вне позиции", r"играл [A-Z]+ \(|вне позиции"),
    ("мало запасных", r"запасных|скамейке"),
    ("недоступные (травмы/дисквалификации/заявка)", r"недоступны"),
    ("низкая точность передач", r"точность передач"),
    ("усталость без замены", r"кондици"),
    ("много пропускаем", r"пропущено"),
    ("не забиваем", r"ни одного гола|атака:"),
    ("провалы игроков (оценка ≤5)", r"провал|оценка [1-5] "),
    ("сбой тактики/движка", r"тактика не|ошибки движка"),
]


def load(path):
    p = DATA / path
    if not p.exists():
        return []
    out = []
    for line in open(p, encoding="utf-8"):
        try:
            out.append(json.loads(line))
        except Exception:
            pass
    return out


def result_of(board):
    home, away, hg, ag = board[0], board[1], int(board[2]), int(board[3])
    gf, ga = (hg, ag) if home == OUR else (ag, hg)
    return gf, ga, (away if home == OUR else home), home == OUR


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    reports = {r["date"]: r for r in load("matches.jsonl") if r.get("board")}
    for e in load("events.jsonl"):                    # результат есть всегда, даже если отчёт с оценками не собрался
        mo = re.match(r"Матч окончен: (.+) (\d+):(\d+) (.+)$", e.get("text", ""))
        if e.get("type") == "result" and mo and e.get("game_date") and e["game_date"] not in reports:
            reports[e["game_date"]] = {"date": e["game_date"], "players": [],
                                       "board": [mo.group(1), mo.group(4), int(mo.group(2)), int(mo.group(3))]}
    analyses = {}
    for a in load("analyses.jsonl"):
        analyses[a["date"]] = a                       # последний разбор матча побеждает
    # 15.12: матчи из веток, отменённых перезагрузкой сейва: дата позже текущей даты игры — не в счёт
    # (для одной даты побеждает последняя запись). Текущая дата — из diagnosis.json (таблица лиги из памяти).
    diag = json.load(open(DATA / "diagnosis.json", encoding="utf-8")) if (DATA / "diagnosis.json").exists() else {}
    now = diag.get("date") or "9999-12-31"
    # 16.03.2008: «лига 43-14-14 за 71 матч» до первого тура — считались все годы, кубок и товарищеские. Сезон — календарный год, турнир — из памяти игры
    if now < "9999":
        reports = {d: r for d, r in reports.items() if d[:4] == now[:4]}
        analyses = {d: a for d, a in analyses.items() if d[:4] == now[:4]}
    try:
        import results
        in_league = {r["date"] for r in results.results() if "Baranovichi" in (r["home"], r["away"]) and r["comp"] in ("BLR_FIRST", "BLR_HIGHEST")}
        cups = {t["date"] for t in json.load(open(DATA / "cup_ties.json", encoding="utf-8")) if isinstance(t, dict)}
    except Exception:
        in_league, cups = None, set()
    kind = lambda d: ("лига" if d >= LEAGUE_START else "товарищеский") if in_league is None else "лига" if d in in_league else "кубок" if d in cups else "товарищеский"
    dates = sorted(d for d in set(reports) | set(analyses) if d <= now)
    matches = []
    for d in dates:
        rep, an = reports.get(d), analyses.get(d)
        board = (rep or {}).get("board") or None
        if not board and an:
            gf, ga = map(int, an["score"].split(":"))
            opp, home = an["opponent"], an["home"]
        elif board:
            gf, ga, opp, home = result_of(board)
        else:
            continue
        res = "В" if gf > ga else "Н" if gf == ga else "П"
        matches.append({"date": d, "kind": kind(d), "opponent": opp,
                        "home": home, "score": f"{gf}:{ga}", "res": res, "gf": gf, "ga": ga,
                        "expectation": (an or {}).get("strength", {}).get("expectation"),
                        "our_avg": (an or {}).get("strength", {}).get("our_avg"),
                        "opp_avg": (an or {}).get("strength", {}).get("opp_avg"),
                        "players": (rep or {}).get("players", []),
                        "good": (an or {}).get("good", []), "bad": (an or {}).get("bad", []),
                        "improve": (an or {}).get("improve", []), "team_stats": (an or {}).get("team_stats")})

    def totals(ms):
        w = sum(m["res"] == "В" for m in ms)
        dr = sum(m["res"] == "Н" for m in ms)
        lo = sum(m["res"] == "П" for m in ms)
        return {"games": len(ms), "w": w, "d": dr, "l": lo, "gf": sum(m["gf"] for m in ms),
                "ga": sum(m["ga"] for m in ms), "points": 3 * w + dr,
                "ppg": round((3 * w + dr) / len(ms), 2) if ms else None}

    league = [m for m in matches if m["kind"] == "лига"]
    vs = collections.defaultdict(list)
    for m in league:
        vs[m["expectation"] or "неизвестно"].append(m["res"])

    form = collections.defaultdict(lambda: {"games": 0, "rsum": 0, "goals": 0, "poor": 0})
    for m in league:
        for p in m["players"]:
            f = form[p["name"]]
            f["games"] += 1
            f["rsum"] += p["rating"]
            f["goals"] += p.get("goals", 0)
            f["poor"] += p["rating"] <= 5
    players = sorted(({"name": n, "games": f["games"], "avg": round(f["rsum"] / f["games"], 2), "goals": f["goals"],
                       "poor": f["poor"]} for n, f in form.items()), key=lambda x: -x["avg"])

    issues = collections.Counter()
    examples = {}
    for m in league:
        seen = set()
        for text in m["bad"] + m["improve"]:
            for name, rx in ISSUE_TYPES:
                if re.search(rx, text) and name not in seen:
                    seen.add(name)
                    issues[name] += 1
                    examples.setdefault(name, text)
    n_an = sum(1 for m in league if m["bad"] or m["improve"])
    recurring = [{"issue": k, "matches": v, "of": n_an, "example": examples[k]} for k, v in issues.most_common()]

    me = diag.get("me") or {}
    lg_tot = totals(league)
    if me.get("p"):                                   # итог лиги — из таблицы игры (истина), не из журналов
        lg_tot = {"games": me["p"], "w": me["w"], "d": me["d"], "l": me["l"], "gf": me["gf"], "ga": me["ga"],
                  "points": me["pts"], "ppg": round(me["pts"] / me["p"], 2), "source": "таблица лиги", "pos": me.get("pos")}
    out = {"league": lg_tot, "friendly": totals([m for m in matches if m["kind"] == "товарищеский"]), "cup": totals([m for m in matches if m["kind"] == "кубок"]),
           "vs_expectation": {k: collections.Counter(v) for k, v in vs.items()},
           "players": players, "recurring": recurring, "matches": matches}
    __import__("safe_json").dump(out, DATA / "season_review.json")
    lg = out["league"]
    if not lg["games"]:
        return out
    fmapi.log({"type": "review", "text": f"Обзор сезона: лига {lg['w']}-{lg['d']}-{lg['l']}, мячи {lg['gf']}:{lg['ga']}, "
                                          f"очков {lg['points']} за {lg['games']} матчей",
               "detail": "повторяется: " + "; ".join(f"{r['issue']} ({r['matches']}/{r['of']})" for r in recurring[:5])})
    return out


if __name__ == "__main__":
    o = main()
    print("лига", o["league"], "товарищеские", o["friendly"])
    print("против силы:", {k: dict(v) for k, v in o["vs_expectation"].items()})
    for r in o["recurring"]:
        print(f"  {r['issue']}: {r['matches']}/{r['of']}")
    for m in o["matches"]:
        print(m["date"], m["kind"], ("дома" if m["home"] else "в гостях"), m["opponent"], m["score"], m["expectation"])
