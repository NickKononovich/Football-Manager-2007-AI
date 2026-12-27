"""Страховка еврозаявки (пользователь 23.12.2026). before() — отдельный сейв SAVE и копия data/*.json до открытия экрана; after() — сверка по памяти: заявлены ровно те, кого выбрал
скрипт, и состав законный; не так → пауза прогона. Итог — data/reg_check.json, check.py напоминает о разборе, пока его не отметят (reviewed).
Откат (только заявка, до следующего матча): остановить прогон → python engine/reg_guard.py restore → запустить прогон."""
import json
import shutil
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "fmhook"), str(HERE.parent / "auto")]
DATA = HERE.parent / "data"
SAVE, STATE, CHECK = "Baranovichi Fair reg", DATA / "reg_state", DATA / "reg_check.json"
import fmapi  # noqa: E402


def _advance():
    m = sys.modules.get("__main__")
    return m if hasattr(m, "save_game") else __import__("advance")


def read():
    try:
        return json.load(open(CHECK, encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _write(d):
    __import__("safe_json").dump(d, CHECK)


def before():
    """Сейв и состояние скрипта до заявки. Раз в игровой день: повтор заявки в тот же день не должен затереть чистый сейв."""
    A = _advance()
    day = str(A.game_date())
    if read().get("saved") == day:
        return False
    try:
        for n in range(3):                            # 05.02.2012: пока игра досчитывала день, имя в окно не встало; через минуту — со второй попытки
            try:
                if A.save_game(SAVE):
                    break
                raise RuntimeError("файл не готов")
            except RuntimeError:
                if n == 2:
                    raise
                __import__("time").sleep(5)
        STATE.mkdir(exist_ok=True)
        for f in DATA.glob("*.json"):
            if f.name not in ("pause_state.json", CHECK.name):
                shutil.copy2(f, STATE / f.name)
    except Exception as e:
        fmapi.log({"type": "alert", "text": "Заявка на турнир: сохранение перед заявкой не вышло", "detail": repr(e)[:200]})
        return False
    _write({"saved": day, "reviewed": False})
    return True


def after(plan, ours, limit=None):
    """plan — кого скрипт хотел заявить; ours — прошёл ли наш выбор (не Auto Select). → список бед."""
    import rating as R
    import squad_register as SR
    pl = R.squad(mode="fast", reserves=True)[1]
    now = SR.entered(pl)
    names = {p["name"] for p in pl}
    bad = [] if ours else ["заявлен выбор игры, а не наш"]
    if plan and ours:
        lost, extra = sorted(set(plan) & names - now), sorted(now - set(plan))
        bad += ([f"не заявлены: {', '.join(lost)}"] if lost else []) + ([f"лишние: {', '.join(extra)}"] if extra else [])
    d = {**read(), "date": str(_advance().game_date()), "plan": sorted(plan or []), "entered": sorted(now), "bad": bad, "reviewed": False, "limit": limit,
         "out": [f"{p['name']} {p.get('ca')} {p.get('best_role')}" + (f" травма до {p.get('out_until')}" if p.get("injured") else "")
                 for p in sorted(pl, key=lambda p: -(p.get("ca") or 0)) if p["name"] not in now][:14]}
    _write(d)
    if bad:
        (DATA / "user_pause").write_text("1", encoding="utf-8")
        fmapi.log({"type": "alert", "text": "Заявка на турнир: вышла не по плану — прогон на паузе, нужен разбор", "detail": "; ".join(bad)[:600]})
    return bad


def pending():
    """Строка для check.py, пока заявку не разобрали."""
    d = read()
    if not d.get("date") or d.get("reviewed"):
        return None
    return (f"ЗАЯВКА {d['date']} ЖДЁТ РАЗБОРА ({len(d['entered'])} чел.): " + ("; ".join(d["bad"]) or "совпала с планом скрипта")
            + f" | вне заявки: {', '.join(d['out'][:8])} | откат: сейв «{SAVE}» от {d.get('saved')}")


def reviewed():
    _write({**read(), "reviewed": True})


def restore():
    """Прогон должен быть остановлен. Загружает сейв до заявки и возвращает файлы состояния скрипта."""
    A = _advance()
    r = A.load_game(SAVE)
    for f in STATE.glob("*.json"):
        shutil.copy2(f, DATA / f.name)
    _write({**read(), "reviewed": True})
    fmapi.log({"type": "decision", "text": "Откат к сохранению перед заявкой (решение пользователя 23.12.2026)", "detail": str(r)[:200]})
    return r


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    import fmmem
    fmmem.attach()
    print({"restore": restore, "reviewed": reviewed, "show": lambda: json.dumps(read(), ensure_ascii=False, indent=1)}[sys.argv[1] if len(sys.argv) > 1 else "show"]())
