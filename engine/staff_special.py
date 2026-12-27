"""Физиотерапевты и скауты (пользователь 15.12).

  python staff_special.py search   — кандидаты без клуба из памяти (без экрана и вызовов) → data/staff_special.json
  python staff_special.py hire [physio|scout]  — условия у лучших по очереди, предложение первому заинтересованному

Атрибуты: NON_PLAYING_DATA (рабочая часть персоны +0x2C) +0x1C + индекс (индексы — из 0xBB2A40): 0..20 или 1..100 (÷5).
Физио: Physiotherapy 0x20. Скаут: Judging Ability 0x1C, Judging Potential 0x1D, Determination 0x0D, Tactical Knowledge 0x21.
Нужно: 1 физиотерапевт, затем 1 скаут, затем 2-й физио — пока укладываемся в бюджет зарплат."""
import json
import re
import struct
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "fmhook"))
import fmmem as M  # noqa: E402

DATA = HERE.parent / "data"
IDX = {"physio": 0x20, "ability": 0x1C, "potential": 0x1D, "determination": 0x0D, "tac_know": 0x21, "man_mgmt": 0x1E, "motivating": 0x1F}
ROLE = {"physio": ("Physio",), "scout": ("Scout",), "assistant": ("Assistant Manager",)}      # 23.12.2026: ассистента у нас не было (пользователь)
REP, MAX_REP = 0x08, 4000      # репутация (рабочая часть +0x08, s16) определяет запрос: 3000 → $400, 4250 → $2 200, 5800 → $5 500 (06.09)


def attrs(npd):
    b = M.mem(npd + 0x1C, 0x28)
    s = lambda k: b[IDX[k]] if b[IDX[k]] <= 100 else 0
    return {"physio": round(s("physio") / 5, 1), "ability": round(s("ability") / 5, 1), "potential": round(s("potential") / 5, 1),
            "coach": round(sum(min(v, 100) for v in b[0x22:0x28]) / 30, 1),     # средний тренерский навык 0..20
            "determination": round(s("determination") / 5, 1), "tac_know": round(s("tac_know") / 5, 1),
            "man_mgmt": round(s("man_mgmt") / 5, 1), "motivating": round(s("motivating") / 5, 1)}


def pure(c, kind):
    """«Профессионал»: у физио почти нулевые судейские навыки (иначе нет роли Physio); у скаута слабые тренерские —
    сильные тренеры на роль скаута к нам не идут (06.09: 12 из 12 отказали)."""
    a = c["attrs"]
    if kind == "assistant":
        return True
    return (a["ability"] <= 2 and a["potential"] <= 2) if kind == "physio" else a["coach"] <= 8


def score(a, kind):
    if kind == "assistant":                           # 23.12.2026 (пользователь): мотивация, управление людьми, настрой
        return round(0.35 * a["motivating"] + 0.35 * a["man_mgmt"] + 0.15 * a["determination"] + 0.15 * a["tac_know"], 1)
    return a["physio"] if kind == "physio" else round(0.45 * a["ability"] + 0.45 * a["potential"] + 0.1 * a["determination"], 1)


def name_of(o):
    return f"{M.fm_string(M.u32(o + 0x60) + 0x1C)} {M.fm_string(M.u32(o + 0x64) + 0x1C)}"


def staff_now():
    """Штаб клуба: [(имя, attrs)] — TEAM+0xA0 (массив ACTUAL_NON_PLAYER*)."""
    import export_state as E
    club = E.find_club("FC Baranovichi")
    t = M.u32(M.u32(club + 0x68))
    p, n = M.u32(t + 0xA4), M.u32(t + 0xA8) & 0xFF
    return [(name_of(o), attrs(M.u32(o + 0x2C))) for o in struct.unpack(f"<{n}I", M.mem(p, 4 * n))]


def search(top=40):
    import export_state as E
    import scout
    import staff_scout as S
    M.attach()
    res = {"physio": [], "scout": [], "assistant": []}
    n = 0
    ptr = {}
    import coach_search
    ours = coach_search.OUR_TEAM()
    busy = scout.contracted_persons()                 # у кого есть клуб, за того просят отступные → сначала свободные
    for o in S.free_staff(contracted=True):           # 23.09: и работающие в клубах (пользователь)
        npd = M.u32(o + 0x2C)
        if not npd or M.rtti(npd) != ".?AVNON_PLAYING_DATA@@":
            continue
        t = M.u32(o + 0xA8)
        if t == ours:
            continue
        n += 1
        a = attrs(npd)
        for kind in res:
            sc = score(a, kind)
            if sc < 9 or not pure({"attrs": a}, kind):
                continue
            try:
                nation = M.fm_string(M.u32(o - 0x110 + 0x54) + 0x20)
                rep = struct.unpack("<h", M.mem(o + REP, 2))[0]
                if not 0 < rep <= MAX_REP:
                    continue
                ptr[M.u32(o + 0x4C)] = o
                res[kind].append({"free": (o - 0x110) not in busy, "name": name_of(o), "uid": M.u32(o + 0x4C), "nation": nation, "tier": scout.tier(nation), "score": sc, "rep": rep, "attrs": a})
            except Exception:
                continue
    import staff_interest                             # 23.09: согласие считает сама игра, без окон → отказы не проверяем по одному
    for kind in res:
        keep = []
        for k in range(0, len(res[kind]), 100):
            part = res[kind][k:k + 100]
            try:
                marks = staff_interest.interest([ptr[c["uid"]] for c in part], ROLE[kind][0])
            except Exception:
                continue
            keep += [{**c, "interest": v} for c, v in zip(part, marks) if v > 0]
        res[kind] = keep
    for kind, c in res.items():                       # СНГ/регион — первыми (пользователь: сговорчивее), внутри — по силе
        c.sort(key=lambda x: (x["tier"] > 1, -x["score"]))
        near = [x for x in c if x["tier"] <= 1][:top]
        res[kind] = near + sorted((x for x in c if x["tier"] > 1), key=lambda x: -x["score"])[:top]
    out = {"date": E.fm_date_to_iso(M.u32(E.CURRENT_DATE)), "checked": n, **res}
    __import__("safe_json").dump(out, DATA / "staff_special.json")
    return out


def price(o, kind):
    """Цена человека без открытия профиля: окно контракта строится сразу (signing.open_offer(персона)), читается и закрывается.
    → {want, comp, wage_limit, role}. o — указатель ACTUAL_NON_PLAYER; окну нужна персона таблицы (+0x34)."""
    import fmui as U
    import signing as S
    import staff_hire as H
    if not any(M.rtti(a) == ".?AVPERSON_ACTIONS@@" and M.u32(a + 0x10) for a in M.objects("PERSON_ACTIONS")[0]):
        try:                                          # 24.11–22.12.2010: профиль 165961 не открывается (на экране другой) — вся работа падала каждый день
            U.open_person(M.u32(o + 0x4C))                # 10.12.2007: окно открывает профиль, а его не было → «не открылось» у всех 25, и все вычеркнуты на 120 дней
        except Exception as e:
            return {"error": f"профиль не открылся: {e}"[:120]}
        time.sleep(0.5)
    if not S.open_offer(person=o + 0x34):
        return {"error": "окно контракта не открылось"}
    win = S.window[0]
    btn = [b for b in U.buttons(["POPUP_BUTTON"], win) if b["abs"] != (0, 0) and b.get("text") in H.ROLES + ["Scout", "Physio", "Goalkeeping Coach"]]
    role = ROLE[kind][0]
    if btn and btn[0]["text"] != role:
        if role not in [t for t, _, _ in U.popup_items(btn[0]["addr"])]:
            S._back()
            return {"error": "роли нет"}
        U.choose(btn[0]["addr"], role)
        S.wait(lambda: any(b.get("text") == role and b["abs"] != (0, 0) for b in U.buttons(["POPUP_BUTTON"], win)), 1.5)
        time.sleep(0.2)
    v = H._read(win)
    S._back()
    if not set(name_of(o).split()) <= set((v.get("top") or "").replace(",", " ").split()):
        return {"error": "в окне другой человек или нет условий"}
    w = re.search(r"worth \$(\d[\d,]*(?:\.\d+)?[KM]?) per month", v.get("top") or "")
    k = re.search(r"compensated with \$(\d[\d,]*(?:\.\d+)?[KM]?)", v.get("notes") or "")
    return {"role": role, "want": S.money(w[1]) if w else None, "comp": S.money(k[1]) if k else 0,
            "wage_limit": v.get("wage_limit"), "top": v.get("top"), "interested": v.get("interested")}


def check(uid, kind):
    """Окно контракта: есть ли нужная роль, интерес, лимит, просимая зарплата. Окно закрывается. → dict."""
    import fmui as U
    import signing as S
    import staff_hire as H
    try:
        U.open_person(uid)
    except Exception:                                  # закрытый профиль (Валентин Иванов, 06.09): открывается наш собственный
        return {"error": "профиль недоступен"}
    if not S.open_offer():
        return {"error": "окно контракта не открылось"}
    time.sleep(0.8)
    btn = [(b, [t for t, _, _ in U.popup_items(b["addr"])]) for b in U.buttons(["POPUP_BUTTON"]) if b["abs"] != (0, 0)]
    btn = [(b, it) for b, it in btn if "Coach" in it or "Physio" in it or "Scout" in it]
    if not btn:
        S._back()
        return {"error": "нет списка ролей"}
    b, roles = btn[0]
    role = next((r for r in ROLE[kind] if r in roles), None)
    if not role:
        S._back()
        return {"error": "роли нет", "roles": roles}
    if b.get("text") != role:
        U.choose(b["addr"], role)
        time.sleep(0.8)
    out = {"role": role, "roles": roles, **H._read()}
    out["top"] = next((t[3] for t in U.screen_texts(("TEXT",)) if t[0] == 160), "")
    S._back()
    return out


def find(kind, limit=8, first=False, skip=()):
    """Первый заинтересованный кандидат нужной профессии. «Чистый» физио — судейские навыки почти нулевые (06.09: Городникову,
    физио 20, но с навыками тренера, игра роль Physio не даёт)."""
    d = json.load(open(DATA / "staff_special.json", encoding="utf-8"))[kind]
    d = [c for c in d if pure(c, kind) and str(c["uid"]) not in skip]
    tried = []
    for c in sorted(d, key=lambda c: (c["tier"], -c["score"]))[:limit]:
        r = check(c["uid"], kind)
        m = re.search(r"worth \$(\d[\d,]*(?:\.\d+)?[KM]?) per month", r.get("top", ""))
        tried.append({**c, **r, "want": __import__("signing").money(m[1]) if m else None})
        if first and tried[-1].get("interested") and tried[-1]["want"] and tried[-1]["want"] <= (r.get("wage_limit") or 0):
            break
    ok = [t for t in tried if t.get("interested") and t.get("want") and t["want"] <= (t.get("wage_limit") or 0)]
    # лучший по соотношению: +1 к навыку стоит не больше ~$100/мес
    return (max(ok, key=lambda t: t["score"] - t["want"] / 100) if ok else None), tried


SENT = DATA / "staff_special_sent.json"
GOOD_ENOUGH = {"physio": 12, "scout": 9, "assistant": 11}
NEED = {"physio": 2, "scout": 2, "assistant": 1}
PRICE_CAP = {"physio": 1000, "scout": 800, "assistant": 10 ** 6}      # ассистенту — по запросу в пределах лимита совета (fm2007-coaches-no-limits)      # $/мес: скаут полезен мало (скрипт читает всю базу сам)


def club_people():
    """Все сотрудники клуба: рабочая часть +0xA8 == наша команда. Тренеры — в массиве TEAM+0xA0, физио и скаутов там НЕТ
    (06.09: Широкий — физио 1.4/20, Метлицкий — скаут 10/1.8). Должность по памяти неизвестна → берём лучший навык."""
    import export_state as E
    import staff_scout as S
    found, club = [], E.find_club("FC Baranovichi")
    teams = set(struct.unpack("<2I", M.mem(M.u32(club + 0x68), 8)))
    t = M.u32(M.u32(club + 0x68))
    coaches = set(struct.unpack(f"<{M.u32(t + 0xA8) & 0xFF}I", M.mem(M.u32(t + 0xA4), 4 * (M.u32(t + 0xA8) & 0xFF))))
    tb = _OURS["tb"] if "DATABASE_TABLE@VPERSON" in (M.rtti(_OURS["tb"] or 0x10000) or "") else M.fixed("?$DATABASE_TABLE@VPERSON@@")[0][0]
    arr = M.u32(tb + 4)
    data, n = M.u32(arr + 4), M.u32(arr + 8)
    out, date = [], M.u32(E.CURRENT_DATE)
    if _OURS["date"] != date or _OURS["tb"] != tb:      # весь мир (5 с) — раз в игровой день, потом только свои
        _OURS.update(date=date, tb=tb, rows=None)
    for p in _OURS["rows"] or [o - 0x110 for o in S.free_staff(contracted=True)]:
        r = M.try_mem(p, 4)
        if r and struct.unpack("<I", r)[0] == S.NON_PLAYER_VT and M.u32(p + 0x110 + 0xA8) in teams and p + 0x110 not in coaches:
            out.append((name_of(p + 0x110), attrs(M.u32(p + 0x110 + 0x2C)), M.u32(p + 0x110 + 0x4C)))
            found.append(p)
    _OURS["rows"] = found
    return out


_OURS = {"date": None, "tb": None, "rows": None}


def role_of(uid):
    """Должность из шапки профиля («Physio, Baranovichi»). Руководство: профиль закрыт → None (Михальцов, Астапчик)."""
    path = DATA / "staff_roles.json"                  # должность сотрудника не меняется — профиль открываем один раз
    cache = json.load(open(path, encoding="utf-8")) if path.exists() else {}
    if str(uid) in cache:
        return cache[str(uid)]
    # 12.05.2007 (пользователь): код должности — метод +0x108 персоны; профиль не открываем
    role = None
    for p in _OURS.get("rows") or ():
        if M.u32(p + 0x110 + 0x4C) == uid:
            vb = p + 0x110 + 0x34
            role = {2: "Coach", 0x0C: "Physio", 0x0E: "Scout", 0x14: "Assistant Manager"}.get(M.safe_ask(M.u32(M.u32(vb) + 0x108), vb) & 0xFF)
    cache[str(uid)] = role
    json.dump(cache, open(path, "w", encoding="utf-8"), ensure_ascii=False)
    return role


MAX_COMP = 3000      # отступные чужому клубу, $: дороже — просел бы счёт, а он нужен для согласия совета на базы
OFFERED = 14         # дней ждём ответа, прежде чем звать следующего


def max_comp():
    """Отступные по карману: 2 % счёта, но не меньше MAX_COMP. 16.12.2007: при $398 тыс. на счету физиотерапевта 19,6/20 за $275 в месяц не брали из-за $4 000."""
    import transfers as T
    try:
        return max(MAX_COMP, round(0.02 * T.budget_usd()[1]))
    except Exception:
        return MAX_COMP


def hire(kind, best, today, sent, limit=25):
    """Первый подходящий по цене получает предложение сразу (пользователь 23.09). Согласие уже
    посчитано игрой (search), окно нужно только для цены. Порядок — сила минус репутация/800: репутация растит и зарплату, и отступные."""
    import fmapi
    import staff_hire as H
    skip = {u for u, d in sent["no"].items() if 0 <= (today - _day(d)).days < 120}
    skip |= {str(u) for _, _, u in club_people()}
    pool = [c for c in json.load(open(DATA / "staff_special.json", encoding="utf-8"))[kind] if str(c["uid"]) not in skip and c["score"] > best + 2]
    seen, shut, closed = [], 0, []
    import staff_scout
    ptr = {M.u32(o + 0x4C): o for o in staff_scout.free_staff(contracted=True)}
    for c in sorted(pool, key=lambda c: (not c.get("free"), -(c["score"] - c["rep"] / 800)))[:limit]:
        v = price(ptr[c["uid"]], kind)
        want, comp = v.get("want"), v.get("comp") or 0
        seen.append(f"{c['name']} {c['score']}: " + (v.get("error") or f"${want}, отступные ${comp:,}"))
        if v.get("error") == "окно контракта не открылось":
            shut += 1
            if shut >= 4 and shut == len(seen):       # никто не открылся подряд — дело в нас, а не в людях: никого не вычёркиваем
                for u in closed:
                    sent["no"].pop(u, None)
                fmapi.log({"type": "alert", "text": f"Штаб: окно контракта не открывается ни у кого ({kind})", "detail": "; ".join(seen)[:300]})
                return None
            closed.append(str(c["uid"]))
        if not want or want > min(PRICE_CAP[kind], v.get("wage_limit") or 0) or comp > max_comp():
            sent["no"][str(c["uid"])] = str(today)
            continue
        usd = max(round(want * 1.08), want + 10)
        if "error" in H.prepare(c["uid"], role=v["role"], wage_units=round(usd / H.USD_PER_UNIT)):
            continue
        r = H.send_offer(f"Найм: {v['role']} {c['name']} ({c['nation']}, {c['score']}/20 вместо {best}), ~${usd}/мес, отступные ${comp:,}")
        if not r.get("error"):
            sent["offers"][kind] = {"date": str(today), "uid": c["uid"], "name": c["name"], "want": want, "comp": comp}
            return c["name"]
    fmapi.log({"type": "review", "text": f"Штаб: замены для «{kind}» по карману нет (сейчас {best}/20)", "detail": "; ".join(seen)[:500]})
    return None


def _day(d):
    import datetime
    return datetime.date.fromisoformat(d)


def ensure():
    """Слабый физио/скаут → предложение лучшему недорогому. Следующего зовём, если прошлый не ответил за OFFERED дней."""
    r = search()
    today = _day(r["date"])
    sent = json.load(open(SENT, encoding="utf-8")) if SENT.exists() else {"offers": {}, "no": {}}
    people, done = [(a, role_of(u), n) for n, a, u in club_people()], []
    names = {n for _, _, n in people}
    # 23.12.2026 (data/probe/formula_assistant_manager.json): ассистент не даёт скрытых бонусов — тренирует как обычный тренер (та же
    # формула звёзд), остальное — советы в письмах и поручения, которые делает скрипт; есть и минус («недоволен разговорами ассистента»).
    # Найм выключен: вместо него — обычный тренер с теми же навыками (coach_search)
    for kind in ("physio", "scout"):
        good = sorted((score(a, kind) for a, role, _ in people if role in ROLE[kind]), reverse=True)
        # 12.11 (пользователь) — по NEED человек; второй не обязан быть лучше первого
        best = good[NEED[kind] - 1] if len(good) >= NEED[kind] else GOOD_ENOUGH[kind] - 2 if good else 0
        last = sent["offers"].get(kind)
        if (len(good) >= NEED[kind] and best >= GOOD_ENOUGH[kind]) or (last and last["name"] not in names and 0 <= (today - _day(last["date"])).days < OFFERED):
            continue
        n = hire(kind, best, today, sent)
        if n:
            done.append(n)
        __import__("safe_json").dump(sent, SENT)
    return done


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    cmd = sys.argv[1] if len(sys.argv) > 1 else "search"
    if cmd == "search":
        t = time.time()
        r = search()
        print("проверено", r["checked"], "за", round(time.time() - t), "с;", "штаб:", staff_now())
        for k in ("physio", "scout"):
            near = [c for c in r[k] if c["tier"] <= 1]
            print("==", k, "регион", len(near))
            for c in near[:10] + [c for c in r[k] if c["tier"] > 1][:5]:
                print("  ", c["name"], c["nation"], c["tier"], c["score"], c["attrs"])
    elif cmd == "find":
        best, tried = find(sys.argv[2], int(sys.argv[3]) if len(sys.argv) > 3 else 6)
        for t in tried:
            print(t["name"], t["nation"], t["score"], "просит", t.get("want"), "|", t.get("error") or ("ЗАИНТЕРЕСОВАН" if t.get("interested") else "нет"), ("есть" if t.get("role") else "-"))
        print("ВЫБОР:", best and (best["name"], best["score"], best["want"]))
