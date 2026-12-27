"""Глубокий разбор матча — детерминированные правила, без ИИ: что хорошо, что плохо, что улучшить.

  python -I match_analysis.py            — разобрать последний отчёт из data/matches.jsonl → data/analyses.jsonl + журнал
Вызывается автоматически из match_report.after() после каждого матча.

Разделы:
  итог        — результат, разница, дома/в гостях
  составы     — сила нашего XI по слотам (rating.py) против лучшего XI соперника; разница = ожидание
  игроки      — оценки и голы за матч (разница сезонной статистики), лучшие/провалы, против силы в роли
  позиции     — кто играл не на своей позиции (сила в слоте ниже лучшей роли на 1.5+)
  доступность — недоступные (травма / дисквалификация / не заявлен) и ширина скамейки
  замены      — замены движка за матч (журнал), ошибки
  тактика     — что было выставлено (журнал «Тактика перед матчем»)
  статистика  — удары/владение/моменты: НЕ ИЗМЕРЕНО (GAME_MATCH_STATS ещё не сопоставлен с полями) — помечается честно
  улучшить    — правила по всем разделам → список действий с приоритетом
"""
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "fmhook"))
import fmapi  # noqa: E402
import fmmem as M  # noqa: E402
import rating as R  # noqa: E402

DATA = HERE.parent / "data"
OUR = "Baranovichi"


CLUB_INDEX = DATA / "club_index.json"


def _club_names(c):
    out = []
    for off in (0x20, 0x30, 0x40):
        try:
            out.append(M.fm_string(c + off))
        except Exception:
            out.append(None)
    return out


def _match(names, name):
    return any(s and (s == name or s.endswith((" " + name, "-" + name)) or s.startswith(name + " ")) for s in names)


_STAT_OFF = {"shots": 0x18, "shots_on": 0x19, "goals": 0x13, "assists": 0x1A, "tackles_att": 0x45, "tackles_won": 0x46,
             "headers_att": 0x48, "headers_won": 0x49, "interceptions": 0x4B, "fouls": 0x1C, "pass_att": 0x42, "pass_ok": 0x43}


def _team_stats(rows):
    """Сумма показателей команды из снимка match.player_stats (поля или raw = байты записи +0x10..+0x50)."""
    tot = {k: 0 for k in _STAT_OFF}
    for r in rows or []:
        raw = bytes.fromhex(r["raw"]) if r.get("raw") else None
        for k, o in _STAT_OFF.items():
            v = r.get(k)
            if v is None and raw and 0x10 <= o < 0x10 + len(raw):
                v = raw[o - 0x10]
            tot[k] += v or 0
    return tot


def _main_team(c):
    """Команда клуба с наибольшим числом игроков: CLUB+0x68 — массив TEAM*, +0x6C — число."""
    arr, n = M.u32(c + 0x68), M.u32(c + 0x6C) & 0xFF
    best = (0, None)
    for i in range(min(n, 8)):
        t = M.u32(arr + 4 * i)
        if M.rtti(t) == ".?AVTEAM@@":
            n_pl = len(M.team_players(t))
            if i == 0 and n_pl >= 16:                  # 16.12: наш дубль стал больше основы — основа всегда первая
                return n_pl, t
            best = max(best, (n_pl, t), key=lambda x: x[0])
    return best


def _full_index():
    """Индекс всех клубов {имя: [адреса]} — один полный проход (минуты), затем из файла; адреса проверяются."""
    if CLUB_INDEX.exists():
        idx = json.load(open(CLUB_INDEX, encoding="utf-8"))
        if idx.get("__complete__"):
            names = [(k, v[0]) for k, v in idx.items() if k != "__complete__" and isinstance(v, list)]
            probe = names[::max(1, len(names) // 12)]

            def same(k, a):
                try:
                    return k in _club_names(int(a, 16))
                except Exception:
                    return False
            if probe and all(same(k, a) for k, a in probe):          # 31.03.2007: после перезапуска адреса другие, одной проверки мало
                return idx
    idx = {}
    for c in M.club_table():
        for s in set(filter(None, _club_names(c))):
            idx.setdefault(s, []).append(hex(c))
    idx["__complete__"] = True
    json.dump(idx, open(CLUB_INDEX, "w", encoding="utf-8"), ensure_ascii=False)
    return idx


def find_club_by_short(name):
    """Клуб по короткому имени табло: все клубы, чьё имя совпадает (точно / «… name» / «…-name» / «name …»), из них —
    с наибольшей командой. 13.05: «Mozyr» первым совпал «MPKC Mozyr» (0 игроков) — а играли со «Славией»."""
    idx = _full_index()
    cands = {a for k, v in idx.items() if k != "__complete__" and _match([k], name) for a in v}
    best = (0, None)
    for a in cands:
        c = int(a, 16)
        n, _ = _main_team(c)
        if n > best[0]:
            best = (n, c)
    return best[1]


def team_strength(club):
    """Лучший XI 4-4-2 по rating.py для любого клуба: (сумма силы по слотам, средняя, XI)."""
    import struct
    n, team = _main_team(club)
    if n < 11:
        raise LookupError(f"у клуба нет команды из 11+ игроков ({n})")
    if team is None:                               # у части клубов +0x68 устроен иначе — TEAM по обратной ссылке +0x38
        r = M.scan(hex_=struct.pack("<I", club).hex(), limit=2000)
        hits = r[0] if isinstance(r, tuple) else r
        teams = [(int(h, 16) if isinstance(h, str) else h) - 0x38 for h in hits]
        teams = [t for t in teams if M.rtti(t) == ".?AVTEAM@@"]
        teams.sort(key=lambda t: -len(M.team_players(t)))
        team = teams[0]
    gd = R.ES.fm_date_to_iso(M.u32(R.ES.CURRENT_DATE))
    pl = []
    for ptr in M.team_players(team):
        try:
            p = R.ES.read_player(ptr, gd)
        except Exception:                          # у части игроков базы нет имени/фамилии — пропустить
            continue
        p["scores"] = {r: round(R.role_score(p, r), 2) for r in R.ROLE_POS}
        p["best_role"] = max(p["scores"], key=p["scores"].get)
        p["best"] = p["scores"][p["best_role"]]
        pl.append(p)
    xi, _ = R.pick_442(pl)
    vals = [p["scores"][R.SLOTS_442[i]] for i, p in enumerate(xi)]
    return round(sum(vals), 1), round(sum(vals) / len(vals), 2), [(R.SLOTS_442[i], p["name"], v) for i, (p, v) in enumerate(zip(xi, vals))]


def our_lineup_strength():
    cfg = json.load(open(HERE.parent / "auto" / "lineup_current.json", encoding="utf-8"))
    _, pl = R.squad()
    by = {p["name"]: p for p in pl}
    rows = []
    for i, n in enumerate(cfg["xi"]):
        p = by.get(n)
        if p:
            v = p["scores"][R.SLOTS_442[i]]
            rows.append((R.SLOTS_442[i], n, v, p["best_role"], p["best"]))
    vals = [r[2] for r in rows]
    return round(sum(vals), 1), round(sum(vals) / max(1, len(vals)), 2), rows, cfg.get("subs", []), by


def events_for(date):
    out = []
    for line in open(DATA / "events.jsonl", encoding="utf-8"):
        try:
            e = json.loads(line)
        except Exception:
            continue
        if e.get("game_date") == date:
            out.append(e)
    return out


def analyze(rep):
    date, board = rep["date"], rep.get("board") or ["?", "?", 0, 0, ""]
    home, away, hg, ag = board[0], board[1], int(board[2]), int(board[3])
    at_home = home == OUR
    gf, ga = (hg, ag) if at_home else (ag, hg)
    opp = away if at_home else home
    res = "победа" if gf > ga else "ничья" if gf == ga else "поражение"
    good, bad, improve = [], [], []

    # составы
    our_sum, our_avg, our_rows, subs, by = our_lineup_strength()
    oc = find_club_by_short(opp)
    opp_sum = opp_avg = None
    if oc:
        try:
            opp_sum, opp_avg, _ = team_strength(oc)
        except Exception:
            pass
    if opp_avg is not None:
        diff = round(our_avg - opp_avg, 2)
        exp = "фаворит" if diff > 0.4 else "аутсайдер" if diff < -0.4 else "равные"
        if res == "победа" and exp != "фаворит":
            good.append(f"победа при силе {exp} ({our_avg} против {opp_avg})")
        if res == "ничья" and exp == "аутсайдер":
            good.append(f"ничья против более сильного соперника ({our_avg} против {opp_avg})")
        if res == "поражение" and exp == "фаворит":
            bad.append(f"поражение, будучи фаворитом по силе ({our_avg} против {opp_avg}) — тактика/форма/доступность")
        if diff < -0.4:
            improve.append((1, f"соперник сильнее по составу ({opp_avg} против {our_avg}) — усиление состава"))
    else:
        exp = "неизвестно"

    # игроки
    pls = rep.get("players", [])
    if pls:
        avg_r = sum(p["rating"] for p in pls) / len(pls)
        for p in pls:
            if p["rating"] >= 8 or p["goals"]:
                good.append(f"{p['name']}: оценка {p['rating']}" + (f", голов {p['goals']}" if p["goals"] else ""))
            if p["rating"] <= 5 or p["rating"] <= avg_r - 1.5:
                bad.append(f"{p['name']}: оценка {p['rating']} (средняя команды {avg_r:.1f})")
                improve.append((3, f"{p['name']} — провал (оценка {p['rating']}): разобрать роль/форму, кандидат на скамейку"))
    else:
        bad.append("оценки игроков ещё не получены (статистика сезона не обновилась)")

    # позиции
    for slot, n, v, br, bv in our_rows:
        if bv - v >= 1.5:
            bad.append(f"{n} играл {slot} ({v:.1f}), лучшая роль {br} ({bv:.1f})")
            improve.append((2, f"позиция {slot}: нужен игрок роли (сейчас {n} {v:.1f} вне позиции)"))

    # статистика игроков по ходу матча (match.player_stats, последний снимок до свистка; id = игрок +0xEC)
    live = []
    lp = DATA / "match_players_last.json"
    if lp.exists():
        try:
            snap = json.load(open(lp, encoding="utf-8"))
            if snap.get("board") and snap["board"][:2] == board[:2]:
                import struct as _st
                ours = snap["teams"][0 if at_home else 1]
                names = {}
                club = R.ES.find_club("FC Baranovichi")
                team = _st.unpack("<I", M.mem(M.u32(club + 0x68), 4))[0]
                for ptr in M.team_players(team):
                    names[_st.unpack("<i", M.mem(ptr + 0xEC, 4))[0]] = M.person_name(ptr)
                for r in ours:
                    if r["passes"] or r["condition"] < 100:
                        live.append({**r, "name": names.get(r["id"], f"id {r['id']}"), "clock": snap["clock"]})
        except Exception as e:
            bad.append(f"статистика игроков не прочитана: {e}")
    gk_names = {p["name"] for p in R.squad()[1] if p["best_role"] == "GK"}
    field = [r for r in live if r["name"] not in gk_names]
    tp, tok = sum(r["passes"] for r in field), sum(r["passes_ok"] for r in field)
    team_acc = round(100 * tok / tp) if tp >= 50 else None
    if team_acc is not None and team_acc < 65:        # проблема команды, а не игроков (24.05: у всех ~45%)
        bad.append(f"точность передач команды {team_acc}% ({tok}/{tp})")
        improve.append((2, f"передачи команды {team_acc}%: короче пас (passing_style ниже), темп ниже, меньше свободы"))
    for r in live:
        acc = round(100 * r["passes_ok"] / r["passes"]) if r["passes"] >= 8 and r["name"] not in gk_names else None
        if acc is not None and team_acc is not None and acc >= team_acc - 15:
            acc_flag = False
        else:
            acc_flag = acc is not None and acc < 60
        if acc_flag:
            bad.append(f"{r['name']}: точность передач {acc}% ({r['passes_ok']}/{r['passes']})")
            improve.append((3, f"{r['name']} — точность передач {acc}%: ниже творческая свобода/короче пас для роли или замена"))
        if acc is not None and acc >= 85 and r["passes"] >= 20:
            good.append(f"{r['name']}: передачи {acc}% ({r['passes_ok']}/{r['passes']})")
        if r["condition"] < 65 and not r.get("off_min"):
            bad.append(f"{r['name']}: кондиция к {r['clock']} — {r['condition']}%, не заменён")
            improve.append((2, f"замены по кондиции: {r['name']} доиграл с {r['condition']}% — менять при <65% после 60'"))

    # командная статистика по ходу матча (14.12: раскладка записи 0x54 — match.PLAYER_STAT_OFF; старые снимки — из raw)
    team_stats = None
    try:
        snap = json.load(open(lp, encoding="utf-8")) if lp.exists() else None
        if snap and snap.get("board") and snap["board"][:2] == board[:2]:
            tt = [_team_stats(snap["teams"][0 if at_home else 1]), _team_stats(snap["teams"][1 if at_home else 0])]
            us, them = tt
            team_stats = {"clock": snap.get("clock"), "us": us, "them": them}
            if us and them:
                good_bad = lambda ok: good if ok else bad
                line = (f"удары {us['shots']}:{them['shots']}, в створ {us['shots_on']}:{them['shots_on']}, "
                        f"отборы {us['tackles_won']}/{us['tackles_att']} против {them['tackles_won']}/{them['tackles_att']}, "
                        f"головой {us['headers_won']}/{us['headers_att']}")
                good_bad(us["shots"] >= them["shots"]).append(f"статистика ({snap['clock']}): {line}")
                if us["shots"] and us["shots_on"] / us["shots"] < 0.35:
                    improve.append((2, f"удары в створ {us['shots_on']}/{us['shots']}: бить из лучших позиций — меньше "
                                       f"дальних (тренировки: Shooting атаке ↑), больше передач в штрафную"))
                if them["shots"] >= max(1, us["shots"]) * 1.6:
                    improve.append((2, f"соперник бил {them['shots']} раз против наших {us['shots']}: плотнее середина, "
                                       f"линия ниже/прессинг выше по плану против соперника"))
                if us["headers_att"] >= 6 and us["headers_won"] / us["headers_att"] < 0.45:
                    improve.append((3, f"воздух проигран ({us['headers_won']}/{us['headers_att']}): сила/прыжок — "
                                       f"тренировки Strength, рослые центральные"))
                if us["tackles_att"] >= 8 and us["tackles_won"] / us["tackles_att"] < 0.6:
                    improve.append((3, f"отборы {us['tackles_won']}/{us['tackles_att']}: Defending защите ↑, плотная опека"))
    except Exception as e:
        bad.append(f"командная статистика не прочитана: {e}")

    # доступность
    unav = R.unavailable()
    if unav:
        bad.append("недоступны: " + ", ".join(f"{k} ({v[0] if isinstance(v, list) else v})" for k, v in unav.items()))
    if len(subs) < 5:
        bad.append(f"на скамейке только {len(subs)} запасных")
        improve.append((2, f"ширина состава: запасных {len(subs)} — нужны игроки (покупки/аренды/резерв)"))

    # события матча: замены, тактика
    evs = events_for(date)
    subs_ev = [e["text"] for e in evs if "Замена" in e.get("text", "") and e["type"] in ("decision", "action")]
    errors = [e["text"] for e in evs if "ошибочн" in e.get("text", "").lower()]
    tactic = [f'{e["text"]}: {e.get("detail") or ""}' for e in evs if e.get("text", "").startswith("Тактика")]
    tac_ev = [e for e in evs if e.get("text", "").startswith("Тактика")]
    if tac_ev and tac_ev[-1]["type"] == "alert":          # сбой без последующей успешной установки
        bad.append("тактика перед матчем не выставлена (см. журнал)")
        improve.append((1, "тактика не применилась — проверить tactics.set_team на этом матче"))
    if errors:
        bad.append("ошибки движка: " + "; ".join(errors))
    # счёт
    if ga >= 3:
        bad.append(f"пропущено {ga}")
        improve.append((2, "оборона: при отставании по силе — ниже линия обороны и меньше прессинга "
                           "(tactics.set_team: defensive_line, closing_down) до матча и при ведении в счёте"))
    if gf == 0:
        bad.append("ни одного гола")
        improve.append((2, "атака: нападающие по роли, установки атаки"))
    if ga == 0:
        good.append("сухой матч")
    if gf >= 3:
        good.append(f"забито {gf}")

    improve.append((4, "статистика матча (удары, владение, моменты) не измерена — сопоставить GAME_MATCH_STATS"))
    improve.sort(key=lambda x: x[0])
    return {"date": date, "opponent": opp, "home": at_home, "score": f"{gf}:{ga}", "result": res,
            "strength": {"our_avg": our_avg, "opp_avg": opp_avg, "expectation": exp},
            "lineup": [{"slot": s, "name": n, "score": v, "best_role": br, "best": bv} for s, n, v, br, bv in our_rows],
            "players": pls, "live_players": [{k: v for k, v in r.items() if k != "raw"} for r in live],
            "substitutions": subs_ev, "tactics": tactic, "unavailable": unav,
            "good": good, "bad": bad, "improve": [t for _, t in improve],
            "team_stats": team_stats,
            "not_measured": ["владение (поле найдено, объект — нет)", "моменты", "угловые", "карточки"]}


def main(rep=None):
    sys.stdout.reconfigure(encoding="utf-8")
    if rep is None:
        lines = [json.loads(l) for l in open(DATA / "matches.jsonl", encoding="utf-8") if l.strip()]
        rep = lines[-1]
    a = analyze(rep)
    with open(DATA / "analyses.jsonl", "a", encoding="utf-8") as f:
        f.write(json.dumps(a, ensure_ascii=False) + "\n")
    fmapi.log({"type": "review", "text": f"Разбор матча: {OUR} {a['score']} {a['opponent']} ({a['result']}, сила: {a['strength']['expectation']})",
               "detail": "хорошо: " + ("; ".join(a["good"]) or "—") + " | плохо: " + ("; ".join(a["bad"]) or "—")
                         + " | улучшить: " + "; ".join(a["improve"][:4])})
    return a


if __name__ == "__main__":
    a = main()
    for k in ("score", "result", "strength", "good", "bad", "improve"):
        print(k, ":", a[k])
