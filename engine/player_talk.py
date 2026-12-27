"""Общение с игроками (пользователь 15.12). Без ИИ, без кликов.

  python player_talk.py survey   — какие варианты игра предлагает по каждому игроку (ничего не выбирая)

  python player_talk.py plan     — кого хвалить и ругать по оценкам последних 5 матчей (без действий)
  python player_talk.py run      — сказать прессе по плану (не чаще раза в 21 день на игрока; если прошлый разговор не помог — 60)

Кому, когда и что сказали, ответ игрока и сдвиг морали — в памяти скрипта data/memory.db (memory_db.py).

Путь: профиль → fmui.person_action("Player Interaction") → OWN_PLAYER_INT_SCREEN, варианты — RADIO_BUTTON ('inst').
"""
import json
import struct
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "fmhook"))
import fmmem as M  # noqa: E402
import fmui as U  # noqa: E402

DATA = HERE.parent / "data"


def open_talk(ptr):
    U.open_person(struct.unpack("<i", M.mem(ptr + 0xEC, 4))[0])
    time.sleep(1.5)
    if not U.person_action("Player Interaction"):
        return False
    for _ in range(10):
        time.sleep(0.5)
        if U.screen_root()[0] == "OWN_PLAYER_INT_SCREEN":
            time.sleep(0.5)
            return True
    return False


def options():
    return [(b["addr"], U.widget_text(b["addr"]) or b.get("text") or "") for b in U.buttons(["RADIO_BUTTON"])
            if b["abs"] != (0, 0)]


LAST, MIN_GAMES, COOLDOWN, COOLDOWN_BAD, MAX_PRAISE, MAX_BLAME = 5, 5, 30, 60, 1, 1
# 17.06.2009: выключал критику (MAX_BLAME 0) из-за Ботвиньева — ошибся: после «below-par» 27.05 его мораль 9 → 20, а до 1 он упал
# от «разочарован» после 0:1 с Даридой 10.06 (это match_brain.personal_talk, исправлено там). Вернул 1
HAPPY = 14             # мораль из 20: довольного хвалить незачем, кроме выдающейся формы (средняя ≥ 8)
LOW = 6                # мораль, с которой игрока поддерживаем отдельно
SKIPS = DATA / "talk_skips.json"       # {имя: дата}: фразы для него не было — месяц не открываем
# ступень → окончание варианта игры (снято с экрана 15.12, Беспанский)
PHRASE = {"delighted": "delighted with", "pleased": "pleased with", "below-par": "recent form is below-par",
          "disappointed": "disappointed with"}


def form():
    """Средняя оценка за последние LAST матчей (data/matches.jsonl): {имя: (средняя, игр, голов)}."""
    by = {}
    for line in open(DATA / "matches.jsonl", encoding="utf-8"):
        if line.strip():
            m = json.loads(line)
            by[m["date"]] = m
    f = {}
    for d in sorted(by)[-LAST:]:
        for p in by[d]["players"]:
            f.setdefault(p["name"], []).append((p["rating"], p.get("goals", 0)))
    return {n: (round(sum(r for r, _ in v) / len(v), 2), len(v), sum(g for _, g in v)) for n, v in f.items()}


def form_official(gd):
    """Форма так, как её считает игра: средняя за LAST последних ОФИЦИАЛЬНЫХ матчей игрока в этом году. {имя: (средняя, игр, голов)}.
    30.04.2011, 113 попыток (probe/praise_when.py): фраза находилась при 6+ официальных матчах 49 раз из 71, при меньшем числе — 3 из 42 (весной считали
    товарищеские и открывали экран впустую). Ступени: «в восторге» — от 8,0, «доволен» — от 7,4 (при 7,2 — реже половины)."""
    by = {}
    for line in open(DATA / "matches.jsonl", encoding="utf-8"):
        if line.strip():
            m = json.loads(line)
            if m["date"][:4] == gd[:4] and m["date"] <= gd:
                by[m["date"]] = m
    f = {}
    for d in sorted(by):
        try:
            if "FRIENDLY" in str(json.load(open(DATA / "match_live" / f"{d}.json", encoding="utf-8")).get("comp")):
                continue
        except (OSError, ValueError):
            pass
        for p in by[d]["players"]:
            f.setdefault(p["name"], []).append((p["rating"], p.get("goals", 0)))
    f = {n: v[-LAST:] for n, v in f.items()}
    return {n: (round(sum(r for r, _ in v) / len(v), 2), len(v), sum(g for _, g in v)) for n, v in f.items()}


GLAD = 10                  # ниже этой морали похвала в прессе не помогает


def plan(gd):
    """Хвалим ≥7.4 (≥8 — в восторге), ругаем ≤6.0 (≤5.5 — разочарован); мало игр — молчим. Ругань — не больше одного за раз:
    в игре есть и обратная жалоба «players are being harshly treated»."""
    import datetime
    import memory_db
    talks = {r["person"]: r for r in memory_db.effect()}          # последний разговор с каждым (по дате)
    today = datetime.date.fromisoformat(gd)
    # 30.09 (пользователь): открывали троих за раз, у двоих
    # нужной фразы не было, и это не запоминалось → те же профили открывались каждые три дня. Теперь — один и только тот, кому это нужно.
    skips = json.load(open(SKIPS, encoding="utf-8")) if SKIPS.exists() else {}
    _, pl = __import__("rating").squad(mode="fast")
    morale = {p["name"]: M.mem(p["ptr"] + 0x48, 1)[0] for p in pl}
    praise, blame = [], []
    for n, (avg, g, goals) in form_official(gd).items():
        if n not in morale or (n in skips and 0 <= (today - datetime.date.fromisoformat(skips[n])).days < COOLDOWN):
            continue
        if 6 < avg < 8 and morale[n] >= HAPPY or avg >= 8 and morale[n] >= 16:      # 08.10.2007: 13 похвал довольным — сверх обычного −0,4 ± 0,8
            continue
        t = talks.get(n)
        wait = COOLDOWN_BAD if t and t["net"] is not None and t["net"] <= memory_db.DROP else COOLDOWN
        if g < MIN_GAMES or (t and (today - datetime.date.fromisoformat(t["date"])).days < wait):
            continue
        tone = ("delighted" if avg >= 8 else "pleased" if avg >= 7.4 else
                "disappointed" if avg <= 5.5 else "below-par" if avg <= 6 else None)
        if morale[n] <= LOW and tone in ("disappointed", "below-par"):
            continue
        # 02.04.2008, 19 похвал с замером: мораль 12–14 и средняя от 7,3 — +5,6 сверх остальных (8 из 8); мораль 9 и ниже — −2,2 (7 случаев): недовольного похвала злит.
        # Раньше первыми шли как раз самые недовольные (Кирик трижды при 3–6)
        if morale[n] < GLAD and tone in ("pleased", "delighted"):
            continue
        if tone:
            (praise if tone in ("pleased", "delighted") else blame).append({"name": n, "avg": avg, "games": g, "goals": goals, "tone": tone, "morale": morale[n]})
    return (sorted(praise, key=lambda r: (r["morale"] > 14, -r["avg"]))[:max(MAX_PRAISE, 2)] + sorted(blame, key=lambda r: r["avg"])[:MAX_BLAME])


def say(ptr, tone, why=None):
    """Выбрать вариант ступени tone и подтвердить. Возвращает (текст варианта, принято)."""
    if not open_talk(ptr):
        raise RuntimeError("экран общения не открылся")
    opts = [(a, t) for a, t in options() if PHRASE[tone] in t and t.startswith("Tell the press")]
    if len(opts) != 1:
        raise LookupError(f"вариант «{tone}» не найден: {[t for _, t in options()]}")
    U.press_addr(opts[0][0], None, None)
    time.sleep(1)
    ok = U.confirm_screen("OWN_PLAYER_INT_SCREEN")
    time.sleep(1.5)
    import fmapi
    fmapi.log({"type": "decision", "text": f"Игроку: {opts[0][1][:110]}", "detail": f"{why or ''}; {'принято' if ok else 'ОТКЛОНЕНО'}"})
    return opts[0][1], ok


def run(limit=None):
    import rating as R
    gd, pl = R.squad(mode="fast")
    ptr = {p["name"]: p["ptr"] for p in pl}
    import memory_db
    memory_db.sync()                                              # сначала прочитать новости: ответы на прошлые разговоры
    done = []
    for r in plan(gd)[:limit]:
        if r["name"] not in ptr:
            continue
        try:
            text, ok = say(ptr[r["name"]], r["tone"], f"средняя {r['avg']} за {r['games']} матчей, голов {r['goals']}")
        except Exception as e:
            done.append((r["name"], f"ошибка: {e}"))
            skips = json.load(open(SKIPS, encoding="utf-8")) if SKIPS.exists() else {}
            skips[r["name"]] = gd
            __import__("safe_json").dump(skips, SKIPS)
            # 22.12.2026 (пользователь): фразы не нашлось — экран
            # оставался открытым молча, следом шло сохранение. Теперь — запись в журнал и уход на экран тактики
            import fmapi
            fmapi.log({"type": "review", "text": f"Игроку {r['name']}: нужной фразы нет — пропуск на месяц",
                       "detail": f"хотели «{r['tone']}» (средняя {r['avg']}, мораль {r.get('morale')}); {str(e)[:200]}"})
            try:
                U.open_menu_link("Manager", "Baranovichi Tactics")
            except Exception:
                pass
            continue
        if ok:
            memory_db.add_talk(gd, r["name"], r["tone"], f"средняя {r['avg']} за {r['games']} матчей, голов {r['goals']}")
        done.append((r["name"], text, ok))
    return done


def morale_snapshot():
    """Мораль состава (PLAYER+0x48, 1..20) по датам → data/morale_track.json: измерить эффект похвалы, увидеть упавших."""
    import rating as R
    gd, pl = R.squad(mode="fast")
    path = DATA / "morale_track.json"
    tr = json.load(open(path, encoding="utf-8")) if path.exists() else {}
    tr[gd] = {p["name"]: M.mem(p["ptr"] + 0x48, 1)[0] for p in pl}
    __import__("safe_json").dump(tr, path)
    # 29.10.2011: сколько практики теряют без матчей, судили по одному травмированному (Ренатус 100 → 81), а здоровая основа за 9 дней без игр
    # осталась на 97–100 → пишем практику, силы и травму по дням: data/sharp_track.json {дата: {имя: [практика, силы, травма]}}
    path = DATA / "sharp_track.json"
    st = json.load(open(path, encoding="utf-8")) if path.exists() else {}
    st[gd] = {p["name"]: [round(p.get("sharp") or 0, 1), round(p.get("condition") or 0, 1), int(bool(p.get("injured")))] for p in pl}
    __import__("safe_json").dump(st, path)
    return gd, tr[gd]


def survey():
    import rating as R
    gd, pl = R.squad(mode="fast")
    res = {}
    for p in pl:
        try:
            res[p["name"]] = [t for _, t in options()] if open_talk(p["ptr"]) else ["(не открылось)"]
        except Exception as e:
            res[p["name"]] = [f"(ошибка: {e})"]
    json.dump({"date": gd, "options": res}, open(DATA / "talk_options.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    return res


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    cmd = sys.argv[1] if len(sys.argv) > 1 else "plan"
    if cmd == "survey":
        for n, o in survey().items():
            print(n, "—", " | ".join(o))
    elif cmd == "morale":
        gd, m = morale_snapshot()
        print(gd, sorted(m.items(), key=lambda x: x[1]))
    elif cmd == "run":
        for d in run(int(sys.argv[2]) if len(sys.argv) > 2 else None):
            print(d)
    else:
        import rating as R
        for r in plan(R.squad(mode="fast")[0]):
            print(r)
