"""Подписание свободных агентов — детерминированно, без ИИ.

  python -I signing.py check [N]   — проверить интерес N лучших кандидатов скаута по «красным» позициям
                                      (ничего не предлагает) → data/signing.json

Как (найдено 14.12.2026, всё событиями игры, без мыши):
  профиль игрока — fmui.open_person(uid) (ссылка dref 0x01<<24 | id, id = игрок+0xEC);
  окно контракта — событие 'apps' («Approach To Sign») экрану игрока → CONTRACT_OFFER_SCREEN;
  верхний текст окна: интерес игрока + лимит зарплаты от совета; ниже — средняя зарплата ключевого игрока и запас
  до бюджета зарплат; назад без предложения — кнопка навигации GOTO (304,71).
"""
import json
import re
import struct
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "fmhook"))
import fmapi  # noqa: E402
import fmmem as M  # noqa: E402
import fmui as U  # noqa: E402

DATA = HERE.parent / "data"


def _texts():
    return [t[3] for t in U.screen_texts(("TEXT",)) if 100 < t[0] < 720]


def wait(cond, limit=3.0, step=0.1):
    """Ждать условия, а не фиксированные секунды (пользователь 23.09). → выполнилось ли."""
    end = time.time() + limit
    while time.time() < end:
        try:
            if cond():
                return True
        except Exception:
            pass
        time.sleep(step)
    return False


window = [None]          # (имя, адрес) окна контракта, открытого open_offer: читается сразу, без поиска по памяти


def _back():
    window[0] = None
    for b in U.buttons(["ACTION_BUTTON"]):
        if b["abs"] == (304, 71):
            was = U.screen_root()
            U.press_addr(b["addr"], None, None)
            wait(lambda: U.screen_root() != was, 1.5)
            return True
    return False


GAME_NEW = 0xDCA880          # operator new игры (cdecl, размер) — экран потом освобождает игра своим delete
OFFER_CTOR = 0x4DCB30        # CONTRACT_OFFER_SCREEN(this, TEAM* наша команда, PERSON* (указатель таблицы), флаг 0)
SHOW_SCREEN = 0xDEBAF0       # thiscall(экран-родитель, новый экран) — показать поверх
OFFER_SIZE = 0x17D0


def open_offer(person=None, team=None):
    """Окно контракта прямым вызовом — как обработчик 'apps' (0x5388D1): PERSON_ACTIONS +8 персона,
    [+0x10]+4 наша команда, +0x14 экран профиля. person — указатель таблицы (ACTUAL_PLAYER / ACTUAL_NON_PLAYER,
    не «рабочая» часть +0x110); без него — персона открытого профиля. Работает и для персонала (найм тренера).
    14.12: событие 'apps' экрану падало (обработчик — PERSON_ACTIONS, не экран); /alloc хука вместо new игры
    ломал навигацию после закрытия окна."""
    name, top = U.screen_root()                      # 24.05.2007: в памяти бывают чужие пустые объекты действий — берём от открытого профиля
    pa = [top + 0x1260] if name == "PERSON_SCREEN" and M.rtti(top + 0x1260) == ".?AVPERSON_ACTIONS@@" else [
        o for o in M.objects("PERSON_ACTIONS")[0] if M.rtti(o) == ".?AVPERSON_ACTIONS@@" and M.u32(o + 0x10)]
    if not pa:
        return False
    o = pa[-1]
    person = person or M.u32(o + 8)
    team = team or M.u32(M.u32(o + 0x10) + 4)
    scr = M.u32(o + 0x14)
    buf = int(M.get("/call", fn=hex(GAME_NEW), conv="cdecl", args=hex(OFFER_SIZE))["ret"], 16)
    M.get("/call", fn=hex(OFFER_CTOR), this=hex(buf), args=f"{hex(team)},{hex(person)},0")
    M.get("/call", fn=hex(SHOW_SCREEN), this=hex(scr), args=hex(buf))
    # готово, когда окно сверху и игра уже написала запрос («… worth $X», «… wants …», «has indicated …»)
    window[0] = ("CONTRACT_OFFER_SCREEN", buf)
    # часть людей игра не показывает: окно тут же уничтожается (RTTI меняется), а в его памяти остаётся чужой текст (23.09)
    alive = lambda: M.rtti(buf) == ".?AVCONTRACT_OFFER_SCREEN@@"
    wait(lambda: not alive() or any(t[0] == 160 and len(t[3]) > 40 for t in U.screen_texts(("TEXT",), window[0])), 3.0, 0.05)
    if not alive():
        window[0] = None
        return False
    return True


def money(s):
    """«2,400», «$1.2K», «$325K», «1.1M» → число. 23.05.2012: игра сокращает крупные суммы, и «$1.2K» читалось как $1."""
    if not s:
        return None
    s = s.strip("$").replace(",", "")
    return round(float(s.rstrip("KM")) * {"K": 1000, "M": 1_000_000}.get(s[-1], 1))


def check_interest(pv):
    """Открыть окно контракта и прочитать условия; ничего не предлагать."""
    uid = struct.unpack("<i", M.mem(pv + 0xEC, 4))[0]
    name = M.person_name(pv)
    U.open_person(uid)
    if "PERSON_SCREEN" not in U.current_screens():
        return {"name": name, "error": "профиль не открылся"}
    open_offer()
    if "CONTRACT_OFFER_SCREEN" not in U.current_screens():
        txt = " ".join(_texts())[:300]
        return {"name": name, "error": "окно контракта не открылось", "text": txt}
    txt = " ".join(_texts())
    res = {"name": name, "uid": uid,
           "not_interested": any(k in txt for k in ("not interested", "no desire")),   # 14.12: обе формулировки
           "wage_limit": money((re.search(r"wages up to \$(\d[\d,]*(?:\.\d+)?[KM]?)", txt) or [None, None])[1]),
           "avg_key_wage": money((re.search(r"average wage for a key player .*? is \$(\d[\d,]*(?:\.\d+)?[KM]?)", txt) or [None, None])[1]),
           "budget_room": money((re.search(r"\$(\d[\d,]*(?:\.\d+)?[KM]?) p/m under your overall wage budget", txt) or [None, None])[1]),
           "text": txt}
    _back()                                        # окно контракта → профиль
    return res


def _ev(evid, **props):
    """Событие экрану контракта со свойствами (valu/slct) — как ползунки/списки окна."""
    # 14.12: только нужные свойства (копия образца тянула чужие свойства кнопки → падение внутри)
    e = U.make_pvl({"evid": evid, "evtg": "scrn", **props})
    return U.fire_pvl(e, U.screen_root()[1])


def offer(pv, wage, why):
    """Предложить контракт: профиль → 'apps' → setw {valu: зарплата} → offr → Yes. Возвращает тексты после."""
    uid = struct.unpack("<i", M.mem(pv + 0xEC, 4))[0]
    U.open_person(uid)
    open_offer()
    if "CONTRACT_OFFER_SCREEN" not in U.current_screens():
        return {"error": "окно контракта не открылось"}
    _ev("setw", valu=int(wage))
    time.sleep(1)
    before = " ".join(_texts())
    U.send_event("offr", target="scrn")
    time.sleep(2)
    dlg = U.current_dialogs()
    dtext = [t[3] for t in U.screen_texts(("TEXT",)) if t[3] and "?" in t[3]][:2]
    if "YES_NO_DIALOG" in dlg:
        y = [b for b in U.buttons(["ACTION_BUTTON"]) if b.get("text") == "Yes" and U.action_fields(b["addr"], span=0xF0)]
        U.press_addr(y[0]["addr"], None, "Yes: отправить предложение") if y else M.get("/key", vk="0x0D")
        time.sleep(3)
    after = " ".join(_texts())
    fmapi.log({"type": "decision", "text": why, "detail": f"зарплата ${wage}/мес; диалог: {dtext}; после: {after[:300]}"})
    return {"before": before[:500], "dialog": dlg, "dialog_text": dtext, "after": after[:600],
            "screens": U.current_screens()[:3]}


CLAUSE_ITEMS = {"Appearance fee": "Appearance Fee", "Win bonus": "Win Bonus", "Goal bonus": "Goal Bonus"}


def requirements(text):
    """Из верхнего текста окна контракта: запрос зарплаты, лимит совета, обязательные пункты (и максимум совета)."""
    req = {"wage": money((re.search(r"wages around \$(\d[\d,]*(?:\.\d+)?[KM]?)", text) or [None, None])[1]),
           "board_wage": money((re.search(r"wages up to \$(\d[\d,]*(?:\.\d+)?[KM]?)", text) or [None, None])[1]),
           "budget_room": money((re.search(r"\$(\d[\d,]*(?:\.\d+)?[KM]?) p/m under your overall wage budget", text) or [None, None])[1]),
           "clauses": {}}
    for k in CLAUSE_ITEMS:
        m = re.search(k + r" of \$(\d[\d,]*(?:\.\d+)?[KM]?)(?: \(Board Maximum: \$(\d[\d,]*(?:\.\d+)?[KM]?)\))?", text)
        if m:
            req["clauses"][k] = (money(m.group(1)), money(m.group(2)) if m.group(2) else None)
    return req


def feasible(req):
    """Жёстко — только лимит совета на этого игрока (зарплата ≤ board_wage). Запас бюджета и максимум бонусов — не
    запрет: 29.05 Корчагин подписан при $1 000 > запаса $475 и без бонусов. Предупреждения — в причины (не блокируют)."""
    why, warn = [], []
    if req["wage"] is None:
        why.append("не прочитан запрос зарплаты")
    elif req["board_wage"] is not None and req["wage"] > req["board_wage"]:
        why.append(f"зарплата ${req['wage']} > лимита совета ${req['board_wage']}")
    if req["wage"] and req["budget_room"] is not None and req["wage"] > req["budget_room"]:
        warn.append(f"сверх запаса бюджета ${req['budget_room']}")
    for k, (need, mx) in req["clauses"].items():
        if mx is not None and need > mx:
            warn.append(f"{k} ${need} > максимума совета ${mx}")
    req["warnings"] = warn
    return not why, why


FOREIGN_CAP = 5   # 4 в заявке + 1 в запасе (09.09.2006: при 6 Корчагин и Козеренко три месяца без игры, мораль 2/20)


def _days_since(iso, today):
    import datetime
    try:
        return (today - datetime.date.fromisoformat(iso)).days
    except Exception:
        return 0


def home_gk(min_ca, limit=3):
    """Свободные вратари-белорусы с CA ≥ min_ca (сильнейшие первыми) в формате кандидатов скаута."""
    import scout as SC
    import rating as R
    gd = R.ES.fm_date_to_iso(M.u32(R.ES.CURRENT_DATE))
    out = []
    for pv in SC.free_agents():
        try:
            if M.fm_string(M.u32(pv + 0x128) + 0x20) != R.HOME_NATION:
                continue
            ca, pa = struct.unpack("<hh", M.mem(pv + 0x14, 4))
            if ca < min_ca:
                continue
            p = R.ES.read_player(pv, gd)
            if R.familiarity(p["position_raw"], "GK") < 0.7 or not 17 <= (p.get("age") or 0) <= 33:
                continue
        except Exception:
            continue
        out.append({"name": p["name"], "age": p["age"], "nation": R.HOME_NATION, "best_role": "GK", "best": ca / 10,
                    "slot": "GK", "replaces": "вратарь (контракт кончается)", "ours": min_ca / 8, "score": round(ca / 10, 2),
                    "gain": 0.0, "ca": ca, "pa": pa, "addr": hex(pv)})
    return sorted(out, key=lambda c: -c["ca"])[:limit]


def auto(max_checks=10):
    """Правило движка (раз в 7 игровых дней из refresh_engine): проверить интерес «достижимых» кандидатов по красным
    позициям, отправить полное предложение первому, чьи требования выполнимы. Без ИИ; всё в журнал и data/signing.json.
    23.09: основной путь — willing.sign (интерес всех свободных одним опросом); прежний — запасной, если опрос не удался."""
    try:
        import willing
        willing.sign()
        return []                                    # все предложения уже отправлены одним проходом
    except Exception as e:
        fmapi.log({"type": "review", "text": "Опрос свободных игроков не удался, иду прежним путём", "detail": repr(e)[:200]})
    sc = json.load(open(DATA / "scout.json", encoding="utf-8"))
    pitch = json.load(open(DATA / "pitch.json", encoding="utf-8")) if (DATA / "pitch.json").exists() else {}
    import datetime
    import scout as SC
    red = [s["role"] for s in pitch.get("slots", []) if s["color"] == "red"]
    amber = [s["role"] for s in pitch.get("slots", []) if s["color"] not in ("red", "green")]
    tried = json.load(open(DATA / "signing_tried.json", encoding="utf-8")) if (DATA / "signing_tried.json").exists() else {}
    tried = {k: v for k, v in tried.items() if isinstance(v, dict)}
    today = datetime.date.fromisoformat(sc.get("date", "2000-01-01")[:10])
    # 14.12: позиция с ждущим ответа предложением (≤ 10 игровых дней) — не дублировать
    # 15.12 (работа над ошибками): одно ждущее предложение блокировало позицию на 10 дней, а состав — 7-й по CA с
    # 16-летним (CA 28) в основе → до 2 ждущих предложений на позицию; позиций с дырой (CA < 50) — до 3
    from collections import Counter
    import rating as R0
    _, sq0 = R0.squad(mode="fast")
    in_squad = {p["name"] for p in sq0}           # 15.12: подписанные — уже не «ждут ответа» (иначе лимит 10 блокировал)
    pend_n = Counter(v.get("slot") for k, v in tried.items() if v.get("offered") and k not in in_squad and
                     (today - datetime.date.fromisoformat(v["offered"])).days <= 10)
    holes = {x["slot"] for x in sc.get("our_xi", []) if x.get("score", 99) < 5.0}
    pending = {s for s, k in pend_n.items() if k >= (3 if s in holes else 2)}
    MAX_PENDING = 10                             # 15.12: потолок ждущих предложений (бюджет зарплат: запас $475/мес)
    if sum(pend_n.values()) >= MAX_PENDING:
        fmapi.log({"type": "review", "text": f"Подписание: ждут ответа {sum(pend_n.values())} ≥ {MAX_PENDING} — новые не шлём"})
        return []
    # 14.12: из «прочих» стран (tier 2) — 20 из 20 отказов → проверяем только регион
    # 14.12 лимит легионеров (≤4 в заявке): иностранцы в составе + ждущие ответа иностранцы ≥ FOREIGN_CAP → только свои
    import rating as R
    _, squad = R.squad(mode="fast")
    foreign_now = sum(R.is_foreign(p) for p in squad)
    foreign_pending = sum(1 for k, v in tried.items() if v.get("offered") and k not in in_squad and v.get("nation") not in (None, R.HOME_NATION)
                          and (today - datetime.date.fromisoformat(v["offered"])).days <= 10)
    only_home = foreign_now + foreign_pending >= R.max_foreign_now() + 1           # 16.12: лимит из игры (M11 — снят)
    # 15.12: слабые слоты — по CA (scout.our_xi, ca_score < 7.0 ≈ CA < 70), слабейшие первыми; pitch.json — старая модель
    weak = [x["slot"] for x in sorted(sc.get("our_xi", []), key=lambda x: x.get("score", 99)) if x.get("score", 99) < 7.0]
    # 15.12: у основного вратаря кончается контракт в этом году и он отказывается продлевать (Свирков, «contract
    # rebel», отказы 06.2006 и 07.2006) → вратарь тоже в поиске, первым
    try:
        import contracts as CT
        gk = next(x["name"] for x in sc.get("our_xi", []) if x["slot"] == "GK")
        if (CT.our_contracts().get(gk) or {}).get("end_year") == today.year:
            weak = ["GK"] + weak
            # 15.12: замена (не усиление) — обычный скаут требует прирост ≥ 1.0 и её не видит; легионер упрётся в
            # лимит 4 в заявке → свободный вратарь-белорус с CA ≥ 80% нынешнего (Степанович 79 против Свиркова 92)
            gkca = next(x["score"] for x in sc["our_xi"] if x["slot"] == "GK") * 10
            extra = home_gk(gkca * 0.72)   # 23.08: Степанович отказал → порог ниже (Шалай 69)
            sc.setdefault("reachable_by_slot", {})["GK"] = extra + sc["reachable_by_slot"].get("GK", [])
    except Exception:
        pass
    pool = [c for role in dict.fromkeys(weak + red + amber) if role not in pending
            for c in sc.get("reachable_by_slot", {}).get(role, [])
            if (c["name"] not in tried or (role == "GK" and _days_since(tried[c["name"]].get("offered"), today) >= 25))
            and SC.tier(c.get("nation")) <= 1
            and (not only_home or c.get("nation") == R.HOME_NATION)][:max_checks]
    report = []
    for c in pool:
        r = check_interest(int(c["addr"], 16))
        tried[c["name"]] = {"addr": c["addr"], "uid": r.get("uid"), "interested": not r.get("not_interested") and not r.get("error"),
                            "age": c["age"], "nation": c.get("nation"), "score": c["score"], "text": r.get("text", "")[:160]}
        if r.get("error") or r.get("not_interested"):
            report.append(f"{c['slot']} {c['name']}: не заинтересован")
            continue
        req = requirements(r.get("text", ""))
        ok, why = feasible(req)
        if not ok:
            report.append(f"{c['slot']} {c['name']}: заинтересован, но " + "; ".join(why))
            continue
        res = offer_full(int(c["addr"], 16), req, why=f"Предложение контракта: {c['slot']} {c['name']} ({c['age']}), "
                                                       f"сила {c['score']} (+{c['gain']})")
        try:                                     # 15.12: единый формат решения — с альтернативами по той же позиции
            alts = [{"option": f"{x['name']} ({x['age']}, {x.get('nation')})", "score": x["score"], "chosen": x is c}
                    for x in [y for y in pool if y["slot"] == c["slot"]][:5]]
            fmapi.decision(f"Подписание: {c['slot']} {c['name']} ({c['age']}, {c.get('nation')})",
                           f"прирост к XI +{c['gain']} (сила {c['score']}), заинтересован, требования выполнимы: "
                           f"${req.get('wage')}/мес; правило — красные/жёлтые позиции, регион, лимит легионеров",
                           alternatives=alts, inputs={"позиция": c["slot"], "зарплата $/мес": req.get("wage"),
                                                      "легионеров (сейчас+ждут)": foreign_now + foreign_pending})
        except Exception:
            pass
        report.append(f"{c['slot']} {c['name']}: ПРЕДЛОЖЕНИЕ ${req['wage']}/мес")
        tried[c["name"]].update({"offered": str(today), "slot": c["slot"]})
        break
    __import__("safe_json").dump(tried, DATA / "signing_tried.json")
    fmapi.log({"type": "review", "text": f"Подписание (правило): проверено {len(report)}",
               "detail": " | ".join(report) or "кандидатов нет"})
    return report


def offer_full(pv, req, why):
    """Полное предложение свободному агенту. 14.12: события setw/offr на окне падают (fmui.send_event) → общий путь
    contracts.offer_full_time: окно прямым вызовом, Full Time, обязательные пункты, зарплата = просимая (≤ лимита
    совета), срок 2.5 г., 0x4E5550 'offr' → Yes."""
    import contracts as C
    uid = struct.unpack("<i", M.mem(pv + 0xEC, 4))[0]
    r = C.offer_full_time(uid, years=2.5, why=why)
    fmapi.log({"type": "decision", "text": why, "detail": f"{ {k: v for k, v in r.items() if k != 'top'} }"})
    return {"screens": U.current_screens()[:2], "result": {k: v for k, v in r.items() if k != "top"}}


def main(n=12):
    sys.stdout.reconfigure(encoding="utf-8")
    sc = json.load(open(DATA / "scout.json", encoding="utf-8"))
    pitch = json.load(open(DATA / "pitch.json", encoding="utf-8")) if (DATA / "pitch.json").exists() else {}
    red = [s["role"] for s in pitch.get("slots", []) if s["color"] == "red"] or list(sc["by_slot"])
    order = []
    for role in dict.fromkeys(red):
        order += (sc.get("reachable_by_slot") or sc["by_slot"]).get(role, [])[:8]
    out = []
    for c in order[:n]:
        r = check_interest(int(c["addr"], 16))
        r.update({"slot": c["slot"], "score": c["score"], "gain": c["gain"], "age": c["age"]})
        out.append(r)
        print(r.get("slot"), r["name"], "не заинтересован" if r.get("not_interested") else "ИНТЕРЕС/неясно",
              "лимит", r.get("wage_limit"), "запас", r.get("budget_room"), r.get("error", ""), flush=True)
    json.dump({"checked": out}, open(DATA / "signing.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    ok = [r for r in out if not r.get("not_interested") and not r.get("error")]
    fmapi.log({"type": "review", "text": f"Подписание: проверено {len(out)}, готовы обсуждать {len(ok)}",
               "detail": "; ".join(f"{r['slot']} {r['name']} (лимит ${r.get('wage_limit')})" for r in ok) or "никто"})
    return out


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "check":
        main(int(sys.argv[2]) if len(sys.argv) > 2 else 12)
    elif len(sys.argv) > 1 and sys.argv[1] == "auto":
        print(auto())
