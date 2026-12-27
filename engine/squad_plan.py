"""Состав на 25 человек: 16.12 пользователь → как у настоящих клубов, по два на позицию,
три вратаря, двое молодых; остальные — в дубль (engine/reserves.py). Раньше было 20 (пользователь 23.09). Кто в двадцатке, кто лишний, где дыра — решает скрипт.
  python squad_plan.py → data/squad_plan.json"""
import datetime
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "fmhook")]
import rating as R  # noqa: E402

OUT = HERE.parent / "data" / "squad_plan.json"
MAX_FIRST = 22                                        # 18.12.2026: основа не больше 22 (решение пользователя), травмированные надолго — сверх
SIZE, YOUNG_N, YOUNG_AGE, YOUNG_CA = 20, 2, 23, 60       # моложе и слабее 60 — растут в дубле, там играют каждую неделю
# 12 замен: по одной на каждую позицию основы + третий вратарь
BENCH = [("вратарь", ["GK"]), ("центр защиты", ["DC"]), ("правый защитник", ["DR"]), ("левый защитник", ["DL"]), ("центр полузащиты", ["MC"]),
         ("правый полузащитник", ["MR"]), ("левый полузащитник", ["ML"]), ("нападающий", ["FC"]), ("второй центр защиты", ["DC"]),
         ("второй центр полузащиты", ["MC"]), ("второй нападающий", ["FC"])]
# 17.06.2007 (пользователь — было 26): без третьего вратаря и без до 26; запасной закрывает две
# позиции, если он сильнее того, кто сидел бы ради одной (Баранов — ML и MC, Шаков — DR и DC) → около 22
TWO, SOLID, YOUNG_PA = 2, 80, 105          # молодой — только с потолком от 105: Козеренко (77/99) вытеснил Шевцова (87)
NATIVE = 0.9
LONG = 45                                  # дней без игрока, после которых его место занимает другой


def loaned_out():
    """Кто отдан в аренду (по последнему чтению контрактов): в составе и среди лишних их не считаем (05.02.2008)."""
    try:
        d = json.load(open(HERE.parent / "data" / "contracts_screen.json", encoding="utf-8"))["players"]
        return {n for n, c in d.items() if c.get("out")}
    except (OSError, ValueError, KeyError):
        return set()


HOME_KEEP = 4        # 20.12.2026 (пользователь): было 2


def by_home(name, pl):
    return any(p["name"] == name and p.get("nation") == R.HOME_NATION for p in pl)


def quota_keep(pl):
    """20.12.2026 (пользователь): сильнейшие белорусы под квоту еврозаявки
    (HOME_KEEP, не слабее уровня ротации − 1) — не продаём и не разгружаем; в основу не тянем (заявка ЛЧ берёт и из дубля).
    Защита — через transfer_list.talents (offload, spare, продажа). → {имя}"""
    strength = lambda p: max((p.get("scores_ca") or p["scores"]).values())
    try:
        import squad_register as SQ
        floor = SQ.rotation_level() - 1.0
    except Exception:
        floor = 0
    away = loaned_out()
    home = sorted((p for p in pl if p.get("nation") == R.HOME_NATION and (p.get("age") or 0) >= 17 and p["name"] not in away
                   and strength(p) >= floor), key=strength, reverse=True)
    out = {p["name"] for p in home[:HOME_KEEP]}
    try:                                              # 26.02.2010: впереди еврокубок — бережём всех, кто нужен для квоты заявки, и слабее планки
        if SQ.europe_ahead():
            out |= SQ.quota_need([p for p in pl if p["name"] not in away])
    except Exception as e:
        print("squad_plan.quota_keep:", e)
    return out


OVERPAID, FUTURE = 2.0, 15        # запасной дороже стольких средних зарплат — лишний; кроме того, чей потолок на FUTURE выше середины основы


def overpaid(pl, xi=None):
    """Небогатый клуб: запасные, чья зарплата вдвое выше средней по потолку. 17.01.2007: Кудаш (63, потолок 90) получает $1 005 из $8 147, а правый
    защитник Rowley (108, просил $425) не пришёл — не хватило $292. Такого предлагаем клубам, как любого лишнего; увольнение — по общим правилам."""
    import contracts as C
    import transfer_list as TL
    if not TL.poor():
        return []
    if xi is None:
        ok = [{**p, "bare": True, "sharp": 100.0, "condition": 100.0, "morale": None, "season": None} for p in pl if not p.get("injured") and (p.get("age") or 0) >= R.MIN_AGE]
        xi = [q["name"] for q in R.pick_442(ok)[0]]
    cons, line = C.read_memory(), OVERPAID * TL.budget()[1] / SIZE
    mid = sorted(p["ca"] for p in pl if p["name"] in xi)[len(xi) // 2]
    return [p["name"] for p in pl if p["name"] not in xi and p["pa"] < mid + FUTURE and (cons.get(p["name"]) or {}).get("kind") != "LOAN_CONTRACT"
            and ((cons.get(p["name"]) or {}).get("wage") or 0) >= line]


def hopeless():
    """Кому потолка не хватит до основы (карточки, prospects_watch.catch_up). 28.07.2010: Гыржоабэ (вратарь, 129/176, сила 9,7 против 13,5) занимал
    место молодого в основе по одному потолку, и продать его план не давал."""
    try:
        view = json.load(open(HERE.parent / "data" / "squad_view.json", encoding="utf-8"))["players"]
        return {x["name"] for x in view if str(x.get("eta_why") or "").startswith("потолка")}
    except (OSError, ValueError, KeyError):
        return set()


def heirs(pl, gd):
    """Кто займёт место уходящих даром (outgrown.last_chance): без них он «основа» или «замена», а сейчас — лишний. 17.07.2011: Хассана (DL 142/173)
    купили 27.06 за $67 тыс., запасным слева план видел Сандерса (контракт до ноября, продлевать не станет), и Хассана предложили в аренду за половину
    зарплаты. Таких не отдаём ни в аренду, ни на продажу. → {имя}"""
    import outgrown as G
    gone = G.last_chance(str(gd)[:10])
    if not gone:
        return set()
    now = plan(pl, gd, save=False)["keep"]
    then = plan([p for p in pl if p["name"] not in gone], gd, save=False)["keep"]
    return {n for n, w in then.items() if n not in now and w.startswith(("основа", "замена"))}


def plan(pl, gd=None, save=True):
    # 23.06.2007: Родригес порвал икру — до октября его нет. План считал его здоровым и замену из дубля не поднимал.
    # Кого нет дольше LONG дней, тот место в составе сохраняет, но играть за него должен кто-то другой
    away = loaned_out()
    pl = [p for p in pl if p["name"] not in away]
    far = str(datetime.date.fromisoformat(str(gd)[:10]) + datetime.timedelta(days=LONG)) if gd else "9999"
    out = [p for p in pl if (p.get("out_until") or "") > far]
    everyone, pl = pl, [p for p in pl if p not in out]
    native = lambda p, roles: [r for r in roles if R.familiarity(p["position_raw"], r) >= NATIVE]
    # 25.08.2010: Османи (133, начал 5 из 6 последних матчей) после оценки 6 «уступил» Мбоме (125) — форма считается по имени, без "bare" она в
    # силе; из плана он попал в дорогие лишние, и в тот же день его отпустили даром. За три дня до «Рейнджерс»: справа и слева играть стало некому, 0:3
    fit = [{**p, "bare": True, "condition": 100.0, "sharp": 100.0, "morale": None, "season": None, "injured": False} for p in pl]              # план — по силе, а не по сегодняшним травмам
    xi, _ = R.pick_442(fit)
    keep, gaps = {}, []
    for i, p in enumerate(xi):
        role = R.SLOTS_442[i]
        keep[p["name"]] = f"основа: {role}"
        if not native(p, [role]):
            gaps.append({"role": role, "who": p["name"], "why": "играет не на своей позиции"})
    rest = [p for p in pl if p["name"] not in keep and (p.get("age") or 0) >= R.MIN_AGE]      # 27.09.2006: «нет замены: второй нападающий» при Хлебосолове
    foreign = sum(R.is_foreign(p) for p in xi)
    for title, roles in BENCH:
        c = [p for p in rest if p["name"] not in keep and native(p, roles) and (not R.is_foreign(p) or foreign < R.max_foreign_now() + 1)]
        if not c:
            gaps.append({"role": roles[0], "who": None, "why": f"нет замены: {title}"})
            continue
        # 17.06.2007: Гицелев (53, ни минуты за сезон) держал место запасного слева, потому что позиция «родная», хотя Котюк (89, знание 0,75) сильнее → сравниваем силу на месте
        # 06.01.2009: запасного брали по CA — Бодден (115, после травмы колена ловкость 5, прыжок 5: сила в воротах 8,5) остался, а купленный
        # ему на смену Симович (104, сила 10,9) ушёл на продажу. Покупки и основа считают силой в роли — и здесь она же
        b = max(c, key=lambda p: max(R.ca_score(p, r) for r in roles))
        near = max((p for p in pl if (p.get("age") or 0) >= 17 and p["name"] not in {x["name"] for x in xi}), key=lambda p: max(R.ca_score(p, r) for r in roles), default=None)
        if b["ca"] < YOUNG_CA and near and max(R.ca_score(near, r) for r in roles) > max(R.ca_score(b, r) for r in roles):
            if near["name"] not in keep:
                foreign += R.is_foreign(near)
            keep.setdefault(near["name"], f"замена: {title}")
            continue
        cover = [p for p in rest if keep.get(p["name"], "").startswith("замена") and native(p, roles) and p["ca"] > b["ca"] and keep[p["name"]].count(",") + 1 < TWO]
        if b["ca"] < SOLID and cover:
            keep[max(cover, key=lambda p: p["ca"])["name"]] += f", {title}"
            continue
        foreign += R.is_foreign(b)
        keep[b["name"]] = f"замена: {title}"
    try:                                              # 20.06.2007: Шевцов забил в последнем матче и в тот же день уехал в дубль → кто играет сейчас, остаётся
        import player_talk
        playing = {n for n, (_, g, _) in player_talk.form().items() if g >= 2}
    except Exception:
        playing = set()
    for p in pl:
        if p["name"] in playing and p["name"] not in keep and p["ca"] >= YOUNG_CA:
            keep[p["name"]] = "играет в последних матчах"
    never = hopeless()
    young = sorted((p for p in pl if p["name"] not in keep and p["name"] not in never and (p.get("age") or 99) <= YOUNG_AGE and p["ca"] >= YOUNG_CA and p["pa"] >= YOUNG_PA),          # 07.04.2007: лимита легионеров нет (Браво, потолок 129, ушёл в дубль)
                   key=lambda p: -(p["pa"] + p["ca"] / 2))[:YOUNG_N]
    for p in young:
        keep[p["name"]] = f"молодой: {p['age']} лет, потолок {p['pa']}"
    for p in sorted((p for p in pl if p["name"] not in keep and p["ca"] >= YOUNG_CA and (p.get("age") or 0) >= 17), key=lambda p: -p["ca"])[:max(0, SIZE - len(keep))]:
        keep[p["name"]] = "ротация: сильнейший из оставшихся"          # места молодых не заняты → не теряем сильных (Шевцов, 04.05.2007)
    # 18.12.2026 (пользователь): было 27 (11 + 11 замен + 3
    # + 2 молодых). Сверх MAX_FIRST уходят в дубль: сначала, потом вторые замены, слабые первыми
    by_name = {p["name"]: p for p in pl}
    try:                                              # кто попал бы в заявку на матч (11 + 7) — не трогаем: Багайоко и Пхонгсура не в дубль
        # 18.12.2026 (пользователь): Тек (ML 125) после травмы без практики выпал из 18 по силе×форме → дубль →. Тут —
        # чистая сила: практика, силы и мораль не в счёт (это решение на день матча, а не на состав)
        bare = [{**p, "bare": True, "sharp": 100.0, "condition": 100.0, "morale": None, "season": None} for p in pl if not p.get("injured") and (p.get("age") or 0) >= R.MIN_AGE]
        xi, subs = R.pick_442(bare)
        matchday = {p["name"] for p in list(xi) + list(subs)}
    except Exception:
        matchday = set()
    strength = lambda n: max((by_name[n].get("scores_ca") or by_name[n]["scores"]).values()) if n in by_name else 0
    order = lambda tag: sorted((n for n, v in keep.items() if v.startswith(tag) and n not in matchday), key=strength)
    for tag in ("играет в последних матчах", "ротация", "замена: второй", "замена: подмена"):
        for n in order(tag):
            if len(keep) <= MAX_FIRST:
                break
            keep.pop(n)
            # 06.01.2009: урезали Токалу (99/194) как вторую замену, а места «молодых» держали Гериби (159) и Прямицин (158): талант,
            # что ценнее слабейшего из «молодых», занимает его место
            t = by_name.get(n)
            if t and (t.get("age") or 99) <= YOUNG_AGE and t["ca"] >= YOUNG_CA and t["pa"] >= YOUNG_PA:
                worth = lambda k: by_name[k]["pa"] + by_name[k]["ca"] / 2
                kids = [k for k, v in keep.items() if v.startswith("молодой") and k in by_name and k not in matchday]
                low = min(kids, key=worth, default=None)
                if low and worth(low) < worth(n):
                    keep.pop(low)
                    keep[n] = f"молодой: {t['age']} лет, потолок {t['pa']}"
    try:
        for n in overpaid(pl, [q["name"] for q in xi]):
            if n in keep:
                gaps.append({"role": max(by_name[n]["scores"], key=by_name[n]["scores"].get), "who": None, "why": f"нет замены: {n} слишком дорог для запасного"})
                keep.pop(n)
    except Exception as e:
        __import__("fmapi").log({"type": "alert", "text": "Дорогие запасные не посчитаны", "detail": repr(e)[:150]})
    # 06.01.2009: Забара (MC, 24, 107/130, $1 900) подписан 30.12 на «дыру: второй центр полузащиты», а придя, первым ушёл в дубль и на
    # продажу — сверх MAX_FIRST урезаются как раз вторые замены. Мест нет → вторая замена не дыра, и ради неё никого не зовём
    if len(keep) >= MAX_FIRST:
        gaps = [g for g in gaps if not g["why"].startswith("нет замены: второй")]
    size = len(keep)                                  # травмированные надолго — сверх состава
    for p in out:
        if p["ca"] >= YOUNG_CA and p.get("team") == 0:
            keep[p["name"]] = f"травма до {p['out_until']}"
    pl = everyone
    extra = [p["name"] for p in pl if p["name"] not in keep and (p.get("age") or 0) >= 17]
    res = {"date": gd, "size": size, "keep": keep, "extra": extra, "gaps": gaps,
           "youth_team": [p["name"] for p in pl if p["name"] not in keep and (p.get("age") or 0) < 17]}
    if save:
        __import__("safe_json").dump(res, OUT)
    return res


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    gd, pl = R.squad()
    r = plan(pl, gd)
    for n, w in r["keep"].items():
        print(f"{n:24}{w}")
    print("лишние:", r["extra"], "\nдыры:", r["gaps"], "\nмолодёжная команда:", r["youth_team"])
