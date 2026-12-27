"""Насколько точен прогноз и какие числа в нём лучшие (пользователь).
  python forecast_fit.py   → data/forecast_fit.json; prep.py берёт числа оттуда

Проверка честная: на каждый матч — только более ранние результаты этого сезона. Уровень составов — сегодняшний (прошлого нет), это небольшая
подсказка задним числом. Точность меряем: лог-потеря исхода (меньше — лучше; «всегда средние частоты» — точка отсчёта) и доля угаданных.
Числа подбираем по первой половине матчей, проверяем по второй — иначе хвалили бы подгонку."""
import itertools
import json
import math
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "fmhook"), str(HERE.parent / "auto")]
DATA = HERE.parent / "data"


def poisson_out(us, them):
    """Вероятности (победа хозяев, ничья, победа гостей) при средних голах us и them."""
    p = [math.exp(-us) * us ** k / math.factorial(k) for k in range(11)]
    q = [math.exp(-them) * them ** k / math.factorial(k) for k in range(11)]
    w = sum(p[i] * q[j] for i in range(11) for j in range(i))
    d = sum(p[i] * q[i] for i in range(11))
    return w, d, max(1e-9, 1 - w - d)


def base(par):
    return (par["total"] + par["home"]) / 2, (par["total"] - par["home"]) / 2


def add(s, x, par):
    """Учесть сыгранный матч: {клуб: [матчей, забито/ожидалось, пропущено/ожидалось]}."""
    bh, ba = base(par)
    for c, f, g, eh, ea in ((x["home"], x["hg"], x["ag"], bh, ba), (x["away"], x["ag"], x["hg"], ba, bh)):
        v = s.setdefault(c, [0, 0.0, 0.0])
        v[0] += 1
        v[1] += f / eh
        v[2] += g / ea


def expect(s, lv, h, a, par):
    """Средние голы матча h — a: атака × оборона с учётом поля, притянутые к среднему, и поправка на уровень состава."""
    k, (bh, ba) = par["shrink"], base(par)
    H, A = s.get(h, (0, 0.0, 0.0)), s.get(a, (0, 0.0, 0.0))
    att = lambda v: (v[1] + k) / (v[0] + k)
    dfn = lambda v: (v[2] + k) / (v[0] + k)
    n = min(H[0], A[0])
    d = par["slope"] * (lv[h] - lv[a]) * k / (n + k) if lv.get(h) and lv.get(a) else 0.0
    return max(0.15, bh * att(H) * dfn(A) + d / 2), max(0.15, ba * att(A) * dfn(H) - d / 2)


def score(matches, lv, par, part):
    """matches — по дате; матчи одного дня друг о друге не знают."""
    loss, hit, err, n, s, wait = 0.0, 0, 0.0, 0, {}, []
    for k, x in enumerate(matches):
        if wait and wait[0]["date"] != x["date"]:
            for y in wait:
                add(s, y, par)
            wait = []
        wait.append(x)
        if not part(k):
            continue
        u, t = expect(s, lv, x["home"], x["away"], par)
        p = poisson_out(u, t)
        r = 0 if x["hg"] > x["ag"] else 1 if x["hg"] == x["ag"] else 2
        loss -= math.log(p[r])
        hit += p.index(max(p)) == r
        err += abs(u - t - (x["hg"] - x["ag"]))
        n += 1
    return {"loss": round(loss / n, 4), "hit": round(hit / n, 3), "err": round(err / n, 2), "n": n}


def table(matches, par, before=None):
    s = {}
    for x in matches:
        if before is None or x["date"] < before:
            add(s, x, par)
    return s


def levels():
    import diagnose
    import next_league
    lv = {r["club"]: r.get("xi") for r in diagnose.league()[1]}
    import export_state as ES
    import fmlayout as L
    import fmmem as M
    gd = ES.fm_date_to_iso(M.u32(ES.CURRENT_DATE))      # 21.12.2026: клубы Высшей лиги — прямо, а не через сравнение (оно теперь с нашей лигой)
    lv.update({M.fm_string(c + L.CLUB["name_short"]): next_league.strength(t, gd)[0] for c, t in next_league.top_league(next_league.top_clubs())[1]})
    return lv


def run():
    import results
    L = results.results()
    year = max(x["date"] for x in L)[:4]
    L = [x for x in L if x["date"][:4] == year]
    lv = levels()
    groups = {c: [x for x in L if x["comp"] == c] for c in sorted({x["comp"] for x in L})}
    half = lambda m: (lambda k: k < len(m) // 2)
    late = lambda m: (lambda k: k >= len(m) // 2)
    tot = sum(x["hg"] + x["ag"] for x in L) / len(L)
    adv = sum(x["hg"] - x["ag"] for x in L) / len(L)
    best = None
    for sh, sl, hm in itertools.product((4, 8, 12, 16, 25, 40), (0.0, 0.1, 0.2, 0.3, 0.45, 0.6, 0.8), (0.5 * adv, 0.75 * adv, adv, 1.25 * adv)):
        par = {"shrink": sh, "slope": sl, "home": round(hm, 3), "total": round(tot, 3)}
        v = sum(score(m, lv, par, half(m))["loss"] * (len(m) // 2) for m in groups.values())
        if best is None or v < best[0]:
            best = (v, par)
    par = best[1]
    f = [sum(1 for x in L if c(x)) / len(L) for c in (lambda x: x["hg"] > x["ag"], lambda x: x["hg"] == x["ag"], lambda x: x["hg"] < x["ag"])]
    out = {"par": par, "matches": len(L), "freq": [round(x, 3) for x in f], "base_loss": round(-sum(x * math.log(x) for x in f), 4),
           "check": {c: score(m, lv, par, late(m)) for c, m in groups.items()},
           "check_no_level": {c: score(m, lv, {**par, "slope": 0.0}, late(m)) for c, m in groups.items()}}
    __import__("safe_json").dump(out, DATA / "forecast_fit.json")
    return out, lv, groups


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    o, lv, g = run()
    print(json.dumps(o, ensure_ascii=False, indent=1))
    m = g["BLR_FIRST"]
    for x in [y for y in m if "Baranovichi" in (y["home"], y["away"])][-8:]:
        u, t = expect(table(m, o["par"], x["date"]), lv, x["home"], x["away"], o["par"])
        print(x["date"], x["home"], x["away"], f"{x['hg']}:{x['ag']}", f"ждали {u:.1f}:{t:.1f}", [round(p, 2) for p in poisson_out(u, t)])
