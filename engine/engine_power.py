"""Сила команды по формуле самой игры (0xA66610, упрощённый расчёт матча 0x6A08F0): пять видов атаки против пяти видов обороны.
  python engine_power.py test   — угадывает ли она счета лиг мира лучше, чем уровень (CA) → data/engine_power_test.json
  python engine_power.py us     — наши суммы и клубов нашей лиги → data/engine_power.json

Навыки — как их читает движок: 1..20. Состояние и мораль здесь не учтены: считаем паспортную силу лучшего 4-4-2.
Виды: верховая (head × jump), пас (creativity × passing против positioning), скорость (acceleration × pace), сила (strength²), дриблинг (против tackling).
Игра бросает случайное число от 0 до суммы атаки и от 0 до суммы обороны · 1,2 — кто больше."""
import json
import math
import struct
import sys
from collections import defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "fmhook"), str(HERE.parent / "auto")]
import export_state as ES    # noqa: E402
import fmmem as M            # noqa: E402
import formation             # noqa: E402
import rating as R           # noqa: E402

DATA = HERE.parent / "data"
KINDS = ("верховая", "пас", "скорость", "сила", "дриблинг")


def share(a, role):
    """Вклад игрока роли role: ([оборона ×5], [атака ×5], удар)."""
    g = lambda k: a.get(k) or 0
    H, J, P, A, S = g("Heading"), g("Jumping"), g("Positioning"), g("Acceleration"), g("Pace")
    F, T, C, Q, D, Z = g("Strength"), g("Tackling"), g("Creativity"), g("Passing"), g("Dribbling"), g("Finishing")
    if role == "GK":
        return [H * J / 12, 0, A * S / 12, F / 2, 0], [0] * 5, 0
    if role == "DC":
        return [H * J / 4, 4 * P, A * S / 6, F * F / 6, 2 * T], [H * J / 100, C * Q / 100, 0, 0, 0], Z / 8
    if role in ("DR", "DL"):
        return [H * J / 9, 2 * P, 2 * S, 2 * F, 2 * T], [H * J / 100, C * Q / 100, S / 10, 0, 0], Z / 8
    if role in ("MR", "ML"):
        return [H * J / 50, P / 10, S / 4, F / 10, T / 10], [H * J / 50, C * Q / 30, A * S / 12, F / 2, D], Z / 4
    if role == "MC":
        return [0, P / 6, A * S / 40, F * F / 40, T / 4], [H * J / 20, C * Q / 20, A * S / 30, F * F / 30, D * S / 20], Z / 2
    return [0] * 5, [H * J / 12, C * Q / 30, A * S / 12, F * F / 12, D * S / 12], Z * Z / 12      # FC


def eleven(team, gd):
    """Лучшее 4-4-2 команды по уровню × знание позиции: [(роль, игрок)] или None."""
    pl = []
    for ptr in M.team_players(team):
        try:
            p = ES.read_player(ptr, gd)
        except Exception:
            continue
        p["ca"] = struct.unpack("<h", M.mem(ptr + 0x14, 2))[0]
        if p["ca"] > 0:
            pl.append(p)
    if len(pl) < 14:
        return None
    a = formation.hungarian([[-R.ca_score(p, r) for p in pl] for r in R.SLOTS_442])
    return [(r, pl[a[i]]) for i, r in enumerate(R.SLOTS_442)]


def sums(xi):
    d, t, z = [0.0] * 5, [0.0] * 5, 0.0
    for role, p in xi:
        fam = 0.3 + 0.7 * R.familiarity(p["position_raw"], role) if role != "GK" else 1
        x, y, s = share(p["attrs"], role)
        d = [u + v * fam for u, v in zip(d, x)]
        t = [u + v * fam for u, v in zip(t, y)]
        z += s * fam
    return {"def": d, "att": t, "shot": z, "ca": sum(R.ca_score(p, r) for r, p in xi) / 11, "gk": next(p["ca"] for r, p in xi if r == "GK")}


def beat(a, b):
    """Шанс, что случайное из [0, a) больше случайного из [0, b)."""
    if a <= 0:
        return 0.0
    if b <= 0:
        return 1.0
    return a / (2 * b) if a <= b else 1 - b / (2 * a)


def edge(u, v):
    """Превосходство u над v: средний по видам шанс нашей атаки минус шанс их атаки."""
    f = lambda x, y: sum(beat(x["att"][k], 1.2 * y["def"][k]) for k in range(5)) / 5
    return f(u, v) - f(v, u)


GOAL_CA, GOAL_EDGE, PER_POINT = 0.194, 2.895, 0.296       # разница голов = 0,456 дома + 0,194·Δуровня + 2,895·Δперевеса (2 131 матч, 06.06.2007); один уровень — 0,296


class Bench:
    """Сколько голов за матч прибавит новичок: ставим его в наше лучшее 4-4-2 и сравниваем с клубами лиги."""

    def __init__(self):
        import diagnose as D
        import next_league as N
        self.gd = ES.fm_date_to_iso(M.u32(ES.CURRENT_DATE))
        self.xi = eleven(D.club_teams(ES.find_club("FC Baranovichi"))[0], self.gd)
        groups = N.top_clubs()
        _, teams, _ = N.rival_league(groups, self.gd)
        self.rivals = [sums(x) for x in (eleven(t, self.gd) for _, t in teams) if x]
        self.was = self._mark(self.xi)

    def _mark(self, xi):
        u = sums(xi)
        return u["ca"], sum(edge(u, v) for v in self.rivals) / len(self.rivals)

    def goals(self, p, role):
        """p — игрок с attrs, ca, position_raw; меняем слабейшего этой роли. → (прибавка голов за матч, она же в пунктах уровня состава)."""
        k = min((i for i, (r, _) in enumerate(self.xi) if r == role), key=lambda i: R.ca_score(self.xi[i][1], role))
        ca, e = self._mark([(r, p if i == k else q) for i, (r, q) in enumerate(self.xi)])
        g = GOAL_CA * (ca - self.was[0]) + GOAL_EDGE * (e - self.was[1])
        return round(g, 3), round(g / PER_POINT * 11, 2)


def world_results():
    """Все сыгранные матчи лиг в памяти: [(день, турнир, TEAM хозяев, TEAM гостей, голы, голы)] — без кубков и товарищеских."""
    out = {}
    for o in M.steady("RESULT", limit=300000)[0]:
        b = M.try_mem(o, 0x90)
        if not b:
            continue
        c, h, a = (struct.unpack_from("<I", b, k)[0] for k in (0x08, 0x1C, 0x28))
        if max(b[0x88], b[0x8E]) > 20 or M.rtti(h) != ".?AVTEAM@@" or M.rtti(a) != ".?AVTEAM@@":
            continue
        d = struct.unpack_from("<I", b, 0x3C)[0]
        out[(d, h, a)] = ((M.rtti(c) or "?").replace(".?AV", "").rstrip("@"), b[0x88], b[0x8E])
    return [(*k, *v) for k, v in out.items()]


def fit(X, y, groups):
    """Доля объяснённого разброса разницы голов на чужих лигах: учим на всех лигах, кроме одной, проверяем на ней."""
    import numpy as np
    X, y = np.array(X, float), np.array(y, float)
    X = np.hstack([np.ones((len(y), 1)), X])
    err = base = 0.0
    for g in sorted(set(groups)):
        te = np.array([q == g for q in groups])
        if te.sum() < 5 or (~te).sum() < 50:
            continue
        b = np.linalg.lstsq(X[~te], y[~te], rcond=None)[0]
        err += ((y[te] - X[te] @ b) ** 2).sum()
        base += ((y[te] - y[~te].mean()) ** 2).sum()
    b = np.linalg.lstsq(X, y, rcond=None)[0]
    return round(1 - err / base, 4), [round(float(v), 3) for v in b]


def test():
    M.attach()
    gd = ES.fm_date_to_iso(M.u32(ES.CURRENT_DATE))
    L = world_results()
    cache = {}

    def S(t):
        if t not in cache:
            try:
                xi = eleven(t, gd)
                cache[t] = sums(xi) if xi else None
            except Exception:
                cache[t] = None
        return cache[t]
    rows = []
    for d, h, a, c, hg, ag in L:
        u, v = S(h), S(a)
        if u and v:
            rows.append((c, max(-4, min(4, hg - ag)), u, v))
    n = defaultdict(int)
    for r in rows:
        n[r[0]] += 1
    y, g = [r[1] for r in rows], [r[0] for r in rows]
    sets = {"уровень (CA)": [[u["ca"] - v["ca"]] for _, _, u, v in rows],
            "формула игры": [[edge(u, v)] for _, _, u, v in rows],
            "формула + удар + вратарь": [[edge(u, v), u["shot"] - v["shot"], (u["gk"] - v["gk"]) / 10] for _, _, u, v in rows],
            "уровень + формула": [[u["ca"] - v["ca"], edge(u, v)] for _, _, u, v in rows],
            "всё": [[u["ca"] - v["ca"], edge(u, v), u["shot"] - v["shot"], (u["gk"] - v["gk"]) / 10] for _, _, u, v in rows]}
    out = {"date": gd, "matches": len(rows), "leagues": dict(n), "r2": {}}
    for k, X in sets.items():
        r2, b = fit(X, y, g)
        out["r2"][k] = {"r2": r2, "coef": b}
    __import__("safe_json").dump(out, DATA / "engine_power_test.json")
    return out


def us():
    """Наши суммы против соперников лиги: где мы сильнее и слабее по каждому виду."""
    import fmlayout as LAY
    import next_league as N
    M.attach()
    gd = ES.fm_date_to_iso(M.u32(ES.CURRENT_DATE))
    groups = N.top_clubs()
    comp, teams, _ = N.rival_league(groups, gd)
    import diagnose as D
    me = sums(eleven(D.club_teams(ES.find_club("FC Baranovichi"))[0], gd))
    rows = []
    for c, t in teams:
        xi = eleven(t, gd)
        if xi:
            v = sums(xi)
            rows.append({"club": M.fm_string(c + LAY.CLUB["name_short"]), "edge": round(edge(me, v), 3), **{k: ([round(x) for x in v[k]] if isinstance(v[k], list) else round(v[k], 1)) for k in v}})
    rows.sort(key=lambda r: r["edge"])
    out = {"date": gd, "us": {k: ([round(x) for x in me[k]] if isinstance(me[k], list) else round(me[k], 1)) for k in me}, "clubs": rows}
    __import__("safe_json").dump(out, DATA / "engine_power.json")
    return out


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    if sys.argv[1:2] == ["test"]:
        r = test()
        print(r["date"], "матчей", r["matches"], "турниров", len(r["leagues"]))
        for k, v in r["r2"].items():
            print(f"  {k:28} R² {v['r2']:.4f}  {v['coef']}")
    else:
        r = us()
        print("мы: оборона", dict(zip(KINDS, r["us"]["def"])), "атака", dict(zip(KINDS, r["us"]["att"])), "удар", r["us"]["shot"])
        for c in r["clubs"]:
            print(f"  {c['club']:22} перевес {c['edge']:+.3f} уровень {c['ca']} об {c['def']} ат {c['att']}")
