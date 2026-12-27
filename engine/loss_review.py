"""Почему не выиграли (пользователь 12.11.2006).
  python loss_review.py [дата]   — разбор матча из архива data/match_live/<дата>.json; без даты — последнего

Сравниваем не «с нормой вообще», а с нашими же записанными матчами: где соперник получил намного больше обычного, там и причина.
Итог — data/loss_reviews.json (пульт, журнал) и data/forecasts.jsonl (прогноз против счёта: ошибка разницы мячей)."""
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "fmhook"), str(HERE.parent / "auto")]
DATA = HERE.parent / "data"
ZONES = {"центр поля": ((7, 8), (7, 8)), "наш правый край": ((1, 5), (2, 6)), "наш левый край": ((2, 6), (1, 5)), "нападение соперника": ((3, 4), (9, 10))}
OUT, FORE = DATA / "loss_reviews.json", DATA / "forecasts.jsonl"


def load(day=None):
    files = [p for p in sorted((DATA / "match_live").glob("????-??-??.json"))]
    p = DATA / "match_live" / f"{day}.json" if day else files[-1]
    return no_ghosts(json.load(open(p, encoding="utf-8"))), [no_ghosts(json.load(open(x, encoding="utf-8"))) for x in files if x != p]


def no_ghosts(d):
    """Отменённый гол табло показывает несколько секунд (19.08.2012, «Торпедо» 0:0: разбор искал автора гола на 29′; 25 матчей из 326) → счёт кадра
    не выше любого следующего."""
    low = [99, 99]
    for x in reversed(d.get("frames") or []):
        low = [min(a, b) for a, b in zip(low, x["score"])]
        x["score"] = list(low)
    return d


def scorers(d, team):
    """[(минута, счёт после, uid автора или None)] по голам команды. 25.05.2011: личный гол в записи появляется и на 1–2 кадра раньше счёта, и позже →
    n-й гол команды = n-й личный гол (не дальше 3 минут); у автогола автора нет."""
    g, F = d["fields"].index("goals"), d["frames"]
    own, team_goals = [], []
    for a, b in zip([None] + F, F):
        old = {r[0]: r[g] or 0 for r in a["rows"][team]} if a else {}
        for r in b["rows"][team]:
            own += [(b["min"], r[0])] * max(0, (r[g] or 0) - old.get(r[0], 0))
        n = b["score"][team] - (a["score"][team] if a else 0)
        team_goals += [(b["min"], b["score"])] * max(0, n)
    out = []
    for m, sc in team_goals:
        k = next((j for j, (t, _) in enumerate(own) if abs(t - m) <= 3), None)
        out.append((m, sc, own.pop(k)[1] if k is not None else None))
    return out


def sums(d, team, slots, frame=-1):
    i = {k: n for n, k in enumerate(d["fields"])}
    rows = d["frames"][frame]["rows"][team]
    s = lambda k: sum((rows[n][i[k]] or 0) for n in slots)
    return {"shots": s("shots"), "key": s("key_passes"), "goals": s("goals"), "runs": s("runs_past")}


def threat(x):
    return x["shots"] + x["key"] + 0.7 * x["runs"] + 2 * x["goals"]


def problems(d, gf, ga):
    """Плохое есть в каждом матче (пользователь 16.12 про 3:2).
    Каждый пропущенный — отдельным пунктом: кто забил, кто просел, что скрипт сделал перед этим. Потом промахи, проигранные единоборства, усталость."""
    us, them = d["us"], 1 - d["us"]
    i = {k: n for n, k in enumerate(d["fields"])}
    F, last = d["frames"], d["frames"][-1]
    who = lambda r: d["people"].get(str(r[0]), ["№?"])[0]
    v = lambda r, k: r[i[k]] or 0
    played = lambda n, r: n < 11 or r[i["on_min"]]
    out = []
    # 1. пропущенные мячи
    author = {}
    for mm, _, u in scorers(d, them):
        author.setdefault(mm, []).append(u)
    for k in range(1, len(F)):
        a, b = F[k - 1], F[k]
        n = b["score"][them] - a["score"][them]
        if n <= 0:
            continue
        m = b["min"]
        late = F[min(k + 2, len(F) - 1)]                  # 08.05.2007: четыре гола «автор не записан» — статистика отстаёт от счёта
        b = {**b, "rows": late["rows"]}
        pairs = list(zip(a["rows"][them], b["rows"][them]))
        scorer = [d["people"].get(str(u), ["№?"])[0] for u in author.get(m, [])[:1] if u is not None]
        maybe = [who(y) for x, y in pairs if x[0] == y[0] and v(y, "rating") > v(x, "rating")]
        fell = [who(y) for x, y in zip(a["rows"][us], b["rows"][us]) if x[0] == y[0] and v(y, "rating") < v(x, "rating")]
        before = [x for x in d["actions"] if x["kind"] in ("tactic", "sub") and 1 <= m - x["min"] <= 6]      # 28.04.2009: решение на той же минуте — ответ на гол, а не «перед этим» (ошибочный вывод аудитов 2007–2008)
        t = f"пропустили на {m}′ ({b['score'][0]}:{b['score'][1]}): " + (f"забил {scorer[0]}" if scorer else f"отличились {' и '.join(maybe[:2])}" if maybe else "автор не записан")
        if fell:
            t += "; просели " + ", ".join(fell[:3])
        if before:
            x = before[-1]
            t += f"; перед этим скрипт на {x['min']}′: {x['text'].replace('Тактика: ', 'тактика ').replace('Замена: ', '')}"
        if m >= 80:
            t += "; концовка"
        out.append({"weight": 20 + n, "text": t})
    rows = last["rows"]
    tot = lambda t, k: sum(v(r, k) for r in rows[t])
    # 2. вратарь: сколько пропустил с какого числа ударов
    if ga and tot(them, "shots") <= 4 * ga:
        out.append({"weight": 12, "text": f"вратарь не выручил: {ga} из {max(tot(them, 'shots'), ga)} ударов соперника стали голами ({who(rows[us][0])}, оценка {v(rows[us][0], 'rating')})"})
    # 3. преимущество растеряли / победа меньше, чем должна быть
    lead = max((f["score"][us] - f["score"][them] for f in F), default=0)
    if lead >= 2 and lead - (gf - ga) >= 1:
        out.append({"weight": 11, "text": f"упустили преимущество: вели в {lead} мяча, закончили с разницей {gf - ga:+d}"})
    s = d.get("strength")
    ratio = 1 + s / 100 if isinstance(s, (int, float)) else None                # в записи — на сколько процентов мы сильнее
    if ratio and ratio >= 1.15 and gf - ga <= 1:
        out.append({"weight": 10, "text": f"мы сильнее на {round(100 * (ratio - 1))} %, а разница всего {gf - ga:+d}"})
    # 4. удары мимо
    sh, on = tot(us, "shots"), tot(us, "shots_on")
    if sh >= 6 and on < 0.45 * sh:
        out.append({"weight": 8, "text": f"удары мимо: из {sh} в створ только {on}"})
    for n, r in enumerate(rows[us]):
        if not played(n, r):
            continue
        name, mins = who(r), (r[i["off_min"]] or 90) - (r[i["on_min"]] or 0)
        if v(r, "shots") >= 3 and not v(r, "goals"):
            out.append({"weight": 7 + v(r, "shots") / 10, "text": f"{name}: {v(r, 'shots')} уд., в створ {v(r, 'shots_on')}, голов нет"})
        if 0 < v(r, "rating") <= 6 and mins >= 20:
            out.append({"weight": 9 - v(r, "rating"), "text": f"{name}: оценка {v(r, 'rating')} за {mins} мин"})
        if v(r, "pass_att") >= 12 and v(r, "pass_ok") < (0.3 if n == 0 else 0.6) * v(r, "pass_att"):      # вратари обеих команд отдают точно 36–46 % (390 матчей) — брак только ниже 30 %
            out.append({"weight": 4, "text": f"{name}: брак в передачах, точных {v(r, 'pass_ok')} из {v(r, 'pass_att')}"})
        if v(r, "headers_att") >= 5 and v(r, "headers_won") < 0.45 * v(r, "headers_att"):
            out.append({"weight": 3.5, "text": f"{name}: проигрывает верх, {v(r, 'headers_won')} из {v(r, 'headers_att')}"})
        if v(r, "tackles_att") >= 3 and v(r, "tackles_won") < 0.45 * v(r, "tackles_att"):
            out.append({"weight": 3.6, "text": f"{name}: отборы {v(r, 'tackles_won')} из {v(r, 'tackles_att')}"})
        c0 = F[0]["rows"][us][n][i["condition"]] if F[0]["rows"][us][n][0] == r[0] else None
        if n < 11 and c0 and c0 < 80:
            out.append({"weight": 5, "text": f"{name} вышел неготовым: сил на старте {c0} %" + (f", заменён на {r[i['off_min']]}′" if r[i["off_min"]] else "")})
    # 5. провал после перерыва
    half = next((f for f in F if f["min"] >= 45), None)
    if half:
        g = lambda t: (sum(v(r, "shots") for r in half["rows"][t]), tot(t, "shots"))
        (a1, a2), (b1, b2) = g(us), g(them)
        if a1 >= 4 and a2 - a1 <= 0.5 * a1 and b2 - b1 > b1:      # halves.py: в среднем 5,4 → 5,3; спад без давления соперника — случайность
            out.append({"weight": 6, "text": f"после перерыва сбавили: ударов {a2 - a1} против {a1} в первом тайме"})
        if b2 - b1 >= b1 + 3:
            out.append({"weight": 6, "text": f"после перерыва дали сопернику играть: его удары {b1} → {b2 - b1}"})
    return out


def review(day=None, forecast=None):
    d, old = load(day)
    old = [o for o in old if len(o["frames"]) >= 10]
    us, them = d["us"], 1 - d["us"]
    i = {k: n for n, k in enumerate(d["fields"])}
    last = d["frames"][-1]
    gf, ga = last["score"][us], last["score"][them]
    causes, fixes, good, fine = [], [], [], []
    ours_red, their_red = __import__("ten_men").reds(d)
    for m, who in ours_red:
        s = next((f["score"] for f in d["frames"] if f["min"] >= m), last["score"])
        causes.append({"weight": 40 if m < 75 else 4, "text": f"удалён {who} на {m}′ (мы {s[us]}:{s[them]} они): {max(0, 90 - m)}′ играли вдесятером"})
        fixes.append(f"{who}: характер и грубость — учитывать при выборе состава")
    fine += [f"у соперника удалён {who} на {m}′" for m, who in their_red]
    # 1. где соперник был опаснее обычного
    for zone, (_, their) in ZONES.items():
        now = threat(sums(d, them, their))
        base = [threat(sums(o, 1 - o["us"], their)) for o in old]
        usual = sum(base) / len(base) if base else 0
        if now >= 4 and now >= 2 * usual:
            x = sums(d, them, their)
            causes.append({"weight": now - usual, "text": f"{zone}: у соперника {x['shots']} уд., {x['key']} ключевых, {x['goals']} гол; "
                           f"обычно опасность здесь {usual:.1f}, в этом матче {now:.1f}"})
            fixes.append("закрывать " + zone)
        else:
            if usual >= 2 and now <= 0.5 * usual:
                good.append(f"{zone}: соперник почти не опасен, {now:.1f} против обычных {usual:.1f}")
            else:
                fine.append(f"{zone}: опасность {now:.1f}, обычно {usual:.1f}")
    # 2. что дали решения: удары после каждой смены тактики
    tot = lambda f, t: sum((r[i["shots"]] or 0) for r in f["rows"][t])
    acts = [a for a in d["actions"] if a["kind"] == "tactic"]
    for k, a in enumerate(acts):
        end = acts[k + 1]["min"] if k + 1 < len(acts) else 90
        seg = [f for f in d["frames"] if a["min"] <= f["min"] <= end]
        if len(seg) < 2 or end - a["min"] < 8:
            continue
        ours, theirs = tot(seg[-1], us) - tot(seg[0], us), tot(seg[-1], them) - tot(seg[0], them)
        lost = seg[-1]["score"][them] - seg[0]["score"][them] - (seg[-1]["score"][us] - seg[0]["score"][us])
        if theirs > ours and (lost > 0 or theirs - ours >= 3):
            causes.append({"weight": 2 * max(lost, 0) + theirs - ours, "text": f"решение {a['min']}′ «{a['text'].replace('Тактика: ', '')}» не помогло: до {end}′ удары {ours}:{theirs}"
                           + (f", пропустили {lost}" if lost > 0 else "")})
        elif lost < 0 or ours - theirs >= 3:
            good.append(f"решение {a['min']}′ «{a['text'].replace('Тактика: ', '')}» помогло: до {end}′ удары {ours}:{theirs}" + (f", забили на {-lost} больше" if lost < 0 else ""))
    # 3. свои: провалы и нападающие без ударов
    ppl = d["people"]
    for n, r in enumerate(last["rows"][us]):
        if n < 11 and 0 < (r[i["rating"]] or 0) <= 5:
            causes.append({"weight": 2, "text": f"{ppl[str(r[0])][0]}: оценка {r[i['rating']]}" + (f", заменён на {r[i['off_min']]}′" if r[i["off_min"]] else ", доиграл до конца")})
    for n, r in enumerate(last["rows"][us]):
        if (n < 11 or r[i["on_min"]]) and ((r[i["rating"]] or 0) >= 8 or (r[i["goals"]] or 0)):
            good.append(f"{ppl[str(r[0])][0]}: оценка {r[i['rating']]}" + (f", голов {r[i['goals']]}" if r[i["goals"]] else "") + (f" (вышел на {r[i['on_min']]}′)" if r[i["on_min"]] else ""))
    sh = [sum((r[i["shots"]] or 0) for r in last["rows"][t]) for t in (us, them)]
    (good if sh[0] >= sh[1] + 3 else fine).append(f"удары {sh[0]}:{sh[1]}") if sh[0] > sh[1] - 4 else causes.append({"weight": 2, "text": f"перебили нас: удары {sh[0]}:{sh[1]}"})
    if ga == 0:
        good.append("сухой матч")
    tired = [ppl[str(r[0])][0] for n, r in enumerate(last["rows"][us]) if (n < 11 or r[i["on_min"]]) and not r[i["off_min"]] and (r[i["condition"]] or 100) < 65]
    if tired:
        causes.append({"weight": 1, "text": "доиграли без сил: " + ", ".join(tired)})
        fixes.append("менять раньше: " + ", ".join(tired))
    else:
        fine.append("сил хватило всем")
    fc = sums(d, us, (9, 10))
    if fc["shots"] <= 2 and gf == 0:
        causes.append({"weight": 3, "text": f"нападающие отрезаны: {fc['shots']} уд. на двоих"})
        fixes.append("больше передач нападающим")
    subs = [a["min"] for a in d["actions"] if a["kind"] == "sub"]
    if ga > gf and (not subs or min(subs) > 60):
        causes.append({"weight": 2, "text": "первая замена " + (f"только на {min(subs)}′" if subs else "не сделана")})
    # 4. прогноз
    if forecast:
        miss = (gf - ga) - forecast["diff"]
        if forecast["diff"] > -0.5 and miss <= -2:
            on = [sum((r[i["shots_on"]] or 0) for r in last["rows"][t]) for t in (us, them)]
            causes.append({"weight": 1, "text": f"хуже прогноза на {-miss:.1f} гола; в створ {on[0]}:{on[1]}" + (" — сказалось и везение" if ga >= 0.5 * max(on[1], 1) else "")})
    names = {n for c in causes for n in [c["text"].split(":")[0]]}          # не повторять оценку одного игрока дважды
    causes = [{**c, "weight": c["weight"] + 5} for c in causes] + [c for c in problems(d, gf, ga) if not (": оценка" in c["text"] and c["text"].split(":")[0] in names)]
    if not causes:                                                          # матч без явных провалов: самое слабое из того, что было
        worst = min((r for n, r in enumerate(last["rows"][us]) if n < 11 and r[i["rating"]]), key=lambda r: r[i["rating"]])
        causes.append({"weight": 0, "text": f"слабее остальных: {ppl[str(worst[0])][0]}, оценка {worst[i['rating']]}"})
    causes.sort(key=lambda c: -c["weight"])
    out = {"date": d["date"], "match": f"{d['home']} {last['score'][0]}:{last['score'][1]} {d['away']}", "result": "победа" if gf > ga else "ничья" if gf == ga else "поражение",
           "tactic": d["tactic"], "causes": [c["text"] for c in causes[:10]], "good": good[:10], "fine": fine, "fixes": sorted(set(fixes)), "forecast": forecast}
    book = json.load(open(OUT, encoding="utf-8")) if OUT.exists() else {}
    book[d["date"]] = out
    __import__("safe_json").dump(book, OUT)
    return out


def remember(date, opp, home, f):
    """До матча: прогноз в книгу (одна запись на дату — перезапуск дня заменяет старую)."""
    L = [json.loads(x) for x in FORE.read_text(encoding="utf-8").splitlines()] if FORE.exists() else []
    L = [x for x in L if x["date"] != date] + [{"date": date, "opp": opp, "home": home, **f}]
    FORE.write_text("\n".join(json.dumps(x, ensure_ascii=False) for x in L) + "\n", encoding="utf-8")


def after(date, gf, ga):
    """После матча: счёт к прогнозу, общая точность, а без победы — разбор причин в журнал."""
    import fmapi
    L = [json.loads(x) for x in FORE.read_text(encoding="utf-8").splitlines()] if FORE.exists() else []
    f = next((x for x in L if x["date"] == date), None)
    if f:
        f.update(gf=gf, ga=ga, miss=round(gf - ga - f["diff"], 2))
        try:
            f["uneven"] = __import__("ten_men").uneven(load(date)[0])      # prep.edge: удаление — не наш уровень
        except Exception as e:
            fmapi.log({"type": "alert", "text": "Удаления в записи матча не прочитаны", "detail": repr(e)[:150]})
        FORE.write_text("\n".join(json.dumps(x, ensure_ascii=False) for x in L) + "\n", encoding="utf-8")
        done = [x for x in L if "miss" in x]
        err = sum(abs(x["miss"]) for x in done) / len(done)
        side = sum((x["diff"] > 0.25) - (x["diff"] < -0.25) == (x["gf"] > x["ga"]) - (x["gf"] < x["ga"]) for x in done)
        fmapi.log({"type": "review", "text": f"Прогноз: ждали {f['diff']:+.1f}, вышло {gf - ga:+d}",
                   "detail": f"средняя ошибка {err:.2f} гола за {len(done)} матчей; исход угадан {side} из {len(done)}"})
    r = review(date, f)                              # 12.11 (пользователь)
    fmapi.log({"type": "review", "text": ("Полный разбор: " if gf > ga else "Почему не выиграли: ") + r["match"],
               "detail": "; ".join(r["causes"]) or "проблем в записи не видно"})
    return r


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    r = review(*sys.argv[1:2])
    print(r["match"], r["result"], r["tactic"])
    print("  хорошо:", "; ".join(r["good"]) or "—", "\n  в норме:", "; ".join(r["fine"]) or "—", "\n  плохо:")
    for n, c in enumerate(r["causes"], 1):
        print(f"  {n}. {c}")
