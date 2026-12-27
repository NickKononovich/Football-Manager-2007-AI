"""Прогон с присмотром: игра закрылась или перестала отвечать → перезапуск ТЕСТОВОЙ копии, рабочий сейв, дальше.

Загрузка сейва разрешена только после падения или зависания, никогда ради результата матча: остановку
из-за незнакомого окна или недоигранного матча (игра при этом жива) присмотр НЕ трогает, только пишет в журнал.
Ручная пауза (data/user_pause) тоже запрещает перезапуск.
"""
import ctypes
import json
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "fmhook"), str(ROOT / "engine"), str(ROOT / "auto")]
SAVE = "Baranovichi Fair"            # 23.12.2026: новая карьера (честные рейтинги); прошлая — «Baranovichi API» + архив career_api_2006_2018
LIMIT = 2            # не больше двух перезапусков за сутки игры: иначе падение повторяется, нужен разбор
LOG = ROOT / "data" / "revive.json"


def answers(wait=60):
    """Отвечает ли хук внутри игры (его поток живёт, пока жив процесс)."""
    t0 = time.time()
    while True:
        try:
            with urllib.request.urlopen("http://127.0.0.1:8706/ping", timeout=5) as r:
                return bool(json.loads(r.read()).get("pid"))
        except Exception:
            if time.time() - t0 > wait:
                return False
            time.sleep(3)


def responds():
    """Главный поток: вызов через хук выполняется именно в нём; за 120 с не ответил → завис."""
    import fmmem as M
    try:
        pid, own = M.attach(), ctypes.c_ulong()
        import advance as A
        A.game_date()
        hwnd = ctypes.windll.user32.FindWindowW(None, "Football Manager 2007")
        ctypes.windll.user32.GetWindowThreadProcessId(hwnd, ctypes.byref(own))
        return own.value != pid or not ctypes.windll.user32.IsHungAppWindow(hwnd)      # чужое окно (основная игра) не судим
    except Exception:
        return False


def broken():
    """None — игра жива; иначе причина словами."""
    h = ROOT / "data" / "hung.json"                    # прогон сам увидел, что игра замерла (advance.wait_processing)
    if h.exists():
        d = json.loads(h.read_text(encoding="utf-8"))
        h.unlink()
        if time.time() - d["at"] < 300:
            return d["why"]
    if not answers():
        return "игра закрылась"
    for _ in range(4):                       # долгая обработка дня тоже «не отвечает» → смотрим две минуты
        if responds():
            return None
        time.sleep(30)
    return "игра не отвечает две минуты"


def restart(why):
    import fmapi
    past = json.loads(LOG.read_text(encoding="utf-8")) if LOG.exists() else []
    fmapi.log({"type": "alert", "text": f"Перезапуск тестовой копии: {why}", "detail": f"загружаем «{SAVE}»"})
    try:                                              # 20.12.2026: рабочий сейв пропал (прервали сохранение) — вернуть из «prev», иначе грузить нечего
        import advance as _A
        f0, prev = _A.SAVES / f"{SAVE}.fm", _A.SAVES / f"{SAVE} prev.fm"
        if not f0.exists() and prev.exists():
            __import__("shutil").copy2(prev, f0)
            fmapi.log({"type": "alert", "text": "Рабочего сейва не было — восстановлен из prev", "detail": str(prev)})
    except Exception as e:
        fmapi.log({"type": "alert", "text": "Проверка рабочего сейва не удалась", "detail": repr(e)[:150]})
    import settings_guard
    settings_guard.check()                           # битый файл настроек экрана роняет игру снова и снова
    subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File",
                    str(ROOT / "fmhook" / "dev_restart.ps1"), "-NoBuild", "-NoLoad"], check=True, timeout=300)
    r = subprocess.run([sys.executable, "-I", str(ROOT / "auto" / "advance.py"), "load", SAVE],
                       capture_output=True, timeout=450)
    day = r.stdout.decode("utf-8", "replace").strip().splitlines()[-1:] or ["?"]
    past.append({"at": time.strftime("%Y-%m-%d %H:%M"), "why": why, "date": day[0]})
    LOG.write_text(json.dumps(past, ensure_ascii=False, indent=1), encoding="utf-8")
    if r.returncode:
        raise RuntimeError("сейв после перезапуска не загрузился")
    return sum(p["date"] == day[0] for p in past)


AGAIN = 2            # перезапусков одного скрипта за игровой день; дальше нужен разбор


def _day():
    try:
        import fmmem as M
        import advance as A
        M.attach()
        return str(A.game_date())
    except Exception:
        return "?"


def run(args):
    tries = {}
    while True:
        code = subprocess.call([sys.executable, "-u", str(ROOT / "auto" / "advance.py"), "continue-child", *args])
        if code == 0 or (ROOT / "data" / "user_pause").exists():
            return code
        why = broken()
        if not why:                          # игра жива: остановился сам скрипт. Игру и сейв не трогаем, только начинаем скрипт заново
            day = _day()                     # 24.03.2007: ложное «игра стоит» на экране результатов — прогон лежал, пока не заметили
            tries[day] = tries.get(day, 0) + 1
            if tries[day] > AGAIN:
                return code
            import fmapi
            fmapi.log({"type": "alert", "text": f"Скрипт остановился (код {code}), начинаем заново", "detail": f"игра жива, попытка {tries[day]} из {AGAIN} за {day}"})
            time.sleep(5)
            continue
        if restart(why) > LIMIT:
            return code


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    print("состояние:", broken() or "игра жива")
