"""Вторая позиция каждому (пользователь 23.09). Состав 20 человек → запас создаём умением, а не зарплатами.

  python positions.py         — план (ничего не меняет) → data/positions.json
  python positions.py apply   — назначить штатно: Training → Position Training (training.set_position_training)

Выбор второй позиции: логичная пара роли × подходящие характеристики × знание уже есть × где у команды мало замен.
Прогресс: снимок знания позиций по датам в data/positions_track.json — так измеряем, сколько длится обучение."""
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "fmhook")]
import rating as R  # noqa: E402

DATA = HERE.parent / "data"
ROLES = ["DR", "DL", "DC", "MR", "ML", "MC", "FC"]            # места 4-4-2
PAIRS = {"MR": ["ML", "DR", "MC"], "ML": ["MR", "DL", "MC"], "DR": ["DL", "MR", "DC"], "DL": ["DR", "ML", "DC"],
         "DC": ["DR", "DL", "MC"], "MC": ["MR", "ML", "DC", "FC"], "FC": ["MC", "MR", "ML"]}
KNOWN, NEED = 0.75, {"DR": 3, "DL": 3, "DC": 4, "MR": 3, "ML": 3, "MC": 4, "FC": 4}      # сколько человек должны уметь каждую роль


FAR = 540                                 # дней: дольше — не учим, если есть что-то ближе
LINE = {"back": 0x7E, "wide": 0xE0, "mid": 0x3FE0, "att": 0x3800, "st": 0x4000}
SIDES = (0x6492, 0x1248, 0x924)           # центр, левый край, правый край — маски игры


def period(code, mask, age, skill=10):
    """Дней на один пункт знания позиции (0x86B980): похожесть линии и края + возраст + обучаемость (0x86AF50, ~10). Сверено с +0x0A у
    Котюка (50), Родригеса (80), Ярюхина (20), Хлебосолова (20)."""
    if code & 0x4000:
        v = 70 if mask & 0x7800 else 40 if mask & 0x3FE0 else 20
        v += 20 if mask & 0x6492 else 0
    elif code & 0x3800:
        v = 70 if mask & 0x7FE0 else 40 if mask & 0xE0 else 20
    elif code & 0xE0:
        v = 70 if mask & 0x3FE0 else 40 if mask & 0x7E else 20
    elif code & 0x3FE0:
        v = 70 if mask & 0x3FE0 else 50 if mask & 0x4000 else 20
    else:
        v = 70 if mask & 0x7E else 50 if mask & 0xE0 else 30 if mask & 0x3FE0 else 10
    v += 20 if any(code & m and mask & m for m in SIDES) else 0
    v += 50 if age < 17 else 40 if age < 19 else 30 if age < 22 else -20 if age < 23 else -60
    v += 2 * skill - 20
    return 10 if v > 150 else 15 if v > 120 else 20 if v > 90 else 30 if v > 60 else 40 if v > 40 else 50 if v > 20 else 80


def days(p, role):
    """Сколько дней учить роль role до 15 из 20 — с этого порога игра считает позицию своей."""
    raw, code = p["position_raw"], CODES[role]
    cells = {CODES.get(r, {"AML": 0x1000, "AMR": 0x800, "WBL": 0x40, "WBR": 0x20}.get(r, 0)): raw[i] for r, i in R.CELL.items()}
    mask = sum(c for c, v in cells.items() if v >= 15)
    return max(0, 15 - cells[code]) * period(code, mask, p["age"] or 25, (p.get("hidden") or {}).get("Versatility") or 10)


LEARN_DAYS = 150                          # покупка под переучивание: место должно стать своим за это время (07.02 → отбор ЛЧ в июле)


def grown(p, role, horizon=LEARN_DAYS):
    """07.02.2010: Рамирес (25, 136/158, свободный, согласен) отсеян — справа 16 из 20, а с выученным местом даёт основе +1,1.
    Копия игрока, каким он будет в роли role через horizon дней учёбы; None — место уже своё или до 15 из 20 не успеет."""
    raw = p["position_raw"]
    if role not in ROLES or len(raw) < 25 or raw[R.CELL[role]] >= 18 or R.familiarity(raw, "GK") >= KNOWN:
        return None
    need = max(0, 15 - raw[R.CELL[role]])
    per = days({**p, "position_raw": _low(raw, role)}, role) // 14          # дней на один пункт
    know = min(20, raw[R.CELL[role]] + horizon // max(1, per))
    if need * per > horizon or know <= raw[R.CELL[role]]:
        return None
    new = list(raw)
    new[R.CELL[role]] = know
    return {**p, "position_raw": type(raw)(new)}


def _low(raw, role):
    new = list(raw)
    new[R.CELL[role]] = 1
    return type(raw)(new)


def bought_for():
    """{имя: роль}: кого взяли под переучивание (market, пометка learn) — учим эту роль первой."""
    try:
        sent = json.load(open(DATA / "transfers_sent.json", encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return {v["name"]: v["learn"] for v in sent.values() if v.get("learn")}


def choices(k):
    """Разумные вторые позиции: соседние с той, что он умеет; не умеет ничего — любые."""
    out = [r for q in k for r in PAIRS[q] if r not in k]
    return out or [r for r in ROLES if r not in k]


def finish(p, known, pl):
    """23.04.2010: Аветисян умеет MR на 17 из 20 и ничего не учил («умеет две и больше»), а с 20 из 20 основа сильнее на 0,2: он вправо, Гуериби в центр.
    Кто умеет две и свободен от учёбы, доводит до 20 почти свою — ту, что больше даёт основе, потом ему самому. → [(основе, себе, роль, было, станет)]"""
    fit = [{**q, "injured": False, "condition": 100.0, "sharp": 100.0} for q in pl]

    def power(who=None, new=None):
        xi, _ = R.pick_442([new if q["name"] == who else q for q in fit])
        return sum(R.ca_score(q, R.SLOTS_442[i]) for i, q in enumerate(xi))

    out, base = [], None
    for r in known:
        q = grown(p, r)
        if not q:
            continue
        base = power() if base is None else base
        q.update(injured=False, condition=100.0, sharp=100.0)
        q["scores"] = {x: R.ca_score(q, x) for x in p.get("scores") or R.ROLE_POS}
        q["scores_ca"] = dict(q["scores"])
        was, will = R.ca_score(p, r), R.ca_score(q, r)
        out.append((round(power(p["name"], q) - base, 2), round(will - was, 2), r, round(was, 1), round(will, 1)))
    return sorted((x for x in out if x[1] > 0), reverse=True)


def plan(pl, gd):
    import squad_plan
    import training as T
    sp = squad_plan.plan(pl, gd)
    loans = loaned()
    team = [p for p in pl if p["name"] in sp["keep"] and p["name"] not in loans and R.familiarity(p["position_raw"], "GK") < KNOWN]
    knows = {p["name"]: [r for r in ROLES if R.familiarity(p["position_raw"], r) >= KNOWN] for p in team}
    code = {v: k for k, v in CODES.items()}
    busy = {p["name"]: [code.get(c) for c in T.position_training(p["ptr"]) if c] for p in team}
    cover = {r: sum(r in k for k in knows.values()) + sum(r in b for b in busy.values()) for r in ROLES}
    out, bought = [], bought_for()
    for p in sorted(team, key=lambda p: (len(knows[p["name"]]), -p["ca"])):
        n, k = p["name"], knows[p["name"]]
        row = {"name": n, "age": p["age"], "knows": k, "training": busy[n], "target": None}
        out.append(row)
        want = bought.get(n)
        if want in ROLES and R.familiarity(p["position_raw"], want) < 0.95:
            if want in busy[n]:
                row["why"] = f"учит {want}: под неё и взят"
            else:
                row.update(target=want, why=f"взят на место {want} — учим его первым")
            continue
        # 06.07.2007, код 0x86D280: сменишь позицию — прежняя забывается (взрослый — пункт в неделю, до начального уровня).
        # Поэтому: брошенную выученную возвращаем, начатую ведём до 20, меняем только безнадёжную, где ничего не набрано
        lost = [(now, code.get(c)) for c, now, start, d in T.position_masks(p["ptr"]) if d < 0 and now >= 12 and now > start and code.get(c) in ROLES]
        if lost and (not busy[n] or all(now < max(lost)[0] for c, now, _, d in T.position_masks(p["ptr"]) if d > 0)):
            row.update(target=max(lost)[1], why=f"забывает {max(lost)[1]} ({max(lost)[0]} из 20) — возвращаем")
            continue
        # 18.12.2026, пользователь
        # (было: соседняя по линии с поправкой на нужды команды и срок — Скелацу дали MC на 1040 дней)
        h = p.get("hidden") or {}
        foot = (h.get("LeftFoot") or 0) - (h.get("RightFoot") or 0)          # + левша: при равных навыках — левый фланг
        side = lambda r: (foot if r.endswith("L") else -foot if r.endswith("R") else 0)
        now = busy[n][0] if busy[n] else None
        best = max((r for r in ROLES if r not in k),
                   key=lambda r: (round(R.role_skill(p["attrs"], r), 2), r == now, side(r)), default=None)      # равны — что уже учит, потом нога
        if busy[n] and len(k) < 2 and busy[n][0] in ROLES:
            left = days(p, busy[n][0])
            got = max((now - start for c, now, start, d in T.position_masks(p["ptr"]) if d > 0), default=0)
            if busy[n][0] == best or got >= 3:            # уже лучшая — или выучено много: бросать жалко (прежняя забывается)
                row["why"] = f"учит {busy[n][0]}, до своей позиции дней: {left}" + ("" if busy[n][0] == best else f"; лучшая по навыкам {best}, но выучено {got}")
                continue
        elif busy[n]:
            row["why"] = "доучивает до 20"
            continue
        if len(k) >= 2:
            half = [] if T.position_masks(p["ptr"]) else finish(p, k, pl)
            if half:
                row.update(target=half[0][2], why=f"доучить {half[0][2]} до своей: оценка {half[0][3]} → {half[0][4]}, основе {half[0][0]:+}")
            else:
                row["why"] = "умеет две и больше"
            continue
        # 03.07.2007: взрослому чужая линия даётся по 80 дней за пункт (годы) → выбираем то, чему он успеет научиться
        mark = {r: round(R.role_skill(p["attrs"], r), 1) for r in ROLES if r not in k}
        t = best
        if not t:
            continue
        row.update(target=t, why=f"{'вторая позиция' if k else 'доучить свою'}: лучшая по навыкам после своей; умеют {t}: {cover[t]} из {NEED[t]}; учить дней: {days(p, t)}",
                   options=dict(sorted(mark.items(), key=lambda x: -x[1])[:3]))
        cover[t] += 1
    return {"date": gd, "rows": out, "cover": cover}


CODES = {"DR": 4, "DL": 8, "DC": 16, "DMC": 128, "MR": 256, "ML": 512, "MC": 1024, "AMC": 8192, "FC": 16384}


def loaned():
    import contracts
    return {n for n, c in contracts.our_contracts().items() if c.get("kind") == "LOAN_CONTRACT"}      # скоро уйдут


def track(pl, gd):
    path = DATA / "positions_track.json"
    tr = json.load(open(path, encoding="utf-8")) if path.exists() else {}
    tr[gd] = {p["name"]: list(p["position_raw"]) for p in pl}
    tmp = path.with_suffix(".tmp")                   # 19.12.2026: файл оборвался при остановке прогона посреди записи → «Вторая позиция» падала
    json.dump(tr, open(tmp, "w", encoding="utf-8"), ensure_ascii=False)
    tmp.replace(path)
    return tr


def run(apply=True, limit=20):
    import fmapi
    import training as T
    gd, pl = R.squad()
    track(pl, gd)
    r = plan(pl, gd)
    ptr = {p["name"]: p["ptr"] for p in pl}
    done, bad = [], []
    for row in [x for x in r["rows"] if x["target"]][:limit] if apply else []:
        try:
            row["applied"] = T.set_position_training(ptr[row["name"]], T.ROLE_POS_LABEL[row["target"]])
        except Exception as e:
            row["applied"], row["error"] = False, f"{type(e).__name__}: {e}"[:120]
        (done if row["applied"] else bad).append(f"{row['name']} → {row['target']}")
    __import__("safe_json").dump(r, DATA / "positions.json")
    if done or bad:
        fmapi.log({"type": "decision", "text": f"Вторая позиция: назначено {len(done)}",
                   "detail": "; ".join(done)[:500] + (f" | не вышло: {'; '.join(bad)}"[:200] if bad else "")})
    return r


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    r = run(apply="apply" in sys.argv)
    for x in r["rows"]:
        print(f"{x['name']:22}{x['age']:3} умеет {','.join(x['knows']) or '—':12} → {x['target'] or '·':4} {x['why']} {x.get('options') or x['training'] or ''} {x.get('applied', '')} {x.get('error', '')}")
    print("сколько умеют:", r["cover"])
