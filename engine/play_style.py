"""Манера игры под тех, кто впереди (пользователь 17.12.2026).

  через таргетмена — он сильнее их центральных в воздухе и есть кому подавать: навесы на него, подача на голову, пас длиннее;
  на скорость      — самый быстрый впереди заметно быстрее их центральных: подача на ход, навесов меньше, пас вразрез;
  в ноги           — остальное: короче пас, подача в ноги, мяч держит тот, у кого лучше первое касание.

15.04.2008: во всех тактиках стояла подача «на голову» и навесы «смешанно», а впереди Виктор (скорость 18, прыжок 9) — выиграл наверху 1 из 21.
Поля: флажки команды (+0x5E0 сессии, u32): 4–8 куда играть (смешанно, оба фланга, левый, правый, центр), 24/25 таргетмен нет/да, 26–29 подача на него (смешанно, в ноги,
на голову, на ход); личные указания, биты 24–28 — куда навешивать (смешанно, ближняя, дальняя, центр, таргетмен). Без игры: python play_style.py"""
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE)]
import set_pieces as S      # noqa: E402

SUPPLY = {"mixed": 26, "feet": 27, "head": 28, "run": 29}
FOCUS = {"mixed": 4, "flanks": 5, "middle": 8}
AIM = {"mixed": 24, "near": 25, "far": 26, "centre": 27, "target": 28}
TALL, BETTER, CROSS = 13.0, 1.5, 10      # верховая сила таргетмена; на сколько он выше их пары; навес двух лучших подающих
THROW = 12                 # короткий ввод — это бросок рукой: Ботвиньев (бросок 2, удар 11) с коротким вводом отдал точно 12 из 42 вместо 41 % — короткий только умеющим бросать


def keeper_pass(gk, st):
    """Длина паса вратаря: −11 («как у команды»), если бросать он не умеет, иначе по манере."""
    a = gk["attrs"]
    if st["name"] != "через таргетмена" and (a.get("Throwing") or 0) < THROW:
        return -11
    return KEEPER_PASS[st["name"]]


KEEPER_PASS = {"через таргетмена": 17, "на скорость": 4, "в ноги": 3}      # длина паса вратаря (1 короткий … 20 длинный): за 49 матчей он терял 58 % мячей — выносил вперёд низкорослым
QUICK, FASTER = 14, 1.0                  # скорость и рывок; преимущество над их парой
MASK_SUPPLY, MASK_FOCUS, MASK_AIM = 0xF << 26, 0x1F << 4, 0x1F << 24


def quick(p):
    return (p["attrs"]["Pace"] + p["attrs"]["Acceleration"]) / 2


def feet(p):
    a = p["attrs"]
    return (a["FirstTouch"] * 2 + a["Technique"] + a["Passing"]) / 4


def choose(on, backs=(), front=(9, 10), no_target=False):
    """on — {место: игрок}, backs — центральные соперника (может не быть). → {name, target (место), why, ...}"""
    front = {s: on[s] for s in front if s in on}        # 4-3-3: трое, 4-5-1: один
    if not front:
        return None
    avg = lambda f, d: sum(map(f, backs)) / len(backs) if backs else d
    air, pace = avg(S.air, 13.0), avg(quick, 11.0)
    tall = max(front, key=lambda s: S.air(front[s]))
    fast = max(front, key=lambda s: quick(front[s]))
    soft = max(front, key=lambda s: feet(front[s]))
    cross = sorted((on[s]["attrs"]["Crossing"] for s in (1, 2, 5, 6) if s in on), reverse=True)[:2]
    cross = sum(cross) / len(cross) if cross else 0
    last = lambda s: front[s]["name"].split()[-1]
    if not no_target and S.air(front[tall]) >= TALL and S.air(front[tall]) >= air + BETTER and cross >= CROSS:
        return {"name": "через таргетмена", "target": tall, "hold": tall, "supply": "head", "focus": "flanks", "aim": "target", "use": True, "passing": 3,
                "why": f"{last(tall)} в воздухе {S.air(front[tall]):.0f} против {air:.0f}, навес подающих {cross:.0f}"}
    if quick(front[fast]) >= QUICK and quick(front[fast]) >= pace + FASTER:
        return {"name": "на скорость", "target": fast, "hold": None if len(front) < 2 else next(s for s in front if s != fast), "supply": "run", "focus": "mixed", "aim": "near", "use": True, "passing": 1,
                "why": f"{last(fast)}: скорость {quick(front[fast]):.0f} против {pace:.0f}, в воздухе {S.air(front[fast]):.0f} против {air:.0f}"}
    return {"name": "в ноги", "target": soft, "hold": soft, "supply": "feet", "focus": "mixed", "aim": "mixed", "use": False, "passing": -2,
            "why": f"ни роста, ни скорости против их пары: первое касание {last(soft)} {front[soft]['attrs']['FirstTouch']}"}


def flags(old, st):
    """Флажки команды с этой манерой."""
    v = old & ~(MASK_SUPPLY | MASK_FOCUS | 3 << 24)
    return v | 1 << SUPPLY[st["supply"]] | 1 << FOCUS[st["focus"]] | 1 << (25 if st["use"] else 24)


def orders(slot, p, st, me=None):
    """Поправки к личным указаниям места: {поле: слово}, куда навешивать, держать ли мяч (None — не трогать)."""
    me = slot if me is None else me                     # slot — чью роль играет, me — его настоящее место
    ins, a, hold = {}, p["attrs"], None
    high = st["name"] == "через таргетмена"
    if slot in (1, 2, 5, 6):
        ins["cross_ball"] = ("часто" if a["Crossing"] >= 8 else "иногда") if high else ("иногда" if a["Crossing"] >= 8 or slot in (5, 6) else "редко")
        if high and slot in (5, 6):
            ins["cross_from"] = "с лицевой" if quick(p) >= 12 else "смешанно"
            ins["long_shots"] = "редко"
    elif slot in (7, 8):
        if high:
            ins["forward_runs"] = "часто" if slot == 7 else "редко"      # один на подборе у штрафной, другой страхует
        elif st["name"] == "на скорость" and a["Decisions"] >= 7:
            ins["through_balls"] = "часто" if (a["Creativity"] + a["Passing"]) / 2 >= 8 else "иногда"
    elif slot in (9, 10):
        hold = me == st["hold"]
        if me == st["target"] and high:
            ins["forward_runs"] = "иногда"
        elif st["name"] == "на скорость" and me == st["target"]:
            ins["forward_runs"] = "часто"
            ins["run_with_ball"] = "часто" if a["Dribbling"] >= 7 else "иногда"
    return ins, hold


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    man = lambda n, **k: {"name": n, "attrs": {**{x: 10 for x in ("Heading", "Jumping", "Strength", "Bravery", "Pace", "Acceleration", "FirstTouch", "Technique", "Passing", "Crossing", "Creativity", "Decisions", "Dribbling")}, **k}}
    team = {s: man(f"№{s}", Crossing=12) for s in range(1, 9)}
    tower, runner, artist = man("Башня", Heading=17, Jumping=18, Strength=16, Pace=8, Acceleration=8), man("Виктор", Heading=9, Jumping=9, Pace=18, Acceleration=18), man("Техник", FirstTouch=17, Technique=17)
    for a, b in ((tower, artist), (runner, artist), (artist, artist), (tower, runner)):
        st = choose({**team, 9: a, 10: b}, [man("ЦЗ", Heading=13, Jumping=13), man("ЦЗ", Heading=13, Jumping=13)])
        print(a["name"], "+", b["name"], "→", st["name"], "|", st["why"], "|", hex(flags(0x11945425, st)))
    st = choose({**{s: man(f"№{s}", Crossing=5) for s in range(1, 9)}, 9: tower, 10: artist}, [])
    print("башня без подающих →", st["name"])
