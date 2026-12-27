"""Мод M11: приёмы (preferred moves) можно освоить по ходу карьеры (пользователь 17.12.2026).
В игре жребий 0xB74E20 бросают один раз, при создании игрока: у каждого приёма условие по навыкам и шанс 1/25–1/75. Мод бросает ТОТ ЖЕ жребий раз
в год (в «свой» месяц: номер игрока по модулю 12) игрокам до 24 лет всех белорусских клубов — правило одно для всех; навыки выросли — условия
выполнились. За раз не больше одного приёма, противоположные не сочетаются, дурные привычки не учат. Есть наставник — ещё MENTOR бросков, но
засчитываются только приёмы самого наставника. На силу не влияет: по 35 248 игрокам приём = +0,000 к оценке (70_mod/QUESTIONS.md).
  python mod_moves.py — шансы наших (всё возвращает как было)"""
import datetime
import json
import struct
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "fmhook"), str(HERE.parent / "auto")]
import fmmem as M            # noqa: E402
import moves as V            # noqa: E402
import export_state as E     # noqa: E402

ROLL, AGE, MENTOR = 0xB74E20, 24, 24
BOOK = HERE.parent / "data" / "moves_learned.json"
NAMES = V.LOW + V.HIGH[:16]
BAD = {"спорит с судьями", "заводит соперников", "передерживает мяч", "не отдаёт пас на ход", "останавливает игру", "избегает слабой ноги"}
APART = (("идёт вперёд при любой возможности", "всегда остаётся сзади"), ("врывается в штрафную", "всегда остаётся сзади"),
         ("играет короткий простой пас", "пробует длинные передачи"), ("бьёт на силу", "бьёт точно, на технику"), ("бросается в подкаты", "не бросается в подкаты"),
         ("смещается в центр", "держится бровки"), ("убирает под правую перед обводкой", "убирает под левую перед обводкой"), ("ищет пас, а не удар", "бьёт издали"),
         ("врывается в штрафную", "опаздывает в штрафную к моменту"))


def mask(ptr):
    return struct.unpack("<Q", M.mem(ptr + V.PPM, 8))[0]


def names(m):
    return [n for i, n in enumerate(NAMES) if m >> i & 1]


LONG = "бьёт издали"          # игра даёт его с шансом (2 × дальние удары + техника) / 75 — почти каждому второму, и защитнику тоже; остальные — 1/25–1/75


def roll(ptr, only=None, long_shots=0):
    """Один бросок жребия игры. Маску игрока возвращаем как была. → приём, которого у него нет и который ему подходит, или None"""
    raw = M.mem(ptr + V.PPM, 8)
    have = names(struct.unpack("<Q", raw)[0])
    try:
        M.safe_call(ROLL, ptr)
        got = names(mask(ptr))
    finally:
        M.write(ptr + V.PPM, raw)
    for n in got:
        if n == LONG and (long_shots < 14 or (ptr >> 4) % 10 != M.u32(E.CURRENT_DATE) % 10):      # только умеющим, и один бросок из десяти
            continue
        if n in have or n in BAD or only is not None and n not in only or any(n in p and (set(p) - {n}).pop() in have for p in APART):
            continue
        return n
    return None


def learn(ptr, name):
    M.write(ptr + V.PPM, struct.pack("<Q", mask(ptr) | 1 << NAMES.index(name)))


def players(month=None):
    """(клуб, адрес, номер, возраст) — до AGE лет, не вратари, все команды белорусских клубов."""
    import league_track as L
    import rating as R
    gd = E.fm_date_to_iso(M.u32(E.CURRENT_DATE))
    for c in L.snapshot()["clubs"]:
        k = E.find_club(c)
        arr, n = M.u32(k + 0x68), M.u32(k + 0x6C) & 0xFF
        for i in range(min(n, 8)):
            t = M.u32(arr + 4 * i)
            for p in M.team_players(t) if M.rtti(t) == ".?AVTEAM@@" else ():
                if M.rtti(p) != ".?AVACTUAL_PLAYER@@" or not M.u32(p + 0x100) or not M.u32(p + 0x104):
                    continue                              # временные игроки без имени в чужих командах
                if month and M.u32(p + 0xEC) % 12 != month - 1:
                    continue
                q = E.read_player(p, gd)
                if 15 <= (q.get("age") or 99) <= AGE and R.familiarity(q["position_raw"], "GK") < 0.7:
                    yield c, p, struct.unpack("<i", M.mem(p + 0xEC, 4))[0], q


def run():
    """Раз в игровой месяц. → [(клуб, игрок, приём)]"""
    import fmapi
    gd = datetime.date.fromisoformat(E.fm_date_to_iso(M.u32(E.CURRENT_DATE)))
    b = json.load(open(BOOK, encoding="utf-8")) if BOOK.exists() else {"month": "", "learned": []}
    month = f"{gd:%Y-%m}"
    if b["month"] >= month:
        return []
    ment = HERE.parent / "data" / "mentors.json"
    ment = json.load(open(ment, encoding="utf-8")) if ment.exists() else {}
    all_, out = list(players(gd.month)), []
    import rating as R
    ours = {p["name"]: p["ptr"] for p in R.squad(reserves=True)[1]}
    for c, p, uid, q in all_:
        ls = q["attrs"].get("LongShots") or 0
        got, by = roll(p, long_shots=ls), None
        m = (ment.get(q["name"]) or {}).get("mentor") if ours.get(q["name"]) == p else None
        if not got and m in ours:
            his = set(names(mask(ours[m])))
            for _ in range(MENTOR if his - set(names(mask(p))) - BAD else 0):
                got = roll(p, only=his, long_shots=20 if LONG in his else 0)
                if got:
                    by = m
                    break
        if got:
            learn(p, got)
            out.append({"date": str(gd), "club": c, "name": q["name"], "age": q["age"], "move": got, "mentor": by})
    b.update(month=month, learned=b["learned"] + out)
    __import__("safe_json").dump(b, BOOK)
    fmapi.log({"type": "system", "text": f"Мод M11: приёмы освоили {len(out)} из {len(all_)} молодых лиги в этом месяце",
               "detail": "; ".join(f"{x['name']} ({x['club']}): {x['move']}" for x in out)[:500]})
    for x in out:
        if x["name"] in ours and "Baranovichi" in x["club"]:
            fmapi.log({"type": "decision", "text": f"{x['name']} освоил приём: {x['move']}", "detail": f"наставник {x['mentor']}" if x["mentor"] else "сам, на тренировках"})
    return out


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    import collections
    M.attach()
    n = int(sys.argv[1]) if len(sys.argv) > 1 else 20
    al = list(players())
    print("молодых в лиге", len(al), "с приёмами", sum(bool(names(mask(p))) for _, p, _, _ in al))
    for c, p, u, q in [x for x in al if "Baranovichi" in x[0]]:
        was = mask(p)
        g = collections.Counter(roll(p, long_shots=q["attrs"].get("LongShots") or 0) for _ in range(n))
        print(f"{q['name']:24} {q['age']} есть {names(was)} | за {n} бросков:", {k: v for k, v in g.items() if k}, "маска цела" if mask(p) == was else "МАСКА ИЗМЕНИЛАСЬ")
