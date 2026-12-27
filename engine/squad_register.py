"""Заявка на турнир (письмо SQUAD_SELECTION_NEWS «… to register players for competition», 06.07.2011, ЛЧ).
Экран TEAM_SCREEN в режиме «Players - Selection»: слева пункты меню «Auto Select», «Clear Selection», «Confirm Selection»,
справа «Information»: «Minimum of 4 players trained by <клуб>», «Minimum of 8 players trained in <страна>»,
«Number Selected: N/25 (minimum 15 required)». Без заявки игра на Continue отвечает «You must select at least 15 players».
Пользователь 18.12.2026.

Порядок: Auto Select (игра сама набирает 25 по своим правилам квот) → проверяем «Number Selected» → Confirm Selection."""
import re
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "fmhook")]
import fmapi  # noqa: E402
import fmui as U  # noqa: E402

MIN_SELECTED = 15
QUOTA_HOME = 8                                 # «Minimum of 8 players trained in Belarus» (4 из них — воспитанники клуба)


def selected():
    """(выбрано, предел) из строки «N/25 (minimum 15 required)» или None."""
    for t in U.screen_texts(("TEXT",)):
        m = re.match(r"(\d+)/(\d+) \(minimum", t[3].strip())
        if m:
            return int(m[1]), int(m[2])
    return None


def is_open():
    return any("minimum" in t[3] and "required" in t[3] for t in U.screen_texts(("TEXT",)))


def _press(text, why):
    """Пункт бокового меню экрана заявки: у него нет evid, есть «id  » (Auto Select — 'ssau', Confirm Selection — 'css?').
    Как U.confirm_screen: обработчик экрана vtable+0x14 (событие = id пункта, свойства пункта)."""
    import fmmem as M
    name, scr = U.screen_root()
    hits = [h for h in U.find_menu_item(text) if not ((h[1].get("disa") or 0) & 1)]
    if not hits:
        raise LookupError(f"«{text}» не найден")
    it, p = hits[-1]
    ev = p.get("evid") or p.get("id  ")
    ev = int.from_bytes(ev.encode("latin-1"), "big") if isinstance(ev, str) else int(ev)
    r = M.get("/call", fn=hex(M.u32(M.u32(scr) + 0x14)), this=hex(scr), args=f"{ev:#x},{it + 8:#x}")
    fmapi.log({"type": "action", "text": why, "detail": f"экран {name}: пункт «{text}» (событие {ev:#x}) → {r.get('ret')}"})
    return r


def wanted(limit=25):
    """Кого заявить, по порядку важности: 18 сильнейших для матча по чистой силе (R.pick_442), два сильнейших вратаря,
    дальше все остальные по силе. Квоту здесь не трогаем (её считает _manual по счётчику экрана).
    18.12.2026, пользователь.
    19.12.2026 (пользователь): квота меняла 8 сильных (Ботвиньев, Гончарук, О. Тун…) на граждан
    Беларуси из дубля силой 5–7, а тех на экране не нашлось (KeyError) → заявили 24 с травмированным Жуком и без запасного
    вратаря. Теперь сильных за квоту не выкидываем: по правилам при нехватке воспитанников просто меньше мест (25 − нехватка)."""
    import rating as R
    gd, pl = R.squad(mode="fast", reserves=True)
    # 23.12.2026 (заявка ЛЧ 05.07.2017: Дащук и Абдулазиз были травмированы — ушли в конец списка, не заявлены, и в отборе с «Рейнджерс»
    # их не было): заявка — на весь турнир; кто вернётся в течение SHORT_INJURY дней, идёт по силе вместе со здоровыми
    import datetime as _dt
    def _short(p):
        try:
            return str(p.get("out_until"))[:10] <= useful_until(gd) and bool(_dt.date.fromisoformat(str(p.get("out_until"))[:10]))
        except (TypeError, ValueError):
            return False
    # 19.06.2009: форма считалась по имени игрока и здесь → левым в основу шёл Брещенко (10,2), а Милошевич (11,3) вылетал из заявки
    bare = [{**p, "bare": True, "sharp": 100.0, "condition": 100.0, "morale": None, "season": None, "injured": False} for p in pl
            if (p.get("age") or 0) >= 16 and (not p.get("injured") or _short(p)) and not barred(p)]
    xi, subs = R.pick_442(bare)
    out = [p["name"] for p in list(xi) + list(subs)]
    gk = sorted((p for p in bare if R.familiarity(p["position_raw"], "GK") >= 0.7), key=lambda p: -(p.get("scores_ca") or p["scores"])["GK"])[:2]
    out += [p["name"] for p in gk if p["name"] not in out]
    strength = lambda p: max((p.get("scores_ca") or p["scores"]).values())
    out += [p["name"] for p in sorted((p for p in bare if p["name"] not in out), key=lambda p: -strength(p))]
    hurt = [p for p in pl if (p.get("age") or 0) >= 16 and (p.get("injured") and not _short(p) or barred(p))]       # долго травмированные и наказанные — в конец, по силе
    out += [p["name"] for p in sorted(hurt, key=lambda p: -strength(p))]
    home = [p["name"] for p in sorted((p for p in bare + hurt if p.get("nation") == R.HOME_NATION), key=lambda p: -strength(p))]
    return out, home


SHORT_INJURY = 30                              # дней: короткая травма не выкидывает из заявки на турнир
QUOTA_CLUB = 4                                 # «Minimum of 4 players trained by <клуб>»


def trained(ptr, club=None):
    """23.12.2026 (data/probe/formula_trained.json, проверка игры 0xB93220, правила 0x26/0x27): воспитанник клуба — у игрока один
    «клуб подготовки» u32(игрок+0x40) == id клуба u32(CLUB+0x14). Воспитанник страны — нация клуба подготовки (CLUB+0xDC) = наша,
    или в списке связей [игрок+0x1A8] (+4 данные, +8 число, запись 8 байт) есть запись (+0 = наша NATION, байт +5 = 0x46).
    → (клуба, страны)"""
    import struct
    import fmmem as M
    import export_state as E
    club = club or E.find_club("FC Baranovichi")
    my_id, my_nat = M.u32(club + 0x14), M.u32(club + 0xDC)
    cid = M.u32(ptr + 0x40)
    by_club = cid != 0xFFFFFFFF and cid == my_id
    if by_club:
        return True, True
    if cid != 0xFFFFFFFF:
        if "clubs" not in _TR:
            _TR["clubs"] = {M.u32(c + 0x14): c for c in M.club_table()}
        c = _TR["clubs"].get(cid)
        if c and M.u32(c + 0xDC) == my_nat:
            return False, True
    lst = M.u32(ptr + 0x1A8)
    if lst:
        d, n = M.u32(lst + 4), struct.unpack("<b", M.mem(lst + 8, 1))[0]
        for i in range(max(0, min(n, 60))):
            e = M.mem(d + 8 * i, 8)
            if struct.unpack_from("<I", e, 0)[0] == my_nat and e[5] == 0x46:
                return False, True
    return False, False


_TR = {}


def with_quotas(order, limit, pl):
    """Первые limit из order, но с квотами: ≥ QUOTA_CLUB воспитанников клуба и ≥ QUOTA_HOME воспитанников страны. Не хватает —
    самого слабого «не воспитанника» меняем на сильнейшего воспитанника вне списка (основу и двух первых вратарей не трогаем).
    16.06.2009 (Интертото, первая заявка новой карьеры): своих в силе почти нет (Брещенко, Хлебосолов), а менять разрешалось только
    места после 20-го — пять штук; вышло 6 воспитанников из 8, и заявили выбор игры. Теперь меняем любого из запаса, слабейших раньше;
    третий вратарь уходит первым."""
    keep = set(order[:11])
    val = {p["name"]: (p.get("scores_ca") or p.get("scores") or {}) for p in pl}
    top = lambda n: max(val.get(n, {}).values(), default=0)
    is_gk = lambda n: bool(val.get(n)) and max(val[n], key=val[n].get) == "GK"
    ptr = {p["name"]: p["ptr"] for p in pl}
    tr = {n: trained(ptr[n]) for n in order if n in ptr}
    # 06.02.2012: Диаките 13,1077 и Кольбик 13,1097 округлились поровну, и вторым вратарём шёл легионер — место Хачаторяна (ML, 0,59 балла силы
    # состава). Запасной вратарь играет ~15 % матчей: воспитанник, если слабее не больше чем на GK_HOME, освобождает место легионера
    hurt = {p["name"] for p in pl if p.get("injured") and not back_soon(p) or barred(p)}
    try:
        import fmmem as M
        import rating as R
        gone = leaving(R.ES.fm_date_to_iso(M.u32(R.ES.CURRENT_DATE)))
    except Exception as e:
        fmapi.log({"type": "alert", "text": "Заявка: уходящие до конца этапа не посчитаны", "detail": repr(e)[:150]})
        gone = set()
    _AWAY.update(days=1, who={})
    try:
        n, who = away(R.ES.fm_date_to_iso(M.u32(R.ES.CURRENT_DATE)), pl, gone)
        _AWAY.update(days=n, who=who)
        if any(d.month == 12 for d in stage_days(R.ES.fm_date_to_iso(M.u32(R.ES.CURRENT_DATE)))):
            gone_w = set()                                # декабрь уже посчитан по дням
        else:
            gone_w = gone
    except Exception as e:
        gone_w = gone
        fmapi.log({"type": "alert", "text": "Заявка: вызовы в сборные не посчитаны", "detail": repr(e)[:150]})
    # запасной вратарь, который уйдёт до декабря: без него матч без замены вратаря — дороже, чем 2,5 балла осенью (15 % × 13 × 1/6 против 15 % × разница × 5/6)
    gk = sorted((n for n in order if is_gk(n) and n in tr), key=lambda n: -val[n]["GK"])
    keep |= set(gk[:1]) | set(sorted(gk[1:], key=lambda n: -(val[n]["GK"] + (GK_HOME if tr[n][1] and n not in hurt else 0) - (GK_GONE if n in gone else 0)))[:1])
    pick = [n for n in order if n in tr][:limit]
    for n in [g for g in gk if g in keep and g not in pick]:          # выбранный запасной вратарь стоит в списке ниже — на место другого запасного вратаря
        out = next((g for g in reversed(gk) if g in pick and g not in keep), None) or next(m for m in reversed(pick) if m not in keep)
        pick[pick.index(out)] = n
    for k, need in ((0, QUOTA_CLUB), (1, QUOTA_HOME)):
        have = sum(tr[n][k] for n in pick)
        spare = [n for n in order if n in tr and n not in pick and tr[n][k]]
        for cand in spare:
            if have >= need:
                break
            out = min((n for n in pick if n not in keep and not tr[n][k] and not (k == 1 and tr[n][0])),
                      key=lambda n: (tr[n][1], not is_gk(n), -round(depth([m for m in pick if m != n], val), 2), top(n)), default=None)
            if out is None:
                break
            pick[pick.index(out)] = cand
            have += 1
    return _deeper(pick, order, keep, val, tr, hurt, gone_w), tr


GK_GONE = 2.5
GK_HOME = 1.0                                  # на столько баллов запасной вратарь-воспитанник может быть слабее легионера
SPARE_W = 0.5                                  # запасной состав против основного: столько весит его сила в глубине заявки
DEEPER = 0.1                                   # меняем заявленного на незаявленного, только если глубина растёт хотя бы на столько


def depth(names, val):
    """Сила двух составов 4-4-2 из этих людей: основной + SPARE_W × запасной, каждый на одном месте (вратари не в счёт — их двое и так).
    26.04.2010, вхолостую: место под квоту отдавал слабейший по лучшей оценке — вылетели Галан (MC) и Геральдо (MR), и в центре с правым флангом
    запасных не осталось, а защитников центра заявили пятерых."""
    import rating as R
    slots = [r for r in R.SLOTS_442 if r != "GK"]
    rows = [[val.get(n, {}).get(r, 0) for r in slots] for n in names]
    rows += [[0] * len(slots)] * max(0, 2 * len(slots) - len(rows))
    # венгерский алгоритм: места (строки) × люди (столбцы), наибольшая сумма
    a = [[-w * row[j] for row in rows] for w in (1.0, SPARE_W) for j in range(len(slots))]
    n, m = len(a), len(rows)
    u, v, p, way = [0.0] * (n + 1), [0.0] * (m + 1), [0] * (m + 1), [0] * (m + 1)
    for i in range(1, n + 1):
        p[0], j0, low, used = i, 0, [float("inf")] * (m + 1), [False] * (m + 1)
        while True:
            used[j0] = True
            i0, d, j1 = p[j0], float("inf"), 0
            for j in range(1, m + 1):
                if not used[j]:
                    c = a[i0 - 1][j - 1] - u[i0] - v[j]
                    if c < low[j]:
                        low[j], way[j] = c, j0
                    if low[j] < d:
                        d, j1 = low[j], j
            for j in range(m + 1):
                if used[j]:
                    u[p[j]] += d
                    v[j] -= d
                else:
                    low[j] -= d
            j0 = j1
            if p[j0] == 0:
                break
        while j0:
            j1 = way[j0]
            p[j0] = p[j1]
            j0 = j1
    return -sum(a[p[j] - 1][j - 1] for j in range(1, m + 1) if p[j])


ABSENT = 0.15                                  # доля матчей, которые игрок пропускает (травмы, карточки, отдых)
COVERED = 0.03                                 # меняем заявленного, если средняя сила состава растёт хотя бы на столько
CASES, SUB_SHARE = 200, 0.1                    # сколько раскладов травм разыгрываем; доля матча, которую на каждом месте играет вышедший на замену


_MISS = {}
_AWAY = {"days": 1, "who": {}}                 # число матчей этапа и кто какие из них точно пропустит: {имя: {номер матча}}


def stage_days(gd):
    """Дни еврокубковых матчей этапа, на который заявляем: известные из календаря и прошлогодние + 364 дня (тот же день недели; 20.10, 24.11, 30.11,
    14.12.2011 → 18.10, 22.11, 28.11, 12.12.2012 — совпало день в день). → [date]"""
    import datetime
    import json
    gd = datetime.date.fromisoformat(str(gd)[:10])
    md = gd.isoformat()[5:]
    end = datetime.date(gd.year, *((5, 31) if md < "06-01" else (8, 31) if md < "08-20" else (12, 31)))
    days = set()
    try:
        import fixtures as FX
        days = {datetime.date.fromisoformat(str(f["date"])[:10]) for f in FX.fixtures() if str(f.get("comp") or "").startswith("EUR_")}
    except Exception as e:
        fmapi.log({"type": "alert", "text": "Заявка: календарь еврокубков не прочитан", "detail": repr(e)[:150]})
    old = set()
    for f in (Path(__file__).resolve().parent.parent / "data" / "match_live").glob(f"{gd.year - 1}-*.json"):
        try:
            d = datetime.date.fromisoformat(f.stem[:10]) + datetime.timedelta(days=364)
            if gd < d <= end and str(json.load(open(f, encoding="utf-8")).get("comp") or "").startswith("EUR_"):
                old.add(d)
        except (ValueError, OSError):
            continue
    days = {d for d in days if gd < d <= end}
    return sorted(days | {d for d in old if all(abs((d - x).days) > 4 for x in days)})


def away(gd, pl, gone=()):
    """Кто какие матчи этапа точно пропустит: сборная (окна в памяти игры на год вперёд) и уход по контракту 30 ноября. → (число матчей, {имя: {номер}})
    21.10.2012: Атуи (FC 171, лучший в заявке) пропустил 13.09 и 18.10 и пропустит 22.11 — матчи сборных Азии идут в те же четверги."""
    import national_away as N
    days, who = stage_days(gd), {}
    for p in pl:
        w = N.windows(p["ptr"])
        miss = {i for i, d in enumerate(days) if any(a <= d <= b for a, b in w) or p["name"] in gone and d.month == 12}
        if miss:
            who[p["name"]] = miss
    return max(1, len(days)), who


def cover(names, val):
    """Средняя сила состава 4-4-2 по раскладам травм: каждый из заявленных пропускает матч с вероятностью ABSENT, плюс SUB_SHARE × второй состав
    (замены по ходу матча). None — нет scipy.
    07.08.2010: depth() считала второй состав целиком, и слева в защите на весь отбор ЛЧ заявили одного Сандерса, а в центр и направо —
    шестерых; он сломался перед «Рейнджерс». Замена Иванов → Фири по depth убыточна, а по выбываниям — самая выгодная.
    25.11.2010 (Galatasaray 2:2, вели до 84′): выбывать могли только люди основы, запасные считались вечно здоровыми. Три полузащитника разом
    не смогли играть, Геральдо (FC/MR 130) остался вне заявки, и на поле вышли Хлебосолов (99) и Брещенко (98)."""
    try:
        import numpy as np
        from scipy.optimize import linear_sum_assignment
    except ImportError:
        return None
    import random
    import rating as R
    slots = [r for r in R.SLOTS_442 if r != "GK"]
    names = [n for n in names if val.get(n)]
    rows = np.array([[float(val[n].get(r, 0) or 0) for r in slots] for n in names])
    out = np.zeros((len(names), CASES), bool)                 # у каждого поровну пропусков, и расклад один и тот же, с кем бы его ни сравнивали
    for k, n in enumerate(names):
        if n not in _MISS:                                    # расклад у имени всегда один и тот же — считаем один раз
            _MISS[n] = random.Random("заявка " + n).sample(range(CASES), round(ABSENT * CASES))
        out[k, _MISS[n]] = True
        for i in _AWAY["who"].get(n, ()):                     # расклады поделены поровну между днями матчей этапа
            out[k, i::_AWAY["days"]] = True
    total = 0.0
    for c in range(CASES):
        a = rows[~out[:, c]]
        i, j = linear_sum_assignment(-a)
        total += float(a[i, j].sum())
        rest = np.delete(a, i, axis=0)
        if len(rest):
            i, j = linear_sum_assignment(-rest)
            total += SUB_SHARE * float(rest[i, j].sum())
    return total / CASES


LATE_SHARE = 1 / 6                             # последний матч группы — в декабре: 1 из 6 и в ЛЧ, и в Кубке УЕФА (первый раунд 2 + группа 4)


def leaving(gd):
    """Кого не будет на последнем матче осеннего этапа (≈14–16.12): контракт кончается раньше, а продлевать не хотят. → {имя}
    04.10.2012: в заявке 30.08 таких девять из 25 — в декабре сила состава 129 вместо 157, центральным защитником вышел бы Романовский (7,6), хотя
    Харрис и Алас вместо запасных, которые уйдут, осенью почти ничего не стоят."""
    gd = str(gd)[:10]
    if not "08-20" <= gd[5:] < "12-20":
        return set()
    import outgrown as G
    info = G.rows(gd)
    return {n for n in G.refusers(gd) if info[n].get("end") and info[n]["end"][:10] < f"{gd[:4]}-12-14"}


def quota_ok(names, out, new, tr):
    """Можно ли заменить out на new: квоты воспитанников (4 клуба, 8 страны) после замены держатся, а если их и не хватало — не хуже, чем было.
    24.12.2026 (20.02.2014): воспитанников клуба заявлено 5 при нужных 4 — лишним сидел Размыслович (вратарь, 49), а Голубович (DC, 125,
    воспитанник страны) вне заявки: менять разрешалось только «не воспитанников»."""
    for k, need in ((0, QUOTA_CLUB), (1, QUOTA_HOME)):
        have = sum(bool(tr[n][k]) for n in names if n in tr)
        if have - bool(tr[out][k]) + bool(tr[new][k]) < min(need, have):
            return False
    return True


def _deeper(pick, order, keep, val, tr, hurt, gone=()):
    """Замены в запасе, пока оба состава становятся сильнее; квоты, основа и два вратаря не меняются. gone — кто не доиграет этап. → список."""
    pick = list(pick)
    one, step = (cover, COVERED) if cover(pick, val) is not None else (depth, DEEPER)
    power = one if not gone else lambda names, v: (1 - LATE_SHARE) * one(names, v) + LATE_SHARE * one([n for n in names if n not in gone], v)
    for _ in range(6):
        base, best = power(pick, val), None
        for out in pick:
            if out in keep:
                continue
            for new in order:
                if new in tr and new not in pick and new not in hurt and quota_ok(pick, out, new, tr):
                    g = power([new if m == out else m for m in pick], val) - base
                    if g > step and (best is None or g > best[0]):
                        best = (g, out, new)
        if not best:
            break
        pick[pick.index(best[1])] = best[2]
    return pick


# 07.08.2010, исправлено: июльская заявка чаще всего действует ВЕСЬ отбор, все три раунда до конца августа (2014 и 2017 — писем в августе не было,
# 2010 — тоже; окно 04.08 пришло один раз, в 2011) → в июле полезен тот, кто вернётся к первому матчу третьего раунда (около 10.08),
# в конце августа её меняют всю (27.08.2009, 01.09.2011, 31.08.2017). 01.08.2010: Ренатус (до 01.09) и Геральдо (до 19.09) — первый прошёл бы
# как «короткая травма, 28 дней» и занял место на третий раунд, не сыграв ни минуты
# 01.02.2012: плей-офф — игры 16 и 23 февраля; Очоа (до 24.02) и Аль-Хутан (до 26.02) проходили как «короткая травма», а сыграть с «Ромой» не могли
STAGE_ENDS = (("06-20", "07-31", "08-10"), ("08-01", "08-20", "08-20"), ("01-20", "02-10", "02-20"))


def useful_until(gd):
    """До какого дня должен вернуться травмированный, чтобы сыграть на этапе, на который заявляем (ISO)."""
    import datetime
    gd = str(gd)[:10]
    for a, z, back in STAGE_ENDS:
        if a <= gd[5:] <= z:
            return f"{gd[:4]}-{back}"
    return str(datetime.date.fromisoformat(gd) + datetime.timedelta(days=SHORT_INJURY))


def stage_matches(gd):
    """Сколько матчей у нас будет до следующей заявки. Заявка — в июле на весь отбор (2 матча на раунд, три раунда; с середины июля — со 2-го),
    около 01.09 на группу (6), 01.02 на плей-офф (там всего 3 замены; берём два раунда — наша оценка)."""
    md = str(gd)[5:10]
    return 4 if md < "06-01" else 6 if md < "07-12" else 4 if md < "08-20" else 6 if md < "12-20" else 4


def barred(p):
    """Дисквалификация УЕФА не короче этапа — не сыграет ни разу, место пропадёт. Короче — заявляем как обычно (пользователь 25.07.2012): до следующей заявки добавить игрока нельзя."""
    try:
        import bans
        import fmmem as M
        import rating as R
        return bans.left(p["ptr"], True) >= stage_matches(R.ES.fm_date_to_iso(M.u32(R.ES.CURRENT_DATE)))
    except Exception:
        return False


def back_soon(p):
    """Травма короче SHORT_INJURY дней."""
    import datetime
    import fmmem as M
    import rating as R
    try:
        now = datetime.date.fromisoformat(R.ES.fm_date_to_iso(M.u32(R.ES.CURRENT_DATE)))
        return datetime.date.fromisoformat(str(p.get("out_until"))[:10]) <= datetime.date.fromisoformat(useful_until(str(now)))
    except (TypeError, ValueError):
        return False


def quota_need(pl):
    """Кого держать ради заявки на еврокубок: сильнейшие воспитанники клуба и страны — по квоте плюс запас QUOTA_SPARE. → {имя}.
    14.07.2009: Рябцева (17, заявлен на Интертото) отпустили, и воспитанников осталось 9 при квоте 8 — ещё двое, и заявку не собрать."""
    strength = lambda p: max((p.get("scores_ca") or p["scores"]).values())
    tr = {p["name"]: trained(p["ptr"]) for p in pl}
    out = set()
    for k, need in ((0, QUOTA_CLUB), (1, QUOTA_HOME)):
        out |= {p["name"] for p in sorted((q for q in pl if tr[q["name"]][k]), key=strength, reverse=True)[:need + QUOTA_SPARE]}
    return out


QUOTA_SPARE = 2                                # запас воспитанников: травма или уход не должны сорвать заявку


def home_count():
    """Значение у строки «Minimum of 8 players trained in <страна>» — сколько воспитанников страны уже отмечено, или None."""
    tx = [t[3].strip() for t in U.screen_texts(("TEXT",))]
    for i, t in enumerate(tx):
        if t.startswith(f"Minimum of {QUOTA_HOME} players trained in"):
            for v in tx[i + 1:i + 4]:
                if v.isdigit():
                    return int(v)
    return None


def quotas():
    """23.12.2026 (01.02.2017, плей-офф Кубка УЕФА: «at least 4 players trained by the club», игра не пускала дальше): строки экрана
    «Minimum of N players trained by <клуб>» / «… trained in <страна>» и следующее за ними число. → [(текст, нужно, есть)]"""
    tx = [t[3].strip() for t in U.screen_texts(("TEXT",))]
    out = []
    for i, t in enumerate(tx):
        m = re.match(r"Minimum of (\d+) players trained (by|in) ", t)
        if m:
            have = next((int(v) for v in tx[i + 1:i + 4] if v.isdigit()), None)
            out.append((t, int(m[1]), have))
    return out


def replacements():
    """«Replacements Made: k/n» (окно замен в плей-офф) → (k, n) или None."""
    tx = [t[3].strip() for t in U.screen_texts(("TEXT",))]
    for i, t in enumerate(tx):
        if t.startswith("Replacements Made"):
            for v in tx[i + 1:i + 3]:
                m = re.match(r"(\d+)/(\d+)", v)
                if m:
                    return int(m[1]), int(m[2])
    return None


def _entered(player):
    """В заявке ли игрок за нас. 01.09.2011: брали запись любой команды — у Ахмети (куплен) и Мусави (был в аренде) остались записи прежних клубов →
    окно замен «сняло» их переключателем, то есть внесло: 27 из 25, 19 легионеров при 17."""
    ours = _our_teams()
    return any(o in ours and t in REG_TYPES for o, t, _ in registrations(player))


def _our_teams():
    import diagnose as D
    import export_state as E
    return set(D.club_teams(E.find_club("FC Baranovichi")))


def entered(pl):
    """Кто из игроков в заявке ЗА НАС → {имя}. 30.11.2011: Ахмети не заявлен, но у него осталась запись прежнего клуба, а проверка перед матчем верила
    записи любой команды — он попал в запас и вышел на 73′ с «Галатасараем». Одна мера для матча, отдыха, продажи и расторжений."""
    ours = _our_teams()
    return {p["name"] for p in pl if any(o in ours and t in REG_TYPES for o, t, _ in registrations(p["ptr"]))}


def _toggle(person, want_in):
    """Переключить и проверить по счётчику экрана, что вышло в нужную сторону; нет — вернуть обратно. → вышло ли"""
    a, b = _place_spis(person)
    if a != b and (b > a) != want_in:
        _place_spis(person)
        return False
    return True


def _pids():
    """Имя → id игрока по всем командам клуба (в заявку можно и из дубля)."""
    import diagnose as D
    import export_state as E
    import lineup as L
    out = {}
    for t in D.club_teams(E.find_club("FC Baranovichi")):
        for k, v in L.players(t).items():
            out.setdefault(k, v)
    return out


def _rows(ts):
    """Записи игроков экрана заявки (Ghidra 0x568870): массив по экран+0x150C (vfunc +0x2C(i)), число — short экран+0x1514.
    Запись: +0 PERSON, +0x3C байт флагов (& 0x18 — состояние In/Out), +0xE8 short номер. → {PERSON: запись}."""
    import struct
    import fmmem as M
    arr, n = M.u32(ts + 0x150C), struct.unpack("<h", M.mem(ts + 0x1514, 2))[0]
    out = {}
    if not arr or n <= 0:
        return out
    d = M.u32(arr + 4)                                  # ARRAY: +4 данные (указатели на записи)
    for i in range(min(n, 120)):
        r = M.u32(d + 4 * i)
        h = M.try_mem(r, 4) if r else None              # 22.12.2026 (06.07.2016 OSError read 0x8b207508+4): запись уже снята — пропуск
        if h:
            out[int.from_bytes(h, "little")] = r
    return out


def _place_spis(person, pause=1.5):
    """Отметка In/Out одного игрока в заявке (агент 22.12.2026, data/probe/formula_registration.json; Ghidra 0x571C60 → APPLY_PENDING
    0x570620 → сервер 0x5761C0/0x5749C0 → FUN_0059F3B0(sel, id) переключает заявку игрока и счётчик ±1).
    Прежняя ошибка: id брали как u32(игрок+0x18) — это не PERSON (виртуальная база PERSON = игрок+0xD4), id — u32(игрок+0xEC); сервер
    не находил персону и ничего не делал (03.07.2013, 02.07.2014, 06.07.2016 — заявка по Auto Select). Поле 0x15B8 (второй id) — строго −1.
    person — указатель игрока (M.team_players). → (счётчик до, счётчик после) по байту экрана +0x127B."""
    import struct
    import fmmem as M
    import lineup as L
    ts = L._team_screen()
    pid = M.u32(person + 0xEC)
    n0 = M.mem(ts + 0x127B, 1)[0]
    M.write(ts + 0x15A8, struct.pack("<ii", -100, -100))
    M.write(ts + 0x15B0, b"\xff")
    M.write(ts + 0x15B4, struct.pack("<iiii", pid, -1, -1, -1))
    M.write(ts + 0x15C4, b"\xff")
    M.get("/call", fn=hex(L.APPLY_PENDING), this=hex(ts))
    t = time.time()                                   # ждём, пока игра обработает отметку (счётчик сдвинется), но не дольше pause: 25 отметок шли 74 с
    while time.time() - t < pause and M.mem(ts + 0x127B, 1)[0] == n0:
        time.sleep(0.05)
    time.sleep(0.2)
    return n0, M.mem(ts + 0x127B, 1)[0]


def _manual_spis(order, why, limit=25, skip=()):
    """Второй способ отметки — переключатель In/Out ('spis'). Пишем, как меняются флаги и счётчик: по первым двум решаем, работает ли."""
    import fmmem as M
    import diagnose as D
    import export_state as E
    objs = {}
    for t in D.club_teams(E.find_club("FC Baranovichi")):
        for p in M.team_players(t):
            objs.setdefault(M.person_name(p), p)
    done, trace = [], []
    for n in order:
        if n in skip or n not in objs or len(done) >= limit:
            continue
        before = selected()
        f = _place_spis(objs[n])
        if f[1] < f[0]:                                  # был заявлен — сняли; переключаем обратно
            f = _place_spis(objs[n])
        now = selected()
        trace.append((n, f, before, now))
        if f[1] > f[0] or (now and before and now[0] > before[0]):
            done.append(n)
        elif len(trace) >= 2 and not done:
            break
    fmapi.log({"type": "check", "text": f"{why}: отметка через In/Out ('spis') — " + (f"работает, отмечено {len(done)}" if done else "не работает"),
               "detail": str(trace[:6])[:600]})
    # 23.12.2026 (01.02.2017: «заявлено 25 из 22», игра 89 раз «You cannot select more than 22» и стояла): Clear Selection не снимает
    # оставшихся со старой заявки (Ковальчук, Каморников, Кузнецов) → снимаем лишних переключателем, пока счётчик выше лимита
    # Счётчики экрана тут не помогают (01.02: байт +0x127B 18→19 у каждого, текст «19/22» не обновлялся), поэтому лишний = у кого запись
    # прошлой заявки (TEAM 0x19/0x1A) и кого нет в нашем выборе: после Clear он всё ещё «In» → один переключатель его снимает
    if done:
        import fmmem as M
        extra = [n for n, p in objs.items() if n not in done
                 and _entered(p)]
        for n in extra:
            _place_spis(objs[n])
        if extra:
            fmapi.log({"type": "check", "text": f"{why}: сняты оставшиеся со старой заявки — " + ", ".join(extra),
                       "detail": "Clear Selection их не снимает (01.02.2017: 25 из 22, игра не пускала дальше)"})
    return len(done) >= MIN_SELECTED, done


ROTATION_N, ROTATION_SLACK = 22, 0.5


def rotation_level():
    """20.12.2026 (пользователь): планка белоруса — сила 22-го в составе (ротация) − ROTATION_SLACK."""
    import rating as R
    gd, pl = R.squad(mode="fast", reserves=True)
    strength = lambda p: max((p.get("scores_ca") or p["scores"]).values())
    top = sorted((p for p in pl if (p.get("age") or 0) >= 16), key=strength, reverse=True)
    return round(strength(top[min(ROTATION_N, len(top)) - 1]) - ROTATION_SLACK, 2) if top else 0


EURO_PLACES, JUNIOR, JUNIOR_SLACK = 3, 9.0, 0.5


EURO_GAP = 21


def _euro_lately(today):
    """Был ли у нас еврокубковый матч за последние EURO_GAP дней (записи матчей)."""
    import datetime
    import json
    for k in range(EURO_GAP + 1):
        f = HERE.parent / "data" / "match_live" / f"{today - datetime.timedelta(days=k)}.json"
        try:
            if f.exists() and str(json.load(open(f, encoding="utf-8")).get("comp")).startswith("EUR_"):
                return True
        except (OSError, ValueError):
            continue
    return False


def tie_open(today):
    """Мы ещё в еврокубке, хотя следующего матча в календаре нет: ждём жеребьёвку. 28.07.2011: прошли «Рейнджерс» 10:0 — и в тот же вечер
    скрипт решил, что еврокубка больше нет, и выставил двоих заявленных. Судим по записи последнего еврокубкового матча за EURO_GAP дней:
    если это ответный и по сумме (потом по голам в гостях) мы хуже — вылетели; всё прочее — ещё играем."""
    import datetime
    import json
    seen = []
    for k in range(EURO_GAP + 30):
        f = HERE.parent / "data" / "match_live" / f"{today - datetime.timedelta(days=k)}.json"
        try:
            d = json.load(open(f, encoding="utf-8")) if f.exists() else {}
        except (OSError, ValueError):
            continue
        if str(d.get("comp")).startswith("EUR_") and d.get("frames"):
            home = "baranovichi" in str(d.get("home")).lower()
            a, b = d["frames"][-1]["score"]
            seen.append({"ago": k, "opp": d["away"] if home else d["home"], "home": home, "us": a if home else b, "them": b if home else a})
    if not seen or seen[0]["ago"] > EURO_GAP:
        return False
    last = seen[0]
    first = next((x for x in seen[1:] if x["opp"] == last["opp"] and x["home"] != last["home"]), None)
    if not first:
        return True
    diff = last["us"] + first["us"] - last["them"] - first["them"]
    out = first if last["home"] else last                    # наш гостевой матч
    inn = last if last["home"] else first
    return diff > 0 or diff == 0 and out["us"] >= inn["them"]


def _league_place():
    """Наше место в таблице лиги сейчас (state.json); 99 — неизвестно."""
    import json
    try:
        rows = json.load(open(HERE.parent / "data" / "state.json", encoding="utf-8"))["table"]["rows"]
        return next(i for i, r in enumerate(rows, 1) if "Baranovichi" in r["club"])
    except (OSError, ValueError, KeyError, TypeError, StopIteration):
        return 99


def europe_ahead():
    """26.02.2010: чемпионы, отбор ЛЧ в июле — а квоту воспитанников не берегли: еврокубка в календаре ещё нет, Хлебосолова (один из пяти
    воспитанников клуба) выставили на трансфер. Еврокубок впереди: есть в календаре или прошлый сезон закончен в первой тройке (до сентября)."""
    import datetime
    import json
    import fixtures as FX
    import export_state as E
    import fmmem as M
    today = datetime.date.fromisoformat(E.fm_date_to_iso(M.u32(E.CURRENT_DATE)))
    if any(f.get("comp") and str(f["comp"]).startswith("EUR_") and str(f.get("date") or "9999")[:10] >= today.isoformat() for f in FX.fixtures()):
        return True
    if today.month in (9, 10):                        # квалификация позади, новый сезон ещё не закончен
        # 30.09.2010: прошли Brøndby в группу Кубка УЕФА, жеребьёвки ещё нет — и троих воспитанников из ровно восьми выставили на трансфер.
        # Еврокубок впереди, если сыграли в нём за последние EURO_GAP дней (ждём жеребьёвку) или идём в лиге в первой тройке
        return _euro_lately(today) or _league_place() <= EURO_PLACES
    y = today.year if today.month >= 11 else today.year - 1
    try:
        g = json.load(open(HERE.parent / "data" / "growth.json", encoding="utf-8"))
    except (OSError, ValueError):
        return False
    last = [v for k, v in sorted(g.items()) if f"{y}-11-01" <= k <= today.isoformat() and v.get("place")]
    return bool(last) and last[-1].get("division") == "HIGHEST" and last[-1]["place"] <= EURO_PLACES


def quota_bar():
    """Какой силы воспитанник страны полезен: обычно — ротация (rotation_level). Но пока места квоты занимают юниоры слабее JUNIOR
    (26.02.2010: четверо уровня 30–72 из 25), годится и чуть слабее ротации: сравнивать его надо с юниором, а не с 22-м."""
    import rating as R
    gd, pl = R.squad(mode="fast", reserves=True)
    strength = lambda p: max((p.get("scores_ca") or p["scores"]).values())
    ready = sum(1 for p in pl if strength(p) >= JUNIOR and trained(p["ptr"])[1])
    lvl = rotation_level()
    return round(lvl - JUNIOR_SLACK, 2) if ready < QUOTA_HOME else max(lvl, home_gap()[1])


def home_gap(limit=25):
    """Сколько сильных граждан Беларуси не хватает под квоту заявки и какая сила для этого нужна.
    Сильный — попадает в 25 по чистой силе и без квоты. → (не хватает, планка = сила 25-го)."""
    import rating as R
    gd, pl = R.squad(mode="fast", reserves=True)
    strength = lambda p: max((p.get("scores_ca") or p["scores"]).values())
    top = sorted((p for p in pl if (p.get("age") or 0) >= 16), key=strength, reverse=True)[:limit]
    have = sum(p.get("nation") == R.HOME_NATION for p in top)
    return max(0, QUOTA_HOME - have), round(strength(top[-1]), 1) if top else 0


def quota_gain(p):
    """На сколько сильнее еврозаявка (cover, с квотами) с этим игроком. p — как из loans.players."""
    import rating as R
    import scout as SC
    pl = [q for q in R.squad(mode="fast", reserves=True)[1] if (q.get("age") or 0) >= 16]
    p = {**p, "ptr": p.get("ptr") or SC.by_uid(p["uid"])}

    def power(pool):
        order = [q["name"] for q in sorted(pool, key=lambda q: -max((q.get("scores_ca") or q["scores"]).values()))]
        return cover(with_quotas(order, 25, pool)[0], {q["name"]: q.get("scores_ca") or q["scores"] for q in pool})
    a, b = power(pl), power(pl + [p])
    return None if a is None or b is None else round(b - a, 2)


def register(why="Заявка на турнир"):
    """Auto Select → Confirm Selection. → {"selected": N, "limit": L} или {"error": …}."""
    if U.current_dialogs():                          # «You must select at least 15 players» — закрыть
        ok = [b for b in U.buttons(["ACTION_BUTTON"]) if b.get("text") == "OK" and b["abs"] != (0, 0)]
        if ok:
            U.press_addr(ok[0]["addr"], None, "OK: сообщение о заявке")
            time.sleep(1)
    if not is_open():
        return {"error": "экран заявки не открыт"}
    names, pick, rep = [], [], None
    try:
        limit = selected()[1] if selected() else 25
        order, home = wanted(limit)
        pick, rest = order[:limit], order[limit:]
        try:                                      # 23.12.2026: квоты воспитанников клуба/страны — в нашем выборе (with_quotas)
            import rating as _R
            pick, _tr = with_quotas(order, limit, _R.squad(mode="fast", reserves=True)[1])
            pick = _capped(pick, _tr, limit)
            rest = [n for n in order if n not in pick]
            order = pick + rest
        except Exception as e:
            fmapi.log({"type": "alert", "text": f"{why}: квоты воспитанников не посчитаны", "detail": repr(e)[:150]})
        rep = replacements()
        if rep:                                   # 23.12.2026: окно замен плей-офф — Clear не работает, меняем только разницу, не больше n−k
            ok, names = _swap(pick, rest, rep, why)
            order = []                            # дальше — проверка квот и Confirm
        if order:                                 # 24.07.2009: отметка «Pkd» не сработала ни разу за все карьеры, только ложная тревога — сразу In/Out
            _press("Clear Selection", f"{why}: Clear Selection")
            time.sleep(1)
            ok, names = _manual_spis(pick, why, limit)
            if not names:
                fmapi.log({"type": "alert", "text": f"{why}: отметка In/Out не работает — заявка по выбору игры"})
    except Exception as e:
        ok = False
        fmapi.log({"type": "alert", "text": f"{why}: ручная заявка не вышла", "detail": repr(e)[:150]})
    if ok:                                            # 23.12.2026: квоты (воспитанники клуба, страны) — игра не пустит дальше; не выполнены → выбор игры
        time.sleep(1)
        cnt, top = selected() or (0, 0)               # пустые места засчитываются в квоту (0x59F020), см. free_ok
        short = [(t, need, have) for t, need, have in quotas() if have is not None and have + max(0, top - cnt) < need]
        if short:
            ok = False
            fmapi.log({"type": "alert", "text": f"{why}: наш выбор нарушает квоты — берём выбор игры",
                       "detail": "; ".join(f"{t}: {have}" for t, need, have in short) + f"; отмечено {cnt} из {top}; замены {replacements()}"})
    if not ok:                                        # запасной путь — выбор игры, с проверкой, кого он оставил за бортом
        _press("Auto Select", f"{why}: Auto Select")
        time.sleep(1.5)
    n = selected()
    if n and n[0] > n[1]:                             # 01.09.2011: подтвердили 27 из 25 — игра пропустила
        fmapi.log({"type": "alert", "text": f"{why}: отмечено {n[0]} при пределе {n[1]} — не подтверждаем, выбор игры", "detail": ", ".join(names)[:600]})
        ok = False
        _press("Auto Select", f"{why}: Auto Select")
        time.sleep(1.5)
        n = selected()
    if not n or n[0] < MIN_SELECTED:
        fmapi.log({"type": "alert", "text": f"{why}: Auto Select набрал мало", "detail": str(n)})
        return {"error": f"выбрано {n}"}
    _press("Confirm Selection", f"{why}: Confirm Selection")
    time.sleep(1.5)
    if U.current_dialogs():                          # подтверждение «Yes»
        yes = [b for b in U.buttons(["ACTION_BUTTON"]) if b.get("text") in ("Yes", "OK") and b["abs"] != (0, 0)]
        if yes:
            U.press_addr(yes[0]["addr"], None, f"{why}: подтверждение")
            time.sleep(1)
    fmapi.log({"type": "decision" if ok else "alert", "text": f"{why}: заявлено {n[0]} из {n[1]} ({'наш выбор по силе' if ok else 'Auto Select — не наш выбор'})",
               "detail": (f"отмечены: {', '.join(names)}; воспитанников страны {home_count()}") if names else "квоты игра соблюдает сама"})
    try:
        _trace_regs(why)
    except Exception as e:
        fmapi.log({"type": "alert", "text": f"{why}: записи заявки не прочитаны", "detail": repr(e)[:150]})
    try:
        __import__("reg_guard").after(names if rep else pick, ok, n[1])
    except Exception as e:
        fmapi.log({"type": "alert", "text": f"{why}: проверка после заявки не вышла", "detail": repr(e)[:150]})
    try:
        _audit(why, order[:n[1]] if not ok else names)
    except Exception as e:
        fmapi.log({"type": "alert", "text": f"{why}: сверка заявки не вышла", "detail": repr(e)[:150]})
    return {"selected": n[0], "limit": n[1]}


def free_ok(names, tr, limit):
    """Правило игры (0x59F020): минимум воспитанников нарушен, только если воспитанники + ПУСТЫЕ места < нормы. То есть не воспитанников страны —
    не больше limit − 8, не воспитанников клуба — не больше limit − 4. → на сколько превышено (0 — можно).
    01.02.2012: наш выбор 21 из 24 с семью воспитанниками страны был законным (7 + 3 места), а мы сочли его нарушением и взяли выбор игры — без Мбомы."""
    names = list(names)
    return sum(max(0, sum(not tr[n][i] for n in names) - (limit - need)) for i, need in ((0, QUOTA_CLUB), (1, QUOTA_HOME))) + max(0, len(names) - limit)


def _capped(pick, tr, limit):
    """Воспитанников не хватает — слабейшие (последние) не воспитанники уходят из списка, место остаётся пустым."""
    pick = list(pick)
    while free_ok(pick, tr, limit):
        bad = free_ok(pick, tr, limit)
        out = next((n for n in reversed(pick) if free_ok([m for m in pick if m != n], tr, limit) < bad), None)
        if out is None:
            break
        pick.remove(out)
    return pick


def plan_swaps(cur, pick, rest, tr, limit, n):
    """Окно замен: кого снять и кого внести. «Replacements Made» игра считает как min(внесено, снято) (0x59ED50): добавить на ПУСТОЕ место можно
    бесплатно и сколько угодно, лимит n — только на пары «снять + внести». 01.02.2012 меняли парами при трёх пустых местах. → (снять, внести)"""
    now, outs, ins = list(cur), [], []
    rank = {m: i for i, m in enumerate(pick + [x for x in rest if x not in pick] + [x for x in cur if x not in pick and x not in rest])}

    def fill():
        for a in [x for x in pick if x not in now] + [x for x in rest if x not in now and x not in outs]:
            if len(now) < limit and free_ok(now + [a], tr, limit) <= free_ok(now, tr, limit):
                now.append(a)
                ins.append(a)

    while len(now) > limit or free_ok(now, tr, limit):      # отмечено больше, чем можно, — лишних снимаем
        bad = free_ok(now, tr, limit)
        r = next((x for x in sorted(now, key=lambda x: -rank[x]) if free_ok([m for m in now if m != x], tr, limit) < bad), None)
        if r is None:
            break
        now.remove(r)
        outs.append(r)
    fill()
    while min(len(ins), len(outs)) < n:
        pair = next(((r, a) for a in pick if a not in now for r in sorted((x for x in now if x in cur and x not in pick), key=lambda x: -rank[x])
                     if free_ok([m for m in now if m != r] + [a], tr, limit) <= free_ok(now, tr, limit)), None)
        if not pair:
            break
        now.remove(pair[0])
        now.append(pair[1])
        outs.append(pair[0])
        ins.append(pair[1])
    fill()
    return outs, ins


def _swap(pick, rest, rep, why):
    """Окно замен (Replacements Made k/n): заявлены — у кого запись TEAM 0x19/0x1A. Кого менять — plan_swaps. → (ok, итоговый список)"""
    import fmmem as M
    import diagnose as D
    import export_state as E
    objs = {}
    for t in D.club_teams(E.find_club("FC Baranovichi")):
        for p in M.team_players(t):
            objs.setdefault(M.person_name(p), p)
    cur = [n for n, p in objs.items() if _entered(p)]
    limit = (selected() or (0, 25))[1]
    tr = {n: trained(p) for n, p in objs.items()}
    outs, ins = plan_swaps(cur, [n for n in pick if n in objs], [n for n in rest if n in objs], tr, limit, rep[1] - rep[0])
    wrong = [n for n in outs if not _toggle(objs[n], False)] + [n for n in ins if not _toggle(objs[n], True)]
    if wrong:
        fmapi.log({"type": "alert", "text": f"{why}: отметка сработала в обратную сторону — вернули как было", "detail": ", ".join(wrong)})
    final = [n for n in cur if n not in outs] + ins
    fmapi.log({"type": "decision", "text": f"{why}: окно замен {rep} — снято {len(outs)}, внесено {len(ins)}, стало {len(final)} из {limit}",
               "detail": f"вышли: {', '.join(outs) or '—'}; вошли: {', '.join(ins) or '—'}; нужны, но не вошли: {', '.join(n for n in pick if n in objs and n not in final) or '—'}"})
    return True, final


def _audit(why, want):
    """20.12.2026 (правило пользователя): после Confirm сверяем по памяти
    (записи 0x19/0x1A у игрока), кто из наших сильнейших не заявлен. Auto Select (ручная отметка пока не работает) — видим, кого игра
    выкинула; на пульт — тревога с именами."""
    import fmmem as M
    import diagnose as D
    import export_state as E
    objs = {}
    for t in D.club_teams(E.find_club("FC Baranovichi")):
        for p in M.team_players(t):
            objs.setdefault(M.person_name(p), p)
    # кто был в клубе в день заявки: пришедшего позже заявить нельзя (euro_review: 24.02.2011 Бака, у нас с 20.02, — «ошибка заявки»)
    __import__("safe_json").dump({"date": E.fm_date_to_iso(M.u32(E.CURRENT_DATE)), "names": sorted(objs)}, HERE.parent / "data" / "euro_squad.json")
    # сразу после Confirm новая заявка — тип 0x1A (03.07.2013); 0x19 бывает и от заявки лиги — не в счёт
    # 23.12.2026 (01.02.2017: «не заявлены из сильнейших: все», а по памяти заявлены все 22): 0x1A — только НОВЫЕ в заявке, кто был
    # заявлен и остался — 0x19. Заявлен = любая запись TEAM 0x19/0x1A (её же читает проверка перед еврокубковым матчем)
    fresh = {nm for nm in objs if _entered(objs[nm])}
    if not fresh:
        # 21.12.2026: заявка на Кубок УЕФА 28.08.2014 — наш выбор 25/25 прошёл, а записей 0x1A нет ни у кого (у ЛЧ 02.07 были) →
        # сверка ложно кричала «не заявлены» обо всех. Нет признака — нет сверки по памяти
        fmapi.log({"type": "check", "text": f"{why}: сверка по памяти невозможна — игра не оставила отметок свежей заявки",
                   "detail": f"кандидатов {len(want)}; заявку проверит игра перед матчем"})
        return
    miss = [nm for nm in want if nm in objs and nm not in fresh]
    fmapi.log({"type": "alert" if miss else "check", "text": f"{why}: сверка — " + (f"не заявлены из сильнейших: {', '.join(miss)}" if miss else "все сильнейшие заявлены"),
               "detail": f"сверяли {len(want)}"})


def _trace_regs(why):
    """20.12.2026: после Confirm — какие турнирные записи (RELATIONSHIP 0x19–0x1D) появились у наших: объект, тип, код. Отсюда код ЛЧ
    для registered(игрок, команда, код) перед еврокубковыми матчами."""
    import collections
    import fmmem as M
    import export_state as ES
    import lineup as L
    team, club = L.first_team(), ES.find_club("FC Baranovichi")
    cnt, names = collections.Counter(), collections.defaultdict(list)
    for p in M.team_players(team):
        for o, t, c in registrations(p):
            kind = "наша команда" if o == team else "наш клуб" if o == club else M.rtti(o).strip(".?AV@")
            cnt[(kind, hex(o), hex(t), c)] += 1
            names[(kind, hex(o), hex(t), c)].append(M.person_name(p).split()[-1])
    fmapi.log({"type": "check", "text": f"{why}: турнирные записи после заявки — {sum(cnt.values())}",
               "detail": "; ".join(f"{k[0]} {k[1]} тип {k[2]} код {k[3]}: {v} ({', '.join(names[k][:6])})" for k, v in cnt.most_common(8))[:1500]})


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    import fmmem as M
    M.attach()
    print(register())


REG_TYPES = (0x19, 0x1A)          # заявлен (0xBE6020): 03.07.2013 сразу после Confirm — 0x1A, через дни — 0x19 (объект — наша команда, код 0); 0x1B–0x1D — смысл не проверен


def registrations(player):
    """Турнирные записи игрока из памяти, без вызова функций игры (20.12.2026, Ghidra: 0x9D2170 → 0xC944D0 → игрок vfunc +0xC4
    0x98E6F0 → +0xBC 0xB6FC90 → 0xBE6020). Массив ARRAY<RELATIONSHIP> по указателю [игрок+0xF4+0xB4]: +4 данные, +8 число (байт),
    запись 8 байт: +0 объект (клуб/сборная/человек/КОМАНДА), +4 ?, +5 тип, +6 код (байт +3 записи ближайшего турнира, 0xC53B30).
    Заявлен — тип 0x19/0x1A, объект = КОМАНДА (TEAM / NATIONAL_TEAM). 03.05.2013: вызовы в сборные — NATIONAL_TEAM 0x19 код 16;
    Пласконный — TEAM 0x19 и 0x1C код 0. Еврокубковых записей ещё нет: проверить в июле после письма о заявке, какой код у ЛЧ.
    → [(объект, тип, стадия)] с типами 0x19–0x1D."""
    import fmmem as M
    a = M.u32(player + 0xF4 + 0xB4)
    if not a:
        return []
    d, n = M.u32(a + 4), M.u32(a + 8) & 0xFF
    out = []
    for i in range(n):
        obj, _, typ, stage = __import__("struct").unpack("<IBBB", M.mem(d + 8 * i, 7))
        if 0x19 <= typ <= 0x1D:
            out.append((obj, typ, stage))
    return out


def registered(player, team, code=None):
    """Заявлен ли игрок за команду team (код турнира code, если известен); None — турнирных записей нет вовсе."""
    r = registrations(player)
    if not r:
        return None
    return any(o == team and t in REG_TYPES and (code is None or s == code) for o, t, s in r)
