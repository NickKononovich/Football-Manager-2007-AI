"""Отчёт матча: оценка и голы каждого игрока за матч = разница сезонной статистики после и до матча.

  before()  — снять сезонную статистику (PLAYER_STATS: старт/замены/голы/сумма оценок) перед выходом на матч
  after(board) — после матча: разница по каждому игроку → data/matches.jsonl + журнал (решение «кто провалился»)
Без поиска полей в данных матча (они освобождаются после Continue). Проверено полями +0x10 (голы) и +0x40 (сумма оценок).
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
PRE = DATA / "pre_match_stats.json"


def _stats():
    gd, pl = R.squad()
    return gd, {p["name"]: {**(p.get("season") or {}), "best": p["best"], "best_role": p["best_role"]} for p in pl}


def before():
    gd, st = _stats()
    DATA.mkdir(exist_ok=True)
    json.dump({"date": gd, "stats": st}, open(PRE, "w", encoding="utf-8"), ensure_ascii=False)


def _extra(board, players):
    """Голы без нашего автора: в статистике их нет ни у кого (03.05.2006, 60′: гол без нашего удара) — похоже, автоголы соперника."""
    if not board:
        return ""
    ours = board[2] if board[0] == "Baranovichi" else board[3]
    n = ours - sum(p["goals"] for p in players)
    return f"; ещё {n} без нашего автора (похоже, автогол)" if n > 0 else ""


def _clean():
    """Убрать из data/matches.jsonl старые записи с невозможной оценкой (не 1–10): это игроки не из того матча."""
    path = DATA / "matches.jsonl"
    rows = [json.loads(l) for l in open(path, encoding="utf-8") if l.strip()]
    good = [{**m, "players": [p for p in m["players"] if 1 <= (p.get("rating") or 0) <= 10]} for m in rows]
    if good == rows:
        return 0
    tmp = path.with_suffix(".tmp")
    tmp.write_text("".join(json.dumps(m, ensure_ascii=False) + "\n" for m in good), encoding="utf-8")
    tmp.replace(path)
    return sum(len(a["players"]) - len(b["players"]) for a, b in zip(rows, good))


def after(board=None):
    if not PRE.exists():
        return None
    saved = json.load(open(PRE, encoding="utf-8"))
    pre = saved["stats"]
    if board is None:
        board = saved.get("board")
    elif not saved.get("board"):
        saved["board"] = list(board)
        json.dump(saved, open(PRE, "w", encoding="utf-8"), ensure_ascii=False)
    gd, post = _stats()
    players = []
    for n, a in post.items():
        # 14.06.2009 «Брещенко 60, Макгинли 21»: кого подняли из дубля после матча, того нет в снимке «до» — и вся сумма оценок сезона
        # шла за один матч (отсюда «в восторге от Брещенко, средняя 24.33»). Нет в снимке — в этом матче не играл
        if n not in pre:
            continue
        b = pre[n]
        games = (a.get("starts", 0) + a.get("subs", 0)) - (b.get("starts", 0) + b.get("subs", 0))
        if games <= 0:
            continue
        players.append({"name": n, "rating": round((a.get("rating_sum", 0) - b.get("rating_sum", 0)) / games),
                        "goals": a.get("goals", 0) - b.get("goals", 0),
                        "sub": a.get("subs", 0) > b.get("subs", 0), "role": a["best_role"], "strength": a["best"]})
    if not players:
        return None                               # статистика сезона ещё не обновлена — повторить позже (снимок «до» сохранён)
    players.sort(key=lambda x: -x["rating"])
    rep = {"date": gd, "board": board, "players": players}
    with open(DATA / "matches.jsonl", "a", encoding="utf-8") as f:
        f.write(json.dumps(rep, ensure_ascii=False) + "\n")
    _clean()
    weak = [f"{p['name']} {p['rating']}" for p in players if p["rating"] <= 5]
    best = players[0] if players else None
    fmapi.log({"type": "review", "text": f"Отчёт матча {board[0]} {board[2]}:{board[3]} {board[1]}" if board else "Отчёт матча",
               "detail": "оценки: " + ", ".join(f"{p['name'].split()[-1]} {p['rating']}" + (f" ({p['goals']} г)" if p['goals'] else "")
                                                  for p in players)
                         + (f"; лучший {best['name']} {best['rating']}" if best else "")
                         + (f"; провал (≤5): {', '.join(weak)}" if weak else "") + _extra(board, players)})
    PRE.unlink()
    try:
        import match_analysis
        match_analysis.main(rep)                  # глубокий разбор: хорошо / плохо / улучшить → data/analyses.jsonl
        import season_review
        season_review.main()                      # обзор сезона: все матчи, повторяющиеся проблемы → пульт
    except Exception as e:
        fmapi.log({"type": "alert", "text": "Разбор матча не выполнен", "detail": str(e)})
    return rep


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    print(after() if PRE.exists() else "нет снимка до матча")
