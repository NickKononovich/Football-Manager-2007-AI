"""Тактики «v3»: тактика пользователя + личные инструкции по атрибутам тех, кто играет сейчас. Без ИИ, без игры (файлы).

  python tac_build.py plan    — что изменится в каждой из 6 тактик и почему
  python tac_build.py build   — записать копии «<имя> v3 (Baranovichi).tac» (файлы пользователя не меняются)

Расстановка по фазам и командные ползунки пользователя сохраняются (кроме HOME Defence: уже и меньше свободы).
Слоты: 0 GK, 1 DR, 2 DL, 3–4 DC, 5 MR, 6 ML, 7–8 MC, 9–10 FC. Роли форвардов: 9 — «столб», 10 — «бегун» (lineup сортирует)."""
import struct
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "fmhook"))
import tac_file as T  # noqa: E402

VERSION = "v3"      # v2 (06.09) — дальние удары и пас вразрез были перепутаны; не использовать
BASE = {"HOME Attack": "HOME Attack (Baranovichi, Jun 2007)", "HOME Balanced": "HOME Balanced (Baranovichi, May 2007)",
        "HOME Defence": "HOME Defence (Baranovichi, May 2007)", "AWAY Attack": "AWAY Attack (Baranovichi, Jul 2007)",
        "AWAY Balanced": "AWAY Balanced (Baranovichi, May 2007)", "AWAY Counter": "AWAY Counter (Baranovichi, Jun 2007)"}
STYLE = {"HOME Attack": "attack", "AWAY Attack": "attack", "HOME Balanced": "balanced", "AWAY Balanced": "balanced",
         "HOME Defence": "defence", "AWAY Counter": "counter"}
CODE = {"редко": 1, "иногда": 2, "часто": 4, "смешанно": 1, "из глубины": 2, "с лицевой": 4}
HOLD_OFF, HOLD_ON = 1 << 39, 1 << 40          # Hold Up Ball (правка пользователя 4.07.2007 в AWAY Attack)
TEAM_FIX = {"HOME Defence": {"width": 9, "creative_freedom": 8}}


import abilities as AB      # noqa: E402  (21.12.2026: умения игрока относительно движка)


def shot_from_range(a):
    """21.12.2026 (пользователь).
    Наши матчи 2013–15: Перич (дальние 16, хладнокровие 11, завершение 11) — 196 ударов, 6,6 % голов; Эль-Халаби (16/10/13) — 8,6 %;
    Мвапе (12/15/14), Багайоко (12/9/13) — 4–7 %; Смирновс (12/19/20) — 25 %, Али (13/16/17) — 20 %. Решает не один навык: оценка удара
    издали — дальние удары, хладнокровие, техника и завершение."""
    return 0.4 * a["LongShots"] + 0.25 * a["Composure"] + 0.2 * a["Technique"] + 0.15 * a["Finishing"]


def level(v, lo, hi):
    return "часто" if v >= hi else "иногда" if v >= lo else "редко"


def target_score(p):
    a = p["attrs"]
    return a["Heading"] * 1.5 + a["Strength"] + a["Jumping"] * 0.5 + a["FirstTouch"] * 0.5


def runner_score(p):
    a = p["attrs"]
    return a["Pace"] * 1.5 + a["Acceleration"] + a["OffTheBall"]


def order_forwards(a, b):
    """(столб, бегун): у кого больше перевес «столб − бегун», тот в слоте 9."""
    d = lambda p: target_score(p) - runner_score(p)
    return (a, b) if d(a) >= d(b) else (b, a)


_SHIFT = {"day": None, "v": {}}


def shift(action):
    """Прибавка к умению против соперников нашей лиги (engine/skill_ref.py), раз в игровой день."""
    import export_state as ES
    import fmmem as M
    try:
        day = M.u32(ES.CURRENT_DATE)
    except Exception:                                 # без игры (проверки) — без прибавки
        return 0.0
    if _SHIFT["day"] != day:
        import skill_ref
        _SHIFT.update(day=day, v=skill_ref.shifts())
    return _SHIFT["v"].get(action, 0.0)


def able(a, action):
    return level(AB.score(a, action) + shift(action), AB.SO, AB.CAN)


def instructions(slot, p, style):
    """Личные инструкции слота по атрибутам игрока: {поле: значение}, hold (True/False/None), [причины]."""
    a, h = p["attrs"], p["hidden"]
    ins, hold, why = {}, None, []
    if slot in (3, 4):
        return {k: "редко" for k in ("forward_runs", "run_with_ball", "long_shots", "through_balls")}, None, ["ЦЗ: без риска"]
    if slot in (1, 2):
        weak = a["Tackling"] + a["Marking"] < 18
        ins["forward_runs"] = "часто" if style == "attack" else "иногда" if style in ("balanced", "counter") or not weak else "редко"
        # 22.12.2026 (аудит 2016): левый защитник — 71 удар, 4 гола (Жумабаев, Абдулазиз), защитники всего 85 ударов → 5 голов.
        # Подключаться «часто» — только тем, у кого сильный навес или ведение (их подключение даёт подачу, а не удар)
        if ins["forward_runs"] == "часто" and "часто" not in (able(a, "навес"), able(a, "ведение")):
            ins["forward_runs"] = "иногда"
        # 21.12.2026 (пользователь): умения — abilities.py (смесь навыков действия, как в движке)
        # 22.12.2026 (пользователь): сильное умение — в полную силу, без потолка
        ins["run_with_ball"] = able(a, "ведение")
        ins["cross_ball"] = able(a, "навес")
        ins["long_shots"] = "редко"
        ins["through_balls"] = "иногда" if able(a, "пас вразрез") == "часто" else "редко"
        why.append(f"отбор {a['Tackling']}, опека {a['Marking']}, навес {a['Crossing']}, дриблинг {a['Dribbling']}")
    elif slot in (5, 6):
        foot = h["RightFoot"] if slot == 5 else h["LeftFoot"]
        ins["forward_runs"] = "иногда" if style == "defence" else "часто"
        ins["run_with_ball"] = able(a, "ведение")
        ins["cross_ball"] = able(a, "навес")
        ins["cross_from"] = ("из глубины" if foot < 12 else "с лицевой" if a["Pace"] >= 12 and a["Dribbling"] >= 9 else "смешанно")
        ins["long_shots"] = level(shot_from_range(a) + shift("удар издали"), 15.5, 17.5)          # 22.12.2026: как у центра поля (данные 2014–2015), но и «часто» для мастеров
        ins["through_balls"] = able(a, "пас вразрез")
        why.append(f"нога фланга {foot}, навес {a['Crossing']}, дриблинг {a['Dribbling']}, скорость {a['Pace']}")
    elif slot in (7, 8):
        ins["forward_runs"] = "редко" if slot == 8 else "часто" if style == "attack" else "иногда"
        ins["run_with_ball"] = able(a, "ведение")
        # 21.12.2026 (сезон 2014): Перич 112 ударов → 5 голов (4,5 %), Эль-Халаби 65 → 4 (6 %), у нападающих ~15 %; дальние «часто»
        # с 13 отнимали атаки у нападающих. «Часто» — только с 18, «иногда» — с 12
        # 21.12.2026 (разбор 2015): Драгомир, Перич, Жумабаев — 82 удара (29 % командных), 1 гол; у Драгомира 14,6 при пороге 14,5 →
        # «иногда». Центру поля — «иногда» только с 15,5, «часто» — с 17,5
        # 23.12.2026 (аудит 2017): опорные 104 удара → 11 голов (0,11 за удар), Драгомир 0,10 два сезона подряд. Опорному (слот 8) порог выше
        ins["long_shots"] = level(shot_from_range(a) + shift("удар издали"), 16.0, 18.0) if slot == 8 else level(shot_from_range(a) + shift("удар издали"), 15.5, 17.5)
        ins["through_balls"] = able(a, "пас вразрез")
        why.append(f"дальние {a['LongShots']}, решения {a['Decisions']}, пас {a['Passing']}, творчество {a['Creativity']}")
    elif slot in (9, 10):
        hold = slot == 9
        ins["forward_runs"] = "часто"
        ins["run_with_ball"] = able(a, "ведение")
        ins["long_shots"] = level(shot_from_range(a) + shift("удар издали"), 14.5, 16.5)
        ins["through_balls"] = able(a, "пас вразрез")
        # 19.12.2026, опыт (бэклог «Дома не добиваем слабых»): нападающие навешивали больше, чем били (Мвамба 5,3 навеса и 3,0 удара за 90′,
        # сезон 2011). С 08.09.2012 FC навешивают редко — сравнить удары/90 нападающих за 8+ матчей с 2011 годом
        ins["cross_ball"] = "редко"
        why.append(("столб: " if hold else "бегун: ") + f"голова {a['Heading']}, сила {a['Strength']}, скорость {a['Pace']}, дальние {a['LongShots']}")
    return ins, hold, why


def lineup():
    import rating as R
    _, pl = R.squad()
    xi = list(R.pick_442(pl)[0])
    xi[9], xi[10] = order_forwards(xi[9], xi[10])
    return xi


def rename(b, name):
    n = struct.unpack_from("<I", b, 10)[0]            # длина имени в символах, затем UTF-16 и нулевой символ
    return b[:10] + struct.pack("<I", len(name)) + name.encode("utf-16-le") + b[14 + 2 * n:]


def build(base, xi):
    """→ (байты, [(слот, игрок, поле, было, стало, причина)])."""
    src = T.TACTICS / (BASE[base] + ".tac")
    b = bytearray(src.read_bytes())
    d, log = T.decode(src), []
    for i in range(1, 11):
        ins, hold, why = instructions(i, xi[i], STYLE[base])
        o = T.player_off(b, i) + 53
        bits = struct.unpack_from("<Q", b, o)[0]
        for k, v in ins.items():
            was = d["players"][i]["instructions"][k]
            if was != v:
                s = T.FIELDS[k][0]
                bits = bits & ~(7 << s) | CODE[v] << s
                log.append((i, xi[i]["name"].split()[-1], k, was, v, why[0]))
        if hold is not None and bool(bits & HOLD_ON) != hold:
            bits = bits & ~(HOLD_ON | HOLD_OFF) | (HOLD_ON if hold else HOLD_OFF)
            log.append((i, xi[i]["name"].split()[-1], "hold_up_ball", not hold, hold, why[0]))
        struct.pack_into("<Q", b, o, bits)
    for k, v in TEAM_FIX.get(base, {}).items():
        j = T.team_off(b) + 12 + T.SLIDERS_T.index(k)
        log.append(("команда", "", k, struct.unpack_from("<b", b, j)[0], v, "оборона: компактнее и проще"))
        struct.pack_into("<b", b, j, v)
    return rename(bytes(b), f"{base} {VERSION}"), log


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    xi = lineup()
    print("состав:", ", ".join(f"{i}:{p['name'].split()[-1]}" for i, p in enumerate(xi)))
    for base in BASE:
        data, log = build(base, xi)
        print("==", base, f"({len(log)} правок)")
        for r in log:
            print("  ", *r[:3], ":", r[3], "→", r[4], "|", r[5])
        if len(sys.argv) > 1 and sys.argv[1] == "build":
            out = T.TACTICS / f"{base} {VERSION} (Baranovichi).tac"
            out.write_bytes(data)
            assert T.decode(out)["team"], out
            print("   записано:", out.name, len(data))
