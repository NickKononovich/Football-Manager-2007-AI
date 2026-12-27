"""Нас меньше одиннадцати: какая схема, кто куда встаёт и точки на поле (30.09.2007: Сечака удалили, справа до конца матча была дыра).

Пользователь.
Места тактики 0..10 (rating.SLOTS_442). Удалённый своё место освобождает; остальных переставляем так, чтобы заняты были места нужной схемы,
а точки полузащиты из трёх и одного нападающего пересчитываем: левый, центральный, правый — без дыры сбоку.
Запись места в сессии тактики (PLAYER_TACTICS, 0x62 байт): +8 — 24 точки (x, y) 0..120, +0x38 — маска позиции без мяча и с мячом (по 2 байта)."""
import itertools

SLOTS = ["GK", "DR", "DL", "DC", "DC", "MR", "ML", "MC", "MC", "FC", "FC"]
DEF, MID, FWD = (1, 2, 3, 4), (6, 8, 7, 5), (10, 9)          # слева направо
POINTS, MASK = 8, 0x38
L, LC, C, RC, R = 0x80, 0x100, 0x200, 0x400, 0x800           # стороны в маске; линия — младший байт: 0x10 полузащита, 0x40 нападение
WIDE = 12                                                    # на сколько крайний из троих уходит от центра к краю



EARLY_RED = 75     # удаление раньше этой минуты меняет матч: в опыт тактик и еврокубков он не идёт


def reds(d):
    """Удаления из записи матча: ([(минута, кто)] у нас, то же у соперника). 28.05.2014 (Динамо Брест 1:1): Альварес удалён на 26′, а разбор винил удары
    и отборы. С 2010 года с удалением у нас 12 матчей из 229 — 1,67 очка против 2,20, и ни в одном разборе этого не было (среди них Rosenborg 0:3, 9′)."""
    if "sent_off" not in (d.get("fields") or []):
        return [], []
    k, out, us = d["fields"].index("sent_off"), ([], []), d["us"]
    seen = set()
    for f in d.get("frames") or []:
        for t in (us, 1 - us):
            for r in f["rows"][t]:
                if len(r) > k and r[k] and (t, r[0]) not in seen:
                    seen.add((t, r[0]))
                    out[0 if t == us else 1].append((f["min"], (d.get("people") or {}).get(str(r[0]), ["№?"])[0]))
    return out


def uneven(d):
    """Матч заметную часть времени шёл не 11 на 11?"""
    return any(m < EARLY_RED for x in reds(d) for m, _ in x)


def shape(n, lead, minute):
    """Сколько защитников, полузащитников и нападающих. n — полевых на поле. Не проигрываем или рано — плотно; проигрываем — двое впереди."""
    if n >= 10:
        return 4, 4, 2
    # 13.04.2011, «Шахтёр» (по сумме 2:3): Эскобара удалили на 52′ — порог был 55′, Токала ушёл в защиту, вместо него вышел защитник, и к 60′ второго
    # нападающего для 4-3-2 уже не было. Проигрываем — двое впереди с начала второго тайма
    if n == 9:
        return (4, 3, 2) if lead < 0 and minute >= 46 else (4, 4, 1)
    if n == 8:
        return (4, 2, 2) if lead < 0 and minute >= 75 else (4, 3, 1)
    return (4, max(0, n - 5), 1) if n >= 5 else (max(0, n), 0, 0)


def name(sh):
    return "-".join(str(x) for x in sh if x)


def plan(occ, score, lead, minute):
    """occ: {место: игрок} — кто на поле (без удалённых); score(игрок, роль) → сила. → (схема, {игрок: новое место}, занятые места)."""
    field = {s: w for s, w in occ.items() if s != 0}
    d, m, f = sh = shape(len(field), lead, minute)
    best = None
    for dd in itertools.combinations(DEF, min(d, 4)):
        for mm in itertools.combinations(MID, m):
            for ff in itertools.combinations(FWD, f):
                need = set(dd + mm + ff)
                extra, fill = [s for s in field if s not in need], [s for s in need if s not in field]
                if len(extra) != len(fill):
                    continue
                stay = sum(score(field[s], SLOTS[s]) for s in field if s in need)
                for perm in itertools.permutations(fill):
                    v = stay + sum(score(field[a], SLOTS[b]) for a, b in zip(extra, perm)) - 0.3 * len(fill)      # лишняя перестановка — путаница
                    if best is None or v > best[0]:
                        best = (v, {field[a]: b for a, b in zip(extra, perm)}, sorted(need))
    if best and f == 2 and any(b in FWD for b in best[1].values()):      # ради второго нападающего полузащитника вперёд не тянем
        return plan(occ, score, 0, minute)
    return (sh, best[1], best[2]) if best else (sh, {}, sorted(field))


def _pts(b):
    return [(b[2 * k], b[2 * k + 1]) for k in range(24)]


def _mix(a, b, shift=0):
    """Середина двух мест, сдвинутая к краю."""
    clip = lambda v: max(2, min(118, round(v)))
    return bytes(v for p, q in zip(_pts(a), _pts(b)) for v in (clip((p[0] + q[0]) / 2 + shift), round((p[1] + q[1]) / 2)))


def layout(slots, base):
    """Точки и маски мест новой схемы. base: {место: (48 байт точек, маска)} — как было с одиннадцатью. → {место: (точки, маска)}."""
    out = {s: base[s] for s in slots if s in base}
    mids, fw = [s for s in MID if s in slots], [s for s in FWD if s in slots]
    line = lambda side, row: ((side | row) & 0xFFFF) * 0x10001                  # одна и та же клетка без мяча и с мячом
    lc, rc = base[8][0], base[7][0]
    if len(mids) == 3:
        for s, pts, side in zip(mids, (_mix(lc, lc, -WIDE), _mix(lc, rc), _mix(rc, rc, WIDE)), (LC, C, RC)):
            out[s] = (pts, line(side, 0x10))
    elif len(mids) == 2:
        for s, k in zip(mids, (8, 7)):
            out[s] = base[k]
    elif len(mids) == 1:
        out[mids[0]] = (_mix(lc, rc), line(C, 0x10))
    if len(fw) == 1:
        out[fw[0]] = (_mix(base[9][0], base[10][0]), line(C, 0x40))
    return out


if __name__ == "__main__":                                   # проверка правил без игры
    occ = {s: f"p{s}" for s in range(11)}
    sc = lambda w, r: 10.0 if SLOTS[int(w[1:])] == r else 8.0 if {SLOTS[int(w[1:])][0], r[0]} <= {"M", "F"} else 5.0
    for gone in range(1, 11):
        for lead, minute in ((0, 60), (-1, 60)):
            o = {k: v for k, v in occ.items() if k != gone}
            sh, mv, need = plan(o, sc, lead, minute)
            print("нет", SLOTS[gone], "счёт", lead, "→", name(sh), mv, need)
