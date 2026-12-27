"""Спонсоры по одной шкале для всех стран (пользователь 24.12.2026).

Что в игре (0xC01E00): общая формула от x = репутация · рейтинг дивизиона / 20, а поверх — поправка страны без системы: Беларусь ×10, Швеция, Швейцария и Турция
×0,1 (выше £12 500), Япония ×1,5. Беларусь с рейтингом 20 и репутацией 9500 получала бы £77 млн в год против £7,7 млн по общей формуле.
Наша шкала (средний договор полной профи-команды в богатой стране):
  x ≤ LOW — то, что игра платит сейчас нашей лиге (в день включения суммы не меняются);
  LOW..HIGH — ровный рост (степень ≈ 1,07) от этого уровня до общей формулы сильнейших лиг;
  x ≥ HIGH — общая формула игры.
Экономика страны (NATION +0xE4): богатая 1, средняя 0,75, бедная 0,5 — те же доли стоят в самой формуле игры, но там они ни на что не влияют.
Удача (жребий игры): +1000 и +500 — по четверти, −500 — половина. Срок 2–5 лет, как в игре.
Как действует: договор, который кончился, подписываем в январе сами — до выплаты 7–14 февраля, иначе игра заключит свой и сразу заплатит по нему.
Действующие договоры не трогаем.
  python sponsors.py   — таблица и что было бы подписано сейчас; ничего не пишет"""
import datetime
import math
import random
import struct
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "fmhook"), str(HERE.parent / "auto")]
import mod_m2 as S  # noqa: E402

TIER = {1: 1.0, 2: 0.75, 3: 0.5}
LUCK = ((1000, 0.25), (500, 0.25), (-500, 0.5))
LOW, HIGH, NOW = 2050, 10_000, TIER[2]                # NOW — экономика Беларуси, при которой шкала привязана к нынешним суммам


def _general(x):
    return sum(max(S.FLOOR, S.base(max(500, x + k))) * w for k, w in LUCK)


def _belarus(x):
    return sum(max(S.FLOOR, S.deal(x, 1, k)) * w for k, w in LUCK)


def scale(x):
    """Средний договор профи-клуба богатой страны, £ в год."""
    if x <= LOW:
        return _belarus(x) / NOW
    if x >= HIGH:
        return _general(x)
    a, b = _belarus(LOW) / NOW, _general(HIGH)
    return a * (x / LOW) ** (math.log(b / a) / math.log(HIGH / LOW))


def amount(x, status, tier, luck):
    """Договор, £ в год: жребий и статус клуба — как в игре, уровень — по шкале."""
    return max(S.FLOOR, round(max(S.FLOOR, S.deal(x, status, luck)) * scale(x) / _belarus(x) * TIER.get(tier, NOW) / 500) * 500)


def mean(x, status, tier):
    return round(sum(amount(x, status, tier, k) * w for k, w in LUCK))


def term(usd, rnd):
    """Срок, лет: 2–5; крупный — не короче трёх и на год дольше (0xC0292F)."""
    n = 2 + rnd.randrange(4)
    if usd > 15_000_000:
        n = max(n, 3)
    return n + (usd > 5_000_000)


def sign(rows, today, tier, write=True):
    """Январь — до выплаты: новые договоры тем, у кого кончился. → [текст]"""
    import fmmem as M
    if not (today.month == 1 or today.month == 2 and today.day < 5):
        return []
    out = []
    for r in rows:
        if r["until"] > today.year:
            continue
        rnd = random.Random(f"{r['club']} {today.year}")                     # жребий один на клуб и год: перезапуск его не меняет
        luck = rnd.choice((1000, 500, -500, -500))
        gbp = amount(r["x"], r["status"], tier, luck)
        years = term(gbp, rnd)
        if write:
            M.write(r["deal"] + 4, struct.pack("<i", gbp))
            M.write(r["deal"] + 0x10, bytes([years]))
            M.write(r["deal"] + 0xE, struct.pack("<H", today.year + years))
        out.append(f"{r['club']}: £{r['now']:,} → £{gbp:,} до {today.year + years}")
        r.update(now=gbp, until=today.year + years)
    return out


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    import economy
    import export_state as E
    import fmmem as M
    import league_rating as L
    M.attach()
    k = economy.home()
    rows = S.clubs(L.nations()["Belarus"]["ptr"])
    for r in rows[:12]:
        print(f"{r['club']:22} x {r['x']:5.0f} сейчас £{r['now']:>9,} до {r['until']}; новый в среднем £{mean(r['x'], r['status'], k):>9,}")
    y = datetime.date.fromisoformat(E.fm_date_to_iso(M.u32(E.CURRENT_DATE))).year + 1
    print(f"январь {y}:", sign(rows, datetime.date(y, 1, 5), k, write=False))
