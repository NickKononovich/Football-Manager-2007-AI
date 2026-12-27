"""Дубль (пользователь 16.12).
  python reserves.py plan | run

Основа — состав squad_plan (до 25 человек из основы и дубля вместе); остальные — «Move To → Reserve Squad». Травмы: если на позиции меньше здоровых,
чем нужно на матч, поднимаем лучшего из дубля («Senior Squad»), пока лазарет не опустеет. Скрипт без ИИ, раз в обновление движка."""
import json
import struct
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "fmhook"), str(HERE.parent / "auto")]
import fmmem as M            # noqa: E402
import rating as R           # noqa: E402

HEALTHY = {"GK": 2, "DC": 3, "DR": 1, "DL": 1, "MC": 3, "MR": 1, "ML": 1, "FC": 3}      # столько здоровых на позицию хватает на матч и скамейку
FULL = 18                                                                              # столько здоровых нужно на матч: 11 и 7 запасных
MIN_CA = 45                                                                            # слабее не поднимаем даже при травмах


def euro_today(gd):
    """Сегодня ещё не сыгранный матч еврокубка? (14.07.2010: на скамейку подняли незаявленных Тамира и Мбому — играть они не могли.)"""
    import fixtures as FX
    return any(x["date"] == str(gd) and "EUR" in x["comp"] and not x.get("score") for x in FX.fixtures())


def plan():
    import squad_plan as S
    gd, pl = R.squad(reserves=True)
    keep = dict(S.plan(pl, gd)["keep"])
    native = lambda p, r: R.familiarity(p["position_raw"], r) >= S.NATIVE
    # 21.12.2026 (корень «полевого в воротах», Нафтан 13.06.2015): «здоровых на позицию» считали только по травмам — вызванные в сборную
    # и дисквалифицированные числились доступными, запасного вратаря из дубля не поднимали. Теперь недоступные (unavailable.json —
    # сборная, «не заявлен», а также дисквалификации из памяти) в счёт не идут
    away = set()
    try:
        u = HERE.parent / "data" / "unavailable.json"
        book = json.load(open(u, encoding="utf-8")) if u.exists() else {}
        # 14.07.2010 (Glentoran): «не заявлен на турнир» — помеха только сегодняшнему еврокубковому матчу, а не всей неделе
        euro = euro_today(gd) if any(v[0] == "не заявлен на турнир" for v in book.values()) else False
        away |= {n for n, v in book.items() if v[0] != "не заявлен на турнир" or euro}
        away |= set(__import__("bans").ours(pl))
    except Exception:
        pass
    for r, n in HEALTHY.items():
        have = sum(native(p, r) and not p["injured"] and p["name"] not in away for p in pl if p["name"] in keep)
        pool = sorted((p for p in pl if p["name"] not in keep and native(p, r) and not p["injured"] and p["name"] not in away and (p["ca"] >= MIN_CA or r == "GK") and (p.get("age") or 0) >= R.MIN_AGE),      # второй вратарь нужен любой: 25.07.2007 скамейка осталась без вратаря
                      key=lambda p: -p["scores_ca"][r])
        for p in pool[:max(0, n - have)]:
            keep[p["name"]] = f"подмена травмированных: {r}"
    # 24.05.2006: пятеро травмированы, на скамейке трое из семи → добираем здоровых из дубля, сильнейших, любого уровня
    fit = [p for p in pl if p["name"] in keep and not p["injured"] and p["name"] not in away and (p.get("age") or 0) >= R.MIN_AGE]
    more = sorted((p for p in pl if p["name"] not in keep and not p["injured"] and p["name"] not in away and (p.get("age") or 0) >= R.MIN_AGE and p["name"] not in S.loaned_out()
                   and p.get("best_role") != "GK"), key=lambda p: -max(p["scores_ca"].values()) - (0.6 if p["team"] == 0 else 0))      # кто уже в основе, остаётся: иначе равные меняются каждые три дня
    for p in more[:max(0, FULL - len(fit))]:
        keep[p["name"]] = "скамейка: в основе мало здоровых"
    # 26.11.2009: в основе числилась битая запись (имя пустое) — перевод её в дубль вызовом 0x5384F0 зависал («main thread
    # timeout»), после чего первый же Continue давал «ARRAY::remove_range() - arguments out of range» и игра падала (3 раза подряд)
    ok = lambda p: bool((p.get("name") or "").strip()) and p.get("ptr")
    down = [p for p in pl if p["team"] == 0 and p["name"] not in keep and ok(p)]
    up = [p for p in pl if p["team"] == 1 and p["name"] in keep and ok(p)]
    return gd, keep, down, up, pl


GROW_AGE, GROW_GAP, IDLE, FRESH, VISITORS = 24, 12, 85, 85, 6
VISIT = HERE.parent / "data" / "reserve_visit.json"


def reserve_day(gd):
    """Ближайший матч дубля (сегодня или завтра) из data/reserve_team.json → дата или None."""
    import datetime
    try:
        nxt = json.load(open(HERE.parent / "data" / "reserve_team.json", encoding="utf-8"))["next"]
    except (OSError, ValueError, KeyError):
        return None
    today = datetime.date.fromisoformat(gd)
    return next((x["date"] for x in nxt if 0 <= (datetime.date.fromisoformat(x["date"]) - today).days <= 1), None)


def visitors(gd, keep, pl, day=None, first=None):
    """29.05.2010: кто из молодых основы сидит без игры и должен сыграть за дубль. Уровень растёт скачками трижды в год (0x99DA70), размер
    скачка зависит от числа матчей, а не от оценок: 4 800 игроков мира 19–24 лет, 118 дней — 16+ матчей дают +4,1…4,9, без матчей +1,4…3,3
    (data/probe/growth_world.py). Дубль играет раз в неделю, а запасные основы за сезон провели по 1–4 матча. Уходят на день матча дубля и
    возвращаются назавтра (visit). Если у основы матч в пределах двух дней — только те, кто вне первых 18."""
    import datetime
    day = day or reserve_day(gd)
    if not day:
        return []
    if first is None:
        try:
            fx = json.load(open(HERE.parent / "data" / "fixtures.json", encoding="utf-8"))["fixtures"]
        except (OSError, ValueError, KeyError):
            return []
        first = sorted(x["date"] for x in fx if x["date"] >= gd)
    gap = [(datetime.date.fromisoformat(f) - datetime.date.fromisoformat(day)).days for f in first]
    if any(-1 <= g <= 0 for g in gap) and gd < day:        # матч основы сегодня или в один день с дублем — решаем в сам день
        return []
    order = [n for n in keep]
    need = set(order[:FULL]) if any(0 <= g <= 2 for g in gap) else set()
    pool = [p for p in pl if p["name"] in keep and p["name"] not in need and (p.get("age") or 99) <= GROW_AGE and p["pa"] - p["ca"] >= GROW_GAP
            and not p["injured"] and (p.get("sharp") or 100) < IDLE and (p.get("condition") or 0) >= FRESH and (p.get("age") or 0) >= R.MIN_AGE]
    return [p["name"] for p in sorted(pool, key=lambda p: p["ca"] - p["pa"])[:VISITORS]]


_SEEN = {}


def visit(gd):
    """Раз в игровой день из прогона: накануне и в день матча дубля — отправить (run), назавтра — вернуть."""
    if _SEEN.get("d") == gd:
        return
    _SEEN["d"] = gd
    out = json.load(open(VISIT, encoding="utf-8")) if VISIT.exists() else {}
    if reserve_day(gd) or out.get("names") and out.get("day", "") < gd:
        run()


OPENED = []                    # кого пришлось переводить через профиль


def move(p, to):
    """Перевод без экрана (01.08.2007, engine/squad_move.py: 0,1–0,25 с); не вышло — по-старому, через профиль."""
    try:
        if __import__("squad_move").move(p["ptr"], bool(to)):
            return True
        why = "игрок остался на месте"
    except Exception as e:
        why = repr(e)[:150]
    import fmapi
    import fmui as U
    OPENED.append(p["name"])
    fmapi.log({"type": "review", "text": f"Дубль: {p['name']} — перевод без экрана не вышел, идём через профиль", "detail": why})
    for k in range(2):
        try:
            U.open_person(struct.unpack("<i", M.mem(p["ptr"] + 0xEC, 4))[0])
            break
        except RuntimeError:
            if k:
                raise
            time.sleep(2)
    time.sleep(1)
    return U.person_submenu("Move To", "Reserve Squad" if to else "Senior Squad")


def run():
    import fmapi
    import fmui as U
    gd, keep, down, up, pl = plan()
    try:
        go = visitors(gd, keep, pl)
    except Exception as e:                            # без матча дубля обойдёмся, основу собрать обязаны
        go = []
        fmapi.log({"type": "alert", "text": "Дубль: не посчитано, кому дать матч", "detail": f"{type(e).__name__}: {e}"[:200]})
    gone = json.load(open(VISIT, encoding="utf-8")) if VISIT.exists() else {}
    if gone.get("day", "") >= gd and reserve_day(gd) == gone.get("day"):      # уже отправлены на этот матч — пусть доиграют
        go = go + [n for n in gone.get("names", []) if n not in go]
    up = [p for p in up if p["name"] not in go]
    down = down + [p for p in pl if p["name"] in go and p["team"] == 0]
    if len(keep) < (15 if __import__("transfer_list").poor() else 18):      # 14.03.2006: у небогатого клуба взрослых всего 17 — лишние так и сидели в основе и в аренду не предлагались
        fmapi.log({"type": "alert", "text": f"Дубль: в состав попали только {len(keep)} — никого не перевожу", "detail": ""})
        return [], []
    for p, to in [(p, 0) for p in up] + [(p, 1) for p in down]:          # сначала поднять, потом отправить
        try:
            move(p, to)
        except Exception as e:
            fmapi.log({"type": "alert", "text": f"Дубль: {p['name']} не переведён", "detail": f"{type(e).__name__}: {e}"[:200]})
    time.sleep(1 if OPENED else 0.2)
    now = {p["name"]: p["team"] for p in R.squad(mode="fast", reserves=True)[1]}        # проверка — по спискам команд игры
    ok_up, ok_down = [p["name"] for p in up if now.get(p["name"]) == 0], [p["name"] for p in down if now.get(p["name"]) == 1]
    there = [n for n in go if now.get(n) == 1]
    __import__("safe_json").dump({"day": reserve_day(gd) or "", "names": there} if there else {}, VISIT)
    if there and there != gone.get("names"):
        fmapi.log({"type": "decision", "text": f"Матч дубля {reserve_day(gd)}: играют {len(there)} молодых из основы", "detail": ", ".join(there) + " — без игры рост вдвое медленнее; назавтра вернутся"})
    if up or down:
        bad = [p["name"] for p in up + down if p["name"] not in ok_up + ok_down]
        fmapi.log({"type": "decision", "text": f"Дубль: отправлены {len(ok_down)}, подняты {len(ok_up)}; в основе {sum(t == 0 for t in now.values())}",
                   "detail": "в дубль: " + ", ".join(ok_down) + "; в основу: " + ", ".join(f"{n} ({keep[n]})" for n in ok_up) + (f"; НЕ вышло: {bad}" if bad else "")})
        if OPENED:
            OPENED.clear()
            U.open_menu_link("Manager", "Baranovichi Tactics")
    return ok_up, ok_down


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    M.attach()
    if sys.argv[1:2] == ["run"]:
        print(run())
    else:
        g, k, d, u, pl = plan()
        by = {p["name"]: p for p in pl}
        print(g, "состав", len(k))
        for n, w in k.items():
            print(f"  {n:22}{by[n]['ca']:>4}/{by[n]['pa']:<4}{w}{'  ТРАВМА' if by[n]['injured'] else ''}{'  (из дубля)' if by[n]['team'] else ''}")
        print("в дубль:", [(p["name"], p["age"], p["ca"], p["pa"]) for p in d])
