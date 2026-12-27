"""Тактика под соперника — детерминированно, без ИИ (запрос пользователя 14.12).

  python -I opponent.py Minsk     → план против клуба (короткое имя табло) + причины; data/opponent_plan.json

Линии 4-4-2 (rating.SLOTS_442: GK, DR, DL, DC, DC, MR, ML, MC, MC, FC, FC), сила в роли — rating.role_score;
лучший XI соперника — formation.best_xi на его основной команде (как pitch.league_xi).
Сравнения (наше − их):
  атака     = наши FC (+½ фланговых полузащитников) − их защита (DC, DR, DL)
  оборона   = наша защита − их FC (+½ фланговых)
  центр     = наши MC − их MC
  фланги    = наши MR, ML, DR, DL − их MR, ML, DR, DL
Правила поверх стиля пользователя (tactics.ATTACKING — открытый атакующий футбол):
  атака ≥ +1          → менталитет 19, темп 17 (давим слабую защиту)
  оборона ≤ −1.5      → менталитет 15, линия 9 (глубже), прессинг 13, контратака (их атака заметно сильнее)
  оборона −1.5..−0.5  → линия 6 (не самая высокая)
  центр ≤ −1          → стиль паса 9 (короче), темп 13 — держать мяч, не терять в середине
  центр ≥ +1          → темп 17
  фланги ≥ +1         → ширина 18 (играть через края); ≤ −1 → ширина 12 (через центр)
  общий перевес ≥ +1  → офсайд-ловушка и высокая линия сохраняются; ≤ −1 → контратака
"""
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "fmhook"))
sys.path.insert(0, str(HERE.parent / "auto"))
import fmmem as M  # noqa: E402
import rating as R  # noqa: E402

DATA = HERE.parent / "data"
DEF, MIDC, WIDE, FC = (1, 2, 3, 4), (7, 8), (5, 6, 1, 2), (9, 10)


def _mean(xs):
    return sum(xs) / len(xs) if xs else 0.0


def opponent_xi(short):
    import export_state as ES
    import formation as F
    import match_analysis as A
    club = A.find_club_by_short(short)
    if not club:
        return None
    n, team = A._main_team(club)
    team = league_team(short) or team          # 12.11: у Слонима самой большой командой был резерв
    n = len(M.team_players(team)) if team else n
    if n < 11:
        return None
    gd = ES.fm_date_to_iso(M.u32(ES.CURRENT_DATE))
    pl = []
    for ptr in M.team_players(team):
        try:
            p = ES.read_player(ptr, gd)
        except Exception:
            continue
        if any(not 0 <= v <= 20 for v in (p.get("attrs") or {}).values()):
            continue
        p["scores"] = {k: R.role_score(p, k) for k in R.ROLE_POS}
        pl.append(p)
    if len(pl) < 11:
        return None
    _, xi = F.best_xi(pl, R.SLOTS_442)
    return [v for _, _, v in xi], [n for _, n, _ in xi]


def formation_guess(short):
    """Вероятная схема соперника (без ИИ): для каждой схемы formation.FORMATIONS — лучший XI по оценкам с учётом знания
    позиции; схема, где сумма максимальна, = та, под которую у соперника есть игроки (ИИ-тренеры выбирают так же).
    14.12: настоящий выбор ИИ (колонка Pkd = свойство строки 'Pccj') из памяти пока не прочитан — это приближение.
    Проверка: Мозырь — по экрану игры (Pkd) 4-4-2."""
    import export_state as ES
    import formation as F
    import match_analysis as A
    club = A.find_club_by_short(short)
    if not club:
        return None
    n, team = A._main_team(club)
    team = league_team(short) or team          # 12.11: у Слонима самой большой командой был резерв
    n = len(M.team_players(team)) if team else n
    gd = ES.fm_date_to_iso(M.u32(ES.CURRENT_DATE))
    pl = []
    for ptr in M.team_players(team):
        try:
            p = ES.read_player(ptr, gd)
        except Exception:
            continue
        if any(not 0 <= v <= 20 for v in (p.get("attrs") or {}).values()):
            continue
        p["scores"] = {k: R.role_score(p, k) * (0.5 + 0.5 * R.familiarity(p["position_raw"], k)) for k in R.ROLE_POS}
        pl.append(p)
    if len(pl) < 11:
        return None
    totals = {}
    for name, slots in F.FORMATIONS.items():
        total, xi = F.best_xi(pl, slots)
        totals[name] = round(total, 2)
    best = max(totals, key=totals.get)
    margin = (totals[best] - totals["4-4-2"]) / max(totals["4-4-2"], 1e-6)
    # 14.12: суммы схем отличаются на доли процента (Мозырь: 4-1-2-1-2 117.66 vs 4-4-2 117.32, а по экрану игры 4-4-2)
    # → при перевесе < 1.5% считаем 4-4-2 (схема по умолчанию в лиге) и помечаем низкую уверенность
    if margin < 0.015:
        best, conf = "4-4-2", "низкая"
    else:
        conf = "средняя"
    return {"formation": best, "confidence": conf, "totals": dict(sorted(totals.items(), key=lambda x: -x[1]))}


def our_xi():
    _, pl = R.squad()
    unav = R.unavailable()
    xi, _ = R.pick_442(pl, exclude=list(unav))
    return [p["scores"][R.SLOTS_442[i]] for i, p in enumerate(xi)], [p["name"] for p in xi]



def our_ca():
    """Средний CA нашего XI (выбор движка без недоступных)."""
    _, pl = R.squad()
    unav = R.unavailable()
    xi, _ = R.pick_442(pl, exclude=list(unav))
    return _mean([p.get("ca") or 0 for p in xi])


def league_team(short):
    """Команда соперника из таблицы нашей лиги (по короткому имени табло) — однозначно, без поиска по всей базе."""
    import export_state as ES
    import fmlayout as L
    import diagnose as D
    club = ES.find_club(D.CLUB)
    comp = M.u32(D.club_teams(club)[0] + L.TEAM["comp"])
    for st in ES._stages_of(comp)[:1]:
        rows, n = M.u32(st + L.LEAGUE_STAGE["rows"]), M.u32(st + L.LEAGUE_STAGE["count"]) & 0xFF
        for i in range(n):
            t = M.u32(rows + i * L.TABLE_ROW_SIZE)
            if M.fm_string(M.u32(t + L.TEAM["club"]) + L.CLUB["name_short"]) == short:
                return t
    return 0


def any_team(short):
    """Основа соперника, откуда бы он ни был: наша лига → матч в календаре (там указатель TEAM) → клуб по имени (12.03.2007: кубок, товарищеские)."""
    t = league_team(short)
    if t:
        return t
    try:
        import fixtures
        f = next((x for x in fixtures.fixtures() if x["opponent"] == short and x.get("opp_team")), None)
        if f:
            return int(f["opp_team"], 16)
    except Exception:
        pass
    import match_analysis as A
    club = A.find_club_by_short(short)
    return M.u32(M.u32(club + 0x68)) if club else 0      # первая команда клуба — основа (наибольшая по числу бывает резервом)


def team_ca(team):
    """Средний CA топ-11 команды по указателю TEAM (календарь даёт его прямо — 15.12: МТЗ-РИПО из высшей лиги не в
    нашей таблице, поиск по короткому имени мог взять другой клуб)."""
    import struct
    ca = sorted((struct.unpack("<h", M.mem(p + 0x14, 2))[0] for p in M.team_players(team)), reverse=True)
    return _mean(ca[:11])


def their_ca(short):
    """Средний CA топ-11 основной команды соперника (CA игры, PLAYER+0x14)."""
    import struct
    import match_analysis as A
    team = league_team(short)               # 15.12: find_club_by_short путает клубы (Minsk → 51.5 вместо 80.3)
    if not team:
        club = A.find_club_by_short(short)
        if not club:
            return 0.0
        _, team = A._main_team(club)
    ca = sorted((struct.unpack("<h", M.mem(p + 0x14, 2))[0] for p in M.team_players(team)), reverse=True)
    return _mean(ca[:11])

def plan(short):
    import tactics as T
    opp = opponent_xi(short)
    ours, our_names = our_xi()
    if not opp and any_team(short) and team_ca(any_team(short)):      # 04.07.2011: у андоррцев в базе 4 игрока — состава нет, но уровень известен
        ca_us, ca_them = our_ca(), team_ca(any_team(short))
        ca = round(100 * (ca_us - ca_them) / max(ca_them, 1), 1)
        base = max(8, min(15, 11 + round(ca / 6)))
        return {"opponent": short, "diff": {"ca": ca}, "plan": {**T.ATTACKING, "mentality": base, "creative_freedom": 11, "passing_style": 11, "tempo": 11 if base <= 11 else 13,
                "width": 13, "closing_down": 12, "time_wasting": 4 if base >= 11 else 8, "defensive_line": 11 if base >= 10 else 13},
                "flags": {"play_offside": False, "counter_attack": ca <= -6}, "why": [f"состав соперника неполный, по уровню: {ca_us:.0f} против {ca_them:.0f} ({ca:+}%) → настрой {base}"]}
    if not opp:
        return {"opponent": short, "plan": dict(T.ATTACKING), "flags": dict(T.ATTACKING_FLAGS),
                "why": ["соперник не найден — базовый атакующий стиль"]}
    theirs, their_names = opp
    # роли в разных шкалах (FC и DC несравнимы напрямую) → нормируем на средний уровень лиги по позиции (league_xi)
    lg = json.load(open(DATA / "league_xi.json", encoding="utf-8")) if (DATA / "league_xi.json").exists() else {"teams": {}}
    cols = [t["slots"] for t in lg.get("teams", {}).values()]
    avg = [(_mean([c[i] for c in cols]) or 1.0) if cols else 1.0 for i in range(11)]
    ro = [ours[i] / avg[i] for i in range(11)]
    rt = [theirs[i] / avg[i] for i in range(11)]
    pct = lambda x: round(100 * x)              # разница в % от уровня лиги
    d = {
        "атака": pct(_mean([ro[i] for i in FC] + [ro[5], ro[6]]) - _mean([rt[i] for i in DEF])),
        "оборона": pct(_mean([ro[i] for i in DEF]) - _mean([rt[i] for i in FC] + [rt[5], rt[6]])),
        "центр": pct(_mean([ro[i] for i in MIDC]) - _mean([rt[i] for i in MIDC])),
        "фланги": pct(_mean([ro[i] for i in WIDE]) - _mean([rt[i] for i in WIDE])),
        "всё": pct(_mean(ro) - _mean(rt)),
    }
    # 15.12 (работа над ошибками): сила сторон — по CA игры (наш XI против топ-11 соперника). Линейные сравнения
    # role_score выше давали −214% (нормировка league_xi устарела) → настрой 5 и «ва-банк» — пропускали.
    # База — близко к стандартной тактике игры (ползунки ~10–11, без офсайд-ловушки): игра сама прогнозирует нам 7-е
    # место, т.е. «нейтрально» мы выше, чем играли с экстремальными установками.
    ca_us, ca_them = our_ca(), their_ca(short)
    d["ca"] = round(100 * (ca_us - ca_them) / max(ca_them, 1), 1) if ca_us and ca_them else 0.0
    base = max(8, min(15, 11 + round(d["ca"] / 6)))
    p = dict(T.ATTACKING)
    p.update(mentality=base, creative_freedom=11, passing_style=11, tempo=11 if base <= 11 else 13, width=13,
             closing_down=12, time_wasting=4 if base >= 11 else 8, defensive_line=11 if base >= 10 else 13)
    flags = {"play_offside": False, "counter_attack": d["ca"] <= -6}
    why = [f"CA: наш XI {ca_us:.1f} против {ca_them:.1f} ({d['ca']:+}%) → настрой {base} (равные = 11), "
           f"ширина 13 (плотная команда), линия {p['defensive_line']} (норма), без офсайд-ловушки"]
    if flags["counter_attack"]:
        why.append("соперник сильнее по CA (≤ −6%) → контратака")
    if not why:
        why.append("силы близки — базовый открытый атакующий стиль")
    out = {"opponent": short, "diff": d, "plan": p, "flags": flags, "why": why,
           "ours": [round(x, 2) for x in ours], "theirs": [round(x, 2) for x in theirs], "their_xi": their_names}
    __import__("safe_json").dump(out, DATA / "opponent_plan.json")
    return out


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    o = plan(sys.argv[1] if len(sys.argv) > 1 else "Minsk")
    print(o["opponent"], o.get("diff"))
    for w in o["why"]:
        print("  -", w)
    print("установки:", o["plan"], o["flags"])
