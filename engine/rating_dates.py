"""Когда обновляются рейтинги (пользователь 21.12.2026) — только из файлов прогона.
Рейтинг страны, её лиг и кубков — раз в год, в первый игровой день с 1 июля (league_rating.apply, мод M1). Сумма очков УЕФА за 5 сезонов —
15 июня, когда игра закрывает сезон (EUR_SEEDING). Очки текущего сезона — каждый игровой день. Таблица — работа «Рейтинги стран»."""
import datetime
import json
from pathlib import Path

DATA = Path(__file__).resolve().parent.parent / "data"
RATING_DAY, UEFA_DAY = (7, 1), (6, 15)


def _read(name):
    try:
        return json.load(open(DATA / name, encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def when(today=None, log=None, jobs=None):
    """{today, rating: {next, days}, uefa: {next, days}, table, last: {date, countries, home}}; пусто, пока нет даты игры."""
    today = today or _read("uefa_live.json").get("date")
    if not today:
        return {}
    d = datetime.date.fromisoformat(today)
    years = {y: r for y, r in ((log if log is not None else _read("league_rating.json")).get("years") or {}).items() if r["date"] <= today}
    mark = datetime.date(d.year, *RATING_DAY)
    if str(d.year) in years:                          # в этом году уже сдвинули
        mark = datetime.date(d.year + 1, *RATING_DAY)
    mark = max(mark, d)                               # 1 июля прошло, а работа ещё не отработала — ближайший день
    uefa = datetime.date(d.year, *UEFA_DAY)
    if uefa < d:
        uefa = datetime.date(d.year + 1, *UEFA_DAY)
    out = {"today": today, "rating": {"next": str(mark), "days": (mark - d).days}, "uefa": {"next": str(uefa), "days": (uefa - d).days},
           "table": (jobs if jobs is not None else _read("job_last.json")).get("Рейтинги стран"), "last": None}
    done = [r for _, r in sorted(years.items()) if "note" not in r]
    if done:
        ch = [c for c in done[-1]["changes"] if ": " not in c]       # «Belarus 5→6» — страна; «Belarus: Belarusian Cup 4→5» — лига или кубок
        out["last"] = {"date": done[-1]["date"], "countries": len(ch), "home": next((c.split(" ", 1)[1] for c in ch if c.startswith("Belarus ")), None)}
    return out


if __name__ == "__main__":
    base = {"years": {"2005": {"date": "2006-03-06", "changes": [], "note": "точка отсчёта"}}}
    moved = {"years": {**base["years"], "2006": {"date": "2006-07-02", "changes": ["Belarus 5→6", "Poland 9→8", "Belarus: Belarusian Cup 4→5"]}}}
    a = when("2006-05-13", base, {})
    assert a["rating"] == {"next": "2006-07-01", "days": 49} and a["uefa"] == {"next": "2006-06-15", "days": 33} and a["last"] is None
    assert when("2006-07-01", base, {})["rating"]["days"] == 0
    b = when("2006-07-05", moved, {})
    assert b["rating"]["next"] == "2007-07-01" and b["uefa"]["next"] == "2007-06-15" and b["last"] == {"date": "2006-07-02", "countries": 2, "home": "5→6"}
    assert when("2007-02-01", moved, {})["rating"]["next"] == "2007-07-01"
    print("ok")
