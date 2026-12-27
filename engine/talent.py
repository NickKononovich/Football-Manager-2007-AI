"""Откуда берутся таланты (пользователь 22.09). Игру только читает.

  python talent.py   — оценка новичков каждого белорусского клуба и шансы страны

1) Новичок, которого игра отдаёт клубу (0x8292B0 → 0xB56C10): балл клуба 0xB56880 =
     (молодёжная база CLUB+0xE1 · 4 + (академия CLUB+0xE0 ? 20 : с шансом 1/4 +20) + репутация / 100) / 2.
   Чем выше балл, тем выше класс потенциала от −1 до −10 (границы 20, 35, 55, 75, 90, 95) плюс разброс на класс-два.
2) Игрок без клуба (0xB71AF0), страна загружена: K = 5 − 0,1·рейтинг лиги (+0xE7) − 0,0002·сила сборной (+0xFC); потенциал
     180–200 с шансом 1/(200K); 160–180 — 1/(100K); 120–180 — 1/(25K); 120–160 — 1/(10K); 100–160 — 1/(10K); 100–120 — 1/(5K);
     иначе 10–120. Отдельного «таланта страны» в формуле нет: сильнее лига и сборная → больше талантов."""
import struct
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "fmhook")]

CLASS = ((20, "−2"), (35, "−3"), (55, "−5"), (75, "−6/−7"), (90, "−7"), (95, "−7/−8"), (999, "−8/−9"))


def club_score(youth, academy, rep):
    return int((youth * 4 + (20 if academy else 0) + rep // 100) / 2)


def usual_class(score):
    return next(c for lim, c in CLASS if score < lim)


def nation_chances(rating, team):
    """Доля игроков без клуба с потенциалом ≥ 120 и ≥ 160 при данном рейтинге лиги и силе сборной."""
    k = 5 - 0.1 * rating - 0.0002 * team
    left, p120, p160 = 1.0, 0.0, 0.0
    for div, lo, hi in ((200, 180, 200), (100, 160, 180), (25, 120, 180), (10, 120, 160), (10, 100, 160), (5, 100, 120)):
        p = left / max(1, int(div * k))
        left -= p
        p120 += p * max(0, hi - max(120, lo)) / (hi - lo)
        p160 += p * max(0, hi - max(160, lo)) / (hi - lo)
    return p120, p160


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    import export_state as E
    import fmmem as M
    import league_rating as L
    import mod_m2 as S
    nat = L.nations()["Belarus"]
    team = struct.unpack("<h", M.mem(nat["ptr"] + 0xFC, 2))[0]
    deals = {r["club"]: r["rep"] for r in S.clubs(nat["ptr"])}
    rows = []
    for c in M.club_table():
        try:
            n = M.fm_string(c + E.L.CLUB["name_long"])
            if M.u32(c + 0xDC) == nat["ptr"] and n in deals:
                y, a = M.mem(c + 0xE1, 1)[0], M.mem(c + 0xE0, 1)[0]
                rows.append((club_score(y, a, deals[n]), n, y, a, deals[n]))
        except Exception:
            continue
    for s, n, y, a, r in sorted(rows, reverse=True):
        print(f"{n:22} балл {s:3}  класс {usual_class(s):7} молодёжная {y:2}  академия {'да' if a else 'нет'}  репутация {r}")
    print(f"\nСтрана: рейтинг лиги {nat['rating']}, сборная {team}. Игроки без клуба с потенциалом ≥120 / ≥160:")
    for rating, t in ((nat["rating"], team), (10, 5500), (14, 7000), (20, 8500)):
        a, b = nation_chances(rating, t)
        print(f"  рейтинг {rating:2}, сборная {t}: {a * 100:.1f} % / {b * 100:.1f} %")
