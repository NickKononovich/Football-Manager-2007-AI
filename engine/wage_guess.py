"""Сколько игрок запросит у нас ($ в месяц) — до того, как звать его и его клуб. Учится на настоящих запросах (data/wage_asks.json).
21.10.2006: потолок зарплат тесный, а скрипт звал сильнейших по очереди: один за $1 700 не влезал, хотя двое по $600 дали бы больше.
15 запросов: ln($) = 3,01 + 0,0356·уровень + 0,269·известность/1000, ошибка на новых игроках — в 1,4 раза (по одному уровню — 1,54).
  python wage_guess.py — проверка на известных запросах"""
import itertools
import json
import math
import struct
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "fmhook"), str(HERE.parent / "auto")]
import fmmem as M            # noqa: E402

ASKS = HERE.parent / "data" / "wage_asks.json"
COEF = (3.008, 0.0356, 0.269)          # свободный член, за пункт уровня, за 1000 известности
REP = 0x0E                             # известность игрока, s16 (адрес игрока + 0x0E)
MIN_FIT = 12


def features(pv):
    return struct.unpack("<h", M.mem(pv + 0x14, 2))[0], struct.unpack("<h", M.mem(pv + REP, 2))[0]


def coef():
    """Подбор заново, когда запросов с уровнем и известностью накопилось MIN_FIT; иначе — числа от 21.10.2006."""
    try:
        d = [v for v in json.load(open(ASKS, encoding="utf-8")).values() if v.get("want") and v.get("ca") and v.get("rep") is not None]
        if len(d) < MIN_FIT:
            return COEF
        import numpy as np
        X = np.array([[1, v["ca"], v["rep"] / 1000] for v in d], float)
        y = np.log([v["want"] for v in d])
        lam = np.diag([0.0, 1.0, 1.0])                # слегка к нынешним числам, чтобы пара выбросов не перевернула наклон
        prior = np.array(COEF)
        b = np.linalg.solve(X.T @ X + lam, X.T @ y + lam @ prior)
        return tuple(b) if 0.01 < b[1] < 0.08 and 0 <= b[2] < 0.8 else COEF
    except (OSError, ValueError, ImportError):
        return COEF


def guess(pv, c=None):
    """Запрос игрока: расчёт самой игры (wage_ask, 17.12.2026), а формула — только если хук его не умеет."""
    exact = __import__("wage_ask").ask(pv)
    if exact:
        return exact
    a, b, r = c or coef()
    ca, rep = features(pv)
    return round(math.exp(a + b * ca + r * max(0, rep) / 1000))


FEE_WEEKS = 50                                     # предел «Signing On Fee» = 50 недельных зарплат предложения (178 → 8 900, 131 → 6 300; 18.03.2007)
POUND, UNIT, FT_FLOOR = 1.9, 7.6, 600


def weeks(today, years):
    """Недель до конца контракта: срок n,5 года кончается 30 ноября."""
    import datetime
    end = datetime.date(today.year + int(years) + (today.month >= 12), 11, 30)
    return max(4, (end - today).days / 7)


def lowest(want, today, years):
    """Наименьшая зарплата, при которой выплата в пределах игры ещё закрывает разницу."""
    low = want / (1 + FEE_WEEKS / 1.05 / weeks(today, years))
    return min(want, max(low, FT_FLOOR if want > FT_FLOOR else 0))


def split(want, room, today, years):
    """Разовая выплата вместо части зарплаты (игра, 0xBD1E10: выплата ÷ недели контракта складывается с зарплатой один к одному).
    → (зарплата, выплата £) под свободное место room или None, если и так не помещается."""
    units = math.floor(min(want, room) / UNIT)
    fee = math.ceil((want / UNIT - units) * weeks(today, years) * 1.05 / 50) * 50
    return (round(units * UNIT), fee) if units * UNIT >= lowest(want, today, years) - UNIT and fee <= FEE_WEEKS * units else None


def point_usd():
    """Сколько разовых долларов стоит пункт силы основы: при пустом счёте 4 000, при запасе — как в цене покупок (market: 25 000)."""
    import transfers as T
    rich = T.wealth()
    # 03.11.2007: стадион за $237 тыс. сдвинул запас с 3 на 1,9, и цена пункта упала скачком с 25 000 до 7 660 — зимний обмен игроков выключился бы
    # при $364 тыс. на счету. Между 1 и 2 — плавно; от лишних трат и так держат доля счёта (SHARE) и прогноз до весны (money_plan)
    if rich >= 2:                                     # 18.12.2026 (пользователь):
        try:                                          # $2 млн на счету и $538 тыс. бюджета, а пункт силы стоил всё те же $25 000 → любой платный
            return max(25000, round(0.25 * T.budget_usd()[0]))      # кандидат «в минусе», обменов ноль. Богатым — четверть бюджета за пункт: деньги есть, места в зарплатах нет
        except Exception:
            return 25000
    return 4000 + 21000 * (rich - 1) if rich > 1 else 4000 * rich


def with_fee(items, today, point=8000):
    """Те же игроки, но с наименьшей зарплатой, которую даёт разовая выплата; цена выплаты вычтена из пользы."""
    out = []
    for x in items:
        n = weeks(today, 3.5 if (x.get("age") or 30) <= 23 else 2.5)
        low = lowest(x["wage"], today, 3.5 if (x.get("age") or 30) <= 23 else 2.5)
        usd = (x["wage"] - low) / UNIT * n * 1.05 * POUND
        out.append({**x, "asks": x["wage"], "wage": round(low), "fee_usd": round(usd), "value": round(x["value"] - usd / point, 2)})
    return out


def best_set(items, room, most=3, pool=24):
    """Набор до most игроков на разные позиции с наибольшей общей пользой, который влезает в room. items: {value, wage, role}. → список"""
    c = [x for x in sorted(items, key=lambda x: -x["value"]) if x["wage"] <= room][:pool]
    c += [x for x in sorted((x for x in items if x["wage"] <= room and x not in c), key=lambda x: -x["value"] / max(50, x["wage"]))][:pool // 2]
    best, pick = 0.0, []
    for n in range(1, most + 1):
        for s in itertools.combinations(c, n):
            if len({x["role"] for x in s}) == n and sum(x["wage"] for x in s) <= room:
                v = sum(x["value"] for x in s)
                if v > best + 1e-9:
                    best, pick = v, list(s)
    return pick


if __name__ == "__main__":
    import scout as SC
    sys.stdout.reconfigure(encoding="utf-8")
    M.attach()
    c, err = coef(), []
    print("числа:", [round(x, 3) for x in c])
    for u, v in json.load(open(ASKS, encoding="utf-8")).items():
        pv = SC.by_uid(u)
        if pv:
            g = guess(pv, c)
            err.append(abs(math.log(g / v["want"])))
            print(f"{v['name']:26} просил ${v['want']:5} оценка ${g:5}")
    print("ошибка в среднем в", round(math.exp(sum(err) / len(err)), 2), "раза")
