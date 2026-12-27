"""Мысли игроков (пользователь 15.12): профиль → раздел — чем доволен/недоволен игрок, в т.ч. тренировками.

  python -I player_concerns.py          — обойти основу, data/concerns.json + событие в журнал
  python -I player_concerns.py NAME     — один игрок (все строки раздела, для разведки)

Как: fmui.open_person(uid) → fmui.select_section("Personal") → тексты справа от меню (TEXT/CLICKABLE_TEXT).
Категории — по словам (training / workload / heavy → тренировки; first team / play → место в составе; contract / wage →
контракт; club / move → желание уйти). Используется в diagnose (находка «мысли игроков») и для правила нагрузки.
"""
import json
import re
import struct
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "fmhook"))
import fmapi  # noqa: E402
import fmmem as M  # noqa: E402
import fmui as U  # noqa: E402

DATA = HERE.parent / "data"
# Формулировки сняты с экрана 15.12 (27.08.2006, 30 игроков). Нейтральные «Considering his options», «Would prefer a
# coaching role…» и подсказки меню жалобами не считаются.
NEG = re.compile(r"^feels |unhappy|concern|worr|disappoint|frustrat|upset|fed up|wants to (leave|move)|"
                 r"too (much|hard|heavy|intense)|unsettled|dissatisf|angry|aren't|isn't|doesn't", re.I)
KIND = [("тренировки", re.compile(r"train|workload|session", re.I)),
        ("похвала команде", re.compile(r"enough credit", re.I)),
        ("место в составе", re.compile(r"first.team|regular|playing time|chance|selection|bench", re.I)),
        ("контракт", re.compile(r"pay-?rise|contract|wage|paid", re.I)),
        ("уход", re.compile(r"leave|move|transfer|bigger club", re.I))]


def read_personal(uid):
    """Строки раздела Personal профиля (без шапки и бокового меню)."""
    U.open_person(uid)
    time.sleep(1.0)
    U.select_section("Personal")
    time.sleep(1.2)
    rows = []
    for t in U.screen_texts(("TEXT", "CLICKABLE_TEXT", "TEXT_BUTTON")):
        y, x, _, s = t
        if 130 < y < 700 and x > 170 and len(s) > 3 and not s.startswith("When viewing"):
            rows.append((y, x, s))
    return rows


def classify(text):
    for k, rx in KIND:
        if rx.search(text):
            return k
    return "прочее"


LOW_MORALE, MORALE_DROP, UNDERPAID = 9, 4, 0.6


def main():
    """Раз в месяц, только память (08.05.2007, пользователь). Раньше открывали раздел Personal каждого недовольного. Нужно это было одному правилу — прибавке зарплаты; теперь недоплату
    считаем сами: мораль низкая или упала, а платим меньше UNDERPAID от того, что такой игрок просит (wage_guess)."""
    import contracts as C
    import rating as R
    import wage_guess as G
    gd, pl = R.squad(mode="fast")
    path = DATA / "morale_track.json"
    last = json.load(open(path, encoding="utf-8")) if path.exists() else {}
    prev, pay, gc, res = last[max(last)] if last else {}, C.read_memory(), G.coef(), []
    for p in pl:
        mood = M.mem(p["ptr"] + 0x48, 1)[0]
        con = []
        if mood <= LOW_MORALE or prev.get(p["name"], mood) - mood >= MORALE_DROP:
            c = pay.get(p["name"]) or {}
            wage, ask = c.get("wage") or 0, G.guess(p["ptr"], gc)
            low = c.get("kind") not in ("Youth Contract", "LOAN_CONTRACT", None) and wage < UNDERPAID * ask
            con = [{"text": f"получает ${wage:,}, такой игрок просит около ${ask:,}", "kind": "контракт"}] if low else [{"text": f"мораль {mood} из 20", "kind": "прочее"}]
        res.append({"name": p["name"], "age": p.get("age"), "ca": p.get("ca"), "morale": mood, "concerns": con})
    json.dump({"date": gd, "players": res}, open(DATA / "concerns.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    bad = [(r["name"].split()[-1], c["kind"], c["text"]) for r in res for c in r["concerns"]]
    fmapi.log({"type": "review", "text": f"Мысли игроков: недовольных {len({b[0] for b in bad})} из {len(res)}", "detail": "; ".join(f"{n} [{k}] {t}" for n, k, t in bad)[:1500]})
    return res


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    if len(sys.argv) > 1:
        import rating as R
        _, pl = R.squad(mode="fast")
        p = next(x for x in pl if sys.argv[1].lower() in x["name"].lower())
        for r in read_personal(struct.unpack("<i", M.mem(p["ptr"] + 0xEC, 4))[0]):
            print(r)
    else:
        for r in main():
            print(r["name"], "—", "; ".join(f"[{c['kind']}] {c['text']}" for c in r.get("concerns", [])) or r.get("error", "ок"))
