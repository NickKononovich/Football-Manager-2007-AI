"""Читает состояние игры из памяти и пишет его в data/state.json для пульта.

  python -I export_state.py [--club "FC Baranovichi"] [--loop 5]

Только чтение. Нужна запущенная копия игры с fmhook (для поиска объектов в куче).
"""
import argparse
import json
import struct
import sys
import time
from datetime import date, datetime, timedelta
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "fmhook"))
import fmmem as M  # noqa: E402
import fmlayout as L  # noqa: E402

DATA = HERE.parent / "data"
CURRENT_DATE = 0x016325B4   # текущая дата игры (DATE.value), проверено Continue 15.07 -> 17.07


def fm_date_to_iso(packed):
    year, day = packed >> 16, packed & 0xFFFF
    if not (1900 < year < 2200) or day > 366:
        return None
    return (date(year, 1, 1) + timedelta(days=day)).isoformat()


def find_club(name):
    return M.club_by_name(name)


def read_player(p, game_date):
    pd = M.u32(p + L.PLAYER["playing_data"])
    raw = M.mem(pd, 0x6C)
    dob = M.u32(p + L.PLAYER["dob"])
    dob_iso = fm_date_to_iso(dob)
    age = None
    if dob_iso and game_date:
        b, g = date.fromisoformat(dob_iso), date.fromisoformat(game_date)
        age = g.year - b.year - ((g.month, g.day) < (b.month, b.day))
    pos = raw[L.POSITIONS_OFF:L.POSITIONS_OFF + 25]
    best = L.positions_text(pos)
    attrs = {k: L.shown(raw[o]) for k, o in L.ATTR.items()}
    hidden = {k: L.shown(raw[o]) for k, o in L.HIDDEN.items()}
    return {
        "name": M.person_name(p), "age": age, "dob": dob_iso,
        "positions": best, "position_raw": list(pos),
        "attrs": attrs, "hidden": hidden,
    }


def read_block(row, off):
    b = row[off:off + 12]
    pl, _, w, d, l, _, gf, ga, pts = struct.unpack("<BBBBBBHHH", b)
    return {"p": pl, "w": w, "d": d, "l": l, "gf": gf, "ga": ga, "pts": pts}


def _stages_of(comp):
    """15.12: LEAGUE_STAGE соревнования — через COMP+0x90 (массив, [0] = стадия); поиск по RTTI находил не все
    стадии (наша Первая лига Беларуси не находилась → таблица была пустой)."""
    out = []
    try:
        arr = M.u32(comp + 0x90)
        s = M.u32(arr) if arr else 0
        if s and M.rtti(s) == ".?AVLEAGUE_STAGE@@":
            out.append(s)
    except OSError:
        pass
    stages, _ = M.steady("LEAGUE_STAGE")
    return out + [s for s in stages if s not in out]


def read_table(comp, my_team):
    for s in _stages_of(comp):
        try:
            if M.u32(s + L.LEAGUE_STAGE["comp"]) != comp:
                continue
            # 15.12: число команд и место — байты (старшие байты слова — мусор: 0x232f220e → 14)
            rows_p, n = M.u32(s + L.LEAGUE_STAGE["rows"]), M.u32(s + L.LEAGUE_STAGE["count"]) & 0xFF
        except OSError:
            continue
        if not 2 <= n <= 40:
            continue
        out = []
        for i in range(n):
            r = M.mem(rows_p + i * L.TABLE_ROW_SIZE, L.TABLE_ROW_SIZE)
            team = struct.unpack_from("<I", r, 0)[0]
            club = M.u32(team + L.TEAM["club"])
            tot = read_block(r, L.TABLE_BLOCKS["total"])
            row = {"pos": (struct.unpack_from("<I", r, 4)[0] & 0xFF) + 1, "club": M.fm_string(club + L.CLUB["name_short"]),
                   "p": tot["p"], "w": tot["w"], "d": tot["d"], "l": tot["l"], "gf": tot["gf"], "ga": tot["ga"],
                   "gd": tot["gf"] - tot["ga"], "pts": tot["pts"],
                   "home": read_block(r, L.TABLE_BLOCKS["home"]), "away": read_block(r, L.TABLE_BLOCKS["away"])}
            if team == my_team:
                row["me"] = True
            out.append(row)
        return sorted(out, key=lambda r: r["pos"])
    return []


def export(club_name):
    M.attach()
    game_date = fm_date_to_iso(M.u32(CURRENT_DATE))
    club = find_club(club_name)
    teams_p, teams_n = M.u32(club + L.CLUB["teams"] + 4), M.u32(club + L.CLUB["teams"] + 8) & 0xFF   # 15.12: байт, старшие — мусор (0x0D84A602 → 2)
    teams = struct.unpack(f"<{teams_n}I", M.mem(teams_p, 4 * teams_n))
    first = teams[0]
    comp = M.u32(first + L.TEAM["comp"])
    squad = [read_player(p, game_date) for p in M.team_players(first)]
    rows = read_table(comp, first)
    me = next((r for r in rows if r.get("me")), None)
    fin = M.u32(club + L.CLUB["finance"])
    rate = L.GBP_TO_DISPLAY
    finance = {"balance": round(M.u32(fin + L.CLUB_FINANCE["balance_gbp"]) * rate),
               "transfer_budget": round(M.u32(fin + L.CLUB_FINANCE["transfer_budget_season_gbp"]) * rate),
               "currency_note": f"в игре фунты, показано в $ по курсу {rate}"}
    ping = M.get("/ping")
    state_path = DATA / "state.json"
    try:
        state = json.loads(state_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        state = {}
    state.update({
        "demo": False,
        "source": {"read_at": datetime.now().isoformat(timespec="seconds"), "pid": ping["pid"],
                   "fmhook": ping["fmhook"], "note": "только чтение памяти"},
        "game": {"date": game_date, "club": M.fm_string(club + L.CLUB["name_short"]),
                 "league": M.fm_string(comp + 0x24), "season": (fm_date_to_iso(M.u32(CURRENT_DATE)) or "")[:4]},
        "squad_list": squad,
        "table": {"position": me["pos"] if me["p"] else None,      # 21.12.2026: до первого тура место — алфавит, не показываем
                   "played": me["p"], "points": me["pts"], "gd": me["gd"], "rows": rows,
                  "total_rounds": (len(rows) - 1) * 2} if me else None,
        "finance": finance,
    })
    try:                                          # 16.12.2010 (пользователь): группа или стадия еврокубка — на первую страницу пульта
        state["euro"] = __import__("euro_table").euro()
        state["cup"] = __import__("euro_table").cup()
    except Exception as e:
        state["euro"] = None
        log_event({"type": "alert", "text": "Таблица еврокубка для пульта не собрана", "detail": repr(e)[:150]})
    state.setdefault("modes", {"info": "full", "decisions": "show"})
    DATA.mkdir(parents=True, exist_ok=True)
    tmp = state_path.with_suffix(".tmp")
    tmp.write_text(json.dumps(state, ensure_ascii=False, indent=1), encoding="utf-8")
    import time
    for i in range(10):                      # 15.12: WinError 5 — файл держит читатель (пульт) → повторить
        try:
            tmp.replace(state_path)
            break
        except PermissionError:
            time.sleep(0.3 * (i + 1))
    else:
        tmp.replace(state_path)
    return state


def log_event(ev):
    ev.setdefault("ts", datetime.now().isoformat(timespec="seconds"))
    with open(DATA / "events.jsonl", "a", encoding="utf-8") as f:
        f.write(json.dumps(ev, ensure_ascii=False) + "\n")


def main():
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("--club", default="FC Baranovichi")
    ap.add_argument("--loop", type=float, default=0, help="повторять каждые N секунд")
    a = ap.parse_args()
    first = True
    while True:
        st = export(a.club)
        if first:
            log_event({"type": "system", "level": "info", "game_date": st["game"]["date"],
                       "text": f"Подключено к игре (pid {st['source']['pid']}): {st['game']['club']}, "
                               f"{st['game']['league']}, игроков основы {len(st['squad_list'])}. Только чтение."})
            print(f"{st['game']['club']} · {st['game']['league']} · {st['game']['date']} · {len(st['squad_list'])} игроков")
            first = False
        if not a.loop:
            break
        time.sleep(a.loop)


if __name__ == "__main__":
    main()
