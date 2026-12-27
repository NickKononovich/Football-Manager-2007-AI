"""Выбор схемы под доступный состав — детерминированно, без ИИ.

  python -I formation.py        — сила лучшей расстановки для каждой схемы → data/formation.json + журнал

Для каждой схемы — оптимальное назначение игроков на позиции (венгерский алгоритм, максимум суммы силы в роли
по rating.py). Недоступные (data/unavailable.json) не участвуют. Атакующий стиль пользователя: при равной силе
(разница < 1.0) предпочтение схемам с большим числом атакующих позиций.
Смена схемы в самой игре через API — ещё не найдена (BACKLOG: тактика → расстановка).
"""
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "fmhook"))
import fmapi  # noqa: E402
import rating as R  # noqa: E402

DATA = HERE.parent / "data"

FORMATIONS = {
    "4-4-2": ["GK", "DR", "DL", "DC", "DC", "MR", "ML", "MC", "MC", "FC", "FC"],
    "4-3-3": ["GK", "DR", "DL", "DC", "DC", "MC", "MC", "MC", "MR", "ML", "FC"],
    "3-5-2": ["GK", "DC", "DC", "DC", "MR", "ML", "MC", "MC", "AMC", "FC", "FC"],
    "3-4-3": ["GK", "DC", "DC", "DC", "MR", "ML", "MC", "MC", "MR", "ML", "FC"],
    "5-3-2": ["GK", "DR", "DL", "DC", "DC", "DC", "MC", "MC", "MC", "FC", "FC"],
    "4-2-3-1": ["GK", "DR", "DL", "DC", "DC", "DMC", "DMC", "MR", "ML", "AMC", "FC"],
    "4-1-2-1-2": ["GK", "DR", "DL", "DC", "DC", "DMC", "MC", "MC", "AMC", "FC", "FC"],
}
ATTACK = {"FC", "AMC", "MR", "ML"}


def hungarian(cost):
    """Минимум суммы для прямоугольной матрицы n×m (n ≤ m): назначение строк столбцам."""
    n, m = len(cost), len(cost[0]) if cost else 0
    if n > m:                                      # 13.05: 0 игроков → бесконечный цикл; игроков меньше, чем слотов
        raise ValueError(f"назначение невозможно: слотов {n}, игроков {m}")
    INF = float("inf")
    u, v, p, way = [0.0] * (n + 1), [0.0] * (m + 1), [0] * (m + 1), [0] * (m + 1)
    for i in range(1, n + 1):
        p[0], j0 = i, 0
        minv, used = [INF] * (m + 1), [False] * (m + 1)
        while True:
            used[j0] = True
            i0, delta, j1 = p[j0], INF, 0
            for j in range(1, m + 1):
                if not used[j]:
                    cur = cost[i0 - 1][j - 1] - u[i0] - v[j]
                    if cur < minv[j]:
                        minv[j], way[j] = cur, j0
                    if minv[j] < delta:
                        delta, j1 = minv[j], j
            for j in range(m + 1):
                if used[j]:
                    u[p[j]] += delta
                    v[j] -= delta
                else:
                    minv[j] -= delta
            j0 = j1
            if p[j0] == 0:
                break
        while True:
            j1 = way[j0]
            p[j0] = p[j1]
            j0 = j1
            if j0 == 0:
                break
    return {p[j] - 1: j - 1 for j in range(1, m + 1) if p[j]}     # слот → игрок


def best_xi(players, slots):
    cost = [[-p["scores"].get(r, 0.0) for p in players] for r in slots]
    a = hungarian(cost)
    xi = [(slots[i], players[a[i]]["name"], players[a[i]]["scores"].get(slots[i], 0.0)) for i in range(len(slots))]
    return round(sum(x[2] for x in xi), 2), xi


def evaluate(players=None):
    if players is None:
        _, players = R.squad()
    unav = R.unavailable()
    avail = [p for p in players if p["name"] not in unav]
    res = []
    for name, slots in FORMATIONS.items():
        if len(avail) < len(slots):
            continue
        total, xi = best_xi(avail, slots)
        weak = [(s, n, round(v, 1)) for s, n, v in xi if v < 5.0]
        res.append({"formation": name, "total": total, "avg": round(total / 11, 2),
                    "attack_slots": sum(s in ATTACK for s in slots), "weak": weak,
                    "xi": [{"slot": s, "name": n, "score": round(v, 2)} for s, n, v in xi]})
    res.sort(key=lambda r: -r["total"])
    top = res[0]["total"]
    pick = max((r for r in res if top - r["total"] < 1.0), key=lambda r: (r["attack_slots"], r["total"]))
    return pick, res


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    pick, res = evaluate()
    json.dump({"pick": pick["formation"], "ranking": res}, open(DATA / "formation.json", "w", encoding="utf-8"),
              ensure_ascii=False, indent=1)
    cur = next(r for r in res if r["formation"] == "4-4-2")
    fmapi.log({"type": "decision", "text": f"Схема под состав: {pick['formation']} (сила {pick['total']} против 4-4-2 {cur['total']})",
               "detail": " | ".join(f"{r['formation']} {r['total']}" + (f" (слабо: {', '.join(f'{s} {n.split()[-1]} {v}' for s, n, v in r['weak'])})" if r['weak'] else "")
                                   for r in res)})
    return pick, res


if __name__ == "__main__":
    pick, res = main()
    for r in res:
        print(r["formation"], r["total"], "атака", r["attack_slots"], "слабо:", r["weak"])
    print("ВЫБОР:", pick["formation"])
    for x in pick["xi"]:
        print("  ", x["slot"], x["name"], x["score"])
