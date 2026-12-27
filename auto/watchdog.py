"""Сторож прогона: если игра «стоит» (нет новых событий в журнале и не меняется дата) дольше лимита —
перезапустить `advance.py continue` до целевой даты. Без ИИ.

  python -I watchdog.py --until 2006-04-01 [--stall 180]

Записывает в журнал: «Сторож: зависание N с — перезапуск» с экранами/диалогами на момент зависания.
Сторож только перезапускает прогон; диалоги, которые advance не знает, он не трогает (журнал + стоп после 3 перезапусков).
"""
import argparse
import json
import subprocess
import sys
import time
from datetime import date
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "fmhook"))
sys.path.insert(0, str(HERE))
import fmapi  # noqa: E402

EVENTS = HERE.parent / "data" / "events.jsonl"
LOG = HERE.parent / "data" / "advance_watchdog.log"


def last_event_ts():
    with open(EVENTS, "rb") as f:
        f.seek(0, 2)
        f.seek(max(0, f.tell() - 4000))
        tail = f.read().decode("utf-8", "replace").strip().splitlines()
    for line in reversed(tail):
        try:
            return json.loads(line)["ts"]
        except Exception:
            continue
    return ""


def start(until):
    import advance as A
    days = (date.fromisoformat(until) - A.game_date()).days
    if days <= 0:
        return None
    out = open(LOG, "a", encoding="utf-8")
    return subprocess.Popen([sys.executable, "-I", "-u", str(HERE / "advance.py"), "continue", "--days", str(days)],
                            cwd=str(HERE), stdout=out, stderr=subprocess.STDOUT)


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("--until", required=True)
    ap.add_argument("--stall", type=int, default=180)
    a = ap.parse_args()
    import advance as A
    import fmui as U
    proc, restarts = start(a.until), 0
    last_ts, last_change = last_event_ts(), time.time()
    while proc:
        time.sleep(10)
        ts = last_event_ts()
        if ts != last_ts:
            last_ts, last_change = ts, time.time()
        if proc.poll() is not None:                       # прогон завершился (дошёл до даты, пауза или ошибка)
            if str(A.game_date()) >= a.until or restarts >= 3:
                break
            fmapi.log({"type": "system", "text": f"Сторож: прогон завершился на {A.game_date()} (код {proc.returncode})",
                       "detail": f"экраны {U.current_screens()[:3]}, диалоги {U.current_dialogs()}"})
            break                                         # остановка с кодом — разбирает человек/cron
        if time.time() - last_change > a.stall:
            restarts += 1
            fmapi.log({"type": "alert", "text": f"Сторож: зависание {int(time.time() - last_change)} с — перезапуск {restarts}",
                       "detail": f"дата {A.game_date()}, экраны {U.current_screens()[:3]}, диалоги {U.current_dialogs()}"})
            proc.kill()
            if restarts > 3:
                break
            proc, last_change = start(a.until), time.time()
    print("сторож: конец", A.game_date())


if __name__ == "__main__":
    main()
