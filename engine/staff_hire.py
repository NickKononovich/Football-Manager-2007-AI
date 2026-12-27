"""Найм персонала (тренеры) — детерминированно, без ИИ.

  python -I staff_hire.py terms <uid> [uid...]   — условия по каждой роли (интерес, лимит зарплаты, лимит штата),
                                                   ничего не предлагает → data/staff_hire.json
  python -I staff_hire.py scan [N]               — интерес к роли Coach у первых N кандидатов staff_scout
  python -I staff_hire.py hire <uid> [зарп_ед] [лимит_ед] [роль] — мод M3: поднять лимит, Full Time, 2.5 г., отправить

Как (найдено 14.12.2026):
  профиль — fmui.open_person(uid) (uid персонала = «рабочая часть» +0x4C, указатель таблицы +0x15C);
  окно контракта — signing.open_offer() (прямой вызов конструктора, персона берётся из PERSON_ACTIONS профиля);
  роль — список 'jobc' (Assistant Manager 20, Coach 2, Fitness Coach 26, First Team Coach 54, Youth Coach 48, Scout 14);
  тип — 'conc' (Full/Part Time); верхний текст: интерес к роли + лимит зарплаты совета; ниже — пункты совета
  («shouldn't have more than one coach», «You currently have one general coach»), запас бюджета зарплат.
"""
import json
import re
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "fmhook"))
import fmui as U  # noqa: E402
import signing as S  # noqa: E402

DATA = HERE.parent / "data"
ROLES = ["Coach", "First Team Coach", "Fitness Coach", "Youth Coach", "Assistant Manager"]


def _read(root=None):
    txt = [t[3] for t in U.screen_texts(("TEXT",), root) if 100 < t[0] < 700 and t[1] > 170 and t[0] not in (163, 405)]
    top = txt[0] if txt else ""
    rest = " ".join(txt[1:])
    lim = re.search(r"wages up to \$(\d[\d,]*(?:\.\d+)?[KM]?)", top)
    room = re.search(r"\$(\d[\d,]*(?:\.\d+)?[KM]?) p/m (under|over) your overall wage budget", rest)
    board_max = re.search(r"shouldn't have more than (\w+) (\w+)", rest)
    return {"interested": not any(k in top for k in ("no interest", "not interested", "no desire")),
            "wage_limit": S.money(lim[1]) if lim else None,
            "budget_room": (S.money(room[1]) * (1 if room[2] == "under" else -1)) if room else None,
            "board_max": f"{board_max[1]} {board_max[2]}" if board_max else None,
            "top": top[:220], "notes": rest[:900]}


def terms(uid, roles=None):
    """Условия по ролям для персонала uid; окно закрывается без предложения."""
    U.open_person(uid)
    name = next((t[3] for t in U.screen_texts(("TEXT",)) if t[0] < 40 and len(t[3]) > 3), str(uid))
    if not S.open_offer():
        return {"uid": uid, "name": name, "error": "окно контракта не открылось"}
    out = {"uid": uid, "name": name, "roles": {}}
    for role in roles or ROLES:
        cur = [b for b in U.buttons(["POPUP_BUTTON"]) if b.get("text") in ROLES + ["Scout", "Physio", "Goalkeeping Coach"] and b["abs"] != (0, 0)]
        if not cur:
            break
        if cur[0].get("text") != role:
            U.choose(cur[0]["addr"], role)
            time.sleep(0.8)
        out["roles"][role] = _read()
    S._back()
    return out


import struct  # noqa: E402
import fmmem as M  # noqa: E402

LIMIT_FIELD = {"Coach": 0x1370, "First Team Coach": 0x1370, "Fitness Coach": 0x1370, "Youth Coach": 0x1370,
               "Assistant Manager": 0x136C}       # лимит зарплаты совета в окне (ед. ≈ £/нед, 1 ед. ≈ $7.5/мес)
WAGE_FIELD = 0x12B0                               # текущая зарплата предложения (так пишет обработчик 'setw' 0x4E5550)
REFRESH_VT = 0x194                                 # виртуальный метод окна «пересчитать» (0x4DA660), затем 0x4DF140


def _window():
    return [o for o in M.objects("CONTRACT_OFFER_SCREEN")[0]
            if M.rtti(o) == ".?AVCONTRACT_OFFER_SCREEN@@" and U._live_widget(o)][-1]


def _role_button():
    return [b for b in U.buttons(["POPUP_BUTTON"]) if b.get("text") in ROLES + ["Scout", "Physio", "Goalkeeping Coach"] and b["abs"] != (0, 0)][0]


LENGTH_FIELD = 0x12B8     # байт срока ('lenc'): проверено 14.12 — 2→Nov 2006 (полгода), 4→Nov 2007, 8→Nov 2008;
                          # 1/3/5 окно сбрасывает в 2, 6/10 → «Jan 1900» (недопустимо)
REBUILD = (0x4E0C60, 0x4DF140, 0x4E4690)   # пересборка виджетов окна


def set_length(w, code):
    for _ in range(2):                         # после первой пересборки окно иногда отстаёт на шаг
        M.write(w + LENGTH_FIELD, bytes([code]))
        M.get("/call", fn=hex(M.u32(M.u32(w) + REFRESH_VT)), this=hex(w), args="")
        for fn in REBUILD:
            M.get("/call", fn=hex(fn), this=hex(w), args="")
        time.sleep(0.8)
    return M.mem(w + LENGTH_FIELD, 1)[0]


ALLOW_PART_TIME = False


def _wanted_type():
    """Какой контракт просит сам («wants a part-time contract worth …»). 23.09: всегда ставили Full Time → Дзаферович отказал:
    «basic wage unacceptable and would prefer signing a part-time deal» (за полный просят больше, а тренеру тип безразличен)."""
    if not ALLOW_PART_TIME:                            # пользователь 23.09 против частичных контрактов тренерам
        return "Full Time"
    return "Part Time" if "part-time contract" in _read()["top"].lower() else "Full Time"


def full_wage(want, top, limit):
    """Зарплата полного контракта, $/мес: формула игры — wage_rule.py (25.09, сверена с 14 прошлыми ответами)."""
    import wage_rule
    if wage_rule.wants_part(top):
        return min(limit, wage_rule.full_time(want))
    return min(limit, max(round(want * 1.08), want + 10))


def set_type(kind):
    b = [b for b in U.buttons(["POPUP_BUTTON"]) if b.get("text") in ("Part Time", "Full Time") and b["abs"] != (0, 0)]
    if b and b[0]["text"] != kind:
        U.choose(b[0]["addr"], kind)
        time.sleep(0.8)


def set_wage(w, units):
    M.write(w + WAGE_FIELD, struct.pack("<i", int(units)))
    M.get("/call", fn=hex(M.u32(M.u32(w) + REFRESH_VT)), this=hex(w), args="")
    M.get("/call", fn="0x4df140", this=hex(w), args="")


NEGO = DATA / "negotiations.json"
MAX_ROUNDS = 3            # 23.05.2012: пределы $1 000 зарплаты и $3 000 отступных сняты — на тренеров своих лимитов нет (19.12.2026), только предел совета и счёт


def _today():
    import export_state as E
    return E.fm_date_to_iso(M.u32(E.CURRENT_DATE))


def negotiate():
    """Открытое письмо «… rejects contract» с кнопкой Negotiate (игра ждёт ответа, Continue не двигает дату) → окно с новым запросом →
    тип, который он просит, и запрос +10 % за каждый раунд, в пределах лимита. → имя или None (ответить нечем)."""
    b = [b for b in U.buttons(["ACTION_BUTTON"]) if b.get("text") == "Negotiate" and b["abs"] != (0, 0)]
    if U.screen_root()[0] != "NEWS_SCREEN" or not b:
        return None
    letter = " ".join(t[3] for t in U.screen_texts(("TEXT",)) if "rejected the contract" in t[3] or "negotiations" in t[3])
    name = letter.split(" has rejected")[0] if " has rejected" in letter else "?"
    day = _today()
    book = json.load(open(NEGO, encoding="utf-8")) if NEGO.exists() else {}
    wf = DATA / "willing_sent.json"                   # от кого сами отказались (лишние в двадцатке) — не торгуемся
    drop = {v.get("full_name", v["name"]) for v in json.load(open(wf, encoding="utf-8")).values() if v.get("cancel")} if wf.exists() else set()
    # 20.12.2026: «одно письмо — один ответ в день» держало игру: письмо без ответа не даёт дате смениться (Эрнандес 30.12.2013).
    # Ответили — кнопки Negotiate больше нет, так что повтор возможен только для неотвеченного письма
    U.press_addr(b[0]["addr"])
    if not S.wait(lambda: U.shown_screen()[0] == "CONTRACT_OFFER_SCREEN" and len(_read()["top"]) > 40, 5):
        return None
    return counter(letter, stop=name in drop)         # от кого сами отказались — сразу отзываем (иначе письмо держит игру)


def counter(letter="", stop=False):
    """Ответ в уже открытом окне переговоров."""
    v = _read()
    who = re.match(r"(.+?) (?:wants|is requesting|is demanding|would like)", v["top"])
    ask = re.search(r"\$(\d[\d,]*(?:\.\d+)?[KM]?) per month", v["top"])
    comp = re.search(r"compensated with \$(\d[\d,]*(?:\.\d+)?[KM]?)", v["notes"])
    book = json.load(open(NEGO, encoding="utf-8")) if NEGO.exists() else {}
    # 24.12.2026 (20.02.2014): «Boris Kostic's agent has announced…» — отвечал агент, имя не прочли, и скрипт сам отозвал предложение лучшему
    # усилению года при запросе $55 000 и пределе $175 000. Имя берём и из письма; без имени торгуемся всё равно — отзываем только из-за цены
    from_letter = re.match(r"(.+?)(?:['’]s agent)? has ", letter or "")
    name = re.sub(r"['’]s agent.*", "", who[1]) if who else from_letter[1] if from_letter else "?"
    n = book.get(name, {}).get("rounds", 0) + 1
    want, comp = S.money(ask[1]) if ask else None, S.money(comp[1]) if comp else 0
    staff = "for this employee" in v["top"]
    top = v["wage_limit"] or 0
    deal = None
    if not staff:
        try:                                          # новичку — не выше того, что он для нас стоит
            import transfers as T
            deal = T.bargain(letter, v["top"])
            if deal and deal[2]:
                top = min(top, deal[2])
        except Exception as e:
            S.fmapi.log({"type": "alert", "text": f"Торг: цена игрока не посчитана — {name}", "detail": repr(e)[:150]})
    book[name] = {"day": _today(), "rounds": n, "want": want, "comp": comp, "letter": letter[:300]}
    __import__("safe_json").dump(book, NEGO)
    if stop or not want or want > top or n > MAX_ROUNDS or (staff and comp > __import__("transfers").budget_usd()[0]):
        # 20.12.2026: Эрнандес (30.12.2013) просил $15 750 при пределе $11 250 — окно закрывали «назад», а письмо «… rejects contract»
        # оставалось без ответа: Continue не двигал дату, Next Response ×52. Прекращаем — значит отзываем предложение в этом же окне
        withdrawn = False
        try:
            withdrawn = bool(U.confirm_screen("CONTRACT_OFFER_SCREEN", "Withdraw Offer"))
            time.sleep(1.2)
            yes = [x for x in U.buttons(["ACTION_BUTTON"]) if x["abs"] != (0, 0) and x.get("text") == "Yes"]
            if U.current_dialogs() and len(yes) == 1:
                U.press_addr(yes[0]["addr"], None, f"Withdraw Offer: {name} — Yes")
                time.sleep(1)
        except Exception:
            withdrawn = False
        if not withdrawn:
            S._back()
        if withdrawn and deal and want:               # отозвали мы, а не игрок: потолок вырастет — рынок позовёт снова (market._cap_now_covers)
            sent = json.load(open(T.SENT, encoding="utf-8"))
            if deal[0] in sent:
                sent[deal[0]]["over"] = f"дорого: просит ${want:,} в месяц, для нас он стоит до ${top:,}"
                T.save_sent(sent)
        S.fmapi.log({"type": "review", "text": f"Переговоры прекращены: {name}" + (", предложение отозвано" if withdrawn else ""),
                     "detail": f"просит ${want}, лимит ${top}, отступные ${comp}, раунд {n}"})
        return None
    w, usd = _window(), min(top, max(round(want * (1 + 0.1 * n)), want + 10))
    if _wanted_type() == "Full Time" and "part-time contract" in v["top"].lower():
        usd = min(top, round(full_wage(want, v["top"], top) * (1 + 0.3 * n)))        # просит частичный, предлагаем полный
    set_type(_wanted_type())
    set_wage(w, round(usd / USD_PER_UNIT))
    # 23.12.2026 (сорванное: Агиус 13.07.2017 — «He thinks the length of contract stinks», два раунда подняли только зарплату): срок —
    # тот, что он просит в окне («… until <дата> <год>»), ближайший из кодов окна
    yr = re.search(r"until \w+ (?P<d>\d+)\w* (?P<m>\w+) (?P<y>\d{4})", v["top"])
    if yr:
        try:
            import contracts as _C
            import datetime as _D
            # 08.05.2012: Голубович просил до ноября 2014-го; по одним годам 2 — поровну до 1,5 и 2,5, взяли 1,5 → прежний ноябрь 2013-го за бо́льшую зарплату
            left = (_D.datetime.strptime(f"{yr['d']} {yr['m']} {yr['y']}", "%d %B %Y").date() - _D.date.fromisoformat(_today())).days / 365.25
            yrs = min(_C.LENGTH_CODES, key=lambda k: abs(k - left))
            set_length(w, _C.LENGTH_CODES[yrs])
        except Exception:
            pass
    r = send_offer(f"Переговоры: {name} — {_wanted_type()}, ${usd}/мес (просит ${want}), раунд {n}" + (f", срок до {yr['y']}" if yr else ""))
    return None if r.get("error") else name


def prepare(uid, role="Coach", wage_units=None, limit_units=None, length_code=8):
    """Мод M3 (баг лимита совета на зарплату персонала): открыть окно контракта, роль, Full Time,
    поднять лимит (поле лимита + пересборка окна сменой роли), поставить зарплату. Ничего не отправляет.
    Найдено 14.12: запись лимита работает только до пересборки окна; зарплата — поле +0x12B0 + пересчёт."""
    U.open_person(uid)
    if not S.open_offer():
        return {"error": "окно контракта не открылось"}
    w = _window()
    other = "First Team Coach" if role != "First Team Coach" else "Coach"
    if limit_units:
        M.write(w + LIMIT_FIELD[role], struct.pack("<i", int(limit_units)))
        U.choose(_role_button()["addr"], other)
        time.sleep(0.8)
        M.write(w + LIMIT_FIELD[role], struct.pack("<i", int(limit_units)))
    if _role_button().get("text") != role:
        U.choose(_role_button()["addr"], role)
        time.sleep(0.8)
    set_type(_wanted_type())
    if wage_units:
        v = _read()
        if "part-time contract" in v["top"].lower() and _wanted_type() == "Full Time":       # цена в окне — за частичный
            ask = re.search(r"\$(\d[\d,]*(?:\.\d+)?[KM]?) per month", v["top"])
            wage_units = max(wage_units, round(full_wage(S.money(ask[1]), v["top"], v["wage_limit"] or 10 ** 9) / USD_PER_UNIT))
        set_wage(w, wage_units)
    if length_code:
        set_length(w, length_code)
    limit = int(M.get("/call", fn="0x4da2a0", this=hex(w), args="")["ret"], 16)
    return {"window": hex(w), "limit_units": limit, "wage_units": struct.unpack("<i", M.mem(w + WAGE_FIELD, 4))[0],
            "texts": _read()}


OFFER_HANDLER = 0x4E5550   # обработчик событий окна контракта (thiscall: окно, evid, props)


def send_offer(why):
    """Confirm Offer: прямой вызов обработчика окна с 'offr' (14.12: fmui.send_event на этом окне падает внутри для
    любых событий) → диалог «Offer contract to …?» → Yes (событие 'set ')."""
    w = _window()
    M.get("/call", fn=hex(OFFER_HANDLER), this=hex(w), args=f"{0x6f666672:#x},{U._empty_props():#x}")
    U.wait(lambda: "YES_NO_DIALOG" in U.current_dialogs() and any(b.get("text") == "Yes" for b in U.buttons(["ACTION_BUTTON"])), 5, settle=0.3)
    q = [t[3] for t in U.screen_texts(("TEXT",)) if "?" in t[3]][:1]
    if "YES_NO_DIALOG" not in U.current_dialogs():
        return {"error": "нет диалога подтверждения", "texts": _read()}
    y = [b for b in U.buttons(["ACTION_BUTTON"]) if b.get("text") == "Yes" and U.action_fields(b["addr"], span=0xF0)]
    U.press_addr(y[0]["addr"], None, "Yes: " + why)
    U.wait(lambda: "YES_NO_DIALOG" not in U.current_dialogs() and "CONTRACT_OFFER_SCREEN" not in U.current_screens(), 5, settle=0.4)
    S.fmapi.log({"type": "decision", "text": why, "detail": f"диалог: {q}"})
    return {"dialog": q, "screens": U.current_screens()[:2]}


def main(uids, roles=None):
    res = []
    for u in uids:
        try:
            res.append(terms(u, roles))
        except Exception as e:                     # профиль не открылся и т.п. — дальше по списку
            res.append({"uid": u, "name": str(u), "error": str(e)[:120]})
    __import__("safe_json").dump(res, DATA / "staff_hire.json")
    return res



# 15.12 (пользователь). Формула игры (0x5A2EE0): вклад = R·(0.5 + доля/200), в категорию — лучший тренер.
# 4 тренера × 2–3 категории (≈0.67–0.75 R) вместо 1 × 9 (0.56 R). Группы и атрибуты тренера (staff_scout):
COACH_GROUPS = [
    ("Тактика+Оборона", ["Tactical", "Defending"]),               # у нас 15 и 14 из 100 — первая дыра
    ("Атака+Удары+Владение", ["Attacking", "Technical"]),          # атака 1 из 100
    ("Физика+Выносливость+Стандарты", ["Fitness", "Technical"]),
    ("Вратари", ["Goalkeepers"]),
]
USD_PER_UNIT = 7.5


def coach_plan(max_coaches=4, check=6):
    """Кандидаты по группам (лучшие по атрибутам группы + Mental как общий множитель), интерес к роли Coach и лимит
    зарплаты — из окна контракта (terms). Зарплата предложения = min(лимит совета, лимит ключевого игрока)."""
    sc = json.load(open(DATA / "staff_scout.json", encoding="utf-8"))["candidates"]
    try:
        key_cap = max((c.get("wage_limit") or 0) for c in json.load(open(DATA / "signing.json", encoding="utf-8"))["checked"])
    except Exception:
        key_cap = 1700
    used, plan = set(), []
    for gname, attrs in COACH_GROUPS[:max_coaches]:
        # 15.12 (пользователь): СНГ/регион сговорчивее → сначала tier ≤ 1 (scout.NEAR/REGION), внутри — по атрибутам группы
        ranked = sorted((c for c in sc if c["uid"] not in used),
                        key=lambda c: (c.get("tier", 2) > 1,
                                       -(sum(c["attrs"].get(a, 0) for a in attrs) / len(attrs) + 0.25 * c["attrs"].get("Mental", 0))))
        pick = None
        for c in ranked[:check]:
            t = terms(c["uid"], ["Coach"]).get("roles", {}).get("Coach", {})
            if t.get("interested"):
                pick = {**c, "group": gname, "group_attrs": {a: c["attrs"].get(a) for a in attrs},
                        "board_limit": t.get("wage_limit"), "budget_room": t.get("budget_room")}
                break
        if pick:
            used.add(pick["uid"])
            cap = min(pick["board_limit"] or key_cap, key_cap)
            # 15.12: 70% ($1 190) — отказали все трое (Usta, Aguilar, de Oliveira, 30.05.2006) → полный лимит
            # ключевого игрока (правило пользователя)
            pick["offer_usd"] = cap
            pick["offer_units"] = round(pick["offer_usd"] / USD_PER_UNIT)
            plan.append(pick)
    json.dump({"key_cap": key_cap, "plan": plan}, open(DATA / "coach_plan.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    return plan


def hire_plan(plan, total_cap=None):
    """Отправить предложения по плану; сумма ≤ total_cap ($/мес, если задан — запас бюджета зарплат)."""
    done, spent = [], 0
    for c in plan:
        if total_cap is not None and spent + c["offer_usd"] > total_cap:
            continue
        r = prepare(c["uid"], role="Coach", wage_units=c["offer_units"], limit_units=None)
        if "error" in r:
            done.append((c["name"], r["error"]))
            continue
        res = send_offer(f"Найм тренера ({c['group']}): {c['name']} {c['group_attrs']}, ${c['offer_usd']}/мес")
        spent += c["offer_usd"]
        done.append((c["name"], res.get("dialog") or res.get("error")))
    return done


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    if len(sys.argv) > 2 and sys.argv[1] == "hire":   # hire <uid> [зарплата_ед=150] [лимит_ед=400] [роль=Coach]
        a = sys.argv[2:] + [None] * 4
        uid, wage = int(a[0]), int(a[1] or 150)
        limit, role = int(a[2] or 400), a[3] or "Coach"
        r = prepare(uid, role=role, wage_units=wage, limit_units=limit)
        print({k: v for k, v in r.items() if k != "texts"})
        if "error" not in r:
            print(send_offer(f"Найм: {role} uid {uid}, {wage} ед. (~${round(wage * 7.5)}/мес), срок 2.5 г., мод M3"))
        sys.exit(0)
    if len(sys.argv) > 1 and sys.argv[1] in ("terms", "scan"):
        if sys.argv[1] == "scan":                  # scan N — первые N кандидатов staff_scout, только роль Coach
            sc = json.load(open(DATA / "staff_scout.json", encoding="utf-8"))["candidates"]
            uids, roles = [c["uid"] for c in sc[:int(sys.argv[2]) if len(sys.argv) > 2 else 12]], ["Coach"]
        else:
            uids, roles = [int(x) for x in sys.argv[2:]], None
        for r in main(uids, roles):
            print(r["name"], r.get("error", ""))
            for role, v in r.get("roles", {}).items():
                print(f"  {role:18} интерес {'да ' if v['interested'] else 'нет'} лимит ${v['wage_limit']}  "
                      f"бюджет {v['budget_room']}  совет: {v['board_max']}")


def renew(name, why="Продление тренера", uid=None):
    """23.12.2026 (пользователь): письмо
    о нашем сотруднике → окно контракта (open_offer работает и для своих), роль не трогаем, тип — какой просит, зарплата — его запрос
    (правило fm2007-coaches-no-limits: платим тренерам, что просят, в пределах лимита совета), срок 2,5 года. → dict"""
    import staff_special as SS
    # 23.12.2026: club_people — без тренеров (они в TEAM+0xA4): все пятеро «не наш сотрудник». uid берём из staff_renew.staff()
    who = (name, uid) if uid else next(((n, u) for n, _, u in SS.club_people() if n == name or n.split()[-1] == name.split()[-1]), None)
    if not who:
        import staff_renew as SR
        who = next(((n, u) for n, u, _ in SR.staff() if n == name), None)
    if not who:
        return {"error": f"{name}: не наш сотрудник"}
    U.open_person(who[1])
    if not S.open_offer():
        return {"error": "окно контракта не открылось"}
    w = _window()
    v = _read()
    ask = re.search(r"\$(\d[\d,]*(?:\.\d+)?[KM]?) per month", v["top"])
    top = v["wage_limit"] or 0                    # предел совета; свой MAX_STAFF_WAGE — для найма, не для своих (fm2007-coaches-no-limits)
    if not ask or S.money(ask[1]) > top:
        S._back()
        return {"error": f"запрос {ask[1] if ask else '?'} выше лимита ${top:,} или не прочитан"}
    set_type(_wanted_type())
    usd = S.money(ask[1])
    if _wanted_type() == "Full Time" and "part-time contract" in v["top"].lower():
        usd = min(top, round(full_wage(usd, v["top"], top)))
    set_wage(w, round(usd / USD_PER_UNIT))
    set_length(w, 8)
    return send_offer(f"{why}: {who[0]} — ${usd}/мес, 2,5 года")
