"""Подменить скрипт посреди матча: матч на паузу → прогон остановить → запускать новый (он подхватит матч с той же минуты).
  python auto/hot_swap.py   → печатает, на чём остановились; потом обычный запуск advance.py continue

Пользователь 04.10.2007. До свистка так не делать: теряется подготовка."""
import py_compile
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "fmhook"), str(HERE.parent / "engine")]


def pause_match():
    """Остановить часы кнопкой «Pause» матч-центра, нет её — экраном тактики (он тоже останавливает матч). → табло."""
    import fmmem as M
    import fmui as U
    import match as MA
    M.attach()
    MA.close_keep_dialog()                            # под вопросом игры табло не видно (06.05.2006)
    b = MA.scoreboard()
    if not b or b[4] in ("00:00", "0:00") or b[4] >= "90:00":
        return None
    if "TACTIC_SCREEN" in U.current_screens():
        return b
    p = MA._button_ev("play", "Pause")
    if p:
        U.press_addr(p, None, "Пауза матча: подмена скрипта")
    else:
        MA.open_tactics()
    return MA.scoreboard() or b


def stop_run():
    ps = ("Get-CimInstance Win32_Process -Filter \"Name='python.exe'\" | Where-Object { $_.CommandLine -match 'advance\\.py continue' } | "
          "ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }")
    subprocess.run(["powershell", "-NoProfile", "-Command", ps], timeout=60)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    for d in ("auto", "engine", "fmhook"):            # с опечаткой матч останется без скрипта
        for f in (HERE.parent / d).glob("*.py"):
            py_compile.compile(str(f), doraise=True)
    import fmmem as M
    import match as MA
    M.attach()
    b0 = MA.scoreboard()                              # 24.06.2009: табло не прочиталось → прогон всё равно убили, матч шёл без скрипта
    if not b0 or b0[4] in ("00:00", "0:00") or b0[4] >= "90:00":
        print("матч не идёт или табло не читается — прогон НЕ останавливаю; менять через паузу на пульте", b0 or "")
        sys.exit(1)
    stop_run()                                        # сперва прогон: иначе он сам снимет паузу
    b = pause_match()
    if not b:
        print("ВНИМАНИЕ: прогон остановлен, а матч не на паузе — сразу запусти advance.py continue")
    print("матч на паузе:" if b else "матч не идёт — менять через паузу на пульте", b or "")
