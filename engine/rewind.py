"""Откат игры на старый сейв: память скрипта (data/*.json, match_live, events.jsonl) возвращаем к тому же дню. Удалённое — в data/rollback_<день, до которого
дошли>. Правим только даты промежутка (day, last]: сроки контрактов и травм — в будущем, их не трогаем.
01.02.2012 — первый случай: заявка на плей-офф Кубка УЕФА ушла выбором игры, пользователь велел откатить."""
import json
import re
import shutil
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "fmhook"), str(HERE.parent / "auto")]
DATA = HERE.parent / "data"
ISO = re.compile(r"^\d{4}-\d{2}-\d{2}")
AHEAD = ("out_until", "end", "until", "back", "ends", "return", "finish", "ready")      # даты вперёд — не след прошлого


def rewind_value(x, day, last):
    late = lambda v: isinstance(v, str) and bool(ISO.match(v)) and day < v[:10] <= last
    if isinstance(x, dict):
        only_dates = bool(x) and all(isinstance(v, str) and ISO.match(v) for v in x.values())      # {имя: дата последнего раза}
        out = {}
        for k, v in x.items():
            if late(k) or isinstance(v, dict) and late(v.get("date")) or isinstance(v, list) and v and late(v[0]) and not all(late(q) or isinstance(q, str) and ISO.match(q) for q in v):
                continue
            if isinstance(v, str) and re.fullmatch(r"\d{4}-\d{2}", v) and day[:7] < v <= last[:7]:      # отметка месяца («списано за 2012-02»)
                v = day[:7]
            if late(v) and k not in AHEAD:
                if only_dates and k != "date":
                    continue
                v = day + v[10:]
            out[k] = v if isinstance(v, str) else rewind_value(v, day, last)
        return out
    if isinstance(x, list):
        return [rewind_value(v, day, last) for v in x
                if not (late(v) or isinstance(v, dict) and late(v.get("date")) or isinstance(v, list) and v and late(v[0]))]
    return x


def rewind(day, last, dry=False):
    """→ {файл: что стало}"""
    keep, done = DATA / f"rollback_{last}", {}
    if not dry:
        keep.mkdir(exist_ok=True)
    for f in sorted(DATA.glob("*.json")):
        # injury_dates: списки дат ВЫЗДОРОВЛЕНИЯ — будущее. 01.02.2012 их срезало, и Токалу (до 03.02) сочли надолго травмированным
        if f.name in ("pause_state.json", "reg_check.json", "injury_dates.json"):
            continue
        try:
            a = json.load(open(f, encoding="utf-8"))
        except (OSError, ValueError):
            continue
        b = rewind_value(a, day, last)
        if a != b:
            done[f.name] = (len(a), len(b)) if hasattr(a, "__len__") else "изменён"
            if not dry:
                shutil.copy2(f, keep / f.name)
                json.dump(b, open(f, "w", encoding="utf-8"), ensure_ascii=False)
    late = [f for f in (DATA / "match_live").glob("*.json") if day < f.stem[:10] <= last]
    done["матчи"] = [f.name for f in late]
    ev = DATA / "events.jsonl"
    lines = open(ev, encoding="utf-8", errors="replace").read().splitlines()
    gd = lambda s: (re.search(r'"game_date": "(\d{4}-\d{2}-\d{2})"', s) or [None, ""])[1]
    tail = max(0, len(lines) - 5000)                       # прошлая карьера с теми же датами — выше по журналу, её не трогаем
    cut = [i for i in range(tail, len(lines)) if day < gd(lines[i]) <= last]
    done["журнал"] = f"{len(cut)} строк из {len(lines)}"
    if not dry:
        for f in late:
            shutil.move(str(f), keep / ("match_" + f.name))
        shutil.copy2(ev, keep / "events.jsonl")
        drop = set(cut)
        open(ev, "w", encoding="utf-8", newline="\n").write("\n".join(s for i, s in enumerate(lines) if i not in drop) + "\n")
    return done


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    print(json.dumps(rewind(sys.argv[1], sys.argv[2], dry="go" not in sys.argv[3:]), ensure_ascii=False, indent=0))
