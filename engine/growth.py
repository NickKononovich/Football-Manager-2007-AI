"""Растёт ли клуб к глобальной цели (Лига чемпионов, сильнейший клуб; растёт и белорусская лига). Пользователь 17.12.2026. Запись делает сам прогон при каждом обновлении → data/growth.json {дата: показатели}; без экранов.
  python growth.py        — таблица: сейчас, месяц назад, начало карьеры"""
import datetime
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "fmhook"), str(HERE.parent / "auto")]
DATA = HERE.parent / "data"
OUT = DATA / "growth.json"
WORLD_DAYS = 7
NAMES = [("place", "место в лиге"), ("points_game", "очков за матч"), ("power", "сила 11 лучших (уровень)"), ("top_pa", "потолок 11 лучших"), ("young_core", "молодых (≤21), кто дорастёт до основы"), ("young_best", "лучший потолок молодого"),
         ("rep", "репутация клуба"), ("balance", "деньги, $"), ("base", "база взрослых"), ("youth", "база молодёжи"), ("seats", "мест на стадионе"),
         ("staff", "сотрудников"), ("league", "рейтинг лиги Беларуси"), ("league_rep", "репутация клубов лиги"), ("league_base", "базы клубов лиги"),
         ("league_power", "сила лиги (уровень 11 лучших)"), ("league_rivals", "сила лиги без нас"), ("league_world", "место лиги в мире по силе")]


def _read(name):
    return json.load(open(DATA / name, encoding="utf-8"))


def record():
    import fmmem as M
    import league_track as L
    import rating as R
    M.attach()
    gd, pl = R.squad(reserves=True)
    xi = [p for p in R.pick_442([{**p, "condition": 100.0, "sharp": 100.0, "injured": False} for p in pl])[0]]
    row = {"power": round(sum(p["ca"] for p in xi) / len(xi), 1), "top_pa": round(sum(max(p["pa"], p["ca"]) for p in xi) / len(xi), 1),
           "young": sum((p["age"] or 99) <= 21 and p["pa"] >= 100 for p in pl)}
    # 20.12.2026 (пользователь): молодые до 21, чей потолок не ниже нынешней силы
    # основы (дорастут до места в XI), и лучший потолок среди молодых
    young = [p for p in pl if (p["age"] or 99) <= 21]
    row["young_core"] = sum(p["pa"] >= row["power"] for p in young)
    row["young_best"] = max((p["pa"] for p in young), default=0)
    try:                                              # 19.12.2026 (пользователь): оценка игры, PERSON+0x24, £ → $
        import struct
        row["squad_value"] = round(sum(struct.unpack("<i", M.mem(p["ptr"] + 0x24, 4))[0] for p in pl) * 1.9)
    except Exception:
        pass
    try:
        t = _read("state.json")["table"]["rows"]
        us = next(i for i, r in enumerate(t) if r["club"] == "Baranovichi")
        if t[us]["p"]:                                # 19.12.2026: до первого тура место — алфавит (мы «первые»), не пишем
            row.update(place=us + 1, points_game=round(t[us]["pts"] / t[us]["p"], 2))
        # 19.12.2026 (пользователь): лига и сколько клубов над ней
        lg = _read("state.json")["game"].get("league") or ""
        row["division"] = "HIGHEST" if "Highest" in lg else "FIRST" if "First" in lg else lg
        if row["division"] == "HIGHEST":
            row["highest_size"] = len(t)
    except (OSError, KeyError, StopIteration, ValueError):
        pass
    s = L.snapshot()
    c = s["clubs"]
    our = next(v for k, v in c.items() if "Baranovichi" in k)
    best = sorted(c.values(), key=lambda v: -v["rep"])[:28]          # 18.02.2007: лига выросла до 30 клубов, два новичка «уронили» среднее
    avg = lambda f: round(sum(f(v) for v in best) / len(best), 1)
    row.update(rep=our["rep"], balance=round(our["balance"] * 1.9),
               club_value=round(our["balance"] * 1.9) + row.get("squad_value", 0),       # стоимость клуба = деньги + состав (стадион и базы игра не оценивает)
               base=our["base"], youth=our["youth"], seats=our["seats"], league=s["rating"],
               league_rep=avg(lambda v: v["rep"]), league_base=avg(lambda v: v["base"] + v["youth"]))
    book = _read("growth.json") if OUT.exists() else {}
    # 24.12.2026: персонал и сила лиги обходят всех людей мира (3 с из 3,8) — раз в WORLD_DAYS, между — прошлые числа
    day = datetime.date.fromisoformat
    last = max((d for d, r in book.items() if r.get("world_at") == d and 0 <= (day(gd) - day(d)).days < WORLD_DAYS), default=None)
    if last:
        row.update({k: v for k, v in book[last].items() if k not in row and (k == "staff" or k.startswith("league_"))}, world_at=last)
    else:
        row["world_at"] = gd
        try:
            import staff_special
            row["staff"] = len(staff_special.club_people())
        except Exception:
            pass
        try:                                              # 10.01.2012 (пользователь)
            row.update(__import__("league_power").now())
        except Exception as e:
            __import__("fmapi").log({"type": "alert", "text": "Сила лиги не посчитана", "detail": repr(e)[:150]})
    book[gd] = row
    json.dump(book, open(OUT, "w", encoding="utf-8"), ensure_ascii=False, indent=0)
    warn(book, gd)
    return row


def warn(book, gd):
    """Полгода без роста силы, репутации или денег при пустых вложениях → тревога в журнал (раз в месяц)."""
    import fmapi
    back = [d for d in book if 150 <= (datetime.date.fromisoformat(gd) - datetime.date.fromisoformat(d)).days <= 240]
    said = [d for d, r in book.items() if r.get("warned") and (datetime.date.fromisoformat(gd) - datetime.date.fromisoformat(d)).days < 30]
    if not back or said:
        return
    a, b = book[max(back)], book[gd]
    bad = [n for k, n in NAMES if k in ("power", "top_pa", "rep", "league_rep") and a.get(k) and b.get(k) and b[k] < a[k] * 0.98]
    if b["balance"] < 0 or len(bad) >= 2:
        b["warned"] = True
        json.dump(book, open(OUT, "w", encoding="utf-8"), ensure_ascii=False, indent=0)
        fmapi.log({"type": "alert", "text": "Рост к цели остановился", "detail": "за полгода упали: " + ", ".join(bad) + f"; на счету ${b['balance']:,}"})


def table():
    book = _read("growth.json")
    days = sorted(book)
    now = days[-1]
    ago = [d for d in days if (datetime.date.fromisoformat(now) - datetime.date.fromisoformat(d)).days >= 28]
    cols = [days[0]] + ([ago[-1]] if ago and ago[-1] != days[0] else []) + ([now] if now != days[0] else [])
    out = [f"{'показатель':28}" + "".join(f"{d:>13}" for d in cols)]
    for k, n in NAMES:
        out.append(f"{n:28}" + "".join(f"{book[d].get(k) if book[d].get(k) is not None else '—':>13}" for d in cols))
    return "\n".join(out)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    if sys.argv[1:2] == ["record"]:
        print(record())
    print(table())
