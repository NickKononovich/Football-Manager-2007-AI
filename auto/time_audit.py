"""Аудит времени (пользователь 17.12.2026).
Считает по журналу событий, на что ушло реальное время на один игровой день, и сравнивает с прошлым аудитом. Без ИИ и без игры.
  python time_audit.py [часов]   — таблица;  run() — раз в 14 игровых дней из прогона → data/time_audit.json, тревога, если стало хуже"""
import collections
import datetime
import json
import sys
from pathlib import Path

DATA = Path(__file__).resolve().parent.parent / "data"
OUT = DATA / "time_audit.json"
EVERY, WORSE, SLOW_JOB = 14, 1.3, 20          # игровых дней между аудитами; во сколько раз хуже — тревога; с на работу — медленная
iso = datetime.datetime.fromisoformat


def load(since):
    with open(DATA / "events.jsonl", encoding="utf-8") as f:
        return [e for e in map(json.loads, f.readlines()[-20000:]) if e["ts"] >= since]


def split(ev):
    """Секунды по видам: матч, подготовка, ход игры (Continue), сохранения, работы клуба, паузы и остановки."""
    t, mode, matches = collections.Counter(), "работы клуба", 0
    for a, b in zip(ev, ev[1:]):
        dt, x = (iso(b["ts"]) - iso(a["ts"])).total_seconds(), a["text"]
        if x.startswith("Состав на матч") or x == "Go To Match":
            mode = "подготовка к матчу"
        elif x.startswith("Матч: старт"):
            mode, matches = "матч", matches + 1
        elif x.startswith("Матч окончен"):
            mode = "работы клуба"
        if x.startswith("Пауза") or "Прогон прервался" in x or dt > 420:
            k = "паузы и остановки"
        elif x == "Continue" and mode != "матч":
            k, mode = "ход игры (Continue)", "работы клуба"
        elif x.startswith("Сохранение игры"):
            k = "сохранения"
        else:
            k = mode
        t[k] += dt
    return t, matches


def report(since):
    ev = load(since)
    days = [iso(e["game_date"]).date() for e in ev if e.get("game_date")]
    if len(ev) < 2 or not days:
        return None
    t, n = split(ev)
    span = max(1, (max(days) - min(days)).days)
    jobs = collections.defaultdict(list)
    first = str(min(days))
    for line in open(DATA / "job_times.jsonl", encoding="utf-8"):
        r = json.loads(line)
        if r["date"] >= first:
            jobs[r["job"]].append(r["sec"])
    work = sum(v for k, v in t.items() if k != "паузы и остановки")
    return {"from": first, "to": str(max(days)), "days": span, "matches": n, "sec_per_day": round(work / span, 1), "sec_per_match": round(t["матч"] / n) if n else None,
            "split": {k: round(v) for k, v in t.most_common()}, "slow_jobs": sorted(((j, round(sum(v)), len(v), round(sum(v) / len(v), 1)) for j, v in jobs.items()), key=lambda x: -x[1])[:8]}


def text(r):
    tot = sum(r["split"].values()) or 1
    return (f"{r['from']} → {r['to']}: {r['sec_per_day']} с на игровой день, матч {r['sec_per_match']} с; "
            + ", ".join(f"{k} {v / tot:.0%}" for k, v in r["split"].items()) + " | работы: " + ", ".join(f"{j} {s} с (по {a})" for j, s, n, a in r["slow_jobs"][:5]))


MATCH_SD = 43          # с: разброс длины одного матча (60 матчей, 22.12.2026) — голы и остановки


def match_base(book):
    """Обычная длина матча — средняя по всей книге. 22.12.2026: сравнивали с прошлой записью, а в ней один матч — тревога «202 → 267 с» была
    случайностью; настоящее замедление (205 → 255 с за сутки) при этом не замечали: каждый шаг был маленьким."""
    v = [(x["sec_per_match"], x["matches"]) for x in book if x.get("sec_per_match") and x.get("matches")]
    n = sum(k for _, k in v)
    return sum(s * k for s, k in v) / n if n >= 5 else None


def run():
    import fmapi
    book = json.load(open(OUT, encoding="utf-8")) if OUT.exists() else []
    ev = load("")[-1:]
    today = ev[0]["game_date"]
    if book and 0 <= (iso(today) - iso(book[-1]["to"])).days < EVERY:
        return None
    r = report(book[-1]["at"] if book else (datetime.datetime.now() - datetime.timedelta(hours=1)).isoformat())
    if not r or r["days"] < 3:
        return None
    r["at"] = datetime.datetime.now().isoformat(timespec="seconds")
    was = book[-1] if book else None
    worse = []
    base = match_base(book)
    if base and r["sec_per_match"] and r["sec_per_match"] > 1.1 * base + 2 * MATCH_SD / max(1, r["matches"]) ** 0.5:
        worse.append(f"матч {base:.0f} → {r['sec_per_match']} с")
    if was and r["sec_per_day"] > WORSE * was["sec_per_day"] and r["matches"] / r["days"] <= 1.2 * was["matches"] / was["days"]:
        worse.append(f"игровой день {was['sec_per_day']} → {r['sec_per_day']} с")
    worse += [f"«{j}» по {a} с, {n} раз" for j, s, n, a in r["slow_jobs"] if a > SLOW_JOB and n >= 3]
    fmapi.log({"type": "alert" if worse else "review", "text": "Аудит времени: " + ("медленно — " + "; ".join(worse) if worse else "в норме"), "detail": text(r)[:700]})
    json.dump((book + [r])[-60:], open(OUT, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    return r


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    h = float(sys.argv[1]) if len(sys.argv) > 1 else 1
    r = report((datetime.datetime.now() - datetime.timedelta(hours=h)).isoformat())
    print(text(r) if r else "мало данных")
