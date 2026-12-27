"""Смена схемы по ходу матча при одиннадцати на поле (пользователь 17.12.2026). Начинаем с тактики пользователя (4-4-2).

  5-4-1 или 4-5-1 — ведём, и надо держать: вместо одного нападающего — третий центральный защитник или третий центральный полузащитник, кто
          из запасных сильнее против своей линии. Впереди остаётся тот, кто полезнее один: сила нападающего + скорость.
  4-3-3 — проигрываем под конец: вместо слабейшего центрального полузащитника — нападающий.
  назад — из 5-4-1, если пропустили: лишний защитник уходит, выходит нападающий (в два захода, см. match._follow_sub).

Только правила и геометрия, без игры: python late_shape.py — прогон по записям сыгранных матчей (data/match_live)."""
import math

import ten_men as TM

SLOTS = TM.SLOTS
C, DEF, MID, FWD = TM.C, 0x04, 0x10, 0x40
APART = 6                                     # то же для центральных защитников, когда их трое
SPREAD = 10                                   # на сколько крайние нападающие расходятся, когда их трое


def speed(p):
    a = p["attrs"]
    return a["Pace"] + a["Acceleration"]


HOLD = {"5-4-1": ("DC", (3, 4)), "4-5-1": ("MC", (7, 8)), "5-3-2": ("DC", (3, 4))}      # схема: кого добавляем и рядом с кем он встаёт


def alone(p):
    """Насколько нападающий хорош один впереди: сила (уровень/10) + скорость (два навыка, до 4)."""
    return p["power"]("FC") + p["speed"] / 10


RATE, EDGE = 1.3, 0.025                # голов каждой стороны за матч при равных силах; поправка на 1 % разницы состава
TRIED, REST_MIN, SLIM = 8, 8, 0.30     # столько минут даём сработать настрою команды, прежде чем менять схему; пауза между схемами; шанс отыграться, ниже которого нужен третий нападающий


def chance(minute, lead, strength):
    """Вероятность не проиграть при таком счёте: сколько осталось играть и кто сильнее (два независимых счётчика голов)."""
    left = max(0.0, 93 - minute) / 93
    u, v = RATE * math.exp(EDGE * strength) * left, RATE * math.exp(-EDGE * strength) * left
    po = lambda m, k: math.exp(-m) * m ** k / math.factorial(k)
    return sum(po(u, a) * po(v, b) for a in range(9) for b in range(9) if a - b + lead >= 0)


def wish(minute, lead, c, theirs, ours, strength, shape, since, level=0, held=99, moved=False):
    """Какая схема нужна → (название или None, почему). Минуты сами по себе ничего не разрешают и не запрещают (08.04.2008, пользователь): решают счёт, сколько осталось играть и помог ли настрой. level — ступень настроя (match_brain), held — сколько минут она стоит,
    moved — схему меняли перестановкой, без замены (тогда вернуть её ничего не стоит)."""
    if shape and minute - since < (5 if lead < 0 else REST_MIN):
        return None, ""
    if shape in HOLD:
        # 19.12.2026 (пользователь): Спортинг 10.08.2011 — 5-4-1 на 60′ при 2:1,
        # на 2:2 остались впятером сзади до конца (сильнее нас на 18%: правило «ничья с сильным — держим» не пускало назад),
        # хотя настрой уже был «вперёд». Повод для 5-4-1 — защитить преимущество; его нет → возвращаем, если до 80′ или идём вперёд
        if lead < 0 or lead == 0 and (minute < 80 or level > 0 or strength >= 10):
            return ("4-4-2", "пропустили — возвращаем нападающего") if moved or minute <= 86 else (None, "")
        return None, ""
    if shape == "4-3-3":
        return ("4-4-2", "отыгрались — возвращаем полузащитника") if moved and lead >= 0 else (None, "")
    if shape:
        return None, ""
    pressed = c <= -25 and theirs >= 3 and theirs > ours
    calm = strength >= 10 and c > -10 and theirs <= ours or c >= 20 and theirs <= ours      # владеем игрой — не отступаем
    tried = held >= TRIED
    if lead >= 1 and pressed and level < 0 and tried:
        return "5-4-1", f"ведём {lead}, осторожная игра {held} мин не помогла: всё ещё прижимают"
    if lead == 1 and minute >= 60 and pressed:
        return "5-4-1", "ведём в один мяч, нас прижали"
    # 20.10.2011 («Лилль» 1:1: на 79′ при 1:0 ушли в 4-5-1, на 83′ пропустили; data/probe/lead_shape2.py). С 78′ при +1, соперник не слабее и не прижал:
    # 4-4-2 — голы 7:2 за 148 мин, 11 побед из 13; оборонная схема — 2:5 за 112 мин, 8 из 12. Сами по себе последние минуты — не повод, только давление
    if lead == 1 and minute >= 78 and not calm and c <= -10 and theirs > ours:
        return "5-4-1", "ведём в один мяч, концовка, соперник давит"
    if lead == 2 and minute >= 72 and pressed:
        return "5-4-1", "ведём в два мяча, но нас прижали"
    if lead == 0 and strength <= -5 and pressed and (minute >= 80 or c <= -45 and level < 0 and tried):
        return "5-4-1", "ничья с более сильным, нас прижали"
    if lead < 0:
        p = chance(minute, lead, strength)
        # 23.12.2026 (аудит 2017): 4-3-3 против более сильного до 70′ — 0:5 после смены схемы. Против сильнее — только с 70′
        if strength < 0 and minute < 70:
            return None, ""
        if p < SLIM and (level > 0 and tried or lead <= -2) and (c > -45 or p < SLIM / 3):
            return "4-3-3", f"проигрываем, шанс отыграться так {p:.0%}: нужен третий нападающий"
    return None, ""


def inner(want, field):
    """Та же схема перестановкой тех, кто уже на поле, — замену бережём. → как choose, но in = None, или None."""
    pw = lambda s, role: field[s]["power"](role) if s in field else 0
    fw, mc, dc = [s for s in (9, 10) if s in field], [s for s in (7, 8) if s in field], [s for s in (3, 4) if s in field]
    if len(fw) < 2 or len(mc) < 2 or len(dc) < 2:
        return None
    avg = lambda ss, role: max(0.1, sum(pw(s, role) for s in ss) / len(ss))
    got = []
    if want == "5-4-1":
        for m in mc:                                  # полузащитник отходит третьим центральным (Перес: ЦЗ, играющий в центре поля)
            fit = pw(m, "DC") / avg(dc, "DC")
            if fit >= 0.85:
                f = max(fw, key=lambda s: pw(s, "MC"))
                if pw(f, "MC") >= 0.6 * avg(mc, "MC"):
                    got.append((fit + 0.1, {"name": "5-4-1", "slot": f, "drop": m, "stay": next(s for s in fw if s != f)}))
                got.append((fit, {"name": "5-3-2", "slot": m, "stay": next(s for s in mc if s != m)}))
        for f in fw:
            fit = pw(f, "MC") / avg(mc, "MC")
            if fit >= 0.75:
                got.append((fit, {"name": "4-5-1", "slot": f, "stay": next(s for s in fw if s != f)}))
    elif want == "4-3-3":
        for m in mc:
            fit = pw(m, "FC") / max(0.1, min(pw(s, "FC") for s in fw))
            if fit >= 0.65:
                got.append((fit, {"name": "4-3-3", "slot": m, "stay": next(s for s in mc if s != m)}))
    if not got:
        return None
    ch = max(got, key=lambda t: t[0])[1]
    return {**ch, "out": field[ch["slot"]]["k"], "in": None}


def choose(want, field, bench, left):
    """Кто уходит и кто выходит. field: {место: {k, starter, power(роль), speed}}, bench: [{k, power, speed}], left — сколько замен осталось.
    → {name, slot, out, in} или None (нет подходящего на лавке или замен)."""
    if left < 1 or not bench:
        return None
    if want == "5-4-1":
        fw = [s for s in (9, 10) if s in field]
        slot = next((s for s in sorted(fw, key=lambda s: alone(field[s])) if field[s]["starter"]), None)      # вышедшего на замену снять нельзя
        if len(fw) < 2 or slot is None:
            return None
        best = None
        for name, (role, line) in ((n, v) for n, v in HOLD.items() if n != "5-3-2"):      # 5-3-2 — только перестановкой
            mates = [field[s]["power"](role) for s in line if s in field]
            new = max(bench, key=lambda p: p["power"](role))
            fit = new["power"](role) / max(0.1, sum(mates) / max(1, len(mates))) + (0.1 if role == "DC" else 0)      # поровну — защитник
            if len(mates) == 2 and fit >= 0.65 and (best is None or fit > best[0]):
                best = (fit, name, new)
        if not best:
            return None
        return {"name": best[1], "slot": slot, "out": field[slot]["k"], "in": best[2]["k"], "stay": fw[0] if fw[1] == slot else fw[1]}
    if want == "4-3-3":
        mc = [s for s in (7, 8) if s in field and field[s]["starter"]]
        fc = [field[s]["power"]("FC") for s in (9, 10) if s in field]
        new = max(bench, key=lambda p: p["power"]("FC"))
        if not mc or len(fc) < 2 or new["power"]("FC") < 0.65 * min(fc):
            return None
        slot = min(mc, key=lambda s: field[s]["power"]("MC"))
        return {"name": want, "slot": slot, "out": field[slot]["k"], "in": new["k"], "stay": 7 if slot == 8 else 8}
    return None


def back(shape, extra, field, bench, left):
    """Из 5-4-1 / 4-5-1 обратно: лишний (место extra) встаёт на место слабейшего в своей линии, тот уходит, выходит нападающий."""
    role, line = HOLD[shape]
    dc = [s for s in line if s in field and field[s]["starter"]]
    if left < 1 or not bench or not dc or extra not in field:
        return None
    weak = min(dc, key=lambda s: field[s]["power"](role))
    new = max(bench, key=lambda p: p["power"]("FC"))
    if new["power"]("FC") < 0.5 * max(0.1, field[weak]["power"](role)):
        return None
    return {"name": "4-4-2", "swap": (extra, weak), "out": field[weak]["k"], "in": new["k"]}


def layout(ch, base):
    """Точки и маски мест новой схемы: {место: (48 байт, маска)}; base — расстановка, с которой вышли."""
    line = lambda row: ((C | row) & 0xFFFF) * 0x10001
    mix, s, stay = TM._mix, ch["slot"], ch["stay"]
    if ch["name"] in HOLD:
        a, b = HOLD[ch["name"]][1]
        row = DEF if a == 3 else MID
        near, far = sorted((a, b), key=lambda k: sum(x for x, _ in TM._pts(base[k][0])))      # двое прежних расходятся, третий встаёт между ними
        rest = (mix(base[7][0], base[8][0]), line(MID)) if ch["name"] == "5-3-2" else (mix(base[9][0], base[10][0]), line(FWD))
        drop = ch.get("drop")                         # полузащитник ушёл в защиту, нападающий занял его место
        return {**({drop: (mix(base[a][0], base[b][0]), line(row)), s: base[drop]} if drop else {s: (mix(base[a][0], base[b][0]), line(row))}), stay: rest,
                near: (mix(base[near][0], base[near][0], -APART), base[near][1]), far: (mix(base[far][0], base[far][0], APART), base[far][1])}
    left, right = sorted((9, 10), key=lambda k: sum(x for x, _ in TM._pts(base[k][0])))
    return {s: (mix(base[9][0], base[10][0]), line(FWD)), stay: (mix(base[7][0], base[8][0]), line(MID)),
            left: (mix(base[left][0], base[left][0], -SPREAD), base[left][1]), right: (mix(base[right][0], base[right][0], SPREAD), base[right][1])}


def like(ch):
    """На каких местах какие личные указания: {место: образец из 4-4-2}. 3 — защитник, 7 — полузащитник, 10 — нападающий на рывках."""
    if ch.get("drop"):
        return {ch["drop"]: 3, ch["slot"]: 7, ch["stay"]: 10}
    if ch["name"] == "5-3-2":
        return {ch["slot"]: 3, ch["stay"]: 7}
    return {ch["slot"]: HOLD[ch["name"]][1][0], ch["stay"]: 10} if ch["name"] in HOLD else {ch["slot"]: 10}


if __name__ == "__main__":
    import glob
    import json
    import sys
    from pathlib import Path
    sys.stdout.reconfigure(encoding="utf-8")
    import match_brain as MB
    for f in sorted(glob.glob(str(Path(__file__).resolve().parent.parent / "data" / "match_live" / "*.json"))):
        r = json.load(open(f, encoding="utf-8"))
        fr, us, shape, since, out = r.get("frames") or [], r.get("us"), None, 0, []
        for i in range(2, len(fr)):
            m = fr[i]["min"]
            if not (fr[i]["min"] // 5 != fr[i - 1]["min"] // 5) or m < 10 or m >= 88:
                continue
            gf, ga = (fr[i]["score"] if us == 0 else fr[i]["score"][::-1]) if fr[i].get("score") else (0, 0)
            c, ours, theirs = MB.window(fr[:i + 1], us)
            acts = [(a["min"], a["text"]) for a in r.get("actions") or [] if a["kind"] == "tactic" and a["min"] <= m]
            word = acts[-1][1].split(":")[-1].strip() if acts else ""
            lv = 1 if any(k in word for k in ("вперёд", "ва-банк")) else -1 if any(k in word for k in ("осторожнее", "держим", "центр")) else 0
            w, why = wish(m, gf - ga, c, theirs, ours, r.get("strength") or 0, shape, since, lv, m - acts[-1][0] if acts else 99, True)
            if w:
                out.append(f"{m}′ {gf}:{ga} → {w} ({why}; удары {ours}:{theirs}, перевес {c:+d})")
                shape, since = (None if w == "4-4-2" else w), m
        print(Path(f).stem, r.get("final") or r.get("score") or "", "|", "; ".join(out) or "без смены схемы")
