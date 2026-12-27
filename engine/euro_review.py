"""Разбор заявки и состава по каждому игроку после КАЖДОГО еврокубкового матча — скриптом, без ИИ.

  python euro_review.py snap          → снимок перед матчем (сегодня еврокубок)
  python euro_review.py after ДАТА    → разбор сыгранного матча

16.12.2010 (пользователь).
Перед матчем — снимок: кто заявлен, кто не может играть и почему, сила каждого на его месте с учётом сил и практики.
После матча три силы состава: лучший из всех, кто мог бы играть (all); лучший из заявленных (reg); кто вышел (played).
  all − reg     — цена заявки. Ошибка скрипта — только та часть, которую вернула бы разрешённая правилами замена (правило УЕФА:
                  25 мест, 8 из них — воспитанникам страны, 4 — клуба), см. swap
  reg − played  — цена выбора состава (отдых, практика)
Игрок — в data/euro_review.json и data/euro_review/<дата>.md; ошибка — тревога в журнале, её чиним в правиле."""
import datetime
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "fmhook"), str(HERE.parent / "auto")]
import rating as R           # noqa: E402

DATA = HERE.parent / "data"
SNAP, OUT, DIR = DATA / "euro_snap.json", DATA / "euro_review.json", DATA / "euro_review"
REG_COST = 0.25              # сила основы (сумма 11 мест), которую вернула бы разрешённая замена в заявке, — ошибка заявки
XI_COST = 1.0                # состав слабее лучшего из заявленных на столько — разобраться, за что отдали
REST_COST = 3.0             # при ротации против намного более слабого заодно наигрывают тех, у кого мало практики (14.07.2011: Очоа, МакГинли, −1,8) — не ошибка
SUB_GAP = 1.5                # вышел на замену, а незаявленный на том же месте сильнее на столько


def _val(p, r):
    return float((p.get("scores_ca") or p["scores"])[r])


def _power(pl, names):
    """Сила лучшего 4-4-2 из names (сумма 11 мест, с силами и практикой) → (сумма, [(место, имя)])."""
    who = [p for p in pl if p["name"] in names and not p.get("injured")]
    if len(who) < 11:
        return 0.0, []
    xi = R._pick_442(who)[0]
    return sum(_val(p, r) * R.fitness_factor(p) for p, r in zip(xi, R.SLOTS_442)), [(r, p["name"]) for p, r in zip(xi, R.SLOTS_442)]


def _limit(day=None):
    """Сколько человек в списке на этот этап: 25, в плей-офф Кубка УЕФА 2012 — 24 (16.02.2012 разбор искал 17-е место легионера, а их 16)."""
    try:
        d = json.load(open(DATA / "reg_check.json", encoding="utf-8"))
        return int(d.get("limit") or 25) if day is None or d["date"] <= str(day)[:10] else 25
    except (OSError, ValueError, KeyError):
        return 25


def _is_gk(p):
    return R.familiarity(p["position_raw"], "GK") >= 0.7


def swap(pl, reg, can, only=None):
    """Лучшая разрешённая замена в заявке: незаявленный здоровый вместо заявленного. Воспитанника меняем только на воспитанника, вратаря —
    только на вратаря. Сначала пустые места. only — (кто, вместо кого): только эта пара. → (прирост основы, кто вошёл, кто вышел) или None."""
    by = {p["name"]: p for p in pl}
    base, best = _power(pl, reg & can)[0], None
    home = {n for n in reg if by[n]["trained"][1]}
    lim = _limit()
    free_foreign = lim - 8 - len(reg - home)              # мест легионеров: 17 из 25, 16 из 24
    for new in sorted(can - reg if only is None else {only[0]} & (can - reg), key=lambda n: -max(by[n]["scores_ca"].values())):
        q = by[new]
        if free_foreign > 0 or q["trained"][1] and len(reg) < lim:
            outs = [None]
        else:
            from squad_register import quota_ok
            tr = {n: by[n]["trained"] for n in by}
            outs = [n for n in reg if quota_ok(reg, n, new, tr) and _is_gk(by[n]) == _is_gk(q)]
        for old in outs if only is None else [only[1]]:
            g, xi = _power(pl, ((reg - {old}) | {new}) & can)
            g -= base
            # 17.02.2011: «Диаките вместо Чернорукова +0,67» — а в ворота вставал заявленный Колбик: это выбор состава, не заявка
            if g > 0.01 and new in {n for _, n in xi} and (best is None or g > best[0]):
                best = (round(g, 2), new, old)
    return best


def snapshot(day, comp, unav=None):
    """Снимок перед матчем: зовётся из auto/advance.py сразу после чтения заявки и дисквалификаций."""
    import fmmem as M
    import squad_register as Q
    unav = unav if unav is not None else json.load(open(DATA / "unavailable.json", encoding="utf-8"))
    pl = [p for p in R.squad(reserves=True)[1] if (p.get("age") or 0) >= R.MIN_AGE]
    # 25.08.2011: Ахмети (куплен 24.08) считался заявленным — у него запись прежнего клуба → только записи нашей команды: её объект у большинства
    from collections import Counter
    recs = {p["name"]: {o for o, t, _ in Q.registrations(p["ptr"]) if M.rtti(o) == ".?AVTEAM@@" and t in Q.REG_TYPES} for p in pl}
    ours = Counter(o for v in recs.values() for o in v).most_common(1)
    reg = {n for n, v in recs.items() if ours and ours[0][0] in v}
    if not reg:
        return None
    rows, why = [], {}
    for p in pl:
        u = unav.get(p["name"])
        if p.get("injured"):
            why[p["name"]] = f"травма до {str(p.get('out_until'))[:10]}"
        elif u and u[0] != "не заявлен на турнир":
            why[p["name"]] = u[0]
        p["trained"] = list(Q.trained(p["ptr"]))
    was = _at_registration(str(day))
    for p in pl:
        if was and p["name"] not in was and p["name"] not in reg:
            why.setdefault(p["name"], "пришёл после заявки")
    can = {p["name"] for p in pl if p["name"] not in why}
    a, r = _power(pl, can), _power(pl, can & reg)
    s = swap(pl, reg, can)
    # 01.08.2012: «Аветисян вместо Хассана +0,27» прошло потому, что по чистой силе находилась ДРУГАЯ замена → проверяем ту же пару (only)
    # замена, которая помогла бы только из-за травм и дисквалификаций, — не ошибка заявки: в день заявки о них не знали
    s0 = s and swap([{**p, "injured": False, "condition": 100.0, "morale": None, "season": {}, "form": None} for p in pl], reg, {p["name"] for p in pl if why.get(p["name"]) != "пришёл после заявки"}, only=(s[1], s[2]))
    planned = bool(s0 and s0[0] >= REG_COST)
    for p in pl:
        best = max(p["scores_ca"], key=p["scores_ca"].get)
        rows.append({"name": p["name"], "age": p["age"], "ca": p["ca"], "pa": p["pa"], "best": best, "scores": {k: round(v, 1) for k, v in p["scores_ca"].items()},
                     "fit": round(R.fitness_factor(p), 3), "cond": p.get("condition"), "sharp": p.get("sharp"), "trained": p["trained"],
                     "reg": p["name"] in reg, "out": why.get(p["name"])})
    d = {"date": str(day), "comp": comp, "all": round(a[0], 2), "best_all": a[1], "best_reg": r[1], "reg": round(r[0], 2), "swap": s, "planned": planned, "players": rows}
    __import__("safe_json").dump(d, SNAP)
    return d


def _at_registration(day):
    """Имена всех, кто был в клубе в день последней заявки (squad_register._audit); нет свежей записи — None."""
    try:
        d = json.load(open(DATA / "euro_squad.json", encoding="utf-8"))
    except (OSError, ValueError):
        return None
    ago = (datetime.date.fromisoformat(day) - datetime.date.fromisoformat(d["date"])).days
    return set(d["names"]) if 0 <= ago <= 150 else None


def _reason(x, rows, home_n, foreign_n, places=17):
    """Почему этот игрок не заявлен — словами."""
    if x["trained"][1]:
        # 14.07.2011: «Сарасек (98) сильнее заявленного Алещенко (38)» — но Алещенко занимает место воспитанника КЛУБА (их нужно 4), Сарасек — только страны
        club4 = sum(1 for y in rows if y["reg"] and y["trained"][0]) <= 4 and not x["trained"][0]
        weak = min((y for y in rows if y["reg"] and y["trained"][1] and not (club4 and y["trained"][0])), key=lambda y: max(y["scores"].values()), default=None)
        return "воспитанник, но слабее заявленных" if weak and max(weak["scores"].values()) >= max(x["scores"].values()) else "воспитанник сильнее заявленного: " + (weak or {}).get("name", "?")
    if x["best"] == "GK":
        return "двух вратарей достаточно"
    same = sorted((y for y in rows if y["reg"] and y["scores"].get(x["best"], 0) >= x["scores"][x["best"]]), key=lambda y: -y["scores"][x["best"]])
    return (f"все {places} мест легионеров заняты; на" if foreign_n >= places else "заявка полна; на" if foreign_n + home_n >= places + 8 else f"место пустовало (легионеров {foreign_n} из {places}), но на") + f" {x['best']} сильнее него заявлено {len(same)}" + (": " + ", ".join(y["name"].split()[-1] for y in same[:3]) if same else "")


def _full_before(day):
    """После последней заявки все 17 мест легионеров были заняты: пустые появились из-за ушедших, а добавить игрока до февраля нельзя — не ошибка
    (14.12.2011: контракты Эскобара и Сандерса кончились 30.11)."""
    try:
        since = json.load(open(DATA / "euro_squad.json", encoding="utf-8"))["date"]
    except (OSError, ValueError, KeyError):
        return False
    # 11.12.2013: заявка была полной как 16 легионеров + 9 воспитанников = 25, после ухода десяти 30.11 разбор назвал пустые места ошибкой
    full = re.compile(rf"легионеров (\d+) из \1\b|заявлено {_limit(day)}:")
    return any(since <= f.stem < day and full.search(f.read_text(encoding="utf-8")) for f in (DATA / "euro_review").glob("*.md"))


def _leavers(day):
    """Кто уйдёт до последнего осеннего матча: их место заявка нарочно отдаёт тем, кто останется (21.11.2013: Сами вместо Премрла,
    контракт до 30.11, а «Абердин» 11.12 — разбор считал это ошибкой). → {имя}"""
    import squad_register as Q
    try:
        return Q.leaving(day)
    except Exception as e:
        __import__("fmapi").log({"type": "alert", "text": "Разбор заявки: кто уходит до конца этапа — не прочитано", "detail": repr(e)[:150]})
        return set()


def _grown_since(name, than, day):
    """Не заявлен name, а заявленный than был на его месте сильнее в одном из разборов после последней заявки → на день заявки выбор был верным
    (25.08.2011: Хассан 14,2 против Сандерса 13,9 — а 14.07, 28.07 и 11.08 сильнее был Сандерс)."""
    try:
        since = json.load(open(DATA / "euro_squad.json", encoding="utf-8"))["date"]
    except (OSError, ValueError, KeyError):
        return False
    last = than.split()[-1]
    for f in sorted((DATA / "euro_review").glob("*.md")):
        if since <= f.stem < day:
            for l in f.read_text(encoding="utf-8").splitlines():
                if l.startswith(f"| {name} |") and "сильнее него заявлено" in l and last in l.split("сильнее него заявлено")[1]:
                    return True
    return False


def _rested(day):
    """Кому правило ротации дало отдых в этот день (auto/advance.py) → {имя: почему}."""
    try:
        d = json.load(open(DATA / "rest_day.json", encoding="utf-8"))
        return d["rest"] if d["date"] == day else {}
    except (OSError, ValueError, KeyError):
        return {}


def _best(rows, slots):
    """Лучший состав из строк снимка на эти места → (сумма, [(место, имя)])."""
    import formation
    if len(rows) < 11:
        return 0.0, []
    a = formation.hungarian([[-x["scores"].get(r, 0) * x["fit"] for x in rows] for r in slots])
    return sum(rows[a[k]]["scores"].get(r, 0) * rows[a[k]]["fit"] for k, r in enumerate(slots)), [(r, rows[a[k]]["name"]) for k, r in enumerate(slots)]


def after(day):
    """После матча: по каждому игроку — где он был и почему; ошибки заявки и состава — тревогой."""
    day = str(day)
    live = DATA / "match_live" / f"{day}.json"
    if not SNAP.exists() or not live.exists():
        return None
    s, m = json.load(open(SNAP, encoding="utf-8")), json.load(open(live, encoding="utf-8"))
    if s["date"] != day:
        return None
    rows, by = s["players"], {x["name"]: x for x in s["players"]}
    f = {k: i for i, k in enumerate(m["fields"])}
    names = {k: v[0] for k, v in m["people"].items()}
    on = {}
    for fr in m["frames"]:                                  # строки по местам; вышедший на замену занимает место ушедшего или идёт ниже
        for i, x in enumerate(fr["rows"][m["us"]]):
            n = names.get(str(x[f["id"]]))
            if n in by:
                o = on.setdefault(n, {"slot": m["slots"][i] if i < 11 else None, "from": None, "to": None})
                o.update({"from": x[f["on_min"]], "to": x[f["off_min"]], "rate": x[f["rating"]]})
    start = [(r, names.get(str(x[f["id"]]))) for r, x in zip(m["slots"], m["frames"][0]["rows"][m["us"]])]
    played = round(sum(by[n]["scores"][r] * by[n]["fit"] for r, n in start if n in by), 2)
    foreign = sum(x["reg"] and not x["trained"][1] for x in rows)
    home = sum(x["reg"] and x["trained"][1] for x in rows)
    err, lines = [], []
    # 15.09.2011: при 0:2 на место ML вышел Сандерс (11,5), а Хачаторян (13,7) остался в запасе — разбор этого не замечал
    squad = [names.get(str(x[f["id"]])) for x in m["frames"][0]["rows"][m["us"]]]
    for a in m.get("actions") or []:
        w = re.match(r"Замена: вышел (.+), ушёл (.+)", a["text"]) if a["kind"] == "sub" and "проигрываем" in str(a.get("why")) else None
        role = next((r for r, q in start if w and q == w[2]), None)
        if not role or w[1] not in by:
            continue
        val = lambda n: by[n]["scores"].get(role, 0) * by[n]["fit"]
        idle = [n for n in squad[11:] if n in by and not by[n]["out"] and (n not in on or not on[n]["from"] or on[n]["from"] > a["min"] + 5) and val(n) - val(w[1]) >= SUB_GAP]
        if idle:
            n = max(idle, key=val)
            err.append(f"{a['min']}′ при отставании на место {role} вышел {w[1]} ({by[w[1]]['scores'].get(role)}), а в запасе остался {n} ({by[n]['scores'].get(role)})")
    for x in sorted(rows, key=lambda x: -max(x["scores"].values())):
        n = x["name"]
        if n in on and any(n == q for _, q in start):
            st = f"основа {next(r for r, q in start if q == n)}" + (f", заменён {on[n]['to']}′" if on[n]["to"] else "") + f", оценка {on[n]['rate']}"
        elif n in on and on[n]["from"]:
            st = f"вышел на {on[n]['from']}′, оценка {on[n]['rate']}"
            role = x["best"]
            up = [y for y in rows if not y["reg"] and not y["out"] and y["scores"].get(role, 0) * y["fit"] - x["scores"][role] * x["fit"] >= SUB_GAP and not y["trained"][1]]
            gone = _leavers(day) if up else set()
            away = [y for y in up if y["name"] in gone and n not in gone]
            up = [y for y in up if y not in away]
            late = [y for y in up if _grown_since(y["name"], n, day)]
            up = [y for y in up if y not in late]
            if away:
                st += "; сильнее незаявленные, но уйдут до конца этапа: " + ", ".join(y["name"].split()[-1] for y in away[:3])
            if late and not up:
                st += "; перерос его уже после заявки: " + ", ".join(y["name"].split()[-1] for y in late[:3])
            elif up and x["trained"][1]:
                st += "; воспитанник по квоте, сильнее незаявленных: " + ", ".join(y["name"].split()[-1] for y in up[:3])
            elif up:
                err.append(f"на замену вышел {n} ({role} {x['scores'][role]}), а незаявленный {up[0]['name']} сильнее ({up[0]['scores'][role]})")
        elif x["out"]:
            st = x["out"] + ("" if x["reg"] else "; не заявлен")
        elif x["reg"]:
            st = "заявлен, не играл"
        else:
            st = "НЕ ЗАЯВЛЕН: " + _reason(x, rows, home, foreign, _limit(day) - 8)
        if n in on and (on[n]["from"] or any(n == q for _, q in start)) and not x["reg"]:      # 30.11.2011: Ахмети вышел незаявленным, а разбор — «без ошибок»
            st += "; НЕ ЗАЯВЛЕН"
            err.insert(0, f"играл незаявленный {n}")
        lines.append((n, x["best"], x["ca"], st))
    places = _limit(day) - 8
    # 12.09.2013, «Корона» 3:0: «пустует место», а заявлены 25 из 25 — девятый воспитанник занял его по делу (замены считает REG_COST ниже)
    if foreign < places and foreign + home < _limit(day) and not _full_before(day):              # 16.12.2010: с 02.09 место легионера пустовало — на скамейке сидел юниор уровня 40
        spare = [x for x in rows if not x["reg"] and not x["trained"][1] and x["best"] != "GK"]
        if spare:
            best = max(spare, key=lambda x: max(x["scores"].values()))
            err.append(f"в заявке пустует мест легионеров: {places - foreign} — сильнейший из незаявленных {best['name']} ({best['best']} {max(best['scores'].values())})")
    sw = s.get("swap")
    if sw and sw[0] >= REG_COST and s.get("planned", True):
        err.insert(0, f"заявка: {sw[1]} " + (f"вместо {sw[2]}" if sw[2] else "на пустое место") + f" сделал бы основу сильнее на {sw[0]}")
    rest = _rested(day)
    best_reg, top = s["reg"], s["best_reg"]
    if rest:                                                # отдых решило правило ротации: сравниваем с лучшим составом без отдыхающих
        # 01.08.2012, Динамо Тбилиси (первый матч 3:0, шанс пройти 99,5 %): шестерых берегли по правилу, а разбор назвал это ошибкой на 10,5 пункта
        weak = (m.get("strength") or 0) >= 60 or any(str(v).startswith("первый матч") for v in rest.values())      # соперник намного слабее — отдых дешёвый; иначе он сам может быть ошибкой: сравниваем со всеми
        if weak:                                            # 20.10.2011, «Лилль»: 2,1 пункта отдали отдыху ради решённого матча лиги, а разбор молчал
            best_reg, top = _best([x for x in rows if x["reg"] and not x["out"] and x["name"] not in rest], m["slots"])
        lines = [(n, b, c, f"отдых: {rest[n]}" if t == "заявлен, не играл" and n in rest else t) for n, b, c, t in lines]
    by = {x["name"]: x["scores"] for x in rows}
    for r, n in start:                                      # 25.07.2013, «Астана»: защитник Флорес начал в центре полузащиты с силой 8,8 из 14,5
        if by.get(n) and by[n].get(r, 0) < 0.8 * max(by[n].values()):
            if (r, n) in [tuple(t) for t in top]:               # 13.03.2014, «Валенсия»: Нагбе слева в полузащите (8,3) — трое в травме, один в сборной; лучший состав из заявленных ставит его туда же
                lines = [(a, b, c, t + f"; не на своём месте ({r}, {by[n].get(r, 0):.1f}) — сильнее из заявленных и здоровых не было" if a == n else t) for a, b, c, t in lines]
                continue
            err.append(f"{n} играл не на своём месте: {r} — сила {by[n].get(r, 0):.1f} из {max(by[n].values()):.1f}")
    if best_reg - played >= (REST_COST if rest and weak else XI_COST):
        miss = [f"{n.split()[-1]} ({r})" for r, n in top if n not in {q for _, q in start}]
        err.append(f"состав слабее лучшего из заявленных{' (без отдыхающих)' if rest and weak else ''} на {best_reg - played:.1f}: не вышли {', '.join(miss) or '—'}")
    end = m["frames"][-1]["score"]
    us, them = end[m["us"]], end[1 - m["us"]]
    head = f"{m['home']} {end[0]}:{end[1]} {m['away']}"
    sums = f"сила основы: все здоровые {s['all']}, заявленные {s['reg']}, вышли {played}; заявлено {foreign + home}: легионеров {foreign} из {places}, воспитанников {home} из 8"
    DIR.mkdir(exist_ok=True)
    (DIR / f"{day}.md").write_text(f"# {day} {head} ({s['comp']})\n\n{sums}\n\n" + ("## Ошибки\n" + "\n".join("- " + e for e in err) if err else "Ошибок нет") +
                                   "\n\n| Игрок | Место | Уровень | Где был и почему |\n|---|---|---|---|\n" + "\n".join(f"| {a} | {b} | {c} | {d} |" for a, b, c, d in lines) + "\n", encoding="utf-8")
    hist = json.load(open(OUT, encoding="utf-8")) if OUT.exists() else []
    hist = [h for h in hist if h["date"] != day] + [{"date": day, "match": head, "won": us > them, "all": s["all"], "reg": s["reg"], "played": played, "errors": err}]
    __import__("safe_json").dump(hist, OUT)
    clean = 0
    for h in reversed(hist):
        if h["errors"]:
            break
        clean += 1
    import fmapi
    fmapi.log({"type": "alert" if err else "review", "text": f"Разбор заявки, {head}: " + ("; ".join(err) if err else f"без ошибок, {clean}-й матч подряд"), "detail": sums})
    return hist[-1], lines


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    if sys.argv[1:2] == ["snap"]:
        import fmmem as M
        import fixtures as FX
        M.attach()
        t = R.ES.fm_date_to_iso(M.u32(R.ES.CURRENT_DATE))
        x = next((x for x in FX.fixtures() if x["date"] == t and "EUR" in str(x["comp"])), None)
        d = x and snapshot(t, x["comp"])
        print(t, d and {k: v for k, v in d.items() if k != "players"})
    elif sys.argv[1:2] == ["after"]:
        r = after(sys.argv[2])
        print(r and r[0])
        for x in (r or [0, []])[1]:
            print(x)
