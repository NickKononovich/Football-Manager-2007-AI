"""У кого расписание тренировок не своё (пользователь 23.09).
  python schedule_check.py — открывает экран Training, НЕ запускать во время прогона. → [(имя, сейчас, нужно)]"""
import sys
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "fmhook")]
import fmmem as M  # noqa: E402


def wrong():
    import rating as R
    import training as T
    names, (gd, pl), out = list(T.schedule_by_name()), R.squad(mode="fast"), []
    for p in pl:
        cur = T.player_schedule(p["ptr"])
        now = names[cur] if 0 <= cur < len(names) else f"№{cur}"
        try:
            need = names[T.target_schedule(R, p["ptr"], names, gd)]
        except ValueError as e:                      # нужного расписания нет в списке
            need = f"нет расписания: {e}"
        if now != need:
            out.append((p["name"], now, need))
    return out


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    for r in wrong() or [("все на своих расписаниях", "", "")]:
        print(*r, sep=" | ")
