"""Аренда белорусов из других клубов (16.12; легионеров на поле можно 4, все места заняты → усиление только своими).
  python loans.py find   → data/loans.json: кто сильнее наших, мало играет у себя и по расчёту самой игры согласен на аренду

Интерес к аренде — та же функция игры 0x9960F0, третий параметр 2 (аренда): отказ −200000 «доволен клубом» на неё не действует."""
import json
import struct
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "fmhook"), str(HERE.parent / "auto")]
import fmmem as M            # noqa: E402
import rating as R           # noqa: E402
import scout as SC           # noqa: E402
import staff_interest as I   # noqa: E402
import willing as W          # noqa: E402

OUT = HERE.parent / "data" / "loans.json"
_stub = None


def loan_interest(people, club="FC Baranovichi"):
    global _stub
    if not _stub:
        code = I._player_code()
        a, b = bytes.fromhex("506a00ff7308"), bytes.fromhex("506a02ff7308")     # push status; push 0 → push 2; push клуб
        if code.count(a) != 1:
            raise RuntimeError("вставка не узнана")
        _stub = I._install(code.replace(a, b), 0x300)      # 0x200 с 27.11.2007 занято модом M9 → интерес к аренде молча не считался
    return I._run(_stub, people, club)


def ask(pvs):
    try:
        return loan_interest(pvs)
    except Exception:
        if len(pvs) == 1:
            return [None]
        h = len(pvs) // 2
        return ask(pvs[:h]) + ask(pvs[h:])


def division_rivals():
    """Клубы нашего дивизиона — из таблицы (data/state.json)."""
    try:
        rows = json.load(open(HERE.parent / "data" / "state.json", encoding="utf-8"))["table"]["rows"]
        return {r["club"] for r in rows}
    except (OSError, ValueError, KeyError):
        return set()


def find():
    gd, sq = R.squad()
    ours = {p["ptr"] for p in sq}
    full = [{**p, "condition": 100.0, "sharp": 100.0, "injured": False} for p in sq]
    xi, _ = R.pick_442(full)
    have = {}
    for i, p in enumerate(xi):
        r = R.SLOTS_442[i]
        have[r] = min(have.get(r, 99), p["scores_ca"][r])
    low, pool = min(p["ca"] for p in xi), []
    # 20.12.2026 (пользователь): квота 8 подготовленных в Беларуси — пока их
    # не хватает (home_gap), берём и тех, кто основу не усиливает, но сильнее 25-го в заявке (bar); раньше фильтр «CA ≥ слабейший
    # в XI + 5 и прирост ≥ 0,8» их отсекал — за окно 0 кандидатов
    try:
        import squad_register as SQ
        gap, bar = SQ.home_gap()[0], SQ.quota_bar()      # 20.12.2026: полезный на подмену, а не «для галочки»; вместо юниоров — чуть ниже ротации
    except Exception:
        gap, bar = 0, 99
    floor = min(low + 5, int(bar * 10) - 10) if gap else low + 5
    for pv, (_, ca, _, t, _) in SC.of_nation(R.HOME_NATION):
        if pv in ours or not floor <= ca <= 200:
            continue
        try:
            if M.rtti(t) == ".?AVTEAM@@":
                pool.append((pv, ca, t))
        except Exception:
            continue
    out, rivals, squads = [], division_rivals(), {}
    for pv, ca, t in pool:
        try:
            # 17.03–02.04.2006, шесть отказов в аренде: «to a divisional rival» и «due to his first-team commitments» → помечаем; купить таких можно
            if t not in squads:
                squads[t] = sorted((struct.unpack("<h", M.mem(q + 0x14, 2))[0] for q in M.team_players(t)), reverse=True)
            stays = M.fm_string(M.u32(t + 0x38) + 0x30) in rivals or len(squads[t]) >= 14 and ca >= squads[t][13]
            p = R.ES.read_player(pv, gd)
            p["ca"], p["pa"] = ca, struct.unpack("<h", M.mem(pv + 0x16, 2))[0]
            s = {r: R.ca_score(p, r) for r in R.ROLE_POS}
            p.update(nation=R.HOME_NATION, scores_ca=s, scores=dict(s), best=max(s.values()), best_role=max(s, key=s.get))
            gain, role = max((round(s[r] - have[r], 1), r) for r in have)
            quota = bool(gap) and max(s.values()) >= bar
            if gain < 0.8 and not quota:
                continue
            st = R.season_stats(pv) or {}
            out.append({"no_loan": stays, "name": p["name"], "uid": struct.unpack("<i", M.mem(pv + 0xEC, 4))[0], "age": p["age"], "ca": ca, "pa": p["pa"], "role": role, "gain": gain,
                        "team_gain": W.team_gain(sq, p), "club": M.fm_string(M.u32(t + 0x38) + 0x30), "games": (st.get("league") or {}).get("games") or 0, "_pv": pv,
                        "quota": quota and gain < 0.8, "strength": round(max(s.values()), 2)})
        except Exception:
            continue
    for c, i in zip(out, ask([c["_pv"] for c in out]) if out else []):
        c["interest"] = i
    for c in out:
        c.pop("_pv")
    out.sort(key=lambda c: (-(c["interest"] is not None and c["interest"] >= W.MIN_INTEREST), -(c["team_gain"] or 0)))
    res = {"date": gd, "seen": len(pool), "list": out}
    __import__("safe_json").dump(res, OUT)
    return res


SENT = HERE.parent / "data" / "loans_sent.json"
MAX_LOANS, WAIT_DAYS, AGAIN = 4, 12, 90          # «no more than 4 domestic loan players»; ждём ответа; когда спрашивать отказавших снова
MONTHS = "12 Months"


def pick(n, sq, pool):
    """Лучшие n вместе, а не поодиночке: после каждого взятого прирост остальных считается заново (двух нападающих на одно место не берём)."""
    chosen, team = [], list(sq)
    pool = list(pool)
    for _ in range(n):
        best = None
        for p in pool:
            g = W.team_gain(team, p)
            if best is None or g > best[0]:
                best = (g, p)
        if not best or best[0] < 0.8:
            break
        chosen.append((best[0], best[1]))
        team.append(best[1])
        pool.remove(best[1])
    return chosen


def short_roles(sq, gd):
    """Где мало здоровых: {роль: сила лучшего запасного}. 29.07.2006: нападающих двое на поле и ни одного на лавке (Чудук травмирован
    до 02.09) — прибавка к основе у запасного нулевая, и аренда его не искала."""
    import datetime
    import reserves as V
    import squad_plan as S
    soon = str(datetime.date.fromisoformat(gd) + datetime.timedelta(days=14))
    up = [p for p in sq if (not p["injured"] or (p.get("out_until") or "9") <= soon) and (p["age"] or 0) >= R.MIN_AGE]
    out = {}
    for r, n in V.HEALTHY.items():
        mine = sorted((p["scores_ca"][r] for p in up if R.familiarity(p["position_raw"], r) >= S.NATIVE), reverse=True)
        if r != "GK" and len(mine) < n and n > 1:
            out[r] = mine[-1] if mine else 0
    return out


def bench(sq, gd, skip=()):
    """Запасные на короткие позиции: белорусы, не игроки основы своих клубов, не соперники по лиге, сами согласны на аренду. → список, лучшие первыми."""
    import squad_plan as S
    need = short_roles(sq, gd)
    if not need:
        return []
    rivals, squads, out, ours = division_rivals(), {}, [], {p["ptr"] for p in sq}
    for pv, (uid, ca, _, t, _) in SC.of_nation(R.HOME_NATION):
        if pv in ours or not 45 <= ca <= 110:
            continue
        try:
            if M.rtti(t) != ".?AVTEAM@@" or str(uid) in skip:
                continue
            p = R.ES.read_player(pv, gd)
            role = next((r for r in need if R.familiarity(p["position_raw"], r) >= S.NATIVE), None)
            if not role or (p["age"] or 0) < R.MIN_AGE:
                continue
            if t not in squads:
                squads[t] = sorted((struct.unpack("<h", M.mem(q + 0x14, 2))[0] for q in M.team_players(t)), reverse=True)
            if M.fm_string(M.u32(t + 0x38) + 0x30) in rivals or len(squads[t]) >= 14 and ca >= squads[t][13]:
                continue
            out.append({"name": p["name"], "uid": struct.unpack("<i", M.mem(pv + 0xEC, 4))[0], "age": p["age"], "ca": ca, "pa": struct.unpack("<h", M.mem(pv + 0x16, 2))[0],
                        "role": role, "club": M.fm_string(M.u32(t + 0x38) + 0x30), "_pv": pv})
        except Exception:
            continue
    for c, i in zip(out, ask([c["_pv"] for c in out]) if out else []):
        c["interest"] = i
        c.pop("_pv")
    yes = [c for c in out if c.get("interest") is not None and c["interest"] >= W.MIN_INTEREST]
    return sorted(yes, key=lambda c: -(c["ca"] + min(60, c["pa"] - c["ca"]) / 12))      # почти равны — тот, кто ещё вырастет


def abroad(sq, gd, skip=(), top=40):
    """Аренда со всего мира (07.02.2007): потолок зарплат полон, белорусы нашего уровня в аренду не хотят, а легионеров не ограничивают.
    Кто усилит основу, сам согласен на аренду и имеет клуб. → [{uid, name, role, ca, pa, team_gain, interest}] — лучшие первыми."""
    import market as K
    _, holes = K.weak()
    need = {role: us for role, _, us, _, _ in holes}
    if not need:
        return []
    free, mine, pool = set(SC.free_agents()), {p["ptr"] for p in sq}, []
    low = min(need.values()) * 10
    rolls = {}

    def spare_there(pv, ca, t):
        """Не нужен ли он своему клубу: в нём не меньше FIRST сильнейших выше него. 24.08.2007: за полгода 27 просьб — ни одного согласия, просили первых-четвёртых
        по силе (Ларин — лучший из 24, Байжанов — лучший из 26)."""
        if t not in rolls:
            rolls[t] = [struct.unpack("<h", M.mem(q + 0x14, 2))[0] for q in M.team_players(t)]
        return sum(x > ca for x in rolls[t]) >= FIRST
    for pv, (uid, ca, pa, t, n) in SC.index().items():
        if pv in mine or pv in free or ca < low + 8 or str(uid) in skip or not SC.plays(pv, need) or not W.sane(pv):
            continue
        try:
            p = R.ES.read_player(pv, gd)
            if not t or M.rtti(t) != ".?AVTEAM@@":    # клуба нет — арендовать не у кого (Перес, Пинто: открывали профиль и не находили «Make An Offer»)
                continue
            if not spare_there(pv, ca, t):
                continue
            if not 17 <= (p.get("age") or 99) <= 31 or not __import__("info_box").allowed(p.get("age"), M.fm_string(n + 0x20)):
                continue
            p.update(ca=ca, pa=pa)
            hit = [(round(R.ca_score(p, r) - need[r], 1), r) for r in need if R.familiarity(p["position_raw"], r) >= 0.9]
            if hit and max(hit)[0] >= 0.9:
                pool.append((pv, p, max(hit), n))
        except Exception:
            continue
    marks = []
    for k in range(0, len(pool), 200):
        marks += ask([x[0] for x in pool[k:k + 200]])
    out = []
    for (pv, p, (g, role), n), i in zip(pool, marks):
        if i is not None and i >= W.MIN_INTEREST:
            s = {r: R.ca_score(p, r) for r in R.ROLE_POS}
            p.update(scores_ca=s, scores=dict(s), best=max(s.values()), best_role=max(s, key=s.get), nation=M.fm_string(n + 0x20))
            out.append({"uid": struct.unpack("<i", M.mem(pv + 0xEC, 4))[0], "name": p["name"], "age": p["age"], "nation": p["nation"], "role": role, "ca": p["ca"], "pa": p["pa"],
                        "gain": g, "interest": i, "_p": p})
    out.sort(key=lambda c: -c["gain"])
    for c in out[:top]:
        c["team_gain"] = W.team_gain(sq, c["_p"])
    for c in out:
        c.pop("_p")
    return sorted([c for c in out[:top] if c["team_gain"] >= 0.8], key=lambda c: -c["team_gain"])


def players(names_uid, gd):
    """Полные карточки кандидатов для расчёта состава."""
    out = []
    for pv, (u, *_) in SC.index().items():
        if u in names_uid:
            p = R.ES.read_player(pv, gd)
            p["ca"], p["pa"] = struct.unpack("<hh", M.mem(pv + 0x14, 4))
            s = {r: R.ca_score(p, r) for r in R.ROLE_POS}
            p.update(nation=R.HOME_NATION, scores_ca=s, scores=dict(s), best=max(s.values()), best_role=max(s, key=s.get), uid=u)
            out.append(p)
    return out


def offer(uid, send=False, why=""):
    """Профиль → Make An Offer → Loan, 12 месяцев, доля зарплаты — наибольшая, что укладывается в лимит совета → Make Offer."""
    import re
    import time
    import fmapi
    import fmui as U
    import transfer_offer as T
    U.open_person(uid)
    time.sleep(0.3)
    if not U.person_action("Make An Offer"):
        return {"error": "Make An Offer отклонено"}
    U.wait(lambda: T._screen() and T.texts(), 5, settle=0.3)
    if not T._screen():
        said = __import__("info_box").close()
        return {"error": said or f"экран предложения не открылся: {U.screen_root()[0]}"}

    def menu(has):
        b = [x for x in U.buttons(["POPUP_BUTTON"]) if x["abs"] != (0, 0) and any(t == has for t, _, _ in U.popup_items(x["addr"]))]
        return b[0]["addr"] if b else None
    U.choose(menu("Loan"), "Loan")
    time.sleep(1.2)
    U.choose(menu(MONTHS), MONTHS)
    time.sleep(0.8)
    tx = " ".join(T.texts())
    wage = re.search(r"on a \$([\d,]+) per month contract", tx)
    cap = re.search(r"offer wages up to \$([\d,]+) p/m", tx)
    loans = re.search(r"no more than (\d+) domestic loan players\. \(Currently (\d+)\)", tx)
    wage, cap = (int(m[1].replace(",", "")) if m else None for m in (wage, cap))
    pct = min(100, cap * 100 // wage // 10 * 10) if wage and cap else 0
    import transfer_list as TL
    import transfers as TR
    if TL.poor() and wage:                            # небогатый клуб: платим не больше, чем свободно под потолком; остальное — его клуб
        sent = json.load(open(TR.SENT, encoding="utf-8")) if TR.SENT.exists() else {}
        pct = min(pct, max(0, round(TR.open_room(sent))) * 100 // wage // 10 * 10)
    if pct:
        U.choose(menu("10%"), f"{pct}%")
        time.sleep(0.8)
    tx = " ".join(T.texts())
    pay = re.search(r"Baranovichi will pay ([^.]*?wages)", tx)
    res = {"wage": wage, "cap": cap, "pct": pct, "pay_usd": round((wage or 0) * pct / 100), "loans": loans and (int(loans[2]), int(loans[1])),
           "line": pay and pay[0], "type": M.mem(T._screen() + T.MODE_OFF, 1)[0], "sent": False}
    if not send or res["type"] != 3 or (pct == 0 and wage):     # 23.12.2026: аренда без оплаты зарплаты — всегда отказ, не отправляем
        U.open_menu_link("Manager", "Baranovichi Tactics")
        return res | ({"error": "платим 0% зарплаты — клуб откажет"} if send and pct == 0 and wage else {})
    m = U.modal_menu_of("Make Offer") or U.modal_menu_of("Make New Offer")
    if not m:
        return {**res, "error": "нет пункта Make Offer"}
    if not U.confirm_screen("TRANSFER_OFFER_SCREEN", "Make Offer" if U.modal_menu_of("Make Offer") else "Make New Offer"):
        return {**res, "error": "Make Offer не принят"}
    U.wait(lambda: "TRANSFER_REASON_DIALOG" in U.current_dialogs(), 5, settle=0.3)
    yes = [b for b in U.buttons(["ACTION_BUTTON"]) if b["abs"] != (0, 0) and b.get("text") == "Yes"]
    if U.screen_root()[0] != "TRANSFER_REASON_DIALOG" or len(yes) != 1:
        return {**res, "error": f"окна подтверждения нет: {U.screen_root()[0]}"}
    U.press_addr(yes[0]["addr"], "Предложение аренды: Yes")
    U.wait(lambda: not U.current_dialogs(), 5, settle=0.3)
    if U.current_dialogs():
        return {**res, "error": f"окно осталось: {U.current_dialogs()}"}
    res["sent"] = True
    fmapi.log({"type": "decision", "text": why, "detail": f"аренда {MONTHS}, платим {pct}% зарплаты (${res['pay_usd']}/мес)"})
    return res


HOLE_TRIES = 3
FIRST = 11                   # столько в клубе сильнее него — тогда он не основа и не первый запасной
MAX_ABROAD, PER_ROLE = 4, {"DC": 2, "MC": 2, "FC": 2}      # «no more than 4 domestic loan players» — иностранных аренд правило не считает


ENOUGH_NO, REST = 20, 365


def hopeless(sent, ours, gd):
    """Издалека нам не дают: ENOUGH_NO отказов и ни одного приехавшего → не просим REST дней после последней просьбы. 25.01.2008: 35 просьб, 24 ответа — все отказ, по 7–25 с каждая."""
    import datetime
    far = [v for v in sent.values() if v.get("abroad")]
    no = [v for v in far if "отказал" in str(v.get("over") or "")]
    if any(v["name"] in ours for v in far) or len(no) < ENOUGH_NO:
        return False
    return 0 <= (datetime.date.fromisoformat(gd) - datetime.date.fromisoformat(max(v["date"] for v in far))).days < REST


def run_abroad(sq, gd, sent, asked, send=True):
    """До MAX_ABROAD иностранцев в аренду; зарплату платит их клуб, пока у нас нет места под потолком. → имена, кому ушли предложения"""
    import datetime
    import fmapi
    import collections
    ours = {p["name"] for p in R.squad(reserves=True)[1]}
    if hopeless(sent, ours, gd):
        return []
    age = lambda v: (datetime.date.fromisoformat(gd) - datetime.date.fromisoformat(v["date"])).days
    mine = [v for v in sent.values() if v.get("abroad") and v.get("sent")]
    busy = [v for v in mine if v["name"] in ours or not v.get("over") and 0 <= age(v) < WAIT_DAYS]
    roles, left, done, tries = collections.Counter(v.get("role") for v in busy), MAX_ABROAD - len(busy), [], 0
    # 29.07.2007: справа и в центре пусто, а звали по одному на позицию и ждали неделю — клубы чаще отказывают. На пустую позицию зовём сразу троих, сверх обычного предела
    try:
        empty = set(__import__("transfers").hole_roles())
    except Exception:
        empty = set()
    came = {v.get("role") for v in mine if v["name"] in ours and 0 <= age(v) < 60}
    empty -= came
    cap = lambda role: HOLE_TRIES if role in empty else PER_ROLE.get(role, 1)
    left = max(left, sum(max(0, HOLE_TRIES - roles[x]) for x in empty))
    if left <= 0:
        return []
    for c in sorted(abroad(sq, gd, asked), key=lambda c: c["role"] not in empty):      # пустые позиции первыми, внутри порядок прежний
        if len(done) >= left or tries >= 8 + 4 * len(empty):
            break
        if roles[c["role"]] >= cap(c["role"]) or c["role"] not in empty and MAX_ABROAD - len(busy) <= 0:
            continue
        tries += 1
        why = f"Аренда издалека: {c['role']} {c['name']} ({c['age']}, {c['nation']}) — уровень {c['ca']}, потолок {c['pa']}, основа +{c['team_gain']}"
        try:
            o = offer(c["uid"], send=send, why=why) if send else {"dry": True}
        except (LookupError, RuntimeError) as e:          # клуба нет (свободный) или профиль не открылся
            o = {"error": f"{type(e).__name__}: {e}"[:120]}
        if not send:
            print(why)
            done.append(c["name"])
            roles[c["role"]] += 1
            continue
        sent[str(c["uid"])] = {"name": c["name"], "date": gd, "gain": c["team_gain"], "abroad": True, "role": c["role"], **{k: o.get(k) for k in ("sent", "pct", "pay_usd", "error")}}
        __import__("safe_json").dump(sent, SENT)
        if o.get("sent"):
            done.append(c["name"])
            roles[c["role"]] += 1
        else:
            fmapi.log({"type": "review", "text": f"Аренда {c['name']}: предложение не ушло", "detail": str(o.get("error"))[:150]})
    return done


MIN_PAY = 100                 # $ в месяц: меньше — оплатить хоть 10% зарплаты арендованного не выйдет
_QUIET = {}


def run(send=True):
    """Занять свободные места аренды лучшей четвёркой (окно: январь–март, июль–август)."""
    import datetime
    import fmapi
    import transfers
    rich = transfers.wealth() > 1.5 and not __import__("transfer_list").poor()                   # деньги есть — покупаем, а не берём в аренду тридцатилетних
    r_date = R.ES.fm_date_to_iso(M.u32(R.ES.CURRENT_DATE))
    today = datetime.date.fromisoformat(r_date)
    if not __import__("search_window").market_open(today):
        return []
    sent = json.load(open(SENT, encoding="utf-8")) if SENT.exists() else {}
    # 23.12.2026 (пользователь): в новой карьере 25 просьб об аренде с оплатой 0% зарплаты — 25 отказов (12, 13, 20.03.2006);
    # в прошлой карьере при 0% — ни одного приехавшего. Платить нечем (свободно меньше MIN_PAY) — аренду не просим, ждём места в зарплатах
    if __import__("transfer_list").poor():
        room = __import__("transfers").open_room(json.load(open(__import__("transfers").SENT, encoding="utf-8")) if __import__("transfers").SENT.exists() else {})
        if room < MIN_PAY:
            if _QUIET.get("d") is None or (today - _QUIET["d"]).days >= 7:
                _QUIET["d"] = today
                fmapi.log({"type": "review", "text": "Аренда: не просим — платить нечем", "detail": f"свободно в зарплатах ${round(room):,}; при оплате 0% клубы отказывают (25 из 25 в марте 2006)"})
            return []
    _, sq = R.squad()
    import contracts as C
    now = sum(v.get("kind") == "LOAN_CONTRACT" for v in C.read_memory().values())
    ours = {p["name"] for p in sq}
    age = lambda v: (today - datetime.date.fromisoformat(v["date"])).days
    waiting = {u for u, v in sent.items() if v.get("sent") and v["name"] not in ours and 0 <= age(v) < WAIT_DAYS}
    asked = {u for u, v in sent.items() if 0 <= age(v) < AGAIN}
    if rich:                                          # 10.12.2009: купить некого — согласны 0 из 143 (репутация), а в аренду из-за границы уже идут
        return run_abroad(sq, r_date, sent, asked, send)      # (MC 131 и 134 при наших 120). Только усиление основы от +0,8
    far = run_abroad(sq, r_date, sent, asked, send) if transfers.wealth() <= 1.5 or __import__("transfer_list").poor() else []
    if MAX_LOANS - now - len(waiting) <= 0:           # мест нет — весь мир не перебираем
        return far
    r = find()
    ok = {c["uid"]: c for c in r["list"] if c["interest"] is not None and c["interest"] >= W.MIN_INTEREST and str(c["uid"]) not in asked
          and c["games"] <= 10 and not c["no_loan"]}                                   # 14.01: все четыре клуба отказали — игроки основы (24–34 матча) в аренду не идут
    free = MAX_LOANS - now - len(waiting)
    if free <= 0:
        return far
    top = sorted(ok, key=lambda u: -(ok[u]["team_gain"] or 0))[:40]
    have = players({int(u) for u in waiting}, r["date"])           # кого уже позвали, в составе считаем своими
    done = []
    for g, p in pick(free, sq + have, players(set(top), r["date"])):
        c = ok[p["uid"]]
        why = f"Аренда: {c['role']} {c['name']} ({c['age']}, {c['club']}) — уровень {c['ca']}, потолок {c['pa']}, основа +{g}"
        o = offer(p["uid"], send=send, why=why) if send else {"dry": True}
        print(why, o)
        if send:
            sent[str(p["uid"])] = {"name": c["name"], "date": r["date"], "gain": g, **{k: o.get(k) for k in ("sent", "pct", "pay_usd", "error")}}
            __import__("safe_json").dump(sent, SENT)
        done.append(c["name"])
    waits = {v.get("bench") for v in sent.values() if v.get("sent") and 0 <= age(v) < WAIT_DAYS and v["name"] not in ours}
    if len(done) < free:                              # место под аренду осталось — запасной туда, где мало здоровых
        for c in [x for x in bench(sq, r["date"], asked) if x["role"] not in waits][:1]:
            why = f"Аренда в запас: {c['role']} {c['name']} ({c['age']}, {c['club']}) — уровень {c['ca']}, потолок {c['pa']}: здоровых на позиции мало"
            o = offer(c["uid"], send=send, why=why) if send else {"dry": True}
            print(why, o)
            if send:
                sent[str(c["uid"])] = {"name": c["name"], "date": r["date"], "gain": 0, "bench": c["role"], **{k: o.get(k) for k in ("sent", "pct", "pay_usd", "error")}}
                __import__("safe_json").dump(sent, SENT)
            done.append(c["name"])
    done += far
    if not done:
        fmapi.log({"type": "review", "text": "Аренда: подходящих белорусов нет", "detail": f"свободных мест {free}"})
    return done


if __name__ == "__main__" and sys.argv[1:2] in (["plan"], ["run"]):
    sys.stdout.reconfigure(encoding="utf-8")
    print(run(send=sys.argv[1] == "run"))
elif __name__ == "__main__" and sys.argv[1:2] == ["offer"]:
    sys.stdout.reconfigure(encoding="utf-8")
    print(offer(int(sys.argv[2]), send="--send" in sys.argv))
elif __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    r = find()
    yes = [c for c in r["list"] if c["interest"] is not None and c["interest"] >= W.MIN_INTEREST]
    print(r["date"], "белорусов сильнее наших:", r["seen"], "подходят:", len(r["list"]), "согласны на аренду:", len(yes))
    for c in r["list"][:30]:
        print(f"{c['name']:24}{c['age']:3} CA {c['ca']:3} PA {c['pa']:3} {c['role']:3} +{c['gain']} команде +{c['team_gain']} {c['club']:20} игр {c['games']:3} интерес {c['interest']}")
