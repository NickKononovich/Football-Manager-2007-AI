"""Травмы: мы против клубов лиги на сегодня (основной состав). Запись в data/injury_compare.json — видно, помогают ли программы тренировок.
  python injury_compare.py"""
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "fmhook"), str(HERE.parent / "auto")]
import fmmem as M            # noqa: E402
import injuries as I         # noqa: E402
import opponent as O         # noqa: E402
import rating as R           # noqa: E402

DATA = HERE.parent / "data"
OUT = DATA / "injury_compare.json"
MUSCLE = {"groin strain", "torn groin muscle", "torn calf muscle", "calf strain", "pulled hamstring", "torn hamstring", "thigh strain",
          "twisted knee", "strained knee ligaments", "strained ankle ligaments"}


def run():
    M.attach()
    clubs = [r["club"] for r in json.load(open(DATA / "state.json", encoding="utf-8"))["table"]["rows"]]
    us, lg = [0, 0, 0, []], [0, 0, 0]
    for n in clubs:
        for p in M.team_players(O.any_team(n)):
            try:
                t = I.of(p)
            except Exception:
                t = None
            row = us if n == "Baranovichi" else lg
            row[0] += 1
            if t:
                row[1] += 1
                row[2] += t[0]["name"] in MUSCLE
                if n == "Baranovichi":
                    us[3].append(t[0]["name"])
    gd = R.ES.fm_date_to_iso(M.u32(R.ES.CURRENT_DATE))
    old = json.load(open(OUT, encoding="utf-8")) if OUT.exists() else []
    rec = {"date": gd, "us": us[:3], "league": lg, "kinds": us[3]}
    json.dump([x for x in old if x["date"] != gd] + [rec], open(OUT, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    return rec


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    r = run()
    pc = lambda a, b: f"{a} из {b} ({100 * a / max(b, 1):.0f} %)"
    print(r["date"], "| мы:", pc(r["us"][1], r["us"][0]), "мышечных", pc(r["us"][2], r["us"][0]), r["kinds"],
          "| лига:", pc(r["league"][1], r["league"][0]), "мышечных", pc(r["league"][2], r["league"][0]))
