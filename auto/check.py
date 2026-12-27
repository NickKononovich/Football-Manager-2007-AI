"""Проверка одним взглядом: идёт ли прогон, что сломалось, растёт ли клуб. Только чтение, игру не трогает.  python check.py [часов назад для тревог]"""
import datetime
import json
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
DATA = HERE.parent / "data"
sys.path[:0] = [str(HERE), str(HERE.parent / "engine"), str(HERE.parent / "fmhook")]
QUIET = 420            # с без единой записи в журнале — подозрительно (день перед окном считается до 3,5 минут)


FAILED = (r"^Подписание отменено: (.+?) не окупится", r"^Покупка: (.+?) — отказываемся", r"^Покупка: контракт (.+?) не предложен, предложение отозвано", r"^Cancel Offer",
          r"^Клубы отказали: (.+)", r"^Покупка: (.+?) — пока не берём")      # «клуб хотел % от продажи → зовём чистой суммой» — так велел пользователь, не срыв


def failed_offers(ev, days=30):
    """Наши предложения, которые сорвались после того, как их отправили/открыли: отказ после ответа клуба, отзыв контракта,
    Cancel Offer, клубы не взяли. → (число, имена)."""
    import re
    last = max((e.get("game_date") or "") for e in ev)
    since = (datetime.date.fromisoformat(last) - datetime.timedelta(days=days)).isoformat()
    who, n = [], 0
    seen = set()
    # 19.03.2009: клуб сам предложил нам игрока (Жильцов, 07.03) — отказ нажимает «Cancel Offer», но это не наша сорванная ставка
    alien = {e.get("game_date") for e in ev if (e.get("text") or "").startswith(("Нам предложили", "Покупка: неизвестное предложение"))}
    for e in ev:
        if (e.get("game_date") or "") < since or (e.get("text") or "").startswith("Cancel Offer") and e.get("game_date") in alien:
            continue
        for pat in FAILED:
            m = re.match(pat, e.get("text") or "")
            if m:
                key = (e["game_date"], m.group(1) if m.groups() else e["ts"][:16])
                if key not in seen:
                    seen.add(key)
                    n += 1
                    if m.groups():
                        who.append(m.group(1))
                break
    return n, sorted(set(who))


def main(hours=0.5):
    now = datetime.datetime.now()
    ev = [json.loads(x) for x in open(DATA / "events.jsonl", encoding="utf-8").readlines()[-6000:]]
    age = (now - datetime.datetime.fromisoformat(ev[-1]["ts"])).total_seconds()
    ps = subprocess.run(["powershell", "-NoProfile", "-Command",
                         "(Get-CimInstance Win32_Process -Filter \"Name='python.exe'\" | Where-Object { $_.CommandLine -match 'advance\\.py continue' }).Count; (Get-Process fm -ErrorAction SilentlyContinue | Measure-Object).Count"],
                        capture_output=True, text=True).stdout.split()
    run, game = (int(ps[0]) if ps and ps[0].isdigit() else 0), (int(ps[-1]) if ps else 0)
    paused = (DATA / "user_pause").exists()
    state = "ПАУЗА" if paused else "ИДЁТ" if run and game and age < QUIET else "СТОИТ"
    print(f"Прогон: {state} | игровой день {ev[-1].get('game_date')} | последняя запись {age:.0f} с назад: {ev[-1]['text'][:90]} | процессов прогона {run}, игр {game}")
    since = (now - datetime.timedelta(hours=hours)).isoformat()
    last = [e for e in ev if e["ts"] >= since]
    days = [e["game_date"] for e in last if e.get("game_date")]
    if days:
        print(f"За {hours:g} ч: {min(days)} → {max(days)}, записей {len(last)}")
    bad = {}
    for e in last:
        if e["type"] == "alert":
            bad.setdefault(e["text"][:110], []).append(e)
    started = [float(x) for x in subprocess.run(["powershell", "-NoProfile", "-Command",
               "Get-CimInstance Win32_Process -Filter \"Name='python.exe'\" | Where-Object { $_.CommandLine -match 'continue-child' } | ForEach-Object { [int64](($_.CreationDate.ToUniversalTime() - [datetime]'1970-01-01').TotalSeconds) }"],
               capture_output=True, text=True).stdout.split()]
    try:                                                  # 20.12.2026: вехи к цели — где мы в ЛЧ (из памяти, только чтение)
        sys.path[:0] = [str(HERE.parent / d) for d in ("engine", "auto", "fmhook")]
        import fmmem as _M
        import next_league as _N
        _M.attach()
        st, txt = _N.cl_status()
        if st is not None:                                # 20.12.2026: после вылета (Корона, 31.07.2013) писало «отбор» — нас всё ещё
            try:                                          # видно в стадии; нет впереди матчей ЛЧ → выбыли
                import fixtures as _F
                import export_state as _E
                today = _E.fm_date_to_iso(_M.u32(_E.CURRENT_DATE))
                if not any(f["comp"] == "EUR_CHAMPIONS_LEAGUE" and str(f["date"]) >= today for f in _F.fixtures()):
                    # 27.06.2012: команды вписаны, а матчей в календаре ещё нет — «выбыли» можно говорить, только если в этом розыгрыше уже играли
                    begun = f"{int(today[:4]) - (today[5:] < '06-20')}-06-20"
                    played = any(json.load(open(p, encoding="utf-8")).get("comp") == "EUR_CHAMPIONS_LEAGUE"
                                 for p in (DATA / "match_live").glob("*.json") if begun <= p.stem[:10] < today)
                    txt = f"выбыли ({txt}); путь в следующий розыгрыш — чемпионство" if played else f"{txt}: мы в турнире, ждём даты матчей"
            except Exception:
                pass
        print("Лига чемпионов:", txt)
    except Exception as e:
        print("Лига чемпионов: не прочитано", repr(e)[:80])
    try:
        reg = __import__("reg_guard").pending()       # пользователь 23.12.2026: каждую еврозаявку разобрать, ошибка — откат
        if reg:
            print(reg)
    except Exception as e:
        print("Заявка: проверка не прочитана", repr(e)[:80])
    new = [f.name for d in ("auto", "engine", "fmhook") for f in (HERE.parent / d).glob("*.py") if started and f.stat().st_mtime > min(started) and f.name != "check.py"]
    if new:
        print("Правки новее прогона, ещё не загружены:", ", ".join(sorted(new)))
    for t, es in bad.items():                          # 11.03.2007: состав не читался три дня, а в списке это была строка среди прочих
        es = [e for e in es if not started or datetime.datetime.fromisoformat(e["ts"]).timestamp() > min(started)]      # до перезапуска — уже история
        if len({e.get("game_date") for e in es}) >= 2 and ("пульт не обновлён" in t or "не разобраны" in t):
            print(f"ПОЛОМКА: {t} — повторяется {len(es)} раз, работы клуба не идут")
    import collections                                # 14.04.2007: семь минут одно и то же по кругу, а тревог не было
    loop = collections.Counter((e.get("game_date"), e["text"]) for e in last if e["type"] in ("decision", "action") and "Continue" not in e["text"] and e["text"] not in ("Next Response", "Матч: продолжить"))
    for (d, t), n in loop.most_common(2):
        if n >= 6 and not t.startswith(("Указание", "Тактика", "Роли", "До матча", "Манера", "Стандарты", "Замена")) and not (t == "Входящие: Next Response" and d != ev[-1].get("game_date")):      # 03.07.2012: 1-го числа игра считает день ≈ минуту; день прошёл — не петля
            print(f"ПОХОЖЕ НА ПЕТЛЮ: «{t[:80]}» — {n} раз за {d}")
    # 03.09.2007: после матча ходил по кругу «разговор ↔ обзор» полторы минуты; каждое действие повторялось трижды, порог шести не сработал — заметил пользователь
    again = collections.Counter((e.get("game_date"), e["text"]) for e in last if e["text"].startswith(("Матч окончен", "Разговор после", "Матч: старт")))
    for (d, t), n in again.most_common(3):
        if n >= 2:
            print(f"ПО КРУГУ: «{t[:80]}» — {n} раз за {d}: матч разбирается повторно")
    print("Тревоги:", len(bad) or "нет")
    try:                                              # 19.12.2026 (пользователь)
        n, who = failed_offers(ev)
        print(f"Сорванные предложения за 30 игровых дней: {n} (цель 0)" + (": " + ", ".join(who[:8]) if who else ""))
    except Exception as e:
        print("Сорванные предложения: не посчитаны", repr(e)[:80])
    try:                                              # 17.12.2026: игра 32-битная, предел памяти 4 ГБ (флаг LAA у fm.exe стоит); сейв летом растёт на ~1 МБ в день — история игроков за новый сезон
        out = subprocess.run(["tasklist", "/FI", "IMAGENAME eq fm.exe", "/FO", "CSV", "/NH"], capture_output=True, text=True, errors="ignore").stdout
        mb = max((int("".join(c for c in r.split('","')[4] if c.isdigit())) // 1024 for r in out.splitlines() if r.count('","') >= 4), default=0)
        saves = list((Path(__import__("os").environ.get("FM2007_DIR", r"C:\fm2007_mod")) / r"userdata\Sports Interactive\Football Manager 2007\games").glob("Baranovichi Fair.fm"))
        size = saves[0].stat().st_size // 1_000_000 if saves else 0
        print(f"Память игры {mb} МБ, сейв " + (f"{size} МБ" if size else "сейчас записывается") + (" — МНОГО: пора перезапустить игру между матчами" if mb > 3000 else ""))
        # 24.12.2026: 01.02.2014 у игры кончились не мегабайты, а свободные адреса (кусочки по 64 КБ) — следим за ними отдельно
        r = subprocess.run([sys.executable, "-I", str(Path(__file__).resolve().parent / "address_space.py")], capture_output=True, text=True, encoding="utf-8", timeout=30).stdout.strip()
        print(r or "Свободные адреса не посчитаны")
    except Exception as e:
        print("Память не посчитана:", repr(e)[:80])
    for t, es in bad.items():
        print(f"  ×{len(es)} {es[-1].get('game_date')} {t} | {(es[-1].get('detail') or '')[:160]}")
    try:
        import time_audit as TA
        r = TA.report((now - datetime.timedelta(hours=1)).isoformat())
        print("Время за час:", TA.text(r) if r else "мало данных")
    except Exception as e:
        print("Время не посчитано:", repr(e)[:120])
    try:
        import screen_audit
        print("Экраны за 3 ч:", "; ".join(f"{k} {n}" for n, k, _ in screen_audit.top(3)[:5]) or "не открывали")
    except Exception as e:
        print("Экраны не посчитаны:", repr(e)[:100])
    try:
        import growth
        print(growth.table())
    except (OSError, ValueError, IndexError) as e:
        print("Роста ещё не записали:", repr(e)[:80])


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main(float(sys.argv[1]) if len(sys.argv) > 1 else 0.5)
