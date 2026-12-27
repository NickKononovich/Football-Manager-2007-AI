"""Перед новой игрой: данные прошлой карьеры — в архив, в data/ остаются только формулы, обученные модели и справочники.
Иначе новая игра получит чужие письма, списки «уже спрашивали», сроки строек и травмы из 2008 года.

  python archive_career.py                 — показать, что уедет и что останется
  python archive_career.py go ИМЯ [ДАТА]   — перенести в ../archive/ИМЯ и, если дана ДАТА начала новой игры, включить честные правила
  python archive_career.py back ИМЯ        — вернуть данные той карьеры (нынешние уедут в ../archive/ИМЯ_other)
  python archive_career.py copy ПАПКА      — чистый набор для проверки, ничего не трогая
Нужна остановленная игра скриптом: при живом прогоне откажет."""
import json
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA, ARCH = ROOT / "data", ROOT.parent / "archive"
KEEP = {"aerial.json", "aspects.json", "attr_effect.json", "dual_nationality.json", "engine_power.json", "engine_power_test.json", "forecast_fit.json",
        "league_curve.json", "match_effect.json", "match_tactic_menus.json", "news_actions.json", "news_catalog.json", "power_test.json", "shooting.json",
        "skill_cost.json", "tactic_effect.json", "role_weights.json", "abilities.json", "attr_code.json", "training_categories.json", "training_safe.json", "training.json", "m5_original.bin", "memory.db"}
KEEP_DIRS = {"probe"}                                 # мои проверочные скрипты и журналы прогонов


def split():
    items = sorted(DATA.iterdir())
    stay = [p for p in items if p.name in KEEP or p.is_dir() and p.name in KEEP_DIRS]
    return stay, [p for p in items if p not in stay]


def running():
    out = subprocess.run(["powershell", "-NoProfile", "-Command", "(Get-CimInstance Win32_Process -Filter \"Name='python.exe'\").CommandLine"],
                         capture_output=True, text=True, errors="replace").stdout
    return "advance.py continue" in out.replace("\\", "/")


def go(name, since=None):
    to = ARCH / name / "data"
    if running():
        raise SystemExit("прогон ещё идёт — сначала остановить")
    if to.exists():
        raise SystemExit(f"архив {name} уже есть — не перезаписываю")
    to.mkdir(parents=True)
    stay, move = split()
    for p in stay:                                    # в архив — копия и того, что остаётся: карьеру можно вернуть целиком
        if p.name not in KEEP_DIRS:
            shutil.copy2(p, to / p.name)
    for p in move:
        shutil.move(str(p), str(to / p.name))
    for n in ("matches.jsonl", "events.jsonl"):       # 18.02.2008, проверка на чистой копии: без них планы состава и аренды падали
        (DATA / n).touch()
    if since:
        (DATA / "honest.json").write_text(json.dumps({"since": since}), encoding="utf-8")
    return len(move), len(stay)


def back(name):
    src = ARCH / name / "data"
    if not src.exists():
        raise SystemExit(f"архива {name} нет")
    go(name + "_other")
    for p in src.iterdir():
        (shutil.copytree if p.is_dir() else shutil.copy2)(p, DATA / p.name)


def copy(folder):
    to = Path(folder)
    to.mkdir(parents=True, exist_ok=False)
    for p in split()[0]:
        if p.is_file():
            shutil.copy2(p, to / p.name)
    return sorted(p.name for p in to.iterdir())


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    a = sys.argv[1:]
    if a[:1] == ["go"]:
        print(go(*a[1:3]))
    elif a[:1] == ["back"]:
        back(a[1])
    elif a[:1] == ["copy"]:
        print(copy(a[1]))
    else:
        s, m = split()
        print("остаются:", [p.name for p in s], "\nв архив:", len(m), [p.name for p in m if p.suffix != ".log"])
