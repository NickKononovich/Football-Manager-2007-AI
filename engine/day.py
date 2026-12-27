"""Оркестратор движка: один игровой день по всем аспектам — прочитать → решить → сделать. Без ИИ.

  python -I day.py --status                 — таблица аспектов (готово/найдено/нет) + data/aspects.json для пульта
  python -I day.py --dry [--when ежедневно]  — прочитать и решить по аспектам, НИЧЕГО не делать в игре (журнал)
  python -I day.py --run --when "день матча" — выполнить готовые действия выбранного расписания

Расписания (Aspect.when): по событию, ежедневно, неделя, месяц, день матча, матч, после матча, сезон.
Незаписанные части (NotDone) — запись «не написано» в журнал, работа продолжается. Ошибка игры — тоже в журнал.
Сейчас прогон дней ведёт auto/advance.py (Continue, матчи, предложения); day.py — каркас для всех решений,
части переносятся сюда по мере заполнения аспектов.
"""
import argparse
import json
import sys
import traceback
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from aspects import ALL  # noqa: E402
from aspects.base import NotDone, log, to_dict  # noqa: E402

DATA = HERE.parent / "data"


def status():
    rows = [a.describe() for a in ALL]
    DATA.mkdir(exist_ok=True)
    json.dump({"aspects": rows}, open(DATA / "aspects.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print(f"{'аспект':42s} {'когда':12s} {'чтение':8s} {'решение':8s} {'действие':8s}")
    for r in rows:
        s = r["status"]
        print(f"{r['title'][:41]:42s} {r['when'][:11]:12s} {s['read']:8s} {s['decide']:8s} {s['act']:8s}")
    done = sum(1 for r in rows for v in r["status"].values() if v == "готово")
    print(f"\nготово частей: {done} из {3 * len(rows)}; файл data/aspects.json")


def run(when=None, execute=False):
    decisions = []
    for a in ALL:
        if when and a.when != when:
            continue
        try:
            st = a.read()
            ds = a.decide(st)
        except NotDone as e:
            log("system", f"[{a.title}] не написано", str(e))
            continue
        except Exception as e:  # ошибка игры/памяти — в журнал, дальше
            log("alert", f"[{a.title}] ошибка", "".join(traceback.format_exception_only(type(e), e)).strip())
            continue
        for d in sorted(ds, key=lambda x: x.priority):
            decisions.append(to_dict(d))
            log("decision", f"[{a.title}] {d.action}", d.why)
            if execute and d.executable:
                try:
                    ok = a.act(d)
                    log("action", f"[{a.title}] выполнено: {d.action}" if ok else f"[{a.title}] не выполнено: {d.action}")
                except NotDone as e:
                    log("system", f"[{a.title}] действие не написано", str(e))
    json.dump({"when": when, "decisions": decisions}, open(DATA / "decisions.json", "w", encoding="utf-8"),
              ensure_ascii=False, indent=1, default=str)
    for d in decisions:
        print(f"[{d['aspect']}] {d['action']} — {d['why']}{'' if d['executable'] else '  (рекомендация)'}")


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("--status", action="store_true")
    ap.add_argument("--dry", action="store_true")
    ap.add_argument("--run", action="store_true")
    ap.add_argument("--when")
    a = ap.parse_args()
    if a.status or not (a.dry or a.run):
        status()
    if a.dry or a.run:
        run(a.when, execute=a.run)


if __name__ == "__main__":
    main()
