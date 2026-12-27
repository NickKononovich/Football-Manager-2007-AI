"""Цена игрока против его пользы и — в конце сезона, скриптом, без ИИ.

  python value_audit.py       → таблица по сегодняшнему составу (ничего не меняет)
  python value_audit.py save  → то же и запись в data/value_audit.json

28.07.2010 (пользователь после пятого вратаря за $4 050 в месяц). Для каждого: сколько платим в год и до конца контракта, сколько стоит
по оценке игры, сколько официальных матчей сыграл, насколько слабее основа без него, сколько своих сильнее на его месте, дорастёт ли до основы.
Группы: основа, запас, растёт, на продажу (нам не нужен, а стоит дороже оставшихся зарплат), лишний (и не нужен, и не стоит).
Подписания с прошлого разбора: нужно / не нужно и во что обошлось, по правилам, которые их привели.
Итог не отчёт, а действие: «на продажу» и «лишний» уходят в transfer_list.spare — зимнее окно начинается сразу после сезона."""
import datetime
import json
import re
import struct
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "fmhook"), str(HERE.parent / "auto")]
import fmmem as M            # noqa: E402
import rating as R           # noqa: E402

DATA = HERE.parent / "data"
OUT = DATA / "value_audit.json"
CORE_SHARE, COVER_SHARE = 0.5, 0.2       # доля официальных матчей: игрок основы; полезный запасной
COVER = 2                                # столько своих сильнее на месте — запас уже есть
DEAR = 2.0                               # зарплата во столько раз выше середины своей группы — дорого
AHEAD, SOON = 4, 2                       # растёт тот, кто через столько лет в основе, а во втором составе — не позже SOON (растут и остальные)
STAR_AGE, STAR_PA = 24, 170              # будущая звезда — растим и продаём (правило пользователя), даже если в основу не проходит
VERSION = 3                              # 3 — без уходящих даром (_leaving); 2 — «растёт» по будущему составу; старый разбор этого сезона пересчитывается один раз
REAL_FEE = 2                             # игра списывает сумму перехода дважды (transfers.real)
LEAVE_DAYS = 60                          # контракт кончается так скоро — в расчёт на следующий сезон не идёт
VALID_DAYS = 120                         # решения разбора действуют одно зимнее окно


def _load(name, default):
    try:
        return json.load(open(DATA / name, encoding="utf-8"))
    except (OSError, ValueError):
        return default


def better(pl, role, power, name=None):
    """Свои (вместе с дублем), кто на этом месте сильнее power; травмированные надолго тоже свои — они вернутся."""
    return [q["name"] for q in pl if q["name"] != name and R.familiarity(q["position_raw"], role) >= 0.9 and R.ca_score(q, role) > power]


def crowded(pl, role, ca, pa, power):
    """Кандидат на место, где своих хватает: COVER и больше сильнее его сейчас, и столько же останутся сильнее, даже если он дорастёт до потолка."""
    if len(better(pl, role, power)) < COVER:
        return False
    top = power * max(pa or ca, ca) / max(ca, 1)
    return sum(R.ca_score(q, role) * max(q["pa"], q["ca"]) / max(q["ca"], 1) > top for q in pl if R.familiarity(q["position_raw"], role) >= 0.9) >= COVER


def _power(pl):
    fit = [{**p, "sharp": 100.0, "condition": 100.0, "morale": None, "season": None, "injured": False} for p in pl if (p.get("age") or 0) >= R.MIN_AGE]
    return sum(q["scores_ca"][R.SLOTS_442[i]] for i, q in enumerate(R.pick_442(fit)[0]))


def future(pl):
    """Где игрок будет через 0…AHEAD лет, если растут все наши: «основа», «запас» (второй состав) или None. → {имя: [по годам]}
    16.12.2010 (пользователь) считалось против
    сегодняшней основы, и нужными вышли все 11 подписаний года — даже Гыржоабэ, Кумаре и Симеонов, которых свои же молодые не пустят в состав."""
    import prospects as P
    base = [{**p, "condition": 100.0, "sharp": 100.0, "morale": None, "season": {}, "form": None, "injured": False} for p in pl if (p.get("age") or 0) >= R.MIN_AGE]
    out = {p["name"]: [] for p in base}
    for y in range(AHEAD + 1):
        g = [{**P.grown(p, y), "injured": False} for p in base]
        xi = {p["name"] for p in R._pick_442(g)[0]}
        rest = [p for p in g if p["name"] not in xi]
        two = {p["name"] for p in R._pick_442(rest)[0]} if len(rest) >= 11 else set()
        for p in g:
            out[p["name"]].append("основа" if p["name"] in xi else "запас" if p["name"] in two else None)
    return out


_WORTH = {}


def not_needed(uid):
    """Перед предложением — той же меркой, что и разбор в конце сезона: где новичок будет у нас через 0…AHEAD лет. → причина не звать или None.
    31.12.2010: Бургос (26, FC 130) позван за $28 000 «сразу в основу» и Потапов (20, 126/165) «на вырост», а по составу первый — запас на год,
    второй не попадает и в запас все четыре года."""
    import struct
    import scout as SC
    gd, pl = R.squad(reserves=True)
    key = (str(gd), int(uid), len(pl))
    if key in _WORTH:
        return _WORTH[key]
    pv = SC.by_uid(int(uid))
    if not pv or pv in {q["ptr"] for q in pl}:
        return None
    p = R.ES.read_player(pv, gd)
    ca, pa = struct.unpack("<hh", M.mem(pv + 0x14, 4))
    p.update(ca=ca, pa=pa, ptr=pv, name=f"{p['name']} #{uid}")      # тёзка в составе не должен подменить новичка
    s = {r: R.ca_score(p, r) for r in R.ROLE_POS}
    p.update(scores_ca=s, scores=dict(s), best=max(s.values()), best_role=max(s, key=s.get))
    age, years = p.get("age") or 99, future(pl + [p]).get(p["name"]) or []
    if age <= STAR_AGE and pa >= STAR_PA:
        ok = True                                    # будущая звезда — растим и продаём (правило пользователя)
    elif age <= 23:
        ok = "основа" in years or "запас" in years[:SOON + 1]
    else:
        ok = "основа" in years[:2]                   # взрослый нужен в основу сейчас, запасных своих хватает
    _WORTH[key] = None if ok else "по годам у нас: " + ", ".join(v or "вне состава" for v in years)
    return _WORTH[key]


def _how(uid, name):
    """Каким правилом и когда взят: (дата, правило, сумма перехода $)."""
    t, w = _load("transfers_sent.json", {}).get(str(uid)), _load("willing_sent.json", {}).get(str(uid))
    got = [(t["date"], "на вырост" if t.get("prospect") else "усиление", t.get("usd") or 0)] if t and t.get("sent") else []
    got += [(w["date"], "дыра в составе", 0)] if w and w.get("sent") else []
    return max(got) if got else (None, "свой / раньше записей", 0)


def _leaving(gd, cons):
    """Не продлят, и контракт кончается за LEAVE_DAYS: через месяц их нет, сравнивать с ними остальных нельзя. → {имя}
    03.11.2012: Сингха (DC 141) разбор отправил на продажу — «сильнее него пятеро», а трое из них уходят 30.11, и он нужен заменой."""
    import outgrown as G
    today = datetime.date.fromisoformat(str(gd)[:10])
    ends = {n: (cons.get(n) or {}).get("end") for n in G.refusers(str(gd)[:10])}
    return {n for n, e in ends.items() if e and 0 <= (datetime.date.fromisoformat(e[:10]) - today).days <= LEAVE_DAYS}


def audit(since=None):
    """→ {"date", "players": [...], "signings": [...], "sell": [имена], "total": {...}}"""
    import contracts as C
    import squad_plan as S
    M.attach()
    gd, pl = R.squad(reserves=True)
    today = datetime.date.fromisoformat(str(gd)[:10])
    since = since or str(today.replace(year=today.year - 1))
    cons = C.read_memory()
    gone = _leaving(gd, cons)
    stay = [p for p in pl if p["name"] not in gone]
    keep = S.plan(stay, gd, save=not gone)["keep"]
    view = {x["name"]: x for x in _load("squad_view.json", {}).get("players", [])}
    try:
        quota = set(S.quota_keep(pl))
    except Exception:
        quota = set()
    games = {}
    for p in pl:
        s = p.get("season") or {}
        games[p["name"]] = max(0, (s.get("starts") or 0) + (s.get("subs") or 0) - ((s.get("friendly") or {}).get("games") or 0))
    most, whole = max(games.values(), default=0) or 1, _power(stay)
    rows, ahead = [], future(stay)
    for p in pl:
        c, v = cons.get(p["name"]) or {}, view.get(p["name"]) or {}
        wage = c.get("wage") or 0
        if (p.get("age") or 0) < 18 or not wage or c.get("kind") in ("LOAN_CONTRACT", "Youth Contract"):
            continue
        end = c.get("end")
        months = max(0, (datetime.date.fromisoformat(end) - today).days) / 30.4 if end else 0
        role = v.get("role") or p["best_role"]
        role = role if role in p["scores_ca"] else p["best_role"]
        above = better(stay, role, p["scores_ca"][role], p["name"])
        eta = v.get("eta")
        wait = (datetime.date.fromisoformat(eta) - today).days / 30.4 if eta else None
        x = {"name": p["name"], "age": p["age"], "role": role, "ca": p["ca"], "pa": p["pa"], "wage": wage, "left_usd": round(wage * months),
             "value_usd": round((p.get("value_gbp") or 0) * 1.9), "games": games[p["name"]], "share": round(games[p["name"]] / most, 2),
             "without": round(whole - _power([q for q in stay if q["name"] != p["name"]]), 2), "better": len(above), "eta_months": None if wait is None else round(wait),
             "end": end, "quota": p["name"] in quota, "plan": keep.get(p["name"], "")}
        first = x["plan"].startswith("основа") or x["share"] >= CORE_SHARE
        cover = x["plan"].startswith("замена") or x["without"] > 0 or x["share"] >= COVER_SHARE and len(above) <= COVER
        x["future"] = ahead.get(p["name"]) or []
        star = (p.get("age") or 99) <= STAR_AGE and (p["pa"] or 0) >= STAR_PA
        grows = star or (p.get("age") or 99) <= 23 and ("основа" in x["future"] or "запас" in x["future"][:SOON + 1])
        x["group"] = "уходит" if p["name"] in gone else "основа" if first else "запас" if cover else "растёт" if grows else "квота" if x["quota"] else "на продажу" if x["value_usd"] > x["left_usd"] else "лишний"
        x["came"], x["rule"], fee = _how(struct.unpack("<i", M.mem(p["ptr"] + 0xEC, 4))[0], p["name"])
        x["fee_usd"] = fee * REAL_FEE
        paid = wage * max(0, (today - datetime.date.fromisoformat(x["came"])).days) / 30.4 if x["came"] else 0
        x["game_usd"] = round(wage * 12 / x["games"]) if x["games"] else None      # во что обошёлся один матч за год
        x["profit_usd"] = round(x["value_usd"] - x["fee_usd"] - paid) if x["came"] else None
        rows.append(x)
    for g in {x["group"] for x in rows}:
        mid = sorted(x["wage"] for x in rows if x["group"] == g)
        mid = mid[len(mid) // 2]
        for x in rows:
            if x["group"] == g:
                x["dear"] = round(x["wage"] / mid, 1) if x["wage"] > DEAR * mid else None
    signed = []
    for x in rows:
        if x["came"] and x["came"] >= since:
            ok = x["group"] in ("основа", "запас", "растёт") or x["group"] == "уходит" and x["share"] >= COVER_SHARE
            signed.append({k: x[k] for k in ("name", "role", "came", "rule", "wage", "fee_usd", "games", "group", "better", "profit_usd")} | {"needed": ok})
    waste = [x for x in rows if x["group"] in ("на продажу", "лишний")]
    rows.sort(key=lambda x: (["основа", "запас", "растёт", "квота", "на продажу", "лишний", "уходит"].index(x["group"]), -x["wage"]))
    return {"date": str(today), "since": since, "players": rows, "signings": sorted(signed, key=lambda x: x["came"]), "sell": [x["name"] for x in waste],
            "total": {"wages": sum(x["wage"] for x in rows), "waste_month": sum(x["wage"] for x in waste), "waste_left": sum(x["left_usd"] for x in waste),
                      "waste_value": sum(x["value_usd"] for x in waste)}}


def left_early(since, names):
    """Подписаны с since и уже ушли: по журналу. 16.12.2010: Гыржоабэ (взят 09.07, 0 матчей, отпущен 13.12 с выплатой $70 000) в разбор
    подписаний не попадал — смотрели только нынешний состав. → [(имя, когда взят, когда ушёл, выплата $)]"""
    came, gone = {}, {}
    for ln in open(DATA / "events.jsonl", encoding="utf-8", errors="replace"):
        if "Подписание подтверждено: " not in ln and '"Расторжение: ' not in ln:
            continue
        try:
            e = json.loads(ln)
        except ValueError:
            continue
        t, day = e.get("text") or "", e.get("game_date") or ""
        if day < since:
            continue
        if t.startswith("Подписание подтверждено: "):
            came[t.split(": ", 1)[1].split(" set to sign")[0].strip()] = day
        elif t.endswith("— отпускаем"):
            m = re.search(r"просит \$([\d,]+)", e.get("detail") or "")
            gone[t.split(": ", 1)[1].split(" — ")[0].strip()] = (day, int(m[1].replace(",", "")) if m else 0)
    return [(n, came[s], d, fee) for n, (d, fee) in gone.items() for s in came if n.split()[-1] == s.split()[-1] and n not in names and came[s] <= d]


def to_sell(gd):
    """Кого разбор конца сезона решил продать, пока он свежий (VALID_DAYS); пробный запуск решений не пишет."""
    d = _load("value_audit.json", {})
    if not d.get("season_end") or not 0 <= (datetime.date.fromisoformat(str(gd)[:10]) - datetime.date.fromisoformat(d["date"])).days <= VALID_DAYS:
        return set()
    return set(d.get("sell") or [])


def season_over(gd):
    """Лига доиграна: впереди в этом году нет матчей чемпионата, а сыгранные есть."""
    import fixtures as FX
    y = str(gd)[:4]
    return str(gd)[5:7] in ("10", "11", "12") and not any(x["date"][:4] == y and x["comp"].startswith("BLR_") and "CUP" not in x["comp"] and x["date"] >= str(gd)
                                                    and not x.get("score") for x in FX.fixtures())


def run():
    """Раз в год, при первом обновлении после последнего тура."""
    import fmapi
    gd = str(R.squad()[0])[:10]
    old = _load("value_audit.json", {})
    again = old.get("season_end") and old["date"][:4] == gd[:4]
    if again and old.get("version", 1) >= VERSION or not season_over(gd):
        return None
    d = audit(old["since"] if again else old["date"] if old.get("season_end") else None) | {"season_end": True, "version": VERSION}
    __import__("safe_json").dump(d, OUT)
    t, line = d["total"], lambda x: f"{x['name']} ({x['role']}, ${x['wage']:,}/мес, матчей {x['games']}, сильнее него {x['better']}, оценка ${x['value_usd']:,} против ${x['left_usd']:,} зарплат)"
    fmapi.log({"type": "decision", "text": f"Цена и польза: на продажу {len(d['sell'])}, лишних зарплат ${t['waste_month']:,} из ${t['wages']:,} в месяц",
               "detail": "; ".join(line(x) for x in d["players"] if x["name"] in d["sell"])[:1500] or "лишних нет"})
    idle = sorted((x for x in d["players"] if x["name"] not in d["sell"]), key=lambda x: -(x["game_usd"] or x["wage"] * 12))[:8]
    fmapi.log({"type": "review", "text": "Дороже всего за матч: " + ", ".join(f"{x['name'].split()[-1]} ${x['game_usd'] or x['wage'] * 12:,}" for x in idle[:4]),
               "detail": "; ".join(f"{x['name']}: ${x['wage']:,}/мес, матчей {x['games']}, по годам: {', '.join(q or 'вне состава' for q in x['future'])}" for x in idle)[:1500]})
    bad = [x for x in d["signings"] if not x["needed"]]
    fmapi.log({"type": "review", "text": f"Подписания сезона: нужны {len(d['signings']) - len(bad)} из {len(d['signings'])}",
               "detail": "; ".join(f"{x['name']} ({x['role']}, {x['rule']}, {x['came']}, ${x['wage']:,}/мес): не понадобился, сильнее него {x['better']}" for x in bad)[:1200] or "все пригодились"})
    early = left_early(d["since"], {x["name"] for x in d["players"]})
    if early:
        fmapi.log({"type": "review", "text": "Взяли зря и отпустили: " + ", ".join(n for n, *_ in early),
                   "detail": "; ".join(f"{n}: взят {a}, ушёл {z}, выплата ${fee:,}" for n, a, z, fee in early)[:1200]})
    dear = [x for x in d["players"] if x["dear"] and x["name"] not in d["sell"]]
    if dear:
        fmapi.log({"type": "review", "text": f"Дорогие для своей роли: {len(dear)}", "detail": "; ".join(f"{x['name']} ({x['group']}) ${x['wage']:,}/мес — в {x['dear']} раза выше середины, контракт до {x['end']}" for x in dear)})
    return d


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    r = audit()
    if "save" in sys.argv:
        __import__("safe_json").dump(r, OUT)
    for x in r["players"]:
        print(f"{x['group']:<11}{x['name'][:23]:<24}{x['role']:<4}{x['age']} {x['ca']}/{x['pa']} ${x['wage']:>5} до {str(x['end'])[:4]} матчей {x['games']:>2} без него −{x['without']:<5} сильнее {x['better']} "
              f"до основы {x['eta_months']} оценка ${x['value_usd']:,} зарплат ${x['left_usd']:,}" + (f" ДОРОГО ×{x['dear']}" if x["dear"] else ""))
    print(r["total"])
    for x in r["signings"]:
        print("нужен   " if x["needed"] else "НЕ НУЖЕН", x)
