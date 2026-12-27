"""Растёт ли лига: снимок всех белорусских клубов раз в ~полгода и сравнение (пользователь 15.12). Игру только читает.

  python league_track.py        — сделать снимок (если прошлый старше EVERY дней) и показать изменения с первого
  python league_track.py show   — только показать

Снимок: репутация, статус (1 — профи, 2 — полупрофи), баланс, спонсор, базы, стадион, спрос → data/league_track.json."""
import datetime
import json
import struct
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "fmhook")]
import export_state as E  # noqa: E402
import fmmem as M  # noqa: E402
import league_rating as L  # noqa: E402
import mod_m2 as S  # noqa: E402

PATH = HERE.parent / "data" / "league_track.json"
EVERY = 170
# снимки до и после событий сезона: конец чемпионата, зимняя перестройка баз (M9/0x765DD0), спонсоры, телеправа 1–2 апреля, рейтинг в июле
CHECKPOINTS = ((11, 5), (11, 20), (12, 20), (3, 25), (4, 5), (7, 10))


def due(last, today):
    if (today - last).days >= EVERY:
        return True
    return any(last < datetime.date(y, m, d) <= today for y in (last.year, today.year) for m, d in CHECKPOINTS)
def _seats(c, st):
    """23.12.2026 (пользователь): на время стройки игра закрывает часть трибун —
    STADIUM+0x38 падает (15 800 → 13 556), а +0x44 — вместимость после стройки (18 400). Во время стройки считаем места до неё:
    +0x44 − прибавка стройки (club_card.stadium_work)."""
    now = M.u32(st + 0x38)
    try:
        import club_card as CC
        w = CC.stadium_work(c)
        if w and w.get("seats"):
            return max(now, M.u32(st + 0x44) - w["seats"])
    except Exception:
        pass
    return now


FIELDS = (("rep", "репутация"), ("balance", "баланс £"), ("sponsor", "спонсор £"), ("base", "база"), ("youth", "молодёжная"), ("seats", "мест"))


def snapshot():
    nat = L.nations()["Belarus"]
    deals = {r["club"]: r for r in S.clubs(nat["ptr"])}
    clubs = {}
    for c in M.club_table():
        try:
            if M.u32(c + 0xDC) != nat["ptr"]:
                continue
            n = M.fm_string(c + E.L.CLUB["name_long"])
            if n not in deals or n in clubs:
                continue
            st, d = M.u32(M.u32(M.u32(c + 0x68)) + 0x68), deals[n]
            clubs[n] = {"rep": d["rep"], "div": d["div"], "status": d["status"], "sponsor": d["now"], "until": d["until"],
                        "balance": struct.unpack("<i", M.mem(M.u32(c + 0x118) + 4, 4))[0], "base": M.mem(c + 0xEB, 1)[0],
                        "youth": M.mem(c + 0xE1, 1)[0], "seats": _seats(c, st), "demand": struct.unpack("<i", M.mem(c + 0xF0, 4))[0]}
        except Exception:
            continue
    return {"date": E.fm_date_to_iso(M.u32(E.CURRENT_DATE)), "rating": nat["rating"], "coef": nat["coef"], "clubs": clubs}


def track():
    """Из refresh_engine: снимок раз в EVERY игровых дней; откат на старый сейв выбрасывает снимки из «будущего»."""
    old = json.load(open(PATH, encoding="utf-8")) if PATH.exists() else []
    today = E.fm_date_to_iso(M.u32(E.CURRENT_DATE))
    old = [s for s in old if s["date"] <= today]
    if not old or due(datetime.date.fromisoformat(old[-1]["date"]), datetime.date.fromisoformat(today)):
        old.append(snapshot())
        __import__("safe_json").dump(old, PATH)
        import fmapi
        fmapi.log({"type": "review", "text": "Рост лиги: снимок белорусских клубов", "detail": summary(old[-2:]) + " | с начала: " + summary([old[0], old[-1]])})
    return old


def total(s, key):
    return sum(c[key] for c in s["clubs"].values())


def summary(old):
    a, b = old[0], old[-1]
    parts = [f"рейтинг лиги {a['rating']}" + (f" → {b['rating']}" if b is not a else "")]
    for k, name in FIELDS:
        x, y = total(a, k) / len(a["clubs"]), total(b, k) / len(b["clubs"])
        parts.append(f"{name} в среднем {x:,.0f}" + (f" → {y:,.0f}" if b is not a else ""))
    return f"{a['date']}" + (f" → {b['date']}" if b is not a else "") + f", клубов {len(b['clubs'])}: " + "; ".join(parts)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    old = json.load(open(PATH, encoding="utf-8")) if sys.argv[1:] == ["show"] and PATH.exists() else track()
    print(summary(old))
    if len(old) > 1:
        for n, c in sorted(old[-1]["clubs"].items(), key=lambda x: -x[1]["rep"]):
            p = old[0]["clubs"].get(n)
            ch = [f"{name} {p[k]:,} → {c[k]:,}" for k, name in FIELDS if p and p[k] != c[k]]
            print(f"  {n}: " + ("; ".join(ch) or "без изменений"))
