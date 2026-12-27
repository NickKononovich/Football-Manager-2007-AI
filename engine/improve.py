"""Топ-10 улучшений клуба — по данным игры на сегодня (пользователь 16.12).
  python improve.py → data/improve.json

Раньше список был вписан текстом летом 2006-го («найма персонала нет», «нагрузка 96») и порядок стоял заранее. Теперь каждый пункт — число сейчас, цель и отставание;
порядок — по отставанию × весу. Решённое (отставания нет) из списка уходит само. Что делает скрипт — из его же записей: стройки, предложения, переводы."""
import datetime
import json
import struct
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "fmhook"), str(HERE.parent / "auto")]
import fmmem as M            # noqa: E402
import rating as R           # noqa: E402

DATA = HERE.parent / "data"
OUT = DATA / "improve.json"
WHERE = {"GK": "вратарь", "DR": "правый защитник", "DL": "левый защитник", "DC": "центр защиты", "MR": "правый полузащитник", "ML": "левый полузащитник",
         "MC": "центр поля", "FC": "нападение"}


def rd(name, default):
    try:
        return json.load(open(DATA / name, encoding="utf-8"))
    except (OSError, ValueError):
        return default


def day(iso):
    d = datetime.date.fromisoformat(iso)
    return f"{d.day:02d}.{d.month:02d}.{d.year}"


MON = ("января", "февраля", "марта", "апреля", "мая", "июня", "июля", "августа", "сентября", "октября", "ноября", "декабря")


def ru(iso):
    d = datetime.date.fromisoformat(iso)
    return f"{d.day} {MON[d.month - 1]}"


def fired(today, days=45):
    """Уволенные с выплатой за последние дни — из журнала: [(имя, дата)]."""
    out = {}
    try:
        with open(DATA / "events.jsonl", encoding="utf-8") as f:
            for ln in f:
                if '"Уволен ' not in ln:
                    continue
                e = json.loads(ln)
                d = e.get("game_date")
                if d and e["text"].startswith("Уволен ") and 0 <= (today - datetime.date.fromisoformat(d)).days <= days:
                    out[e["text"][7:].split(" (")[0]] = d
    except (OSError, ValueError):
        pass
    return sorted(out.items(), key=lambda t: t[1])


def base_text(b, today):
    """Конкретно (пользователь 16.12)."""
    a = b.get("asked")
    if b.get("ready"):
        return f"строится{' с ' + ru(a['date']) if a and a['agreed'] else ''}, {b['level'] + b['plus']} из 20 будет {ru(b['ready'])}"
    if b.get("why"):
        return b["why"]
    was = f"просили {ru(a['date'])} — {'согласились, уже построено' if a['agreed'] else 'отказ'}; " if a else "ещё не просили; "
    return was + (f"не хватает ${round(b['short_gbp'] * 1.9):,} на счету" if b.get("short_gbp") else f"следующая просьба {ru(max(b.get('next') or str(today), str(today)))}")


def hunt_text(rows, gap, next_day):
    """Что с покупкой: последний, кому предлагали, его ответ, что мешает и когда дальше."""
    out = []
    last = max(rows, key=lambda v: v["date"], default=None)
    if last:
        over = last.get("over") or ""
        why = "отказ из-за зарплаты" if "wage" in over else "совет не дал нужную зарплату" if "лимит" in over else "клуб его не отпустил" if "negotiation" in over or "просят" in over else "отказ: " + over[:60] if over else "ждём ответа"
        out.append(f"последнее предложение: {last['name']}, {ru(last['date'])} — {why}")
    else:
        out.append("предложений ещё не было")
    out.append(f"новые ждут: зарплаты выше потолка совета на ${gap:,}, отдаём лишних в аренду, с 25 июля увольняем оставшихся" if gap > 0 else f"следующий поиск {ru(next_day)}")
    return "; ".join(out)


def build():
    M.attach()
    gd, pl = R.squad(reserves=True)
    today = datetime.date.fromisoformat(gd)
    main = [p for p in pl if p["team"] == 0]
    sent = rd("transfers_sent.json", {})
    ago = lambda iso: (today - datetime.date.fromisoformat(iso)).days
    waiting = [v for v in sent.values() if v.get("sent") and not v.get("over") and 0 <= ago(v["date"]) <= 30 and v["name"] not in {p["name"] for p in pl}]
    items = []

    def add(what, now, goal, lack, weight, why, does):
        """lack — доля отставания от цели 0…1."""
        if lack > 0.01:
            items.append({"what": what, "now": now, "goal": goal, "lack": round(min(lack, 1), 2), "score": round(min(lack, 1) * weight, 3), "why": why, "does": does})

    club = rd("club.json", {})
    # 1. базы и стадион
    for b in club.get("bases", []):
        add(b["name"].capitalize(), f"{b['level']} из 20", "20 из 20", (20 - b["level"]) / 20, 1.0,
            "поднимает все девять оценок тренировок" if b["code"] == 1 else "чем выше, тем сильнее новые юниоры",
            base_text(b, today))
    st = club.get("stadium") or {}
    if st:
        w = st.get("work")
        add("Стадион", f"{st['capacity']} мест", f"{st['demand']} (столько хотят прийти)", 1 - st["capacity"] / max(st["demand"], 1), 0.7, "мест меньше, чем желающих: теряем выручку",
            (f"строится +{w['seats']}" + (f" с {ru(st['begun'])}" if st.get("begun") else "") + f", готово {ru(w['ready'])}") if w else "стройки нет; расширим, когда окупится за три года")
    wg = (club.get("money") or {}).get("wages") or {}
    over_cap = max(0, (wg.get("now") or 0) - (wg.get("cap") or 10 ** 9))
    jobs = rd("job_last.json", {})
    import search_window as SW
    buys = ("Усиление слабых позиций", "Точный нападающий", "Покупка на вырост", "Покупка белорусов")

    def after(job, gap):
        """Дата следующего запуска; поиск игроков — не раньше ближайшего окна."""
        d = max(today, datetime.date.fromisoformat(jobs[job]) + datetime.timedelta(days=gap)) if job in jobs else today
        return str(SW.next_open(d) if job in buys else d)
    # 2. состав против своей лиги (next_league.rival_league): каждая позиция отдельно
    import next_league
    try:
        lg = next_league.fresh()
    except Exception as e:
        __import__("fmapi").log({"type": "alert", "text": "Сравнение с лигой не удалось", "detail": repr(e)[:150]})
        lg = rd("next_league.json", {})
    whose = lg.get("league") or "лиги"
    for role, rows in (lg.get("positions") or {}).items():
        for x in rows:
            if x["gap"] > 0.3:
                v = [s["name"] for s in waiting]
                add(f"Усилить: {WHERE.get(role, role)}", f"{x['who'].split()[-1]} {x['us']}", f"{x['middle']} — середина {whose} (лучший {x['best']})", x["gap"] / x["middle"] * 2.5, 0.9,
                    f"слабее середины {whose}", hunt_text([s for s in sent.values() if s.get("role") == role and s.get("sent")], over_cap, after("Усиление слабых позиций", 7)))
    # 3. точность нападающих
    import striker as ST
    fc = sorted((p for p in main if R.familiarity(p["position_raw"], "FC") >= 0.9), key=lambda p: -p["ca"])[:3]
    if fc:
        a = lambda p: (p.get("attributes") or p.get("attrs") or p).get("Finishing") or 0
        avg = sum(map(a, fc)) / len(fc)
        hunt = [v["name"] for v in waiting if v.get("striker")]
        add("Точность нападающих", ", ".join(f"{p['name'].split()[-1]} {a(p)}" for p in fc), "15 из 20", (15 - avg) / 15, 1.0, "много ударов, мало голов",
            hunt_text([v for v in sent.values() if v.get("striker") and v.get("sent")], over_cap, after("Точный нападающий", 14)))
    # 4. тренеры: самая слабая из девяти категорий
    sb = rd("staff_board.json", {})
    if sb.get("categories"):
        c = min(sb["categories"], key=lambda x: x["now"])
        add(f"Тренер: {c['name']}", f"{c['now']} ({c['coach']})", "100", (100 - c["now"]) / 100, 1.0, "самая слабая из девяти категорий тренировок",
            (lambda ds: (f"последние предложения тренерам: {ru(ds[-1])}; " if ds else "предложений тренерам не было; "))(sorted(str(v.get("date")) for v in rd("coach_sent.json", {}).get("offers") or [] if v.get("date")))
            + f"следующий поиск {ru(after('Набор тренеров', 7 if SW.is_open(today) else 28))}")
    # 5. травмы
    hurt = [p["name"].split()[-1] + (f" (до {ru(p['out_until'])})" if p.get("out_until") else "") for p in main if p["injured"]]
    phys = next((o for o in sb.get("others", []) if o["role"].startswith("Физио")), {})
    add("Травмы", f"{len(hurt)} из {len(main)}: " + ", ".join(hurt), "не больше двух", max(0, len(hurt) - 2) / 8, 0.8, "основа играет не сильнейшим составом",
        f"физиотерапевт {phys.get('best', '—')} из 100; замены поднимаются из дубля")
    # 6. сыгранность и форма
    xi, _ = R.pick_442(pl)
    con = sum(p["condition"] for p in xi) / len(xi)
    add("Игровая форма основы", f"{con:.0f} %", "90 %", (90 - con) / 90, 0.8, "форма растёт только в матчах", "товарищеские перед сезоном, свежие игроки в ротации")
    # 7. лишние зарплаты
    import contracts as C
    cons = C.read_memory()
    extra = [p for p in pl if p["team"] == 1 and p["ca"] >= 45]
    wage = lambda ps: sum((cons.get(p["name"]) or {}).get("wage") or 0 for p in ps)
    total = wage(pl)
    listed = rd("transfer_list.json", {})
    if total:
        add("Лишние зарплаты", f"{len(extra)} игроков дубля, ${wage(extra):,.0f} в месяц", "0", wage(extra) / total, 0.9, "платим тем, кто не играет в основе",
            "; ".join(x for x in (
                "выставлены на продажу: " + ", ".join(f"{p['name'].split()[-1]} ({ru(listed[p['name']])})" for p in extra if p["name"] in listed) if any(p["name"] in listed for p in extra) else "",
                "уволены: " + ", ".join(f"{n.split()[-1]} ({ru(d)})" for n, d in fired(today)) if fired(today) else "", "предлагаем их в аренду, кого не возьмут — увольняем с 25 июля") if x))
    # 8. контракты основы, которые скоро кончатся
    import squad_plan as SP
    keep = SP.plan(pl, gd)["keep"]
    soon = [(p["name"].split()[-1], (cons.get(p["name"]) or {}).get("end_year")) for p in pl if p["name"] in keep and (cons.get(p["name"]) or {}).get("end_year") == today.year]
    asked = rd("contracts_sent.json", {})
    add("Контракты основы", "кончаются в этом году: " + ", ".join(n for n, _ in soon), "ни одного", len(soon) / 10, 0.9, "уйдут бесплатно",
        "новые условия предложены: " + (", ".join(n for n, _ in soon if any(k.split()[-1] == n and 0 <= ago(v["date"]) < 60 for k, v in asked.items())) or "пока никому, очередь раз в месяц"))
    # 9. деньги
    mp = rd("money_plan.json", {})
    if mp:
        net = 1.2 * mp.get("per_home_game", 0) + (mp["drift_month"] if mp.get("drift_month") is not None else
                                                  mp.get("tv_month", 0) - mp.get("players_month", 0) - mp.get("staff_month", 0) - mp.get("other_month", 0))
        add("Доходы клуба", f"{'+' if net >= 0 else '−'}${abs(net):,.0f} в обычный месяц", "в плюсе каждый месяц", -net / max(mp.get("balance_usd", 1) / 12, 1), 0.8,
            "живём на деньги спонсора", "растут с местом в лиге, стадионом и рейтингом страны")
    # 10. уровень лиги
    if club.get("league_rating"):
        add("Рейтинг лиги Беларуси", f"{club['league_rating']} из 20", "20", (20 - club["league_rating"]) / 20, 0.6, "от него телеправа, спонсоры и согласие сильных игроков",
            f"следующий пересчёт — июль {today.year + (today.month > 7)}, от мест наших клубов в Европе")
    items.sort(key=lambda x: -x["score"])
    res = {"date": gd, "total": len(items), "items": items[:10]}
    __import__("safe_json").dump(res, OUT)
    return res


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    r = build()
    print(r["date"], "всего пунктов", r["total"])
    for n, x in enumerate(r["items"], 1):
        print(f"{n}. {x['what']}: {x['now']} → {x['goal']} (отставание {x['lack']:.0%}) | {x['why']} | {x['does']}")
