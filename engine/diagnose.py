"""Работа над ошибками (15.12.2026, требование пользователя): почему играем плохо — скриптом, без ИИ.

  python -I diagnose.py            — разбор: таблица, сила составов лиги, заявка, тренировки, тренеры, тактика,
                                     трансферы → data/diagnosis.json + событие в журнал (findings + действия)

Вызывается из advance.refresh_engine после каждого матча. Источник результатов — ТАБЛИЦА ЛИГИ из памяти игры
(matches.jsonl содержит матчи из веток, отменённых перезагрузкой сейва, — для итогов не годится).
Каждая находка: {area, severity 1..3, text, action} — action исполняет движок (или ставит задачу).
"""
import json
import struct
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "fmhook"))
sys.path.insert(0, str(HERE))
import fmmem as M  # noqa: E402
import fmlayout as L  # noqa: E402
import export_state as ES  # noqa: E402

DATA = HERE.parent / "data"
CLUB = "FC Baranovichi"
SUBS_MAX = 7


def club_teams(club):
    arr, n = M.u32(club + L.CLUB["teams"] + 4), M.u32(club + L.CLUB["teams"] + 8) & 0xFF
    return [t for t in struct.unpack(f"<{n}I", M.mem(arr, 4 * n)) if M.rtti(t) == ".?AVTEAM@@"]


def xi_strength(players):
    """Сила лучшего 4-4-2 по CA игры × знание позиции (rating.ca_score, шкала CA/10) — без учёта физсостояния.
    15.12: по role_score мы были 14-ми из 14, по CA — 7-ми (= прогноз игры) → сила только по CA."""
    import rating as R
    import formation
    pl = [p for p in players if (p.get("age") or 99) >= R.MIN_AGE]
    if len(pl) < 11:
        return 0.0, []
    sc = [{r: R.ca_score(p, r) for r in set(R.SLOTS_442)} for p in pl]
    a = formation.hungarian([[-s[r] for s in sc] for r in R.SLOTS_442])
    xi = [(R.SLOTS_442[i], pl[a[i]]["name"], round(sc[a[i]][R.SLOTS_442[i]], 2)) for i in range(11)]
    return round(sum(x[2] for x in xi) / 11, 2), xi


def league():
    """Таблица + паспортная сила XI каждого клуба лиги (кто реально сильнее)."""
    gd = ES.fm_date_to_iso(M.u32(ES.CURRENT_DATE))
    club = ES.find_club(CLUB)
    first = club_teams(club)[0]
    comp = M.u32(first + L.TEAM["comp"])
    rows = ES.read_table(comp, first)
    # сила: по командам из строк таблицы
    s = next(iter(ES._stages_of(comp)), None)
    teams = []
    if s:
        rows_p, n = M.u32(s + L.LEAGUE_STAGE["rows"]), M.u32(s + L.LEAGUE_STAGE["count"]) & 0xFF
        teams = [M.u32(rows_p + i * L.TABLE_ROW_SIZE) for i in range(n)]
    strength = {}
    for t in teams:
        name = M.fm_string(M.u32(t + L.TEAM["club"]) + L.CLUB["name_short"])
        pl = []
        for p in M.team_players(t):
            try:
                q = ES.read_player(p, gd)
                q["ca"] = struct.unpack("<h", M.mem(p + 0x14, 2))[0]
                pl.append(q)
            except OSError:                    # 15.12: у части игроков чужих клубов нет строки имени
                continue
        strength[name] = xi_strength(pl)[0]
    for r in rows:
        r["xi"] = strength.get(r["club"])
    order = sorted(strength, key=lambda k: -strength[k])
    for r in rows:
        r["xi_rank"] = order.index(r["club"]) + 1 if r["club"] in order else None
    return gd, rows


def squad_depth(club):
    """Заявка: годные в основе (≥16 лет, без травмы), сколько запасных выйдет, кого добрать из резерва."""
    import rating as R
    gd, first = R.squad(mode="fast")
    fit = [p for p in first if not p.get("injured") and (p.get("age") or 99) >= R.MIN_AGE]
    teams = club_teams(club)
    reserves = []
    for t in teams[1:]:
        for ptr in M.team_players(t):
            p = ES.read_player(ptr, gd)
            if (p.get("age") or 99) < R.MIN_AGE:
                continue
            p["ca"] = struct.unpack("<h", M.mem(ptr + 0x14, 2))[0]
            sc = {r: R.ca_score(p, r) for r in R.ROLE_POS}
            b = max(sc, key=sc.get)
            reserves.append({"name": p["name"], "age": p.get("age"), "ca": p["ca"], "best_role": b, "best": round(sc[b], 2)})
    reserves.sort(key=lambda p: -p["best"])
    return {"first_team": len(first), "fit": len(fit), "subs_possible": max(0, min(SUBS_MAX, len(fit) - 11)),
            "injured": [p["name"] for p in first if p.get("injured")],
            "too_young": [p["name"] for p in first if (p.get("age") or 99) < R.MIN_AGE],
            "reserves_top": reserves[:8], "first_team_players": first}


def coaches(club):
    """Оценки тренеров клуба по 9 категориям (CLUB+0x140, 0..100; MEMORY_MAP) → звёзды 90/70/50/30."""
    raw = M.mem(club + 0x140, 9)
    cats = ["Strength", "Aerobic", "Goalkeeping", "Tactics", "Ball Control", "Defending", "Attacking", "Shooting",
            "Set Pieces"]
    stars = lambda v: sum(v >= x for x in (30, 50, 70, 90)) + 1 if v else 0
    return {c: {"rating": v, "stars": stars(v)} for c, v in zip(cats, raw)}


def training_state(first):
    """Расписания: назначены ли свои (а не стандартные/пустые), нагрузка, тип контракта (P/T тренируются меньше)."""
    t = json.load(open(DATA / "training.json", encoding="utf-8")) if (DATA / "training.json").exists() else {}
    sch = t.get("schedules", {})
    rows = t.get("players", [])
    empty = [r["name"] for r in rows if sum(sch.get(r["schedule"], {}).values() or [0]) == 0]
    default = [r["name"] for r in rows if r["schedule"] in ("General", "General (P/T)", "General (Yth)")]
    pt = [r["name"] for r in rows if r.get("type") == "PT"]
    snaps = sorted((DATA / "attr_snapshots").glob("*.json")) if (DATA / "attr_snapshots").exists() else []
    return {"assigned": len(rows), "empty_schedule": empty, "default_schedule": default, "part_time": pt,
            "snapshots": [f.stem for f in snaps]}


def last_tactic():
    """Последние установки команды из журнала (решение движка) — для сверки с силой состава."""
    out = None
    with open(DATA / "events.jsonl", encoding="utf-8") as f:
        for line in f:
            if '"mentality=' in line and '"decision"' in line:
                out = line
    if not out:
        return {}
    e = json.loads(out)
    txt = e.get("reason") or e.get("detail") or ""
    vals = {}
    for part in txt.split(":", 1)[-1].split(","):
        if "=" in part:
            k, v = part.strip().split("=", 1)
            try:
                vals[k.strip()] = int(v.strip().split()[0])
            except ValueError:
                pass
    return {"date": e.get("game_date"), "values": vals}


def finance_track(club, gd):
    """15.12: баланс клуба (CLUB_FINANCE+4, £; экран $ = ×1.9) по датам → data/finance_track.json; темп за ≥ 14 дней и
    прогноз, через сколько месяцев кончатся деньги (после 11 подписаний и 2 тренеров зарплаты выше бюджета)."""
    import datetime
    fin = M.u32(club + L.CLUB["finance"])
    bal = struct.unpack("<i", M.mem(fin + L.CLUB_FINANCE["balance_gbp"], 4))[0]
    path = DATA / "finance_track.json"
    hist = json.load(open(path, encoding="utf-8")) if path.exists() else []
    hist = [h for h in hist if h["date"] < gd] + [{"date": gd, "balance_gbp": bal}]   # отменённые ветки — вон
    __import__("safe_json").dump(hist, path)
    d1 = datetime.date.fromisoformat(gd)
    old = [h for h in hist if (d1 - datetime.date.fromisoformat(h["date"])).days >= 14]
    per_month, months = None, None
    if old:
        h0 = old[-1] if len(old) < 4 else old[-4]
        days = (d1 - datetime.date.fromisoformat(h0["date"])).days
        per_month = round((bal - h0["balance_gbp"]) / days * 30)
        if per_month < 0:
            months = round(bal / -per_month, 1)
    return {"balance_gbp": bal, "per_month_gbp": per_month, "months_left": months}


def signing_state():
    tried = json.load(open(DATA / "signing_tried.json", encoding="utf-8")) if (DATA / "signing_tried.json").exists() else {}
    pend = [(k, v.get("slot"), v.get("offered")) for k, v in tried.items() if isinstance(v, dict) and v.get("offered")]
    return {"pending_offers": pend, "tried": len(tried)}


def diagnose():
    import fmapi
    club = ES.find_club(CLUB)
    gd, table = league()
    me = next((r for r in table if r.get("me")), {})
    depth = squad_depth(club)
    my_xi, my_xi_slots = xi_strength(depth.pop("first_team_players"))
    co = coaches(club)
    tr = training_state(None)
    tac = last_tactic()
    sg = signing_state()
    n = len(table) or 14
    f = []

    def add(area, sev, text, action):
        f.append({"area": area, "severity": sev, "text": text, "action": action})

    if me:
        if me["pos"] > n - 2:
            add("итог", 3, f"{me['pos']}-е место из {n}: {me['w']}-{me['d']}-{me['l']}, мячи {me['gf']}:{me['ga']}, "
                         f"{me['pts']} очк. (зона вылета)", "все пункты ниже — по приоритету")
        if me.get("xi_rank"):
            better = [r["club"] for r in table if (r.get("xi") or 0) > (me.get("xi") or 0)]
            add("состав", 3 if me["xi_rank"] > n // 2 else 2,
                f"паспортная сила XI {me.get('xi')} — {me['xi_rank']}-я из {n} (сильнее: {len(better)} клубов; "
                f"лучший {max((r.get('xi') or 0) for r in table)})",
                "усиление: подписание свободных агентов по слабейшим слотам (signing.auto) — главный рычаг")
        if me["ga"] > me["p"] * 1.5 or me["gf"] < me["p"]:
            add("игра", 2, f"забиваем {me['gf'] / max(1, me['p']):.1f}, пропускаем {me['ga'] / max(1, me['p']):.1f} за матч",
                "тактика от силы: слабее соперника → осторожнее (mentality ≤ 12, контратака), сильнее → атака")
    weak = sorted(my_xi_slots, key=lambda x: x[2])[:3]
    add("состав", 2, "слабейшие слоты: " + ", ".join(f"{s} {nme} {v}" for s, nme, v in weak),
        "искать усиление именно на эти позиции")
    if depth["subs_possible"] < SUBS_MAX:
        add("заявка", 3, f"запасных возможно {depth['subs_possible']} из {SUBS_MAX}: годных {depth['fit']} "
                         f"(травмы: {', '.join(depth['injured']) or '—'}; до 16 лет: {', '.join(depth['too_young']) or '—'})",
            "перевести лучших из резерва в основу: " + ", ".join(f"{p['name']} {p['best_role']} {p['best']}"
                                                                for p in depth["reserves_top"][:SUBS_MAX - depth['subs_possible']]))
    low = [c for c, v in co.items() if c != "Goalkeeping" and v["stars"] <= 2]
    if low:
        add("тренеры", 2, f"тренеры слабые: {len(low)} из 8 категорий ≤ 2★ ("
                          + ", ".join(f"{c} {co[c]['rating']}" for c in low) + ")",
            "нанять тренеров (staff_hire): каждый +10 к оценке категории ≈ +3% к цели тренировки")
    if tr["empty_schedule"] or tr["default_schedule"]:
        add("тренировки", 3, f"без своего расписания: {', '.join(tr['empty_schedule'] + tr['default_schedule'])}",
            "training.ensure_v3_typed()")
    if tr["part_time"]:
        add("тренировки", 1, f"частичная занятость (P/T, тренируются меньше): {len(tr['part_time'])} из {tr['assigned']}",
            "полные контракты лучшим (contracts) — тренировки и развитие")
    if len(tr["snapshots"]) < 2:
        add("тренировки", 1, "прогресс тренировок не измерен: снимков атрибутов " + str(len(tr["snapshots"])),
            "снимок атрибутов раз в 2 недели (training.attr_snapshot) и сравнение")
    if tac.get("values") and me.get("xi_rank") and me["xi_rank"] > n // 2 and tac["values"].get("mentality", 0) >= 15:
        add("тактика", 3, f"слабый состав ({me['xi_rank']}-й по силе), а настрой {tac['values']['mentality']}/20 "
                          f"(очень атакующий) — пропускаем", "tactics: настрой от разницы сил, не «атака всегда»")
    fin = finance_track(club, gd)
    try:                                              # 06.01.2009: стройка ($168 тыс.) считалась месячным расходом — «денег на 1.3 мес.» при прогнозе $167 тыс. до спонсора
        import money_plan
        mp = json.load(open(DATA / "money_plan.json", encoding="utf-8"))
        if fin["months_left"] is not None and mp["low_usd"] > money_plan.RESERVE_USD:
            fin["months_left"] = None
    except (OSError, ValueError, KeyError):
        pass
    if fin["months_left"] is not None and fin["months_left"] < 6:
        add("финансы", 3 if fin["months_left"] < 3 else 2,
            f"баланс £{fin['balance_gbp']:,}, темп {fin['per_month_gbp']:+,}/мес → денег на {fin['months_left']} мес.",
            "разгрузка зарплат (contracts.offload), пауза подписаний дороже медианы")
    if sg["pending_offers"]:
        add("трансферы", 1, f"ждут ответа предложения: {len(sg['pending_offers'])} (" +
            ", ".join(f"{s} {nme}" for nme, s, _ in sg["pending_offers"]) + ")", "ответы — после продвижения дней")
    f.sort(key=lambda x: -x["severity"])
    res = {"date": gd, "table": table, "me": me, "my_xi": my_xi, "my_xi_slots": my_xi_slots, "depth": depth,
           "coaches": co, "training": tr, "tactic": tac, "signing": sg, "finance": fin, "findings": f}
    __import__("safe_json").dump(res, DATA / "diagnosis.json")
    # 21.12.2026 (пользователь): без сыгранных матчей места нет
    place = f"{me.get('pos')}-е место" if (me or {}).get("p") else "лига не началась"
    fmapi.log({"type": "review", "text": f"Работа над ошибками ({gd}): {place}, сила XI {me.get('xi_rank')}-я",
               "detail": " | ".join(f"[{x['area']}] {x['text']} → {x['action']}" for x in f)})
    return res


def main():
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    r = diagnose()
    print(f"Дата {r['date']}")
    for t in r["table"]:
        print(f"{t['pos']:>2} {t['club']:<20} {t['p']} {t['w']}-{t['d']}-{t['l']} {t['gf']}:{t['ga']} {t['pts']:>2}  "
              f"сила XI {t.get('xi')} ({t.get('xi_rank')})" + ("  <<" if t.get("me") else ""))
    print("\nНаходки:")
    for x in r["findings"]:
        print(f" {'!' * x['severity']:<3} [{x['area']}] {x['text']}\n      → {x['action']}")


if __name__ == "__main__":
    main()
