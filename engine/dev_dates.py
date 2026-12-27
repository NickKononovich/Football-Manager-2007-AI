"""Даты «скачков» развития (пересчёт CA, 0x99DA70) для игроков клуба — по формуле 0xB6E160.

У игрока 3 даты в году (день года, 0 = 1 янв.): d1 = ((id % 350)//10)*10, d2 = ((d1+120) % 350)//10*10,
d3 = ((d2+120) % 350)//10*10; id = int по адресу ptr + [[ptr+4]+4] + 0x1C. Проверка идёт в дни, кратные 10
(0x805800). CLI: python dev_dates.py  → data/dev_dates.json
"""
import json, os, struct, sys
from datetime import date, timedelta
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, "..", "fmhook"), os.path.join(HERE, "..")]
import fmmem as M
import export_state as ES


def dev_days(ptr):
    pid = M.u32(ptr + M.u32(M.u32(ptr + 4) + 4) + 0x1C)
    pid = struct.unpack("<i", struct.pack("<I", pid))[0]
    d1 = (pid % 350) // 10 * 10
    d2 = (d1 + 120) % 350 // 10 * 10
    d3 = (d2 + 120) % 350 // 10 * 10
    return pid, sorted({min(max(d, 0), 350) for d in (d1, d2, d3)})


def next_jump(days, today_doy, year):
    for d in days:
        if d >= today_doy:
            return date(year, 1, 1) + timedelta(days=d)
    return date(year + 1, 1, 1) + timedelta(days=days[0])


def build(club_name="FC Baranovichi"):
    packed = M.u32(ES.CURRENT_DATE)
    year, doy = packed >> 16, packed & 0xFFFF
    gd = ES.fm_date_to_iso(packed)
    team = M.u32(M.u32(ES.find_club(club_name) + 0x68))
    out = []
    for ptr in M.team_players(team):
        p = ES.read_player(ptr, gd)
        pid, days = dev_days(ptr)
        ca, pa = struct.unpack("<hh", M.mem(ptr + 0x14, 4))
        nxt = next_jump(days, doy, year)
        out.append({"name": p["name"], "age": p.get("age"), "ca": ca, "pa": pa, "id": pid,
                    "dates": [(date(year, 1, 1) + timedelta(days=d)).strftime("%d.%m") for d in days],
                    "next": nxt.isoformat(), "days_left": (nxt - date.fromisoformat(gd)).days})
    out.sort(key=lambda x: x["days_left"])
    json.dump({"date": gd, "players": out}, open(os.path.join(HERE, "..", "data", "dev_dates.json"), "w",
              encoding="utf-8"), ensure_ascii=False, indent=1)
    return gd, out


if __name__ == "__main__":
    gd, out = build()
    print("Сегодня", gd)
    for r in out:
        print(f"{r['name'][:22]:22s} {r['age'] or 0:3d}  CA {r['ca']:3d}/{r['pa']:3d}  даты {', '.join(r['dates']):20s} след. {r['next']} (+{r['days_left']})")
