"""Лишние игроки — на трансфер и в аренду (16.12; предложения клубам по одному в неделю никто не брал, а в составе 43 человека).
  python transfer_list.py plan | run [сколько]

Профиль → «Set Transfer Status» → SET_TRANSFER_STATUS_SCREEN: Transfer listed, Available for loan, Accept all offers → Confirm.
Кто: вне состава squad_plan (они играют в дубле, engine/reserves.py), кроме юниоров и молодых с потолком; не больше PER_WEEK в неделю — мораль.
Пользователь 16.12."""
import datetime
import json
import re
import struct
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "fmhook"), str(HERE.parent / "auto")]
import fmmem as M            # noqa: E402
import rating as R           # noqa: E402

DONE = HERE.parent / "data" / "transfer_list.json"
GRACE = 28                   # столько дней вне состава, прежде чем избавляться: вытесненный новичком завтра может понадобиться
PER_WEEK, MIN_AGE, MIN_CA, GROW = 4, 18, 45, 25          # MIN_CA — только для юношеских контрактов (03.04.2007: Мицевич, 27/32, полгода вне состава и не выставлен); запас держит сама двадцатьпятка; юниоров дубля (CA < 45) и молодых с потолком не трогаем
WANT = ("Transfer listed", "Available for loan", "No instructions", "Backup to the first team")      # 18.12.2026 (пользователь):
# без — предложения идут письмами, и offers.py решает по рыночной цене (price.py), а не игра «за любые деньги»      # у Сигова стояло «Indispensable to the club»


def spare(pl, gd):
    """Имена тех, кто уже GRACE дней подряд вне состава squad_plan (data/spare_since.json) и не играл в последних матчах."""
    import player_talk
    import squad_plan as S
    path = HERE.parent / "data" / "spare_since.json"
    old = json.load(open(path, encoding="utf-8")) if path.exists() else {}
    extra = set(S.plan(pl, gd)["extra"])
    now = {n: min(old.get(n, gd), gd) for n in extra}
    here = {p["name"] for p in pl}                       # ушедших помним: после падения и старого сейва счёт дней не начнётся заново (30.05.2007)
    json.dump({**{n: d for n, d in old.items() if n not in here}, **now}, open(path, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    today = datetime.date.fromisoformat(gd)
    playing = {n for n, (_, g, _) in player_talk.form().items() if g >= 2} - (surplus(pl, gd) if winter(gd) else set())
    keep = talents(pl, gd)
    out = {n for n, d in now.items() if (today - datetime.date.fromisoformat(d)).days >= GRACE and n not in playing and n not in keep} | dead_weight(pl, extra)
    out -= first_team(pl)
    fresh = __import__("contracts").newcomers(gd)
    try:                                              # 01.02.2011: Потапов (подписан 31.12, $5 995 в месяц до 2015) вне состава все пять лет — ждать 60 дней
        import value_audit as VA                      # незачем, окно до 6 апреля; остальных новичков по-прежнему бережём
        years = VA.future(pl) if fresh & out else {}
        fresh -= {n for n in fresh & out if n in years and not any(years[n])}
    except Exception as e:
        __import__("fmapi").log({"type": "alert", "text": "Нужен ли новичок — не посчитано", "detail": repr(e)[:150]})
    return out - fresh      # 06.01.2009: Симович (куплен 12.12) выставлен через 18 дней


def first_team(pl):
    """25.08.2010: кого ни один путь (лишний, дорогой, разбор сезона) не продаёт и не отпускает: начинал 3 из 6 последних матчей или входит в
    18 сильнейших по чистой силе. Раньше защита «играет» была только у ждущих GRACE, а дорогих (dead_weight) пропускала мимо. → {имя}"""
    import fmapi
    out = set()
    try:
        ids = __import__("swap_wages").regulars()
        out |= {p["name"] for p in pl if p.get("ptr") and M.u32(p["ptr"] + 0xEC) in ids}
        ok = [{**p, "bare": True, "sharp": 100.0, "condition": 100.0, "morale": None, "season": None, "injured": False} for p in pl if (p.get("age") or 0) >= R.MIN_AGE]
        xi, subs = R.pick_442(ok)
        out |= {p["name"] for p in list(xi) + list(subs)}
    except Exception as e:                            # не знаем основу — не отпускаем никого
        fmapi.log({"type": "alert", "text": "Основа не посчитана — никого не продаём", "detail": repr(e)[:150]})
        return {p["name"] for p in pl}
    return out


def euro_listed(pl, gd):
    """Заявленные на еврокубок, пока впереди есть его матчи: заменить их в заявке нельзя, расторгать — терять место. → {имя}"""
    import fixtures as FX
    import squad_register as Q
    if not any("EUR" in x["comp"] and x["date"] >= str(gd) and not x.get("score") for x in FX.fixtures()):
        return set()
    return Q.entered(pl)


def euro_need(pl, gd):
    """Кого нельзя увольнять ради еврокубка: заявленных, пока впереди есть матчи, и воспитанников под квоту следующей заявки. → {имя}
    16.02.2012: Евневич (19, 87, контракт без срока, $40) уволен в день матча с «Ромой», а был заявлен: место пустовало до конца турнира."""
    import fmapi
    import squad_register as Q
    try:
        return euro_listed(pl, gd) | (Q.quota_need(pl) if Q.europe_ahead() else set())
    except Exception as e:                            # не знаем заявку — не увольняем никого
        fmapi.log({"type": "alert", "text": "Заявка не прочитана — никого не увольняем", "detail": repr(e)[:150]})
        return {p["name"] for p in pl}


def surplus(pl, gd):
    """05.01.2010 (пользователь): 14 лишних с оценкой игры ≈$830 тыс. и зарплатами ≈$500 тыс.
    до конца контрактов, а клубам предлагали двоих: остальных держало правило талантов (до 24 лет, потолок выше середины основы) и «играл
    в последних матчах» — зимой матчей нет. Лишний на продажу: вне состава, уже не будет сильнее нашего 22-го (contracts.seasons = 0) и не
    растёт (до 21 года с запасом 25+ — отдельная цена в offers). Квоту еврозаявки и новичков не трогаем. → {имя}"""
    import contracts as C
    import squad_plan as S
    extra = set(S.plan(pl, gd)["extra"])
    try:
        extra -= set(S.quota_keep(pl))
        extra -= S.heirs(pl, gd)
    except Exception:
        pass
    extra -= C.newcomers(gd)
    # 23.01.2010: Забара вылетел из плана в тот же день — и сразу «на продажу»; состав зимой колеблется → не меньше SALE_GRACE дней вне плана
    try:
        since = json.load(open(HERE.parent / "data" / "spare_since.json", encoding="utf-8"))
    except (OSError, ValueError):
        since = {}
    day = datetime.date.fromisoformat(gd)
    extra = {n for n in extra if (day - datetime.date.fromisoformat(min(since.get(n, gd), gd))).days >= SALE_GRACE}
    return {p["name"] for p in pl if p["name"] in extra and (p.get("age") or 0) >= MIN_AGE and C.seasons(p["age"], p["ca"], p["pa"]) == 0
            and not (p["age"] <= 21 and p["pa"] - p["ca"] >= GROW)}


SALE_GRACE = 14


SALE_WINDOWS, SALE_DAYS = (((1, 1), (1, 31)), ((7, 1), (8, 31))), 25      # когда нас покупают (91 предложение: июль–август 46, январь 9); сколько дней окна считаем попыткой
SALE_CHANCE = 0.25           # из 28 выставленных до 27 лет и уровня 100+ купили 7


def sale_first(value, wage, listed_on, today, fee=0):
    """Подождать ли продажи в ближайшее окно, прежде чем расторгать. 13.12.2010: Гыржоабэ (GK 21, 133/176) выставлен 27.10, 45 дней прошли в
    ноябре–декабре при закрытом окне, и его отпустили с выплатой $70 000 за две недели до января. Ждём, пока он не простоял SALE_DAYS дней
    открытого окна и ожидание до его конца дешевле, чем шанс продажи плюс выплата, которую просят."""
    listed = datetime.date.fromisoformat(str(listed_on)[:10]) if listed_on else today
    days, end = 0, None
    for y in range(listed.year, today.year + 2):
        for a, z in SALE_WINDOWS:
            a, z = datetime.date(y, *a), datetime.date(y, *z)
            days += max(0, (min(z, today) - max(a, listed)).days)
            if z >= today and end is None:
                end = z
    if days >= SALE_DAYS or not end:
        return False
    return SALE_CHANCE * (value or 0) + fee > (wage or 0) * (end - today).days / 30.4


def gift(p, c, today):
    """Расторжение подарит деньги: оценка игрока больше, чем зарплата до конца контракта, а окно, чтобы его продать, до этого конца ещё будет.
    27.11.2011: Диаките (вратарь, 22, 138; $800 в месяц до 2013-го, оценка $224 тыс.) простоял в списке 194 дня — и ему предложили уйти даром.
    Такого держим, сдаём в аренду или продаём, но не отпускаем: месяц содержания стоит $800."""
    if not c.get("end"):
        return False
    end = datetime.date.fromisoformat(c["end"])
    window = any(datetime.date(y, *z) >= today and datetime.date(y, *a) < end for y in range(today.year, end.year + 1) for a, z in SALE_WINDOWS)
    value = struct.unpack("<i", M.mem(p["ptr"] + 0x24, 4))[0] * 1.9
    return window and value > (c.get("wage") or 0) * max(0, (end - today).days) / 30.4


def cheap_exit(p, c, listed_on, today):
    """Предлагать ли расторжение по согласию: 05.01.2010 Тимралиев (оценка $26 тыс., зарплат до 2012 $80 тыс.) ушёл даром, а Шемена стоит $146 тыс. —
    отпустить его даром значит подарить эти деньги. Сначала продажа: пока оценка больше оставшихся зарплат, не отпускаем (gift)."""
    value = struct.unpack("<i", M.mem(p["ptr"] + 0x24, 4))[0] * 1.9
    left = (c.get("wage") or 0) * max(0, (datetime.date.fromisoformat(c["end"]) - today).days) / 30.4 if c.get("end") else 0
    if sale_first(value, c.get("wage"), listed_on, today) and budget()[0] <= budget()[1]:      # сверх потолка зарплат ждать нельзя
        return False
    return value < left or not gift(p, c, today)      # 27.11.2011: было ещё «или 180 дней в списке» — так предложили уйти даром Диаките


DEAD_SHARE = 0.04            # от такой доли потолка зарплат лишний безнадёжный — уже цена игрока: ждать GRACE незачем


FAR_MONTHS = 12              # дальше стольких месяцев до основы дорогого лишнего не держим


def S_quota(pl):
    """Игроки под квоту еврозаявки — не на продажу."""
    try:
        return set(__import__("squad_plan").quota_keep(pl))
    except Exception:
        return set()


def dead_weight(pl, extra):
    """Лишние, которым потолка никогда не хватит до основы, а стоят они дорого: отсчёт (трансфер 45 дней → расторжение → выплата) — сразу.
    25.08.2006: запасной вратарь Тарасевич (уровень 27, потолок 30) получает $380 из $3 982; после прихода сменщика ждали бы ещё 28 дней, а
    на трансфер не выставили бы вовсе (уровень ниже MIN_CA). Правило пользователя о 45 днях не меняется."""
    import contracts as C
    try:
        view = {x["name"]: x for x in json.load(open(HERE.parent / "data" / "squad_view.json", encoding="utf-8"))["players"]}
        cons, cap = C.read_memory(), budget()[1]
        # 03.11.2012: Сингха (сменщик уходящих 30.11 центральных) выставили по разбору сезона, мимо защиты сменщиков в surplus и talents
        extra = set(extra) - __import__("squad_plan").heirs(pl, R.ES.fm_date_to_iso(M.u32(R.ES.CURRENT_DATE)))
        # 17.01.2007: слишком дорогой запасной (squad_plan.overpaid) — тоже сразу на трансфер: окно идёт, ждать GRACE нельзя
        over = set(__import__("squad_plan").overpaid(pl)) & set(extra)
        # 28.07.2010 (пользователь): кого разбор конца сезона
        # признал ненужным — на трансфер сразу, и молодых тоже: зимнее окно короткое
        import value_audit as VA
        over |= (VA.to_sell(R.ES.fm_date_to_iso(M.u32(R.ES.CURRENT_DATE))) - {n for n in S_quota(pl)}) & set(extra)
    except Exception:
        return set()
    import re
    # 03.04.2007: Кудаш (68/90, $1 005) вне состава, до основы ему ≈20 месяцев, а выставили бы через 28 дней — 19.04, когда окно уже закрыто
    def far(n):
        why = str((view.get(n) or {}).get("eta_why") or "")
        m = re.search(r"≈(\d+) мес", why)
        return why.startswith(("потолка", "не растёт", "не успеет")) or bool(m) and int(m[1]) > FAR_MONTHS
    return over | {p["name"] for p in pl if p["name"] in extra and far(p["name"])
            and ((cons.get(p["name"]) or {}).get("wage") or 0) >= DEAD_SHARE * cap and (cons.get(p["name"]) or {}).get("kind") != "LOAN_CONTRACT"}


def talents(pl, gd=None):
    """18.12.2026 (пользователь): 30.10.2010 Харитонова
    (22 года, 108/151) выставили на трансфер и предложили расторжение — план состава держит в основе только двух молодых.
    Молодой (до squad_plan.YOUNG_AGE) с потолком не ниже середины основы — не лишний: дубль или аренда, но не продажа."""
    import squad_plan as S
    keep = S.plan(pl, gd)["keep"] if gd else {}
    core = sorted(p["ca"] for p in pl if p["name"] in keep) or sorted((p["ca"] for p in pl), reverse=True)[:22]
    core = sorted(core)
    mid = core[len(core) // 2] if core else 0
    out = {p["name"] for p in pl if (p.get("age") or 99) <= S.YOUNG_AGE and (p.get("pa") or 0) >= mid} - (surplus(pl, gd) if gd else set())
    try:                                              # 20.12.2026: белорусы под квоту еврозаявки — тоже не на продажу (могут быть в дубле)
        out |= S.quota_keep(pl)
    except Exception:
        pass
    if gd:
        try:
            out |= S.heirs(pl, gd)
        except Exception as e:
            __import__("fmapi").log({"type": "alert", "text": "Сменщики уходящих не посчитаны", "detail": repr(e)[:150]})
    return out


def winter(gd):
    """Межсезонье: матчей нет, до марта есть время найти замену (18.11.2007: Беспанского и Шакова сняли с продажи ради матчей, которых нет)."""
    return gd[5:10] >= "11-04" or gd[5:10] <= "02-10"


def weak_cover(pl, keep, gd):
    """Зимой продаём и слабых запасных: уровень ниже WEAK_COVER, а расти уже некуда. Вратарей не трогаем."""
    return [p for p in pl if winter(gd) and keep.get(p["name"], "").startswith("замена") and "вратарь" not in keep[p["name"]]
            and p["ca"] < WEAK_COVER and ((p.get("age") or 0) >= 28 or p["pa"] - p["ca"] < 10)]


WEAK_COVER = 85


def outgrown(pl, gd):
    """01.02.2011: Карчава (22, 137/157, цена игры $576 тыс.) продлевать не станет и в основу не проходит, а числится талантом — ушёл бы
    через полтора года даром. → [имена] на продажу (engine/outgrown.py)"""
    try:
        import outgrown as O
        return [n for n, _, _ in O.to_sell(pl, gd)]
    except Exception as e:
        import fmapi
        fmapi.log({"type": "alert", "text": "Переросшие клуб не посчитаны", "detail": repr(e)[:200]})
        return []


def key_sale(pl, gd):
    """Переросшие клуб, без которых состав заметно слабее (потеря больше price.SAME). 29.08.2011: Ренатуса (160, основа) выставили за два дня до
    закрытия окна со статусом «запасной» — мораль 15 → 12. Таких на трансфер не ставим: в окно их предлагает клубам contracts.offload. → {имя}"""
    try:
        import outgrown as O
        import price
        return {n for n, lost, _ in O.to_sell(pl, gd) if lost > price.SAME}
    except Exception as e:
        __import__("fmapi").log({"type": "alert", "text": "Ключевые среди переросших не посчитаны", "detail": repr(e)[:200]})
        return set()


def selling(pl, gd):
    """Кого с продажи не снимает ни одно правило: переросшие клуб и те, чью ставку мы приняли. 12.02.2011: keepers это знал, recall — нет: Карчаву и Иванова
    сняли и через 10 секунд выставили снова. → {имя}"""
    # 11.09.2011 (data/probe/listed_morale.py): после «Transfer listed» мораль падает на 4,5 ± 0,6 за неделю и 6,0 ± 0,9 за две (Карчава 12 → 1), а Фири
    # и Тамира купили без него → переросших клуб на трансфер не ставим вовсе: в окно их предлагает клубам contracts.offload
    out = set()
    try:                                              # 06.02.2011: ставку за Иванова приняли 02.02, сделка шла, а его сняли с продажи
        out |= {x["player"] for x in __import__("offers").letters(days=45) if x["answer"] == 0 and x["usd"] > 0}
    except Exception as e:
        __import__("fmapi").log({"type": "alert", "text": "Принятые ставки не прочитаны", "detail": repr(e)[:150]})
    return out


def top_gk(pl):
    """Два сильнейших здоровых вратаря — не на продажу (18.12.2026, Ботвиньев). 10.01.2012: снятие с продажи это знало, а выставление — нет: пока один из
    двух травмирован, Диаките снимали и через 20 секунд выставляли снова, каждые три дня. → {имя}"""
    g = [p for p in pl if R.familiarity(p["position_raw"], "GK") >= 0.7 and not p.get("injured") and (p.get("age") or 0) >= R.MIN_AGE]
    return {p["name"] for p in sorted(g, key=lambda p: -(p.get("scores_ca") or p["scores"])["GK"])[:2]}


def plan():
    import contracts as C
    import squad_plan as S
    gd, pl = R.squad(reserves=True)
    by = {p["name"]: p for p in pl}
    cons = C.read_memory()
    free = spare(pl, gd)
    sp = S.plan(pl, gd)
    dead = dead_weight(pl, set(sp["extra"]))
    extra = weak_cover(pl, sp["keep"], gd) + [by[n] for n in sp["extra"] if n in free and (by[n].get("age") or 0) >= MIN_AGE and (by[n]["ca"] >= MIN_CA or n in dead or cons.get(n, {}).get("kind") != "Youth Contract")
             and (n in dead or not ((by[n].get("age") or 99) <= 21 and by[n]["pa"] - by[n]["ca"] >= GROW)) and cons.get(n, {}).get("kind") != "LOAN_CONTRACT"]
    extra.sort(key=lambda p: -p["ca"])
    done = json.load(open(DONE, encoding="utf-8")) if DONE.exists() else {}
    extra += [by[n] for n in outgrown(pl, gd) if n not in {p["name"] for p in extra}]
    key = set(outgrown(pl, gd))
    extra = [p for p in extra if p["name"] not in key | top_gk(pl)]
    # 18.10.2011: Аветисяна (135) выставили при закрытом окне — купить его до января нельзя, а мораль падает (probe/listed_morale.py). Вне окна —
    # только безнадёжных: им идёт срок 45 дней до увольнения
    if not __import__("search_window").market_open(datetime.date.fromisoformat(gd)):
        extra = [p for p in extra if p["name"] in dead]
    return gd, [(p, cons.get(p["name"], {}).get("wage")) for p in extra if p["name"] not in done], done


def set_status(p, send=True):
    import fmapi
    import fmui as U
    U.open_person(struct.unpack("<i", M.mem(p["ptr"] + 0xEC, 4))[0])
    time.sleep(1.2)
    if not U.person_action("Set Transfer Status"):
        return {"error": "пункт отклонён"}
    time.sleep(1.5)
    if U.screen_root()[0] != "SET_TRANSFER_STATUS_SCREEN":
        return {"error": f"экран не открылся: {U.screen_root()[0]}"}
    was = {b.get("text") for b in U.buttons(["RADIO_BUTTON"]) if b["abs"] != (0, 0) and M.mem(b["addr"] + 0xF0, 1)[0] == 1}
    if set(WANT) <= was:                              # 18.07.2008: Воронова минутой раньше выставил soft_exit — «Confirm» серый, менять нечего; это не ошибка
        return {"ok": True, "on": sorted(was), "already": True}
    for w in WANT:
        b = [b for b in U.buttons(["RADIO_BUTTON"]) if b.get("text") == w and b["abs"] != (0, 0)]
        if len(b) != 1:
            return {"error": f"нет «{w}»"}
        U.press_addr(b[0]["addr"], None, f"{p['name']}: {w}")
        time.sleep(0.6)
    on = [b.get("text") for b in U.buttons(["RADIO_BUTTON"]) if b["abs"] != (0, 0) and M.mem(b["addr"] + 0xF0, 1)[0] == 1]
    if not set(WANT) <= set(on):
        return {"error": f"не отметилось: {on}"}
    if not send:
        return {"on": on}
    if not U.confirm_screen("SET_TRANSFER_STATUS_SCREEN", "Confirm"):
        return {"error": "Confirm не принят"}
    time.sleep(1.5)
    yes = [b for b in U.buttons(["ACTION_BUTTON"]) if b["abs"] != (0, 0) and b.get("text") == "Yes"]
    if U.current_dialogs() and len(yes) == 1:
        U.press_addr(yes[0]["addr"], None, "Статус: Yes")
        time.sleep(1)
    return {"ok": not U.current_dialogs(), "on": on}


KEEP_STATUS = ("Important first team player", "No instructions")
OFFER_OFF, ACCEPT_ALL = 0x34, 1      # FULL_CONTRACT +0x34: что делать с предложениями (1 — «Accept all offers»), найдено 18.12.2026


def offer_flags(pl=None):
    """{имя: байт +0x34 контракта с нашей командой} за ~1,5 с, без экранов (тот же путь, что contracts.read_memory)."""
    if pl is None:
        pl = R.squad(mode="fast", reserves=True)[1]
    call = lambda vb, off, args="": int(M.get("/call", ro=1, fn=hex(M.u32(M.u32(vb) + off)), this=hex(vb), args=args)["ret"], 16)
    out = {}
    for p in pl:
        try:
            vb = p["ptr"] + M.u32(M.u32(p["ptr"] + 4) + 4) + 4
            team = call(vb, 0xFC)
            c = call(vb, 0x174, hex(team)) if team else 0
            if c and M.rtti(c) != ".?AVLOAN_CONTRACT@@":
                out[p["name"]] = M.mem(c + OFFER_OFF, 1)[0]
        except Exception:
            continue
    return out     # роль и что делать с предложениями (решает offers.handle)


def open_offers(limit=6):
    """Снять с наших любое указание «отклонять/принимать самому» (FULL_CONTRACT +0x34 ≠ 0): каждую ставку решает offers.handle.
    02.08.2011: указание 4 оставалось от наших отказов у шестерых (Фири, Токала, Карчава, Мбома, Бургос, Дурдевич). → [имена]"""
    import fmapi
    import fmui as U
    global WANT
    pl = R.squad(mode="fast", reserves=True)[1]
    flags, out, old = offer_flags(pl), [], WANT
    for p in sorted((p for p in pl if flags.get(p["name"])), key=lambda p: -p["ca"])[:limit]:
        WANT = ("No instructions",)
        try:
            r = set_status(p)
        finally:
            WANT = old
        fmapi.log({"type": "decision" if r.get("ok") else "alert", "text": f"Ставки за {p['name']} снова решаем сами" + ("" if r.get("ok") else " — не вышло"),
                   "detail": f"было указание {flags[p['name']]}: игра отвечала клубам без нас; {str(r)[:160]}"})
        if r.get("ok"):
            out.append(p["name"])
    if out:
        U.open_menu_link("Manager", "Baranovichi Tactics")
    return out


def _status(p):
    """Байт статуса продажи: FULL_CONTRACT (игрок +0x16C → [0]) +0x27; 0 — нет своего контракта. Только память."""
    a = M.u32(p["ptr"] + 0x16C)
    fc = M.u32(a) if a else 0
    return M.mem(fc + 0x27, 1)[0] if fc and M.rtti(fc) != ".?AVLOAN_CONTRACT@@" else 0


def on_sale(p):
    """Выставлен нами («Transfer listed», бит 0): снимается экраном статуса."""
    return bool(_status(p) & 1)


def by_request(p):
    """Выставлен по своей просьбе (бит 3, 0xB69880 «By request»). 16.02.2013: Баку отпустили 22.09.2012, потом он снова понадобился — экран статуса
    этот бит НЕ снимает (Confirm прошёл, байт остался 8), просится обратно только сам игрок (0x620C80). Контракт такой не обсуждает."""
    return bool(_status(p) & 8)


def keepers():
    """Нужные составу, а выставленные на продажу с «Accept all offers» — снять (18.12.2026, пользователь). В июне 2009 обмен ради Мвамбы выставил
    Гончарука (основной DL); обмен сорвался, статус остался — игра сама принимала
    заявки Полоцка, Локомотива, Динамо Брест, а на последнем шаге accept_departure отменял: 8 раз с 26.11.2009.
    Снимаем: роль «важный игрок основы», предложения — «No instructions» (решает offers.handle, с торгом), трансфер —
    «No status set». Нужен = в плане состава (squad_plan.keep) или начинал в основе 3 из 6 последних матчей."""
    import fmapi
    import fmui as U
    import squad_plan as S
    import swap_wages as SW
    try:
        open_offers()
    except Exception as e:
        fmapi.log({"type": "alert", "text": "Указания по ставкам не сняты", "detail": repr(e)[:200]})
    gd, pl = R.squad(reserves=True)
    plan_ = S.plan(pl, gd)
    keep = plan_["keep"]
    playing = SW.regulars()
    done = json.load(open(DONE, encoding="utf-8")) if DONE.exists() else {}
    out = []
    tal = talents(pl, gd)                             # 18.12.2026: таланты (Харитонов 108/151) — тоже снимаем с продажи
    # 06.01.2009: Тимралиев (21, 85/131, $2 100) шесть раз с ноября снят как талант и тут же выставлен как дорогой безнадёжный (spare
    # ставит dead_weight выше талантов) — счёт 45 дней каждый раз начинался заново. Кого продаём как dead_weight, того не снимаем
    tal -= dead_weight(pl, set(plan_["extra"]))
    leave = selling(pl, gd)
    key = set(outgrown(pl, gd))
    tal |= key                                        # уже выставленного ключевого — снять, статус «важный игрок основы»
    tal |= top_gk(pl)                                 # 18.12.2026: два сильнейших вратаря — не на продажу (Ботвиньев)
    flags = offer_flags(pl)                           # пользователь 18.12.2026
    for p in pl:                                      # — экран только тем, кому надо
        uid = M.u32(p["ptr"] + 0xEC)
        if p["name"] in leave:
            continue
        if p["name"] not in keep and uid not in playing and p["name"] not in tal:
            continue
        # 31.03.2012: Мусави (23, 136/175, заявлен на еврокубок) вернулся из аренды в январе и два месяца стоял на трансфере: в нашем списке его
        # уже не было, а игру не спрашивали. Продлевать отказывался («будущее в клубе неясно»), мораль между матчами падала до 3–5
        if flags.get(p["name"]) != ACCEPT_ALL and not (p["name"] in tal and p["name"] in done) and not on_sale(p):     # экран — только выставленным
            continue
        U.open_person(struct.unpack("<i", M.mem(p["ptr"] + 0xEC, 4))[0])
        time.sleep(1.0)
        try:
            if not U.person_action("Set Transfer Status"):
                continue
        except LookupError:
            continue
        time.sleep(1.2)
        if U.screen_root()[0] != "SET_TRANSFER_STATUS_SCREEN":
            continue
        radios = [b for b in U.buttons(["RADIO_BUTTON"]) if b["abs"] != (0, 0)]
        on = {b.get("text") for b in radios if M.mem(b["addr"] + 0xF0, 1)[0] == 1}
        if not ({"Transfer listed", "Accept all offers", "Not needed by the club"} & on):
            continue
        for w in KEEP_STATUS:
            b = [x for x in radios if x.get("text") == w]
            if len(b) == 1:
                U.press_addr(b[0]["addr"], None, f"{p['name']}: {w}")
                time.sleep(0.5)
        # 05.12.2012: «No status set» два и на одной высоте: слева — продажа (столбец «Transfer listed»), справа — аренда («Available for loan»).
        # Брали «нижний», то есть любой: Сингх, Харрис и Тун после «снятия» так и стояли на продаже. Берём по столбцу и жмём оба
        none = [x for x in radios if x.get("text") == "No status set"]
        for head in ("Transfer listed", "Available for loan"):
            h = [x for x in radios if x.get("text") == head]
            if h and none and head in on:
                U.press_addr(min(none, key=lambda x: abs(x["abs"][0] - h[0]["abs"][0]))["addr"], None, f"{p['name']}: {head} → No status set")
                time.sleep(0.5)
        try:
            ok = U.confirm_screen("SET_TRANSFER_STATUS_SCREEN", "Confirm")
        except LookupError:
            ok = False
        time.sleep(1.2)
        yes = [x for x in U.buttons(["ACTION_BUTTON"]) if x["abs"] != (0, 0) and x.get("text") == "Yes"]
        if U.current_dialogs() and len(yes) == 1:
            U.press_addr(yes[0]["addr"], None, "Статус: Yes")
            time.sleep(1)
        ok = not on_sale(p)                           # не по кнопке, а по самой игре
        if ok:
            done.pop(p["name"], None)
        fmapi.log({"type": "decision" if ok else "alert", "text": f"Снят с продажи: {p['name']} — нужен составу" if ok else f"Не снялся с продажи: {p['name']}",
                   "detail": f"было: {', '.join(sorted(on))}"})
        out.append(p["name"])
    __import__("safe_json").dump(done, DONE)
    if out:
        U.open_menu_link("Manager", "Baranovichi Tactics")
    return out


def run(n=PER_WEEK):
    import fmapi
    import fmui as U
    gd, todo, done = plan()
    today = datetime.date.fromisoformat(gd)
    week = sum(0 <= (today - datetime.date.fromisoformat(d)).days < 7 for d in done.values())
    out = []
    for p, wage in sorted(todo, key=lambda x: -(x[1] or 0))[:max(0, n - week)]:            # сначала самые дорогие
        r = set_status(p)
        fmapi.log({"type": "decision" if r.get("ok") else "alert", "text": f"На трансфер: {p['name']} ({p['age']}, {p['ca']}, ${wage}/мес)" + ("" if r.get("ok") else " — не вышло"),
                   "detail": str(r)[:200]})
        if r.get("ok"):
            done[p["name"]] = gd
            __import__("safe_json").dump(done, DONE)
            out.append(p["name"])
    if out:
        U.open_menu_link("Manager", "Baranovichi Tactics")
    return out



OFFERED = HERE.parent / "data" / "terminations.json"
TERM_PER_RUN, TERM_AGAIN, TERM_MIN_WAGE = 2, 200, 250      # сколько за раз; повтор отказавшим; дешевле — само кончится


def terminate(n=TERM_PER_RUN):
    """Расторжение по согласию («Release» → «Mutual Termination») тем, кто выставлен на трансфер и в дубле. Пользователь 16.12.
    Односторонний разрыв не используем: компенсация — вся зарплата до конца контракта (Сигов: $24 000)."""
    import contracts as C
    import fmapi
    import fmui as U
    gd, pl = R.squad(mode="fast", reserves=True)
    today = datetime.date.fromisoformat(gd)
    listed = json.load(open(DONE, encoding="utf-8")) if DONE.exists() else {}
    asked = json.load(open(OFFERED, encoding="utf-8")) if OFFERED.exists() else {}
    if any(0 <= (today - datetime.date.fromisoformat(v)).days < 7 for v in asked.values()):
        return []                                       # раз в неделю — мораль команды
    cons = C.read_memory()
    free = spare(pl, gd) - euro_listed(pl, gd)
    # 22.08.2010: Османи выставили и отпустили в один день — правило пользователя здесь не проверялось
    free = {n for n in free if n in listed and (today - datetime.date.fromisoformat(listed[n])).days >= STALE_DAYS}
    todo = [p for p in pl if p["team"] == 1 and p["name"] in listed and p["name"] in free and (cons.get(p["name"]) or {}).get("wage", 0) >= TERM_MIN_WAGE
            and (cons.get(p["name"]) or {}).get("kind") != "LOAN_CONTRACT" and cheap_exit(p, cons[p["name"]], listed[p["name"]], today)
            and not (p["name"] in asked and (today - datetime.date.fromisoformat(asked[p["name"]])).days < TERM_AGAIN)]
    todo.sort(key=lambda p: -(cons[p["name"]]["wage"] / max(p["ca"], 1)))          # дороже всего за единицу уровня
    out = []
    for p in todo[:n]:
        U.open_person(struct.unpack("<i", M.mem(p["ptr"] + 0xEC, 4))[0])
        time.sleep(1.5)
        try:
            U.person_submenu("Release", "Mutual Termination")
        except (LookupError, RuntimeError) as e:      # 19.12.2026: 10.07.2012 «подменю Release нет» (уже ушёл/в аренде) валило всю работу —
            asked[p["name"]] = gd                     # пропускаем игрока, следующая попытка через TERM_AGAIN
            __import__("safe_json").dump(asked, OFFERED)
            fmapi.log({"type": "review", "text": f"Расторжение: {p['name']} — в профиле нет пункта", "detail": str(e)[:150]})
            continue
        time.sleep(1.5)
        tx = " ".join(t[3] for t in U.screen_texts(("TEXT",)) if len(t[3]) > 20)
        yes = [b for b in U.buttons(["ACTION_BUTTON"]) if b["abs"] != (0, 0) and b.get("text") == "Yes"]
        no = [b for b in U.buttons(["ACTION_BUTTON"]) if b["abs"] != (0, 0) and b.get("text") == "No"]
        # 19.12.2026: «…mutual termination of contract to Victor?» — игра зовёт Симоэса де Оливейру по имени: любая часть имени
        fine = "offer mutual termination" in tx and any(w in tx for w in p["name"].split() if len(w) > 2) and "compensation" not in tx
        if len(yes) != 1 or not fine:                   # другой вопрос или с нас просят денег — не соглашаемся
            if no:
                U.press_addr(no[0]["addr"], None, "Расторжение: No")
            fmapi.log({"type": "alert", "text": f"Расторжение: {p['name']} — не предложено", "detail": tx[:250]})
            continue
        U.press_addr(yes[0]["addr"], None, "Расторжение: Yes")
        time.sleep(1.5)
        asked[p["name"]] = gd
        __import__("safe_json").dump(asked, OFFERED)
        c = cons[p["name"]]
        fmapi.log({"type": "decision", "text": f"Расторжение по согласию: {p['name']} ({p['age']}, {p['ca']})", "detail": f"${c['wage']}/мес до {c.get('end')}; диалоги после: {U.current_dialogs()}"})
        out.append(p["name"])
    if todo:
        U.open_menu_link("Manager", "Baranovichi Tactics")
    return out



# 22.12.2026 (пользователь): просил $190 000 при $296 546 оставшейся
# зарплаты (64 %) — отказ по порогу 60 %. Порог был произвольным: любые отступные меньше оставшейся зарплаты — это экономия, и место в
# зарплатах освобождается сразу. Соглашаемся, пока экономим хотя бы 10 % и деньги до весны есть (money_plan)
FEE_SHARE = 0.9            # платим за расторжение не больше такой доли зарплаты, что осталась до конца контракта
OVER_SHARE = 0.95          # зарплаты выше бюджета совета → отступные всё равно дешевле увольнения с полной выплатой
WAGE_UNIT, ROOM = 7.6, 1500                              # $/мес в единице зарплаты; столько места держим под нужный контракт
OLD, PAY_WAGE, MONTH_SHARE = 29, 700, 0.15
HEAVY_SHARE = 0.2            # 10.07.2007: Кудаш ради полного контракта Шемене
URGENT_SPARE = 60         # дней вне состава, после которых в крайнем случае (нет вратаря) лишнего отпускаем с выплатой
STALE_DAYS, TERM_WAIT = 45, 14     # 21.12.2026: было 30 при правиле пользователя                # 18.12.2026: выставлен 45 дней и 14 дней как предложили расторжение — увольняем               # с этого возраста не продать; дешевле не стоит выплаты; доля счёта на выплаты за раз


def our_share(name, c):
    """Сколько за игрока платим мы: отданному в аренду — то, что не платит клуб (data/loans_out.json пишет auto/offers.py)."""
    wage = c.get("wage") or 0
    if not c.get("out"):
        return wage
    p = HERE.parent / "data" / "loans_out.json"
    pct = (json.load(open(p, encoding="utf-8")) if p.exists() else {}).get(name, {}).get("pct", 0)
    return wage * (1 - pct / 100)


POOR_CAP = 25_000        # 04.03.2007: было 12 000 — потолок вырос до $14 577, и обмен зарплат, набор под место и увольнение лишних молча выключились, а свободно $177; $25 тыс. — уровень Высшей лиги


def poor():
    """Небогатый клуб (потолок зарплат ниже POOR_CAP): берём на частичный контракт за просимую сумму. 08.03.2006: потолок $3 899 на всех,
    а полный контракт просили за $600–1 100 — в прошлой карьере так и вылезли за потолок вчетверо."""
    import export_state as E
    fin = M.u32(E.find_club("FC Baranovichi") + 0x118)
    return sum(struct.unpack("<i", M.mem(fin + o, 4))[0] for o in (0xA8, 0xDC)) * WAGE_UNIT < POOR_CAP


def scaled(usd, share):
    """Порог в деньгах для богатого клуба usd, для небогатого — доля потолка зарплат."""
    import export_state as E
    fin = M.u32(E.find_club("FC Baranovichi") + 0x118)
    cap = sum(struct.unpack("<i", M.mem(fin + o, 4))[0] for o in (0xA8, 0xDC)) * WAGE_UNIT
    return usd if cap >= POOR_CAP else min(usd, round(cap * share))


def budget():
    """(зарплаты игроков, бюджет совета), $/мес. Бюджет — CLUB_FINANCE +0xA8 и прибавка +0xDC (сверено с окном контракта 26.05.2007: «$8.5K over»)."""
    import contracts as C
    import export_state as E
    fin = M.u32(E.find_club("FC Baranovichi") + 0x118)
    return round(sum(our_share(n, v) for n, v in C.read_memory().items())), round(sum(struct.unpack("<i", M.mem(fin + o, 4))[0] for o in (0xA8, 0xDC)) * WAGE_UNIT)


def release(p, limit, why):
    """«Release On A Free» одному игроку, если игра просит не больше limit. → выплата или None."""
    import fmapi
    import fmui as U
    import export_state as E
    if blocked(p["name"], E.fm_date_to_iso(M.u32(E.CURRENT_DATE))):        # 21.12.2026: совет запретил — не повторяем
        return None
    if p["name"] in euro_need(R.squad(mode="fast", reserves=True)[1], E.fm_date_to_iso(M.u32(E.CURRENT_DATE))):
        fmapi.log({"type": "review", "text": f"Не увольняем {p['name']}: нужен в еврозаявке", "detail": why})
        return None
    U.open_person(struct.unpack("<i", M.mem(p["ptr"] + 0xEC, 4))[0])
    time.sleep(0.5)
    for k in range(3):
        try:
            U.person_submenu("Release", "Release On A Free")
            break
        except LookupError:                              # меню ещё строится — или уже уволен сегодня, уйдёт при смене дня
            if k == 2:
                return None
            time.sleep(0.6)
    U.wait(lambda: U.current_dialogs() and any(p["name"].split()[-1] in t[3] and "release" in t[3] for t in U.screen_texts(("TEXT",))), 3, settle=0.3)
    tx = " ".join(t[3] for t in U.screen_texts(("TEXT",)) if len(t[3]) > 20)
    b = {x["text"]: x["addr"] for x in U.buttons(["ACTION_BUTTON"]) if x["abs"] != (0, 0) and x.get("text") in ("Yes", "No")}
    m = re.search(r"have to pay \$([\d,.]+)(K|M)? in compensation", tx)
    ask = round(float(m[1].rstrip(".").replace(",", "")) * {"K": 1e3, "M": 1e6}.get(m[2], 1)) if m else 0
    if len(b) != 2 or not all(w in tx for w in p["name"].split()) or "release" not in tx or ask > limit:      # китайцев игра пишет фамилией вперёд: «Yu Zilong»
        if "No" in b:
            U.press_addr(b["No"], None, "Увольнение: No")
        fmapi.log({"type": "alert", "text": f"Увольнение {p['name']}: остановились", "detail": f"ждали до ${limit:,}, игра просит {ask}; {tx[:200]}"})
        if ask > limit:                               # 23.12.2026 (новая карьера: шесть увольнений «остановились» каждый день): дороже — полгода не пробуем
            try:
                _block(p["name"], E.fm_date_to_iso(M.u32(E.CURRENT_DATE)), f"выплата {ask} больше ждали {limit}")
            except Exception:
                pass
        return None
    U.press_addr(b["Yes"], None, f"Увольнение: {p['name']}")
    time.sleep(1.5)
    if _after_yes(p):
        return None
    U.wait(lambda: not U.current_dialogs(), 3, settle=0.4)
    __import__("transfers").unpromise(struct.unpack("<i", M.mem(p["ptr"] + 0xEC, 4))[0])
    fmapi.log({"type": "decision", "text": f"Уволен {p['name']} ({p['age']}, уровень {p['ca']})", "detail": f"{why}; выплата ${ask:,}"})
    try:
        import export_state as E
        rec = json.load(open(RELEASED, encoding="utf-8")) if RELEASED.exists() else {}
        rec[p["name"]] = {"date": E.fm_date_to_iso(M.u32(E.CURRENT_DATE)), "pay": ask}
        __import__("safe_json").dump(rec, RELEASED)
    except Exception as e:
        fmapi.log({"type": "alert", "text": f"Увольнение {p['name']} не записано для проверки", "detail": repr(e)[:150]})
    return ask


RELEASED = HERE.parent / "data" / "released.json"
BLOCKED = HERE.parent / "data" / "release_blocked.json"
BLOCK_DAYS = 180       # 21.12.2026 (пользователь): совет запретил — полгода не трогаем


def _block(name, gd, why):
    rec = json.load(open(BLOCKED, encoding="utf-8")) if BLOCKED.exists() else {}
    rec[name] = {"date": gd, "why": why}
    __import__("safe_json").dump(rec, BLOCKED)


def blocked(name, today, board_only=False):
    """Совет запретил увольнять (или «Yes» не сработал) меньше BLOCK_DAYS дней назад."""
    import datetime
    rec = json.load(open(BLOCKED, encoding="utf-8")) if BLOCKED.exists() else {}
    # 12.08.2006: запрет «выплата больше ждали» ставит release() с её пределом в год зарплаты — pay_off считает выплату до конца контракта
    # сам, ему этот запрет не указ (мешал отпустить тех, кого полгода никто не берёт)
    if board_only and str((rec.get(name) or {}).get("why") or "").startswith("выплата"):
        return False
    d = (rec.get(name) or {}).get("date")
    return bool(d) and 0 <= (datetime.date.fromisoformat(str(today)) - datetime.date.fromisoformat(d)).days < BLOCK_DAYS


def _after_yes(p):
    """После «Yes»: окно игры с отказом (совет против) → закрыть, запомнить запрет, тревога. 21.12.2026: Молашко «уволен» 5 раз
    (18.08–16.09.2015) — совет блокировал, а скрипт писал «Уволен» и через 3 дня пробовал снова. → текст отказа или None."""
    import fmapi
    import fmui as U
    import export_state as E
    if not U.current_dialogs():
        return None
    tx = " ".join(t[3] for t in U.screen_texts(("TEXT",)) if len(t[3]) > 15)[:400]
    low = tx.lower()
    if any(w in low for w in ("board", "block", "refuse", "not allow", "cannot", "unable")):
        b = [x for x in U.buttons(["ACTION_BUTTON"]) if x["abs"] != (0, 0) and x.get("text") in ("OK", "Ok", "Close", "No")]
        if b:
            U.press_addr(b[0]["addr"], None, "Увольнение: закрыть отказ")
        gd = E.fm_date_to_iso(M.u32(E.CURRENT_DATE))
        _block(p["name"], gd, tx[:200])
        fmapi.log({"type": "alert", "text": f"Увольнение {p['name']}: совет запретил — не трогаем {BLOCK_DAYS} дней", "detail": tx})
        return tx
    fmapi.log({"type": "review", "text": f"Увольнение {p['name']}: окно после «Yes»", "detail": tx})      # для разбора формулировок
    return None


def _mark_released(p, ask):
    import fmapi
    try:
        import export_state as E
        rec = json.load(open(RELEASED, encoding="utf-8")) if RELEASED.exists() else {}
        rec[p["name"]] = {"date": E.fm_date_to_iso(M.u32(E.CURRENT_DATE)), "pay": ask}
        __import__("safe_json").dump(rec, RELEASED)
    except Exception as e:
        fmapi.log({"type": "alert", "text": f"Увольнение {p['name']} не записано для проверки", "detail": repr(e)[:150]})


def check_released():
    """Ушёл ли уволенный: 14.11.2007 в журнале «Уволен Chyuduk», а он остался — игра приняла «Yes» не всегда. Через два дня сверяем состав. → кто остался"""
    import datetime
    import fmapi
    rec = json.load(open(RELEASED, encoding="utf-8")) if RELEASED.exists() else {}
    if not rec:
        return []
    gd, pl = R.squad(mode="fast", reserves=True)
    today, here, left = datetime.date.fromisoformat(gd), {p["name"] for p in pl}, []
    for n, r in list(rec.items()):
        if 0 <= (today - datetime.date.fromisoformat(r["date"])).days < 2:
            continue
        if n in here:
            left.append(n)
            _block(n, gd, f"нажимали {r['date']}, а он остался")
            fmapi.log({"type": "alert", "text": f"Увольнение не состоялось: {n} остался в клубе", "detail": f"нажимали {r['date']}, выплата ${r['pay']:,}; не трогаем {BLOCK_DAYS} дней"})
        del rec[n]
    __import__("safe_json").dump(rec, RELEASED)
    return left


def no_term(n=3):
    """Взрослые лишние без срока контракта (помесячно) уходят сразу и почти даром (пользователь 17.06.2007)."""
    import contracts as C
    import fmui as U
    import squad_plan as S
    gd, pl = R.squad(mode="fast", reserves=True)
    cons, extra = C.read_memory(), set(S.plan(pl, gd)["extra"]) - euro_need(pl, gd)
    todo = [p for p in pl if p["name"] in extra and (p["age"] or 0) >= 19 and (cons.get(p["name"]) or {}).get("kind") in ("Full Time Contract", "Part Time Contract")
            and not cons[p["name"]].get("end")]
    out = [(p["name"], release(p, 1000, f"контракт без срока, ${cons[p['name']]['wage']}/мес")) for p in todo[:n]]
    if out:
        U.open_menu_link("Manager", "Baranovichi Tactics")
    return out


WAIT_MONTHS = 18                                      # ради ждущего новичка выплата вперёд — не больше стольких месячных зарплат


def pay_off(send=True, urgent=0, waiting=0):
    """Увольнение с выплатой («Release On A Free»): дорогие, но бесполезные (пользователь 30.05.2007).
    Только пока зарплаты выше бюджета совета: иначе он не даёт ни продлевать, ни покупать. Кто старше OLD — сразу (покупателей нет);
    моложе — с 25 июля по декабрь: с 1 июля их пробуем продать или отдать в аренду, а место под правого защитника нужно, пока окно открыто. Травмированных не трогаем.
    Порядок: сначала те, за кого платить меньше всего на $1 снятой зарплаты. Предел выплат — MONTH_SHARE счёта и прогноз money_plan."""
    import contracts as C
    import fmapi
    import fmui as U
    import money_plan
    import transfers
    gd, pl = R.squad(mode="fast", reserves=True)
    today = datetime.date.fromisoformat(gd)
    paid, cap = budget()
    over = paid > cap                                 # 16.12.2007: выше потолка порядок задаёт swap_wages, но залежавшихся увольняем и тогда (18.12.2026: Нолберто при $61 140 из $59 804)

    need = paid - cap + scaled(ROOM, 0.1)
    # 16.11.2007 (пользователь): сперва окно на продажу, выплата — только в его конце
    end = (2, 15) <= (today.month, today.day) <= (3, 31) or (7, 25) <= (today.month, today.day) <= (8, 31)
    if end:                                           # 02.02.2008: место считаем с теми, кому контракт уже предложен, — нужен один игрок основы
        import transfers as TR
        sent = json.load(open(TR.SENT, encoding="utf-8")) if TR.SENT.exists() else {}
        need = TR.pay("team") - TR.free_room(sent)
    import search_window
    tight = poor() and search_window.is_open(today) and __import__("transfers").tight_wages()
    if tight:                                         # 25.06.2006: талант (потолок 140) просил $210 при свободных $164, а трое лишних получали $205 → расстаёмся сразу, выплаты по $2–3 тыс.
        import transfers as TR
        sent = json.load(open(TR.SENT, encoding="utf-8")) if TR.SENT.exists() else {}
        need, end = round(0.15 * cap - TR.free_room(sent)), True
    # 18.12.2026 (пользователь): выставлен STALE_DAYS дней,
    # расторжение по согласию предлагали TERM_WAIT дней назад и он ещё здесь → увольняем с выплатой (кроме талантов: spare их не даёт)
    listed = json.load(open(DONE, encoding="utf-8")) if DONE.exists() else {}
    asked = json.load(open(OFFERED, encoding="utf-8")) if OFFERED.exists() else {}
    ago = lambda d: (today - datetime.date.fromisoformat(str(d)[:10])).days if d else 0
    loans = json.load(open(LOANS, encoding="utf-8")) if LOANS.exists() else {}
    # 18.12.2026 (пользователь): в аренду
    # предлагали до последнего шага (10 % зарплаты) и LOAN_AGAIN дней никто не взял — тоже залежавшийся. spare() талантов не даёт
    # 18.12.2026 (пользователь): ветерану (от OLD − 1) хватит одной
    # неудачной попытки, остальным — двух (50 % и 30 %), а не трёх
    age_of = {p["name"]: p.get("age") or 0 for p in pl}
    unloaned = lambda n: (loans.get(n) or {}).get("step", -1) >= (0 if age_of.get(n, 0) >= OLD - 1 else 1) and ago((loans.get(n) or {}).get("date")) >= LOAN_AGAIN
    stale = {n for n in spare(pl, gd) if ago(listed.get(n)) >= STALE_DAYS and ago(asked.get(n)) >= TERM_WAIT or unloaned(n)}
    only = None
    if urgent:
        # 12.08.2006: Свирков сломался до 08.10, в воротах уровень 25–32, а вратарь уровня 72–73 просит $91 при свободных $2. Крайний случай
        # (willing.keeper): отпускаем лишнего, которого не берут даже в аренду (предлагали дважды) и кто вне состава от URGENT_SPARE дней, —
        # не дожидаясь LOAN_AGAIN; ровно столько людей, сколько нужно места
        since = json.load(open(HERE.parent / "data" / "spare_since.json", encoding="utf-8"))
        only = {n for n in spare(pl, gd) if n in stale or (loans.get(n) or {}).get("step", -1) >= 1 and ago(since.get(n)) >= URGENT_SPARE}
        need, end, over = urgent, True, True
        if not only:
            return []
    # 23.12.2006: Тарасевич (28, $380/мес) залежался с ноября, а в окно при тесных зарплатах (tight → end, need > 0) сюда не попадали и ниже
    # выходили ни с чем — место под защитника не освобождалось. Залежавшихся отпускаем при любом положении
    elif stale:
        need, end, only = 10 ** 9, True, stale
    elif over:
        return []
    # 21.12.2026 (правило пользователя fm2007-no-firing-for-swaps): увольнять с выплатой — только залежавшихся (45 дней на трансфере
    # и 14 дней после предложения расторжения, или аренду не взяли до последнего шага). Ради места в зарплатах в конце окна — нет
    if only is None:
        return []
    # 05.01.2010 (пользователь): Ривера — выплата $16 тыс. в день выставления на трансфер, при свободных $4 300 в
    # фонде. Ниже потолка и без новичка, которому нужно место, выплата ничего не даёт: ждём покупателя, расторжения даром или конца контракта
    if paid <= cap and not waiting and not urgent:
        return []
    if need <= 0 or paid <= cap and not end:      # 28.07.2007: ниже потолка, но места под новичка нет → в окно освобождаем ROOM
        return []
    cons, free, todo = C.read_memory(), spare(pl, gd), []
    late = end or (9, 1) <= (today.month, today.day) <= (12, 31)          # с 1 июля окно открыто: сначала продажа и аренда (loan_out), выплата — последнее
    for p in pl:
        c = cons.get(p["name"]) or {}
        if only is not None and p["name"] not in only:
            continue
        if blocked(p["name"], today, board_only=True):   # 21.12.2026: совет запретил — не повторяем
            continue
        if p["name"] not in free or (c.get("wage") or 0) < (50 if tight or urgent else PAY_WAGE) or not c.get("end") or c.get("kind") == "LOAN_CONTRACT" or p.get("injured") and not tight:
            continue
        if (p["age"] or 0) >= OLD or late:
            todo.append((round(c["wage"] * (datetime.date.fromisoformat(c["end"]) - today).days / 30.4), c["wage"], p))
    # 21.09.2008 (пользователь 11.08.2007): Тимралиев залежался — уволен с выплатой $110 000,
    # то есть почти все зарплаты до 2012 разом, при свободных $6 400 в фонде. Ниже потолка выплата не освобождает ничего нужного, а
    # снимает с базы деньги: залежавшимся ниже потолка — только если выплата не больше года зарплаты; остальных держим на продаже и в аренде
    # 20.08.2009: в зарплатах свободен $1, Дурдевич (MR 104, потолок 158, даром) ждёт с 01.08, а Рохас (35 лет, 80), Гонсалес и Синев полгода
    # на продаже — их не отпускали: до конца контракта 15 месяцев, правило «не больше года» пустило бы их лишь в декабре, после окна.
    # Выплата — та же зарплата, только сразу. Место ждёт живой новичок → залежавшиеся сверх года, пока не наберётся ровно его зарплата
    if paid <= cap and only is not None and not urgent and not tight:
        near, far, gap = [x for x in todo if x[0] <= 12.1 * x[1]], [x for x in todo if x[0] > 12.1 * x[1]], (waiting or 0) - (cap - paid)
        gap = gap - sum(x[1] for x in near) if waiting else 0
        far = [x for x in far if x[0] <= WAIT_MONTHS * x[1] and not blocked(x[2]["name"], today)]
        one = min((x for x in far if x[1] >= gap), key=lambda x: x[0], default=None) if gap > 0 else None      # хватит одного — уходит один, самый дешёвый
        for x in [one] if one else sorted(far, key=lambda x: (x[0] / x[1], x[2]["ca"])):
            if gap <= 0:
                break
            near.append(x)
            gap -= x[1]
        todo = near if gap <= 0 else [x for x in near if x[0] <= 12.1 * x[1]]      # места всё равно не хватит — никого вперёд не платим
    if paid <= cap and only is None:                  # 18.12.2026: залежавшимся — выплата до конца контракта (в пределах MONTH_SHARE и money_plan). 04.08.2007: ради места под новичка отдали $28 тыс. за Кудаша ($895 в месяц) → ниже потолка только дёшево
        todo = [x for x in todo if x[0] <= (42 if tight else 12.1) * x[1]]      # 10.11.2007: контракт кончается через год → выплата равна зарплате за этот год, а место свободно сразу
    # 25.07.2007: уволили Шалая, пока Ботвиньев травмирован, — остался один вратарь. Вратаря не трогаем, если здоровых меньше трёх
    keepers = [p for p in pl if R.familiarity(p["position_raw"], "GK") >= 0.7 and (p.get("age") or 0) >= R.MIN_AGE and not p.get("injured")]   # 18.12.2026: без порога уровня
    if len(keepers) < 3:
        todo = [x for x in todo if R.familiarity(x[2]["position_raw"], "GK") < 0.7]
    hold = euro_need(pl, gd)
    todo = [x for x in todo if x[2]["name"] not in hold]
    todo.sort(key=lambda x: (x[0] / x[1], x[2]["ca"]))
    cash, out = transfers.budget_usd()[1], []
    left = MONTH_SHARE * cash
    heavy, free_cash = set(), 0
    try:                                              # 02.05.2007: выплата Кудашу ($54 000) сорвала бы ноябрьскую базу ($498 000 на счету): крупные
        # выплаты — только сверх копилки на базу; мелкие (до 2 % счёта) — как раньше
        free_cash = cash - transfers.pending_usd() - transfers.base_fund()
        left = min(left, max(0.02 * cash, free_cash))
        # 10.07.2007: Кудаш ($1 005 в месяц, выплата $50 000) не помещался в 15 % счёта ($39 000), а его место нужно на полный контракт Шемене
        # (иначе тот уйдёт даром 30.11) — слишком дорогого лишнего (dead_weight) отпускаем в пределах свободных сверх копилки денег
        heavy = dead_weight(pl, set(__import__("squad_plan").plan(pl, gd)["extra"]))
        # выплата слишком дорогому лишнему — те же деньги, что его зарплата до конца контракта; если его место ждёт своя звезда (contracts.star_reserve
        # больше свободного), платим и из копилки — до HEAVY_SHARE счёта (прогноз money_plan проверяется ниже всё равно)
        if heavy and __import__("contracts").star_reserve() > transfers.open_room(json.load(open(transfers.SENT, encoding="utf-8")) if transfers.SENT.exists() else {}):
            free_cash = max(free_cash, HEAVY_SHARE * cash)
    except Exception as e:
        fmapi.log({"type": "alert", "text": "Копилка на базу не посчитана", "detail": repr(e)[:150]})
    for cost, wage, p in todo:
        if need <= 0:
            break
        # тому, кому осталось не больше года, всё равно платить ту же сумму → допускаем короткую яму, как ради ключевого игрока
        if cost > (max(left, free_cash) if p["name"] in heavy else left) or not money_plan.can_spend(money_plan.KEY_GAIN if cost <= 12.1 * wage else 0.0, cost):
            continue
        if not send:
            out.append((p["name"], p["age"], p["ca"], wage, cost))
            need, left = need - wage, left - cost
            continue
        U.open_person(struct.unpack("<i", M.mem(p["ptr"] + 0xEC, 4))[0])
        time.sleep(1.5)
        try:
            U.person_submenu("Release", "Release On A Free")
        except (LookupError, RuntimeError) as e:      # 19.12.2026: 20.10.2012 «подменю Release нет» ×2 валило всё увольнение — пропускаем игрока
            fmapi.log({"type": "review", "text": f"Увольнение: {p['name']} — в профиле нет пункта", "detail": str(e)[:150]})
            continue
        time.sleep(1.5)
        tx = " ".join(t[3] for t in U.screen_texts(("TEXT",)) if len(t[3]) > 20)
        b = {x["text"]: x["addr"] for x in U.buttons(["ACTION_BUTTON"]) if x["abs"] != (0, 0) and x.get("text") in ("Yes", "No")}
        m = re.search(r"have to pay \$([\d,.]+)(K|M)? in compensation", tx)
        ask = round(float(m[1].rstrip(".").replace(",", "")) * {"K": 1e3, "M": 1e6}.get(m[2], 1)) if m else None
        if len(b) != 2 or not any(w in tx for w in p["name"].split() if len(w) > 2) or "release" not in tx or ask is None or ask > 1.2 * cost + 1000:
            if "No" in b:
                U.press_addr(b["No"], None, "Увольнение: No")
            fmapi.log({"type": "alert", "text": f"Увольнение {p['name']}: остановились", "detail": f"ждали до ${cost:,}, игра просит {ask}; {tx[:200]}"})
            if ask and ask > 1.2 * cost + 1000:       # 23.12.2026: дороже ожидания — полгода не пробуем (было: каждый день заново)
                import export_state as _E
                _block(p["name"], _E.fm_date_to_iso(M.u32(_E.CURRENT_DATE)), f"выплата {ask} больше ждали {cost}")
            continue
        U.press_addr(b["Yes"], None, f"Увольнение: {p['name']}")
        time.sleep(2)
        after = _after_yes(p)
        if after:                                     # 21.12.2026: совет запретил — не «уволен», а запрет на BLOCK_DAYS
            continue
        fmapi.log({"type": "decision", "text": f"Уволен {p['name']} ({p['age']}, уровень {p['ca']})", "detail": f"${wage:,}/мес, выплата ${ask:,}; зарплаты были ${paid:,} при бюджете ${cap:,}"})
        _mark_released(p, ask)
        out.append((p["name"], p["age"], p["ca"], wage, ask))
        need, left = need - wage, left - ask
    if out and send:
        U.open_menu_link("Manager", "Baranovichi Tactics")
    return out


REFUSED = HERE.parent / "data" / "transfer_refused.json"      # {имя: день, когда отказали в просьбе о трансфере как нужному}
REFUSED_DAYS = 90


def answer_letter():
    """Открытое письмо «has agreed to terminate his contract for a fee of $35K»: кнопки «Agree to termination» / «Don't release person».
    Соглашаемся, если отступные заметно меньше оставшейся зарплаты (Карпов: просит $35 тыс. при $43 тыс. до 11.2009 — отказ)."""
    import re
    import contracts as C
    import fmapi
    import fmui as U
    req = {x["text"]: x["addr"] for x in U.buttons(["ACTION_BUTTON"]) if x["abs"] != (0, 0) and x.get("text") in ("Accept Request", "Reject Request")}
    if len(req) == 2:                                   # 18.05.2007: «has handed you a written transfer request» — письмо держит игру
        import squad_plan as S
        tx = " ".join(t[3] for t in U.screen_texts(("TEXT",)) if len(t[3]) > 20)
        gd, pl = R.squad(mode="fast", reserves=True)
        keep = S.plan(pl, gd)["keep"]
        who = next((p["name"] for p in pl if p["name"] in tx), None) or next((p["name"] for p in pl if " ".join(reversed(p["name"].split())) in tx), None)
        # 18.12.2026 (пользователь):
        # отказ всем из плана состава, а сверх него — молодым с потолком выше нынешнего уровня основы и всем не слабее середины основы.
        # Отпускаем только явно лишних: ушёл бы и так
        me = next((p for p in pl if p["name"] == who), None)
        core = sorted(p["ca"] for p in pl if p["name"] in keep) or [0]
        mid = core[len(core) // 2]
        talent = me is not None and (me.get("age") or 99) <= S.YOUNG_AGE and (me.get("pa") or 0) >= mid
        # 22.12.2026 (пользователь): Эль-Халаби (152, $15 000/мес,
        # дубль) — 8 отказов с 30.09.2015 по 17.03.2016 по, а разгрузка зарплат одновременно предлагала его клубам.
        # Сила держит игрока, только если он в плане состава; лишнего, кто хочет уйти, отпускаем (цену держит offers/price — от запроса движка)
        # 22.09.2012: Баку (MC 14,0 — запасной центр) отпустили в день, когда план на один день обошёлся без него, а 30.11 уходят Вальехос и ещё
        # двенадцать → сменщиков уходящих тоже не отпускаем
        heir = False
        if who is not None and who not in keep:
            try:
                heir = who in S.heirs(pl, gd)
            except Exception as e:
                fmapi.log({"type": "alert", "text": "Сменщики уходящих не посчитаны", "detail": repr(e)[:150]})
        # 16.02.2013: согласие назад не взять (by_request), а Баку отпустили в день, когда план один раз обошёлся без него. Нужен ещё и тот, кто
        # играет (основа 3 из 6 последних матчей), и тот, кому за REFUSED_DAYS дней уже отказали как нужному
        refused = json.load(open(REFUSED, encoding="utf-8")) if REFUSED.exists() else {}
        today = R.ES.fm_date_to_iso(M.u32(R.ES.CURRENT_DATE))
        recent = who in refused and 0 <= (datetime.date.fromisoformat(today) - datetime.date.fromisoformat(refused[who])).days <= REFUSED_DAYS
        plays = me is not None and M.u32(me["ptr"] + 0xEC) in __import__("swap_wages").regulars()
        ok = who is not None and who not in keep and not talent and not heir and not recent and not plays
        if who in keep or talent or heir or plays:
            refused[who] = today
            __import__("safe_json").dump(refused, REFUSED)
        U.press_addr(req["Accept Request" if ok else "Reject Request"], None, f"Просьба о трансфере {who}: {'отпускаем' if ok else 'нужен составу'}")
        time.sleep(1.5)
        yes = [x for x in U.buttons(["ACTION_BUTTON"]) if x["abs"] != (0, 0) and x.get("text") == "Yes"]
        if U.current_dialogs() and len(yes) == 1:
            U.press_addr(yes[0]["addr"], None, "Просьба о трансфере: Yes")
            time.sleep(1)
        why = ("в плане состава: " + keep[who]) if who in keep else f"молодой с потолком {me.get('pa')} (середина основы {mid})" if talent \
            else "займёт место тех, у кого скоро кончается контракт" if heir else "играет в основе последних матчей" if plays \
            else f"был нужен {refused.get(who)}: план меняется, а согласие назад не взять" if recent else f"лишний: в плане состава его нет, уровень {me['ca'] if me else '?'} (середина основы {mid})"
        fmapi.log({"type": "decision", "text": f"Просьба о трансфере: {who or 'игрок не найден'} — {'отпускаем' if ok else 'отказ, пересидим'}", "detail": why})
        return True
    b = {x["text"]: x["addr"] for x in U.buttons(["ACTION_BUTTON"]) if x["abs"] != (0, 0) and x.get("text") in ("Agree to termination", "Don't release person")}
    if len(b) != 2:
        return False
    tx = " ".join(t[3] for t in U.screen_texts(("TEXT",)) if len(t[3]) > 20)
    m = re.search(r"([A-Z][^.]*?) has agreed to terminate his contract(?: for a fee of \$([\d,.]+)(K|M)?)?", tx)
    # 20.08.2010, Санчес: «feels it would be best for his career to leave the club and is thus prepared to terminate his contract
    # with immediate effect» — без отступных; регулярка не узнавала, игра стояла 30 минут на Next Response
    m = m or re.search(r"([A-Z][^.]*?) feels it would be best for his career to leave the club and is thus prepared to terminate his contract()()", tx)
    # 27.06.2012, Скелац: «X is pleased to have the chance to leave the club.  He is willing to terminate his contract for a fee of $2K.» —
    # не узнавали, игра стояла на Next Response
    m = m or re.search(r"([A-Z][^.]*?) is pleased to have the chance to leave the club\.\s+He is willing to terminate his contract(?: for a fee of \$([\d,.]+)(K|M)?)?", tx)
    if not m:
        return False
    who = m[1].strip().split(" agrees to contract termination ")[-1]
    fee = round(float(m[2].rstrip(".").replace(",", "")) * {"K": 1e3, "M": 1e6}.get(m[3], 1)) if m[2] else 0
    gd = R.ES.fm_date_to_iso(M.u32(R.ES.CURRENT_DATE))
    sur = who.split()[-1]                             # 10.01.2010: в памяти есть запись с пустым именем — "".split()[-1] ронял разбор, игра стояла
    c = next((v for n, v in C.read_memory().items() if n.strip() and n.split()[-1] == sur), {})
    months = (datetime.date.fromisoformat(c["end"]) - datetime.date.fromisoformat(gd)).days / 30.4 if c.get("end") else 0
    rest = round((c.get("wage") or 0) * months)
    gd_, pl = R.squad(mode="fast", reserves=True)
    free = spare(pl, gd_) - euro_listed(pl, gd_)
    paid, cap = budget()
    share = OVER_SHARE if paid > cap else FEE_SHARE
    yes = fee <= share * rest and any(n.strip() and n.split()[-1] == sur for n in free)          # понадобился за это время — не отпускаем
    mine = next((p for p in pl if c and p["name"].split()[-1:] == [sur]), None)
    if yes and mine and gift(mine, c, datetime.date.fromisoformat(gd)):      # и на ответ, что уже в пути
        yes = False
    if yes and fee:
        import money_plan
        yes = money_plan.can_spend(cost_usd=fee)
        me = next((p for p in pl if p["name"].split()[-1:] == [sur]), None)
        listed = json.load(open(DONE, encoding="utf-8")) if DONE.exists() else {}
        if yes and me and paid <= cap:                # 13.12.2010: платить за уход — только если в окно не купили
            yes = not sale_first(struct.unpack("<i", M.mem(me["ptr"] + 0x24, 4))[0] * 1.9, c.get("wage"), listed.get(me["name"]), datetime.date.fromisoformat(gd), fee)
    staff = __import__("staff_fire").deal(who, fee, datetime.date.fromisoformat(gd))      # 28.07.2007: тренеры тоже уходят по согласию
    yes = yes if staff is None else staff
    U.press_addr(b["Agree to termination" if yes else "Don't release person"], None, f"Расторжение {who}: {'согласны' if yes else 'отказ'}")
    time.sleep(1.5)
    ok = [x for x in U.buttons(["ACTION_BUTTON"]) if x["abs"] != (0, 0) and x.get("text") == "Yes"]
    if U.current_dialogs() and len(ok) == 1:
        U.press_addr(ok[0]["addr"], None, "Расторжение: Yes")
        time.sleep(1)
    who = who.split(" agrees to contract termination ")[-1]
    if staff is not None:
        fmapi.log({"type": "decision", "text": f"Тренер {who} — {'уходит' if yes else 'просит дорого, остаётся'}", "detail": f"просит ${fee:,}; согласны на зарплату до 1 апреля"})
        return True
    fmapi.log({"type": "decision", "text": f"Расторжение: {who} — {'отпускаем' if yes else 'дорого, остаётся в дубле'}",
               "detail": f"просит ${fee:,}, до конца контракта ещё ${rest:,} зарплаты; согласны до {share:.0%}"})
    return True



LOANS = HERE.parent / "data" / "loan_offers.json"
LOAN_STEPS, LOAN_AGAIN, LOAN_WEEK, LOAN_WAGE = (50, 30, 10), 14, 2, 250      # сколько % зарплаты просим у клуба; через сколько дней — меньше; в неделю; дешевле не стоит (небогатому клубу — от 1,5 % потолка: 21.12.2026, при потолке $3 982 порог $250 не пускал в аренду никого из лишних)


def out_since(pl, gd, days):
    """Кто вне состава не меньше days дней (data/spare_since.json)."""
    spare(pl, gd)                                     # обновить даты
    book = json.load(open(HERE.parent / "data" / "spare_since.json", encoding="utf-8"))
    today, here = datetime.date.fromisoformat(gd), {p["name"] for p in pl}
    return {n for n, d in book.items() if n in here and (today - datetime.date.fromisoformat(d)).days >= days}


SELL_FIRST = 10


def loan_plan():
    """Кого отдать в аренду: вне состава, в дубле, здоров, не свежий новичок. 11.07.2007: за весь год не продали никого — цена всего $3 тыс.,
    но клубам не нужна зарплата $1000. Аренда с долей зарплаты освобождает потолок без выплаты (Карпов: увольнение — $39 тыс.)."""
    import contracts as C
    import player_talk
    import squad_plan as S
    gd, pl = R.squad(mode="fast", reserves=True)
    today = datetime.date.fromisoformat(gd)
    extra, cons = out_since(pl, gd, 14) | dead_weight(pl, set(S.plan(pl, gd)["extra"])), C.read_memory()      # 04.08.2007: Карасева (85) предложили через четыре дня вне состава
    book = json.load(open(LOANS, encoding="utf-8")) if LOANS.exists() else {}
    playing = {n for n, (_, g, _) in player_talk.form().items() if g >= 2}
    week = sum(0 <= (today - datetime.date.fromisoformat(v["date"])).days < 7 for v in book.values())
    # 21.12.2026: Цыгалко (белорус под квоту еврозаявки, squad_plan.quota_keep) открывали на аренду — в аренде он вне заявки, квота
    # снова пустеет (пользователь 20.12.2026). Квотных в аренду не отдаём
    try:
        quota = S.quota_keep(pl)
    except Exception:
        quota = set()
    try:
        quota |= S.heirs(pl, gd)
    except Exception as e:
        __import__("fmapi").log({"type": "alert", "text": "Сменщики уходящих не посчитаны", "detail": repr(e)[:150]})
    # 28.07.2011: лишнего сначала продаём, потом отдаём в аренду. Бургоса (на продаже с 11.07) 26.07 предложили в аренду — и продажу это закрыло.
    # Аренда — после второго предложения клубам (по ценнику, contracts.HIGH) либо в последние SELL_FIRST дней окна
    if __import__("search_window").market_open(today + datetime.timedelta(days=SELL_FIRST)):
        try:
            asked = json.load(open(HERE.parent / "data" / "offload_ask.json", encoding="utf-8"))
        except (OSError, ValueError):
            asked = {}
        quota = set(quota) | {n for n in surplus(pl, gd) if (asked.get(n) or [None, 9])[1] > 1.0}
    out = []
    for p in pl:
        c, b = cons.get(p["name"]) or {}, book.get(p["name"])
        if p["name"] not in extra or p["name"] in playing or p["name"] in quota or p["team"] != 1 or p.get("injured") or (c.get("wage") or 0) < scaled(LOAN_WAGE, 0.015) or c.get("kind") == "LOAN_CONTRACT":
            continue
        if b and ((today - datetime.date.fromisoformat(b["date"])).days < LOAN_AGAIN or b["step"] >= len(LOAN_STEPS) - 1 and (today - datetime.date.fromisoformat(b["date"])).days < 30):
            continue
        out.append((c["wage"], p, min(b["step"] + 1, len(LOAN_STEPS) - 1) if b else 0))
    return gd, today, book, sorted(out, key=lambda x: -x[0])[:max(0, LOAN_WEEK - week)]


def loan_out(send=True, who=None):
    """«Offer To Clubs» → Offer Type: Loan, Wages: N % → Make Proposal → Yes. Ответ клуба придёт письмом (auto/offers.py)."""
    import fmapi
    import fmui as U
    gd, today, book, todo = loan_plan()
    if who is not None:                               # конкретные люди (обмен зарплат): [(зарплата, игрок, шаг доли)]
        todo = who
    if not __import__("search_window").market_open(today):
        return []
    done = []
    for wage, p, step in todo:
        pct = f"{LOAN_STEPS[step]}%"
        shown = []
        for attempt in range(3):                        # процент ставится сразу, а надпись меняется только при новом открытии окна (21.07.2007)
            U.open_person(struct.unpack("<i", M.mem(p["ptr"] + 0xEC, 4))[0])
            U.wait(lambda: U.modal_menu_of("Offer To Clubs "), 1.5, settle=0.1)      # 16.03.2010: было 5–6 с твёрдых пауз на игрока — ждём само окно
            try:
                if not U.person_action("Offer To Clubs "):
                    break
            except LookupError:                       # у Воронова пункта нет (21.07.2007) — не останавливаться на нём
                break
            # 19.12.2026: Ломако — список «Transfer» стоял на x=419, а искали строго 380–400 → «окно не открылось», хотя оно открыто.
            # Узнаём списки по содержимому: тип предложения и доля зарплаты («NN%»), только на экране OFFER_TO_CLUBS
            kinds = ("Transfer", "Loan", "Trial")
            rows = lambda: [x for x in U.buttons(["POPUP_BUTTON"]) if x["abs"] != (0, 0) and U.screen_root()[0] == "OFFER_TO_CLUBS_SCREEN"
                            and ((x.get("text") or "") in kinds or (x.get("text") or "").endswith("%"))]
            U.wait(rows, 2.5, settle=0.25)
            shown = [x.get("text") for x in rows()]
            if not shown:                               # 19.12.2026: Ломако (12.03.2013) — окно «Offer To Clubs» не открылось, а профиль
                break                                   # открывали ещё дважды впустую (пользователь) → сразу выходим
            if "Loan" in shown and pct in shown:
                break
            if attempt and "Loan" in shown:          # 18.12.2026 (пользователь): тип уже
                b = [x for x in rows() if (x.get("text") or "").endswith("%")]       # «Loan» — процент ставим здесь же и отправляем
                if b:                                                                # без третьего захода (надпись процента
                    U.choose(b[0]["addr"], pct)                                      # обновится только при новом открытии)
                    time.sleep(0.8)
                    shown = [s_ for s_ in shown if not s_.endswith("%")] + [pct]
                    break
            b = [x for x in rows() if x.get("text") in ("Transfer", "Trial")]
            if b:
                U.choose(b[0]["addr"], "Loan")
                U.wait(lambda: any((x.get("text") or "").endswith("%") for x in rows()), 1.5, settle=0.4)
            b = [x for x in rows() if (x.get("text") or "").endswith("%")]
            if b:
                U.choose(b[0]["addr"], pct)
                time.sleep(0.3)
            home = U.open_menu_link("Manager", "Baranovichi Tactics")      # уйти, чтобы окно открылось заново
            U.wait(lambda: U.screen_root()[0] not in ("OFFER_TO_CLUBS_SCREEN", "PERSON_SCREEN"), 1.5, settle=0.2)
        failed = lambda why: (book.__setitem__(p["name"], {"date": gd, "step": step - 1, "pct": LOAN_STEPS[step], "fail": why}),
                              __import__("safe_json").dump(book, LOANS))
        if not shown:                                 # 18.12.2026: Селайя — «Offer To Clubs» не открывается (прошлое ещё висит?), профиль
            if send:                                  # открывали 12 раз за несколько дней. Записываем попытку: следующая — через LOAN_AGAIN дней,
                failed("пункт Offer To Clubs не открылся")      # тот же шаг (step − 1 + 1)
            continue
        if "Loan" not in shown or pct not in shown or not send:
            if send:
                failed("окно не настроилось")
                fmapi.log({"type": "alert", "text": f"Аренда: {p['name']} — окно не настроилось", "detail": str(shown)})
            else:
                done.append((p["name"], wage, pct, shown))
            continue
        if not U.confirm_screen("OFFER_TO_CLUBS_SCREEN", "Make Proposal"):
            continue
        U.wait(lambda: U.screen_root()[0] == "TRANSFER_REASON_DIALOG", 5.6, settle=0.3)
        yes = [b for b in U.buttons(["ACTION_BUTTON"]) if b["abs"] != (0, 0) and b.get("text") == "Yes"]
        if len(yes) != 1:
            fmapi.log({"type": "alert", "text": f"Аренда: {p['name']} — не подтверждено", "detail": str(U.screen_root()[0])})
            break
        U.press_addr(yes[0]["addr"], None, f"Предложить в аренду: {p['name']}")
        U.wait(lambda: not U.current_dialogs(), 2, settle=0.3)
        book[p["name"]] = {"date": gd, "step": step, "pct": LOAN_STEPS[step]}
        __import__("safe_json").dump(book, LOANS)
        fmapi.log({"type": "decision", "text": f"Предложили клубам в аренду: {p['name']} ({p['age']}, уровень {p['ca']})", "detail": f"просим платить {pct} зарплаты ${wage:,} в месяц"})
        done.append(p["name"])
    if todo:
        U.open_menu_link("Manager", "Baranovichi Tactics")
    return done


KEEP_WANT = ("No instructions", "Unavailable for transfer", "Unavailable for loan", "Used in a squad rotation system")


def recall():
    """Выставленные, но снова нужные составу — снять с трансфера."""
    import fmapi
    import fmui as U
    import squad_plan as S
    global WANT
    gd, pl = R.squad(reserves=True)
    if winter(gd):                                    # кого не купят до 10 февраля и кто нужен — вернём тогда
        return []
    done = json.load(open(DONE, encoding="utf-8")) if DONE.exists() else {}
    keep = set(S.plan(pl, gd)["keep"]) - (selling(pl, gd) if done else set())
    out, old = [], WANT
    for p in pl:
        if p["name"] in done and p["name"] in keep:
            WANT = KEEP_WANT
            try:
                r = set_status(p)
            finally:
                WANT = old
            fmapi.log({"type": "decision" if r.get("ok") else "alert", "text": f"Снят с трансфера: {p['name']} ({p['ca']}) — нужен составу", "detail": str(r)[:200]})
            if r.get("ok"):
                done.pop(p["name"])
                out.append(p["name"])
    __import__("safe_json").dump(done, DONE)
    return out


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    if sys.argv[1:2] == ["loan"]:
        print(loan_out(send="send" in sys.argv))
    elif sys.argv[1:2] == ["recall"]:
        print(recall())
    elif sys.argv[1:2] == ["terminate"]:
        print(terminate())
    elif sys.argv[1:2] == ["run"]:
        print(run(int(sys.argv[2]) if len(sys.argv) > 2 else PER_WEEK))
    else:
        g, t, d = plan()
        print(g, "выставить:", [(p["name"], p["age"], p["ca"], w) for p, w in t])
