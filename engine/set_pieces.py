"""Стандарты (пользователь 17.12.2026).

До 13.06.2007 списки исполнителей были пусты — бил тот, кого выберет игра, а места на угловых были одни и те же для любых людей (из файла тактики).
Теперь: исполнители (штрафные, угловые, ауты, пенальти), капитан, плеймейкер, «столб» и место каждого на своих и чужих стандартах — по качествам тех,
кто на поле. Коды мест — из названий самой игры (функция 0x9FCDA0), списки — TACTIC_ROLES (0x9FE490 / 0x9FE4D0). Чистый расчёт, игру не трогает.

  python set_pieces.py — кто кем станет для нынешнего состава"""
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "fmhook")]

# 64 бита мест игрока: PLAYER_TACTICS +0x4A = файл .tac [65:73]; в каждой группе стоит ровно один бит
DEF_FK = {"по умолчанию": 0, "назад": 1, "остаётся впереди": 2, "персонально": 3, "стенка": 4, "ближняя штанга": 5, "дальняя штанга": 6}
ATT_FK = {"по умолчанию": 7, "страхует сзади": 8, "страхует, если надо": 9, "вперёд": 10, "мешает стенке": 11, "мешает вратарю": 12, "рядом с бьющим": 13, "пробегает над мячом": 14}
DEF_COR = {"по умолчанию": 15, "назад": 16, "остаётся впереди": 17, "персонально": 18, "ближняя штанга": 19, "дальняя штанга": 20, "держит рослого": 21,
           "держит низкого": 22, "накрывает подающего": 23}
ATT_COR = {"по умолчанию": 24, "страхует сзади": 25, "страхует, если надо": 26, "вперёд": 27, "атакует ближнюю": 28, "атакует дальнюю": 29, "скидка на ближней": 30,
           "стоит на дальней": 31, "набегает из глубины": 32, "мешает вратарю": 33, "у линии штрафной": 34, "короткий розыгрыш": 35}
THROW_A = {"по умолчанию": 36, "страхует сзади": 37, "ближе к мячу": 38, "у линии штрафной": 39, "ближняя штанга": 40, "вперёд": 41}
THROW_B = {"по умолчанию": 43, "страхует сзади": 44, "ближе к мячу": 45, "у линии штрафной": 46, "ближняя штанга": 47, "вперёд": 48}
GROUPS = {"def_fk": DEF_FK, "att_fk": ATT_FK, "def_cor": DEF_COR, "att_cor": ATT_COR, "throw_a": THROW_A, "throw_b": THROW_B}
RU = {"def_fk": "чужой штрафной", "att_fk": "свой штрафной", "def_cor": "чужой угловой", "att_cor": "свой угловой", "throw_a": "аут слева", "throw_b": "аут справа"}

LISTS = {0: "штрафные слева", 1: "штрафные справа", 2: "угловые слева", 3: "угловые справа", 4: "ауты слева", 5: "ауты справа", 6: "пенальти", 7: "капитан",
         8: "плеймейкер", 9: "«столб»"}
LONG_THROW = 13            # с такого броска аут — это почти угловой
AIR_GOOD = 11.0            # верховая сила, с которой есть смысл подавать на голову


def air(p):
    """Верховая сила: голова, прыжок (в нём и рост), немного мощь и смелость."""
    a = p["attrs"]
    return (a["Heading"] * 3 + a["Jumping"] * 3 + a["Strength"] + a["Bravery"]) / 8


def _free_kick(p, side):
    a, h = p["attrs"], p["hidden"]
    other = h["RightFoot"] if side == "L" else h["LeftFoot"]            # слева удобнее правше: мяч закручивается в ворота
    # 21.12.2026 (полный движок, агент set pieces): прямой удар — FreeKicks вместо завершения (до 2·FK + 250 ед., ~26–31 м), подача «на
    # ход» — только если rand(FK+2) ≥ 11 (при FK ≤ 9 никогда); навес со штрафного — ещё Crossing. Composure/Concentration игра не читает
    return a["FreeKicks"] * 3 + a["Crossing"] * 0.5 + other * 0.1 + (2 if a["FreeKicks"] >= 10 else 0)


def _corner(p, side):
    a, h = p["attrs"], p["hidden"]
    other = h["RightFoot"] if side == "L" else h["LeftFoot"]
    # 21.12.2026 (полный движок): промах подачи до ±(60 − Corners) при rand(Corners+2) < 10; минимум ошибки — по Crossing; техника и
    # концентрация не читаются; подача неудобной ногой — минус (20 − её значение)
    return a["Corners"] * 2 + a["Crossing"] + other * 0.1


def _captain(p):
    """21.12.2026 (полный движок, 0xA8DAA0, агент «действующие навыки»): лидерство капитана L = Influence (± отношения, 1..30); у всей
    команды решения, опека, выбор позиции, трудолюбие, грубость, смелость и командная игра смешиваются с КАПИТАНСКИМИ: ((60 − L)·свой
    + L·капитана)/60 — до половины. Значит, капитан нужен с высоким авторитетом И высокими этими навыками (грубость — чем ниже, тем лучше)."""
    a = p["attrs"]
    h = p.get("hidden") or {}
    own = (a["Decisions"] + a["Marking"] + a["Positioning"] + a["WorkRate"] + a["Bravery"] + a["Teamwork"] + (20 - (h.get("Dirtiness") or 10))) / 7
    return a["Influence"] / 20 * own * 3 + a["Influence"] + min(p.get("age") or 20, 32) * 0.1


def takers(on, spare=()):
    """{номер списка: [игроки по порядку]}. on — {место 0..10: игрок} на поле, spare — запасные (идут следом, на случай замены)."""
    field = [p for s, p in on.items() if s != 0]
    bench = [p for p in spare if p["attrs"]["Reflexes"] < 8]
    heads = {id(p) for p in sorted(field, key=air, reverse=True)[:2] if air(p) >= AIR_GOOD}      # двое лучших в воздухе нужны в штрафной, а не у флажка

    def order(score, n=4):
        return sorted(field, key=score, reverse=True)[:n] + sorted(bench, key=score, reverse=True)[:2]

    def corner(side):
        return lambda p: _corner(p, side) - (14 if id(p) in heads else 0)                       # их зовём подавать, только если остальные совсем не умеют

    def throw(side):
        near = {"L": (2, 6), "R": (1, 5)}[side]
        home = {id(on[s]) for s in near if s in on}
        return lambda p: (p["attrs"]["LongThrows"] * (2 if p["attrs"]["LongThrows"] >= LONG_THROW else 0.5) + (12 if id(p) in home else 0)      # 21.12.2026: сила не читается
                          - (10 if id(p) in heads else 0))
    a = lambda p: p["attrs"]
    import tac_build as B
    return {0: order(lambda p: _free_kick(p, "L")), 1: order(lambda p: _free_kick(p, "R")), 2: order(corner("L")), 3: order(corner("R")),
            4: order(throw("L")), 5: order(throw("R")),
            6: order(lambda p: a(p)["PenaltyTaking"] * 3 + a(p)["Finishing"] * 0.1, 5),      # 21.12.2026: пенальти — только PenaltyTaking (1,6·P+16); хладнокровие не читается
            7: sorted(list(on.values()), key=_captain, reverse=True)[:4] + sorted(spare, key=_captain, reverse=True)[:2],
            8: order(lambda p: a(p)["Passing"] + a(p)["Creativity"] + a(p)["Decisions"] + a(p)["Technique"] * 0.5),
            9: [p for p in sorted((on[s] for s in (9, 10) if s in on), key=B.target_score, reverse=True)]}


def places(on, lists=None):
    """{место на поле: {группа: что делает}} — для полевых. Решает сила в воздухе, отбор, скорость, дальний удар."""
    lists = lists or takers(on)
    f = {s: p for s, p in on.items() if s != 0}
    slot = {id(p): s for s, p in f.items()}
    who = lambda k: slot.get(id(next((p for p in lists[k] if id(p) in slot), None)))
    high = sorted(f, key=lambda s: air(f[s]), reverse=True)
    val = lambda s, *n: sum(f[s]["attrs"][x] for x in n)
    out = {s: {} for s in f}
    strong = [s for s in high if air(f[s]) >= AIR_GOOD]

    # — свой угловой: подающие, двое сзади, дальше по верховой силе
    corner = {x for x in (who(2), who(3)) if x is not None}
    for s in corner:
        out[s]["att_cor"] = "у линии штрафной" if val(s, "LongShots") >= 9 else "страхует, если надо"      # когда подаёт не он
    rest = [s for s in high if s not in corner]
    keep = [s for s in rest if s not in strong[:3]]
    back = sorted(keep, key=lambda s: val(s, "Pace", "Tackling", "Positioning") + (8 if s in (1, 2, 3, 4) else 0), reverse=True)[:2]
    for s in back:
        out[s]["att_cor"] = "страхует сзади"
    box = [s for s in rest if s not in back]
    if strong:                                                        # есть кому бить головой: лучший — на дальнюю, второй — на ближнюю
        plan = ["атакует дальнюю", "атакует ближнюю", "мешает вратарю", "набегает из глубины"]
    else:                                                             # рослых нет: борьбу не выиграть — скидка на ближней, розыгрыш и подбор
        plan = ["скидка на ближней", "короткий розыгрыш", "мешает вратарю", "стоит на дальней"]
    edge = max(box, key=lambda s: val(s, "LongShots", "Technique")) if len(box) > 4 else None
    if edge in high[:2]:
        edge = next((s for s in sorted(box, key=lambda s: val(s, "LongShots", "Technique"), reverse=True) if s not in high[:2]), None)
    if edge is not None:
        out[edge]["att_cor"] = "у линии штрафной"
        box.remove(edge)
    if not strong and "короткий розыгрыш" in plan and len(box) > 1:    # короткий — самому техничному, а не второму в воздухе
        s = max(box[1:], key=lambda s: val(s, "Passing", "Technique"))
        out[s]["att_cor"] = "короткий розыгрыш"
        box.remove(s)
        plan.remove("короткий розыгрыш")
    if len(box) > 2:                                                   # мешает вратарю — самый мощный из оставшихся, кроме двух лучших в воздухе
        s = max(box[2:], key=lambda s: val(s, "Strength", "Bravery", "Aggression"))
        out[s]["att_cor"] = "мешает вратарю"
        box.remove(s)
        plan.remove("мешает вратарю")
    for s, t in zip(box, plan + ["вперёд"] * 9):
        out[s]["att_cor"] = t

    # — чужой угловой: впереди остаётся один быстрый, у штанг — невысокие, рослого держит лучший в воздухе защитник
    front = [s for s in f if s >= 9] or [max(f, key=lambda s: val(s, "Pace"))]
    ahead = max(front, key=lambda s: val(s, "Pace", "Acceleration") - air(f[s]) * 0.7)
    left = [s for s in high if s != ahead]
    tall = max(left[:3], key=lambda s: air(f[s]) * 2 + val(s, "Marking") * 0.6)
    posts = sorted((s for s in left if s != tall), key=lambda s: air(f[s]) - val(s, "Positioning", "Concentration") * 0.1)
    near = next((s for s in (2, 1) if s in posts[:6]), posts[0])
    far = next((s for s in (1, 2) if s in posts[:6] and s != near), next(s for s in posts if s != near))
    for s in f:
        out[s]["def_cor"] = "персонально"
    small = min((s for s in left if s not in (tall, near, far)), key=lambda s: air(f[s]))
    out[ahead]["def_cor"], out[tall]["def_cor"], out[near]["def_cor"], out[far]["def_cor"] = "остаётся впереди", "держит рослого", "ближняя штанга", "дальняя штанга"
    out[small]["def_cor"] = "держит низкого"

    # — чужой штрафной: в стенке четверо, кто хуже держит игрока; лучшие в воздухе и в опеке — персонально
    marks = sorted((s for s in left), key=lambda s: air(f[s]) + val(s, "Marking") * 0.7, reverse=True)
    for k, s in enumerate(marks):
        out[s]["def_fk"] = "персонально" if k < len(marks) - 4 else "стенка"
    out[ahead]["def_fk"] = "остаётся впереди"

    # — свой штрафной: бьющие, двое сзади, рослые вперёд, один мешает стенке
    kick = {x for x in (who(0), who(1)) if x is not None}
    back = sorted((s for s in f if s not in kick and s not in strong[:3]), key=lambda s: val(s, "Pace", "Tackling", "Positioning") + (8 if s in (1, 2, 3, 4) else 0),
                  reverse=True)[:2]
    wall = max((s for s in f if s not in kick and s not in back and s not in strong[:2]), key=lambda s: val(s, "Strength", "Aggression", "Bravery"))
    for s in f:
        out[s]["att_fk"] = "страхует сзади" if s in back else "мешает стенке" if s == wall else "рядом с бьющим" if s in kick else "вперёд"

    # — ауты: дальний бросок — как угловой, иначе ближний игрок открывается коротко
    for g, k, flank in (("throw_a", 4, (6, 7, 8)), ("throw_b", 5, (5, 7, 8))):
        t = who(k)
        far_throw = t is not None and val(t, "LongThrows") >= LONG_THROW
        for s in f:
            if s in (1, 2, 3, 4) and not (far_throw and s in strong[:2]):
                out[s][g] = "страхует сзади" if s in (3, 4) else "по умолчанию"
            elif far_throw:
                out[s][g] = "ближняя штанга" if s == high[0] or (s in high[:2] and s >= 9) else "у линии штрафной" if s in (7, 8) else "вперёд"
            else:
                out[s][g] = "ближе к мячу" if s in flank else "вперёд"
        if t is not None:
            out[t][g] = "по умолчанию"
    return out


def encode(bits, place):
    """Новые 64 бита: в каждой группе оставляем один бит — наше место."""
    for g, name in place.items():
        for b in GROUPS[g].values():
            bits &= ~(1 << b)
        bits |= 1 << GROUPS[g][name]
    return bits


def decode(bits):
    return {g: next((n for n, b in t.items() if bits >> b & 1), "?") for g, t in GROUPS.items()}


def valid(bits):
    """Похоже ли на места: в каждой группе ровно один бит, лишних нет."""
    mask = sum(1 << b for t in GROUPS.values() for b in t.values())
    return not bits & ~mask and all(sum(bits >> b & 1 for b in t.values()) == 1 for t in GROUPS.values())


if __name__ == "__main__":
    import fmmem as M
    import rating as R
    sys.path.insert(0, str(HERE.parent / "auto"))
    M.attach()
    sys.stdout.reconfigure(encoding="utf-8")
    import tactics as T
    by = {p["ptr"]: p for p in R.squad(mode="fast")[1]}
    on = {k: by[v] for k, v in T.on_slots(list(by)).items() if v in by}
    last = lambda p: p["name"].split()[-1]
    spare = [p for p in by.values() if p not in on.values()]
    t = takers(on, spare)
    for k, v in t.items():
        print(f"{LISTS[k]:16}", ", ".join(last(p) for p in v))
    for s, d in sorted(places(on, t).items()):
        print(f"{s:2} {last(on[s]):12} воздух {air(on[s]):4.1f} |", "; ".join(f"{RU[g]}: {n}" for g, n in d.items()))
