"""Увольнение слабого персонала (пользователь 12.09).

  python staff_fire.py plan          — кого и почему (без действий)
  python staff_fire.py cost NAME     — открыть окно «Terminate Contract», прочитать компенсацию и ответить No
  python staff_fire.py run           — уволить по плану

Порядок безопасный: сначала приходит сильный, потом уходит слабый. Тренер лишний, если без него сумма оценок штаба падает
меньше чем на KEEP (coach_search.assign). Физио/скаут — если в клубе уже есть другой той же должности сильнее хотя бы на 4/20.
Действие: PERSON_ACTIONS «Terminate Contract» ('free', компенсация в тексте окна)."""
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
import coach_search as C  # noqa: E402
import staff_special as P  # noqa: E402

KEEP, MAX_PER_RUN = 12, 2


def coach_uids():
    import export_state as E
    t = M.u32(M.u32(E.find_club("FC Baranovichi") + 0x68))
    p, n = M.u32(t + 0xA4), M.u32(t + 0xA8) & 0xFF
    return {P.name_of(o): M.u32(o + 0x4C) for o in struct.unpack(f"<{n}I", M.mem(p, 4 * n))}


GOOD_BACKUP = 8        # «почти не хуже главного» на категории (шкала оценок 0..100)
SECOND = 0.75          # второй тренер нужен, если работы на категории не меньше 3/4 от самой загруженной


def relief():
    """Тренеры, которые нужны вторыми: без них нагрузка категории станет Average (пользователь 30.09.2007). 24.10.2007: скрипт сам поставил Малинова вторым на Tactics и сам же предложил ему уйти. → имена."""
    import training as T
    work, rows, keep = T.category_work(), T.coach_assignments(), set()
    top, main = max(work.values()), {}
    rate = {r["name"]: C.rating(M.u32(int(r["coach"], 16) - 0x34 + 0x2C))[1] for r in rows}
    names = [r["name"] for r in rows]
    for c, k in zip(C.CATS, C.assign([rate[n] for n in names])[1]):
        main[c] = names[k]
    for c in sorted((c for c in work if work[c] >= SECOND * top), key=lambda c: -work[c]):
        free = [n for n in names if n not in main.values() and n not in keep]
        if free:
            keep.add(max(free, key=lambda n: rate[n][C.CATS.index(c)]))
    return keep | set(main.values())                  # и первых: второй занят, подменить первого ему некогда


def plan():
    try:
        keep = relief()
    except Exception as e:
        keep = set()
        fmapi.log({"type": "alert", "text": "Нагрузка тренеров не посчитана", "detail": repr(e)[:150]})
    st, uids, out = C.ours(), coach_uids(), []
    rows = [(n, r) for n, _, r in st]
    while len(rows) > 3:                                  # по одному: после ухода слабейшего вклад остальных меняется
        rs = [r for _, r in rows]
        v = C.assign(rs)[0]
        loss = [(v - C.assign(rs[:i] + rs[i + 1:])[0], i) for i in range(len(rs))]
        loss = [x for x in loss if rows[x[1]][0] not in keep]      # нужен вторым на загруженной категории
        # 23.12.2026 (пользователь): сумма оценок считает только
        # главного на категории, поэтому хороший второй даёт и шёл под увольнение (Джаферович, второй на Shooting, 19.11.2017).
        # Не увольняем того, кто хоть в одной категории почти не хуже её главного (GOOD_BACKUP) — он хороший запасной и снимает нагрузку
        head = C.assign(rs)[1]
        loss = [x for x in loss if not any(rs[x[1]][ci] >= rs[head[ci]][ci] - GOOD_BACKUP for ci in range(len(C.CATS)) if head[ci] != x[1])]
        if not loss:
            break
        low, i = min(loss)
        if low >= KEEP:
            break
        out.append({"name": rows[i][0], "uid": uids[rows[i][0]], "role": "Coach", "why": f"без него сумма оценок штаба −{low:.0f}"})
        rows.pop(i)
    people = [(n, a, u, P.role_of(u)) for n, a, u in P.club_people()]
    for kind in ("physio", "scout"):
        mine = sorted(((P.score(a, kind), n, u) for n, a, u, r in people if r in P.ROLE[kind]), reverse=True)
        for sc, n, u in mine[P.NEED[kind]:]:                  # 16.12: пользователь просил по двое — второго не трогаем (хотел уволить Чепмена в день прихода)
            if mine[0][0] - sc >= 4:
                out.append({"name": n, "uid": u, "role": kind, "why": f"{sc}/20, есть {mine[0][1]} {mine[0][0]}/20"})
    return out


def terminate(uid, do=False, cap=None):
    """Открыть окно увольнения, прочитать текст/компенсацию; do=True и сумма ≤ cap → Yes, иначе No."""
    U.open_person(uid)
    time.sleep(1)
    if not U.person_action("Terminate Contract"):
        return {"error": "действие отклонено"}
    for _ in range(12):
        time.sleep(0.5)
        if U.current_dialogs():
            break
    else:
        return {"error": "окна подтверждения нет", "screens": U.current_screens()}
    txt = " ".join(t[3] for t in U.screen_texts(("TEXT",)) if "contract" in t[3].lower() or "compensation" in t[3].lower())
    m = re.search(r"pay \$([\d,.]+)(K|M)?", txt)
    usd = float(m[1].replace(",", "")) * {"K": 1e3, "M": 1e6}.get(m[2], 1) if m else 0
    yes = do and "terminate" in txt.lower() and (cap is None or usd <= cap)
    b = [x for x in U.buttons(["ACTION_BUTTON"]) if x["abs"] != (0, 0) and x.get("text") == ("Yes" if yes else "No")]
    if len(b) != 1:
        return {"error": "кнопки не найдены", "text": txt}
    U.press_addr(b[0]["addr"], f"Увольнение: {'Yes' if yes else 'No'}")
    time.sleep(2)
    return {"text": txt, "compensation": usd, "fired": yes}


MUTUAL = HERE.parent / "data" / "staff_mutual.json"


def wages():
    """{имя: ($ в месяц, дата конца контракта)} всего персонала клуба — FULL_CONTRACT: +0x04 персона, +0x08 клуб, +0x10 зарплата, +0x20 конец."""
    import datetime
    import export_state as E
    club, out, date = E.find_club("FC Baranovichi"), {}, M.u32(E.CURRENT_DATE)
    if _PAY["date"] == date:                          # все контракты мира (3 с) — раз в игровой день
        return dict(_PAY["out"])
    for o in M.steady("FULL_CONTRACT", limit=200000)[0]:
        b = M.try_mem(o, 0x40)
        if b and struct.unpack_from("<I", b, 8)[0] == club:
            d, y = struct.unpack_from("<2H", b, 0x20)
            try:
                n = M.person_name(struct.unpack_from("<I", b, 4)[0] - 0xD4)
            except Exception:
                continue
            out[n] = (round(struct.unpack_from("<i", b, 0x10)[0] * 7.6), str(datetime.date(y, 1, 1) + datetime.timedelta(days=d)))
    _PAY.update(date=date, out=dict(out))
    return out


_PAY = {"date": None, "out": {}}


def mutual(limit=4):
    """Лишним тренерам — расторжение по согласию («Mutual Termination», 28.07.2007): без них сумма оценок 912 → 909, а стоят они $6 400 в месяц;
    увольнение — $30–55 тыс. за каждого. Ответ приходит письмом (transfer_list.answer_letter → deal)."""
    import datetime
    import export_state as E
    import fmapi
    today = datetime.date.fromisoformat(E.fm_date_to_iso(M.u32(E.CURRENT_DATE)))
    book = json.load(open(MUTUAL, encoding="utf-8")) if MUTUAL.exists() else {}
    pay, out = wages(), []
    for r in plan():
        b = book.get(r["name"])
        if r["role"] != "Coach" or len(out) >= limit or b and (today - datetime.date.fromisoformat(b["date"])).days < 240:      # просят зарплату за 11–18 месяцев → вернёмся к этому весной
            continue
        U.open_person(r["uid"])
        time.sleep(1.3)
        try:
            if not U.person_action("Mutual Termination"):
                continue
        except LookupError:
            # 21.12.2026 (03.09.2014): пункта нет в меню профиля (новичок/особый контракт?) — падал весь шаг «Увольнение слабых»
            # дважды в день. Отмечаем и не открываем профиль 240 дней
            book[r["name"]] = {"date": str(today), "no_item": True}
            __import__("safe_json").dump(book, MUTUAL)
            fmapi.log({"type": "review", "text": f"Расторжение по согласию: у {r['name']} нет такого пункта — вернёмся позже"})
            continue
        time.sleep(1.2)
        tx = " ".join(t[3] for t in U.screen_texts(("TEXT",)) if "termination" in t[3].lower())
        b = {x["text"]: x["addr"] for x in U.buttons(["ACTION_BUTTON"]) if x["abs"] != (0, 0) and x.get("text") in ("Yes", "No")}
        ok = len(b) == 2 and "offer mutual termination" in tx and r["name"].split()[-1] in tx and "compensation" not in tx
        if b.get("Yes" if ok else "No"):
            U.press_addr(b["Yes" if ok else "No"], None, f"Расторжение по согласию: {r['name']}")
            time.sleep(1.2)
        if ok:
            w, end = pay.get(r["name"], (0, None))
            book[r["name"]] = {"date": str(today), "wage": w, "end": end}
            __import__("safe_json").dump(book, MUTUAL)
            fmapi.log({"type": "decision", "text": f"Тренеру {r['name']} предложили уйти по согласию", "detail": f"{r['why']}; ${w:,} в месяц до {end}"})
            out.append(r["name"])
    return out


def deal(who, fee, today):
    """Тренер назвал сумму: соглашаемся, если она не больше его зарплаты до 1 апреля (тогда снова пойдут домашние матчи). None — не наш тренер."""
    import datetime
    book = json.load(open(MUTUAL, encoding="utf-8")) if MUTUAL.exists() else {}
    # 30.12.2008: письмо пишет «Li Huajun», а в книге «Huajun Li» (фамилия впереди) — сравнивали последние слова, тренер считался
    # игроком (до конца контракта $0) и получил отказ. Сравниваем набор слов имени
    b = next((v for n, v in book.items() if set(n.split()) == set(who.split()) or n.split()[-1] == who.split()[-1]), None)
    if not b:
        return None
    spring = datetime.date(today.year + (today.month >= 4), 4, 1)
    return fee <= b["wage"] * (spring - today).days / 30.4


PRICE, RETRY = HERE.parent / "data" / "staff_fire_price.json", 60


def run(cap=3000):
    # 03.07.2007: каждую неделю открывали окно увольнения одного и того же тренера (57 раз) и отвечали «нет»: выплата $30 000.
    # Помним цену и спрашиваем снова через RETRY дней
    import datetime
    import export_state as E
    import fmmem as M
    done, book = [], json.load(open(PRICE, encoding="utf-8")) if PRICE.exists() else {}
    today = datetime.date.fromisoformat(E.fm_date_to_iso(M.u32(E.CURRENT_DATE)))
    fresh = lambda r: 0 <= (today - datetime.date.fromisoformat(book.get(str(r["uid"]), {}).get("date", "1990-01-01"))).days < RETRY
    pay, months = wages(), lambda e: (datetime.date.fromisoformat(e) - today).days / 30.4

    def cheap(r):
        """Выплата = зарплата до конца контракта (Heng Li: $790 до 30.11.2008 → игра просит $16 тыс., по расчёту $15,2 тыс.). Дорого — окно не открываем."""
        w, e = pay.get(r["name"], (0, None))
        return not e or w * max(0, months(e)) <= cap * 1.15
    for r in [r for r in plan() if not fresh(r) and cheap(r)][:MAX_PER_RUN]:
        res = terminate(r["uid"], do=True, cap=cap)
        if not res.get("fired") and not res.get("error"):
            book[str(r["uid"])] = {"name": r["name"], "date": str(today), "usd": res.get("compensation")}
            __import__("safe_json").dump(book, PRICE)
        fmapi.log({"type": "decision" if res.get("fired") else "alert", "text": f"Увольнение: {r['name']} ({r['role']}) — " + ("уволен" if res.get("fired") else "не уволен"),
                   "detail": f"{r['why']}; компенсация ${res.get('compensation')}; {res.get('error') or ''}"})
        done.append({**r, **res})
    return done


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    cmd = sys.argv[1] if len(sys.argv) > 1 else "plan"
    if cmd == "cost":
        uids = {**coach_uids(), **{n: u for n, _, u in P.club_people()}}
        n = next(x for x in uids if sys.argv[2].lower() in x.lower())
        print(n, terminate(uids[n]))
    else:
        print(json.dumps(run() if cmd == "run" else plan(), ensure_ascii=False, indent=1))
