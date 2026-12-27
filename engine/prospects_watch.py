"""Юниоры под наблюдением (пользователь 20.12.2026).
  python prospects_watch.py → data/prospects_watch.json (+ data/squad_view.json для вкладки «Состав»)

Раз в игровую неделю (auto/advance.py, работа «Юниоры под наблюдением») по каждому нашему молодому: где он (основа / дубль / аренда),
уровень и потолок, рост по месяцам (история CA копится здесь же, data/prospects_watch_hist.json; старые месяцы — из attr_snapshots),
лучшая роль и разрыв с нашим основным на этом месте, тренировки, минуты за 30 дней и готовность: куда его можно пускать сейчас и когда
он догонит основного при нынешнем темпе роста. Только чтение и правила, никаких решений «на глаз».

Кто юниор (PROSPECT_AGE, HORIZON_YEARS): до 21 года включительно и потолок (PA) не ниже медианы CA основы ИЛИ по модели роста
(prospects.future, та же, что у покупок на вырост) за три сезона догоняет основного на своём месте.

Готовность (READY_*): сила на месте, где он ближе всего к основному (шкала rating.ca_score, 1..20), против слабейшего основного на этом месте:
  «основа» — не слабее основного; «скамейка» — отстаёт не больше READY_BENCH или сильнее лучшего запасного на этом месте;
  «кубок/товарищеские» — отстаёт не больше READY_CUP; иначе «пока рано». Травма и возраст младше допуска лиги (rating.MIN_AGE) — «пока рано».
  Силы и практика уровень не меняют (правило пользователя), только пишутся в.
rating.talents (последнее место в запасе и выход при крупном счёте, auto/match.py) берёт готовых отсюда — ready_names()."""
import datetime
import json
import struct
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "fmhook")]
import fmmem as M            # noqa: E402
import rating as R           # noqa: E402

DATA = HERE.parent / "data"
OUT = DATA / "prospects_watch.json"
HIST = DATA / "prospects_watch_hist.json"
VIEW = DATA / "squad_view.json"

PROSPECT_AGE = 21            # юниор — до 21 года включительно
HOME_NATION = "Belarus"      # 22.12.2026: юниоры — наши белорусские ребята (купленные молодые легионеры — не юниоры)
HORIZON_YEARS = 3            # «догонит основного за три сезона» по модели роста
READY_XI = 0.0               # отставание от слабейшего основного на месте (шкала 1..20): не больше — «основа»
READY_BENCH = 1.0            # ≈ 10 пунктов CA: замена на полчаса без потери игры
READY_CUP = 2.5              # ≈ 25 пунктов CA: кубок со слабым соперником и товарищеские
GROWTH_MIN_DAYS = 56         # темп роста по факту — если история длиннее двух месяцев, иначе по модели
GROWTH_WINDOW = 183          # темп считаем за последние полгода
SUB_MIN = 25                 # минут за выход на замену (точных минут в памяти нет: старт = 90)
BENCH_READY = ("основа", "скамейка")
FRIENDLY_READY = BENCH_READY + ("кубок/товарищеские",)
POS_STRIP = ("GK", "DL", "DC", "DR", "DMC", "ML", "MC", "MR", "AML", "AMC", "AMR", "FC")
CLUB = "FC Baranovichi"


def _load(path, default):
    try:
        return json.load(open(path, encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _sc(p, r):
    return (p.get("scores_ca") or p["scores"])[r]


def _uid(p):
    return struct.unpack("<i", M.mem(p["ptr"] + 0xEC, 4))[0]


def _days(a, b):
    return (datetime.date.fromisoformat(b[:10]) - datetime.date.fromisoformat(a[:10])).days


def model_ca(ca, pa, age, mind, months):
    """Уровень через months месяцев по модели prospects.future (доля разрыва «потолок − уровень» за год по возрасту, не больше MAX_YEAR)."""
    import prospects as P
    for m in range(int(months)):
        a = age + m / 12.0
        rate = next(r for top, r in P.RATE if a <= top)
        ca = min(pa, ca + (min(P.MAX_YEAR, (pa - ca) * rate) + (mind if pa > ca else 0)) / 12.0)
    return ca


def cells(p):
    """Оценка мест 1..20 как в карте позиций игры: rating.cell (своя клетка или соседняя с поправкой — так её берёт матч); вратарь — роль GK."""
    raw = p.get("position_raw") or []
    out = {}
    for r in POS_STRIP:
        try:
            out[r] = raw[0] if r == "GK" else R.cell(raw, r) if len(raw) >= 25 else round(R.familiarity(raw, r) * 20)
        except Exception:
            out[r] = None
    return out


# ---------- где игрок ----------
def _team_of(ptr):
    """Команда, за которую он играет сейчас (тот же геттер, что training._away: виртуальная база +0xFC). Вызов игры — только в прогоне."""
    vb = ptr + M.u32(M.u32(ptr + 4) + 4) + 4
    return int(M.get("/call", ro=1, fn=hex(M.u32(M.u32(vb) + 0xFC)), this=hex(vb), args="")["ret"], 16)


def where(p, club, live, away_names):
    """(«основа»|«дубль»|«аренда», клуб аренды или None)."""
    if live:
        try:
            t = _team_of(p["ptr"])
            if t and M.u32(t + 0x38) != club:
                return "аренда", M.fm_string(M.u32(t + 0x38) + 0x20)
        except Exception:
            pass
    if p["name"] in away_names:
        return "аренда", None
    return ("основа" if p.get("team") == 0 else "дубль"), None


# ---------- тренировки ----------
def _training(p, plan, posrows, live, names):
    t = {}
    row = next((x for x in plan.get("players", []) if x.get("name") == p["name"]), None)
    if row:
        t["schedule"] = row.get("schedule")
    pos = next((x for x in posrows if x.get("name") == p["name"]), None)
    if pos and pos.get("training"):
        t["position"] = pos["training"]
    if live and (not row or not pos):
        import training as T
        try:
            if not row and names:
                i = T.player_schedule(p["ptr"])
                t["schedule"] = names[i] if i is not None and 0 <= i < len(names) else i
            if not pos:
                import positions
                code = {v: k for k, v in {**positions.CODES, "AML": 0x1000, "AMR": 0x800, "WBL": 0x40, "WBR": 0x20}.items()}
                learn = [code.get(c, hex(c)) for c in T.position_training(p["ptr"])]
                if learn:
                    t["position"] = learn
        except Exception:
            pass
    return t


# ---------- история ----------
def _backfill(name, age):
    """CA по месячным снимкам атрибутов (там только основа): [(дата, ca)]."""
    out = []
    for f in sorted((DATA / "attr_snapshots").glob("*.json")):
        try:
            s = json.load(open(f, encoding="utf-8"))
        except (OSError, ValueError):
            continue
        x = (s.get("players") or {}).get(name)
        if x and x.get("ca") and (x.get("age") is None or abs((x["age"] or 0) - age) <= 10):
            out.append([s.get("date") or f.stem, x["ca"]])
    return out


def _growth(ca_hist, today):
    """Темп роста CA в месяц по факту за последние GROWTH_WINDOW дней (None, если истории меньше GROWTH_MIN_DAYS)."""
    pts = [x for x in ca_hist if 0 <= _days(x[0], today) <= GROWTH_WINDOW]
    if len(pts) < 2:
        return None
    (d0, c0), (d1, c1) = pts[0], pts[-1]
    days = _days(d0, d1)
    return round((c1 - c0) / (days / 30.44), 2) if days >= GROWTH_MIN_DAYS else None


def _minutes(apps, today, first_team_apps):
    """Минуты за 30 дней: разница сезонной статистики (старты × 90 + выходы × SUB_MIN) с записью месячной давности.
    Нет такой записи — по протоколам матчей основы (data/matches.jsonl), дубль тогда неизвестен."""
    old = [a for a in apps if _days(a[0], today) >= 30]
    if old and apps:
        _, s0, u0 = old[-1]
        _, s1, u1 = apps[-1]
        ds, du = s1 - s0, u1 - u0
        if ds < 0 or du < 0:                      # новый сезон — счёт с нуля
            ds, du = s1, u1
        return 90 * ds + SUB_MIN * du, f"за {_days(old[-1][0], today)} дн. по статистике сезона"
    if first_team_apps is not None:
        s, u = first_team_apps
        return 90 * s + SUB_MIN * u, "по матчам основы (дубль ещё не посчитан)"
    return None, "нет данных"


def _first_team_apps(today):
    """{имя: (старты, выходы)} за 30 дней по протоколам матчей основы."""
    out = {}
    try:
        for line in open(DATA / "matches.jsonl", encoding="utf-8"):
            if not line.strip():
                continue
            m = json.loads(line)
            if not 0 <= _days(m["date"], today) < 30:
                continue
            for x in m.get("players", []):
                s, u = out.get(x["name"], (0, 0))
                out[x["name"]] = (s + (not x.get("sub")), u + bool(x.get("sub")))
    except (OSError, ValueError, KeyError):
        pass
    return out


# ---------- правило готовности ----------
def levels(first):
    """По местам 4-4-2: слабейший основной и лучший запасной (по чистой силе, как squad_plan: силы и практика не в счёт)."""
    fit = [{**p, "condition": 100.0, "sharp": 100.0, "injured": False, "morale": None, "season": None} for p in first]
    xi, _ = R.pick_442(fit, max_foreign=99)
    names = {p["name"] for p in xi}
    out = {}
    for r in set(R.SLOTS_442):
        st = [p for s, p in zip(R.SLOTS_442, xi) if s == r]
        low = min(st, key=lambda p: _sc(p, r))
        rest = [p for p in first if p["name"] not in names and not p.get("injured") and (r != "GK" or p.get("best_role") == "GK")]
        bk = max(rest, key=lambda p: _sc(p, r), default=None)
        out[r] = {"starter": low["name"], "starter_sc": round(_sc(low, r), 2), "starter_ca": low.get("ca"),
                  "backup": bk["name"] if bk else None, "backup_sc": round(_sc(bk, r), 2) if bk else None}
    return out


def readiness(p, role, lv, gd):
    """(ready_for, почему) — по разрыву с основным на месте role (см. шапку)."""
    s, st, bk = _sc(p, role), lv["starter_sc"], lv.get("backup_sc")
    gap = round(st - s, 2)
    note = []
    if (p.get("condition") or 100) < R.TIRED:
        note.append(f"сейчас силы {p['condition']:.0f} %")
    if (p.get("sharp") or 100) < R.RUSTY:
        note.append(f"практика {p['sharp']:.0f} % — наберёт в матчах")
    tail = ("; " + ", ".join(note)) if note else ""
    if p.get("injured"):
        return "пока рано", f"травма{' до ' + p['out_until'] if p.get('out_until') else ''}" + tail
    if (p.get("age") or 99) < R.MIN_AGE:
        return "пока рано", f"{p['age']} лет: лига допускает с {R.MIN_AGE}"
    vs = f"{role} {s:.1f} против {lv['starter'].split()[-1]} {st:.1f}"
    if gap <= READY_XI:
        return "основа", f"не слабее основного: {vs}" + tail
    if gap <= READY_BENCH or (bk is not None and s >= bk):
        why = f"отстаёт на {gap:.1f} ({vs})" if gap <= READY_BENCH else f"сильнее запасного {lv['backup'].split()[-1]} {bk:.1f} ({vs})"
        return "скамейка", why + tail
    if gap <= READY_CUP:
        return "кубок/товарищеские", f"отстаёт на {gap:.1f} ({vs}): матчи, где проигрыш не страшен" + tail
    return "пока рано", f"отстаёт на {gap:.1f} ({vs}): растёт в дубле" + tail


def compete_role(p, lv):
    """Место, где он ближе всего к основному (как rating.lineup_reasons); вратарь — только в воротах, полевой — только в поле."""
    gk = p.get("best_role") == "GK"
    roles = [r for r in lv if (r == "GK") == gk]
    return max(roles, key=lambda r: _sc(p, r) - lv[r]["starter_sc"])


# ---------- сборка ----------
GROWN, STILL = 30, 0.1           # с этого возраста уровень не растёт; рост меньше STILL в месяц — стоит на месте


def pace(age, fact, model):
    """(рост CA в месяц, откуда). 04.2007 (пользователь): Беспанскому писали —
    факт был отрицательный, и вместо него брали модель (+0,04). За год карьеры: до 26 лет +0,3…+1,9 в месяц, 31 и старше — от +0,24 до −0,5.
    С GROWN лет — только факт, без истории — ноль; моложе — факт, если растёт, иначе модель (история ещё короткая)."""
    if age >= GROWN:
        return (min(fact, 0.0) if fact < STILL else fact, "по факту") if fact is not None else (0.0, "по возрасту")
    return (fact, "по факту") if fact and fact > 0 else (model, "по модели")


def years(n):
    return f"{n} " + ("год" if n % 10 == 1 and n % 100 != 11 else "года" if 2 <= n % 10 <= 4 and not 12 <= n % 100 <= 14 else "лет")


def catch_up(p, age, need, rate, basis, today):
    """→ (дата, когда догонит основного, или None; почему)."""
    if need > p["pa"]:
        return None, f"потолка {p['pa']} не хватит: нужно ≈{need:.0f}"
    if rate <= -STILL:
        return None, f"не растёт: {years(age)}, уровень падает на {-rate:.1f} в мес."
    if rate < STILL:
        return None, f"не растёт: {years(age)}, уровень стоит на месте"
    months = (need - p["ca"]) / rate
    last = max(GROWN, age + 1)                       # после GROWN лет рост кончается; кто ещё растёт по факту — даём год
    left = (last - age) * 12
    if months > left:
        return None, f"не успеет: к {last} годам будет ≈{min(p['pa'], p['ca'] + rate * left):.0f}, а нужно ≈{need:.0f}"
    eta = str(datetime.date.fromisoformat(today) + datetime.timedelta(days=round(months * 30.44)))
    return eta, f"нужно CA ≈{need:.0f}, рост {rate:.1f} в мес. ({basis}), ≈{months:.0f} мес."


def outlook(p, h, lv, today):
    """23.12.2026 (пользователь): для ЛЮБОГО игрока — темп роста CA (по факту за полгода, иначе по модели prospects), CA через год,
    место, где он ближе всего к основе, разрыв с основным и дата, когда догонит при нынешнем темпе. → dict"""
    age = p.get("age") or 25
    if not lv or p["ca"] <= 0:
        return {}
    role = compete_role(p, lv)
    s, st = _sc(p, role), lv[role]["starter_sc"]
    need = p["ca"] * st / s if s > 0 else 999
    gpm = _growth(h["ca"], today) if h else None
    model_m = round((model_ca(p["ca"], p["pa"], age, p.get("mind") or 0.0, 12) - p["ca"]) / 12, 2)
    rate, basis = pace(age, gpm, model_m)
    in1 = round(min(p["pa"], p["ca"] + rate * 12))
    starter_self = lv[role]["starter"] == p["name"]
    if s >= st or starter_self:
        eta, eta_why = today, ("основной на месте" if starter_self else "уже на уровне основного")
    else:
        eta, eta_why = catch_up(p, age, need, rate, basis, today)
    return {"growth_per_month": round(rate, 2) if rate is not None else None, "growth_basis": basis, "ca_in_1y": in1,
            "role": role, "role_strength": round(s, 2), "starter": lv[role]["starter"], "starter_strength": st,
            "gap_to_starter": round(st - s, 2), "eta": eta, "eta_why": eta_why, "ca_history": (h or {}).get("ca", [])[-24:]}


def build(live=True, pl=None, gd=None, club=None):
    """live=False — без вызовов игры (разовый просмотр при идущем прогоне): аренда только по списку контрактов, тренировки дубля — нет."""
    import character as C
    import prospects as P
    import squad_plan as S
    if pl is None:
        gd, pl = R.squad(reserves=True)
    if club is None:
        club = R.ES.find_club(CLUB)
    today = str(gd)[:10]
    away = S.loaned_out()
    hist = _load(HIST, {})
    plan = _load(DATA / "training.json", {})
    posrows = _load(DATA / "positions.json", {}).get("rows", [])
    contracts = _load(DATA / "contracts_screen.json", {}).get("players", {})
    keep = _load(DATA / "squad_plan.json", {}).get("keep", {})
    names = None
    if live:
        try:
            import training as T
            names = list(T.names_from_memory() or {})
        except Exception:
            names = None
    ft_apps = _first_team_apps(today)
    view, rows = [], []
    for p in pl:
        try:
            p["uid"] = _uid(p)
        except Exception:
            p["uid"] = None
        p["where"], p["loan_club"] = where(p, club, live, away)
        try:
            p["character"] = C.of(p["ptr"])
            p["mind"] = C.growth(p["ptr"])
        except Exception:
            p["character"], p["mind"] = {}, 0.0
    first = [p for p in pl if p.get("team") == 0 and p["where"] != "аренда"]
    lv = levels(first)
    cas = sorted(p["ca"] for p in first)
    median = cas[len(cas) // 2] if cas else 0
    for p in pl:
        h = hist.setdefault(str(p["uid"]), {"name": p["name"], "ca": [], "apps": []})
        h["name"] = p["name"]
        if not h["ca"]:
            h["ca"] = [x for x in _backfill(p["name"], p.get("age") or 20) if x[0] < today]
        if not h["ca"] or h["ca"][-1][0] != today:
            h["ca"].append([today, p["ca"]])
        se = p.get("season") or {}
        if not h["apps"] or h["apps"][-1][0] != today:
            h["apps"].append([today, se.get("starts") or 0, se.get("subs") or 0])
        h["ca"], h["apps"] = h["ca"][-60:], h["apps"][-30:]
        c = contracts.get(p["name"], {})
        view.append({"name": p["name"], "uid": p["uid"], "team": p.get("team"), "where": p["where"], "loan_club": p["loan_club"],
                     "age": p.get("age"), "nation": p.get("nation"), "positions": p.get("positions"), "position_raw": p.get("position_raw"),
                     "ca": p["ca"], "pa": p["pa"], "best_role": max(p["scores_ca"], key=p["scores_ca"].get), "best": round(max(p["scores_ca"].values()), 2),
                     "scores_ca": p["scores_ca"], "cells": cells(p), "condition": p.get("condition"), "sharp": p.get("sharp"), "morale": p.get("morale"),
                     "injured": p.get("injured"), "injury": p.get("injury"), "out_until": p.get("out_until"),
                     "wage": c.get("wage"), "contract_end": c.get("end"), "contract_kind": c.get("kind"),
                     "attrs": p.get("attrs"), "hidden": p.get("hidden"), "character": p["character"], "season": p.get("season"),
                     "plan": keep.get(p["name"])})
        try:
            view[-1].update(outlook(p, h, lv, today))
        except Exception:
            pass
        age = p.get("age") or 99
        # 22.12.2026 (пользователь): юниоры — только граждане Беларуси
        if age > PROSPECT_AGE or p["ca"] <= 0 or not lv or p.get("nation") != HOME_NATION:
            continue
        role = compete_role(p, lv)
        s, st = _sc(p, role), lv[role]["starter_sc"]
        need = p["ca"] * st / s if s > 0 else 999        # сила на месте растёт вместе с CA (как prospects.long_value)
        in3 = model_ca(p["ca"], p["pa"], age, p["mind"], 12 * HORIZON_YEARS)
        why_in = []
        if p["pa"] >= median:
            why_in.append(f"потолок {p['pa']} ≥ медианы основы {median}")
        if need <= in3:
            why_in.append(f"за {HORIZON_YEARS} сезона по модели дорастёт до {in3:.0f} при нужных {need:.0f}")
        if not why_in:
            continue
        gpm = _growth(h["ca"], today)
        model_m = round(model_ca(p["ca"], p["pa"], age, p["mind"], 12) - p["ca"], 1) / 12
        rate, basis = pace(age, gpm, model_m)
        if s >= st:
            eta, eta_why = today, "уже на уровне основного"
        else:
            eta, eta_why = catch_up(p, age, need, rate, basis, today)
        ready, why = readiness(p, role, lv[role], today)
        if p["where"] == "аренда":
            why += f"; в аренде{' в ' + p['loan_club'] if p['loan_club'] else ''}"
        mins, mins_basis = _minutes(h["apps"], today, ft_apps.get(p["name"], (0, 0)) if p.get("team") == 0 else None)
        rows.append({"name": p["name"], "uid": p["uid"], "age": age, "nation": p.get("nation"), "ca": p["ca"], "pa": p["pa"],
                     "ca_history": h["ca"], "growth_per_month": gpm, "growth_model_per_month": round(model_m, 2),
                     "in_3_seasons": round(in3), "best_role": max(p["scores_ca"], key=p["scores_ca"].get), "role": role,
                     "role_strength": round(s, 2), "starter": lv[role]["starter"], "starter_strength": st, "gap_to_starter": round(st - s, 2),
                     "where": p["where"], "loan_club": p["loan_club"], "plan": keep.get(p["name"]),
                     "minutes_last_30d": mins, "minutes_basis": mins_basis,
                     "training": _training(p, plan, posrows, live, names), "character": {k: p["character"].get(k) for k in ("профессионализм", "честолюбие", "давление")},
                     "condition": p.get("condition"), "sharp": p.get("sharp"), "injured": p.get("injured"),
                     "ready_for": ready, "why": why, "eta": eta, "eta_why": eta_why, "why_prospect": "; ".join(why_in)})
    order = {k: i for i, k in enumerate(FRIENDLY_READY + ("пока рано",))}
    rows.sort(key=lambda x: (order[x["ready_for"]], x["gap_to_starter"]))
    seen = {str(p["uid"]) for p in pl}
    gone = [{"uid": u, "name": h["name"], "last": h["ca"][-1] if h["ca"] else None} for u, h in hist.items() if u not in seen]
    for u in [g["uid"] for g in gone if g["last"] and _days(g["last"][0], today) > 400]:
        hist.pop(u, None)                                  # ушедшие больше года назад — из истории вон
    res = {"date": today, "rule": {"PROSPECT_AGE": PROSPECT_AGE, "HORIZON_YEARS": HORIZON_YEARS, "READY_XI": READY_XI, "READY_BENCH": READY_BENCH,
                                  "READY_CUP": READY_CUP, "median_ca_first": median,
                                  "text": f"граждане Беларуси до {PROSPECT_AGE} лет и (потолок ≥ медианы CA основы или за {HORIZON_YEARS} сезона догоняет основного); "
                                          f"основа — не слабее основного на месте, скамейка — отстаёт ≤ {READY_BENCH} или сильнее запасного, "
                                          f"кубок/товарищеские — ≤ {READY_CUP}, иначе пока рано"},
           "levels": lv, "prospects": rows, "left": [g for g in gone if g["last"] and _days(g["last"][0], today) <= 400]}
    import safe_json
    safe_json.dump(hist, HIST)
    safe_json.dump(res, OUT)
    safe_json.dump({"date": today, "players": view}, VIEW)
    return res


def squad_view(live=True):
    """Только карточка состава (без истории) — для обновления пульта чаще, чем раз в неделю."""
    import character as C
    import squad_plan as S
    gd, pl = R.squad(reserves=True)
    club = R.ES.find_club(CLUB)
    away = S.loaned_out()
    contracts = _load(DATA / "contracts_screen.json", {}).get("players", {})
    keep = _load(DATA / "squad_plan.json", {}).get("keep", {})
    hist = _load(HIST, {})                            # 23.12.2026: рост и срок до основы — и в частой карточке (история — из недельного расчёта)
    today = str(gd)[:10]
    lv = levels([q for q in pl if q.get("team") == 0 and q["name"] not in away])
    view = []
    for p in pl:
        w, lc = where(p, club, live, away)
        c = contracts.get(p["name"], {})
        try:
            ch = C.of(p["ptr"])
        except Exception:
            ch = {}
        view.append({"name": p["name"], "uid": _uid(p), "team": p.get("team"), "where": w, "loan_club": lc, "age": p.get("age"),
                     "nation": p.get("nation"), "positions": p.get("positions"), "position_raw": p.get("position_raw"), "ca": p["ca"], "pa": p["pa"],
                     "best_role": max(p["scores_ca"], key=p["scores_ca"].get), "best": round(max(p["scores_ca"].values()), 2), "scores_ca": p["scores_ca"],
                     "cells": cells(p), "condition": p.get("condition"), "sharp": p.get("sharp"), "morale": p.get("morale"), "injured": p.get("injured"),
                     "injury": p.get("injury"), "out_until": p.get("out_until"), "wage": c.get("wage"), "contract_end": c.get("end"),
                     "contract_kind": c.get("kind"), "attrs": p.get("attrs"), "hidden": p.get("hidden"), "character": ch, "season": p.get("season"),
                     "plan": keep.get(p["name"])})
        try:
            p["mind"] = C.growth(p["ptr"])
            view[-1].update(outlook(p, hist.get(str(view[-1]["uid"])), lv, today))
        except Exception:
            pass
    __import__("safe_json").dump({"date": str(gd)[:10], "players": view}, VIEW)
    return len(view)


_READY = {"stamp": None, "d": None}


def ready_names(players, friendly=False):
    """Для rating.talents: имена юниоров из players, которых правило готовности пускает в заявку (в товарищеском — и «кубок/товарищеские»),
    ближайший к основному первым. Нет свежего расчёта (старше 21 дня) — None: тогда у rating прежнее правило."""
    try:                                               # состав выбирают сотни раз за обновление — файл читаем, только если он изменился
        stamp = OUT.stat().st_mtime_ns
    except OSError:
        return None
    if _READY["stamp"] != stamp:
        _READY.update(stamp=stamp, d=_load(OUT, None))
    d = _READY["d"]
    if not d or not d.get("prospects"):
        return None
    try:
        now = R.ES.fm_date_to_iso(M.u32(R.ES.CURRENT_DATE))
        if _days(d["date"], now) > 21:
            return None
    except Exception:
        pass
    ok = FRIENDLY_READY if friendly else BENCH_READY
    have = {p["name"] for p in players}
    return [x["name"] for x in d["prospects"] if x["ready_for"] in ok and x["name"] in have]


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    M.attach()
    r = build(live="--no-calls" not in sys.argv)
    print(r["date"], "юниоров", len(r["prospects"]), "| медиана CA основы", r["rule"]["median_ca_first"])
    for x in r["prospects"]:
        print(f"{x['name']:24}{x['age']} {x['where']:6} {x['ca']}/{x['pa']} {x['role']:3} {x['role_strength']:5.1f} −{x['gap_to_starter']:4.1f} "
              f"{x['ready_for']:18} ETA {x['eta'] or '—'} | {x['why']}")
