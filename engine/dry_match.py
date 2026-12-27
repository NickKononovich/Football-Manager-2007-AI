"""Холостой прогон кода матча на записанной игре (16.12): без нажатий, без записи в игру, журнал и данные.
  python dry_match.py [дата]   — подготовка, указания до свистка, решения каждые 5 минут, замены, разбор после матча

Подменяется всё, что трогает игру: экран тактики, сессия, замены, журнал. Чтение памяти (игроки, уровни) — настоящее."""
import copy
import json
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "fmhook"), str(HERE.parent / "auto")]
DATA = HERE.parent / "data"


def main(day="2006-11-12"):
    import fmapi
    import fmmem as M
    import loss_review as LR
    import match as MA
    import match_brain as MB
    import opponent as O
    import prep
    import tactics as T
    say = lambda e: print(f"   [{e.get('type')}] {e.get('text')} | {str(e.get('detail') or '')[:170]}")
    fmapi.log = say
    tmp = Path(tempfile.mkdtemp())
    LR.OUT, LR.FORE, MB.LIVE, MB.ARCHIVE, MB.save = tmp / "r.json", tmp / "f.jsonl", tmp / "l.json", tmp / "a", lambda *a, **k: None
    d = json.load(open(DATA / "match_live" / f"{day}.json", encoding="utf-8"))
    us, home = d["us"], d["us"] == 0
    opp = d["away"] if home else d["home"]
    bad = []

    def step(name, fn):
        print("—", name)
        try:
            return fn()
        except Exception as e:
            import traceback
            bad.append(name)
            print("   СБОЙ", repr(e), traceback.format_exc().splitlines()[-3].strip())

    team = O.any_team(opp)
    f = step("подготовка", lambda: prep.prepare(opp, home, O.our_ca(), O.team_ca(team)))
    if f:
        print("  ", f[0], "|", f[2])
        import opp_scout
        import tac_flank
        print("   край:", step("край соперника", lambda: tac_flank.choose(f[0], opp_scout.report(opp)["zones"])))
        LR.remember(day, opp, home, f[1])
        MA.BASE_DIFF["ca"] = f[1]["eff"]
    # заявка соперника в «сессии»: место → указатель игрока, как ждём в живом матче
    byid = {str(M.u32(p + 0xEC)): p for p in M.team_players(team)}
    place = {k: byid.get(str(r[0]), 0) for k, r in enumerate(d["frames"][0]["rows"][1 - us])}
    FAKE, real, orders = 0x10, M.u32, {}

    def u32(a):
        k, rest = divmod(a - (FAKE + T.OPP_SHIFT + 0xFA0), 0x68)
        return place.get(k, 0) if 0 <= k < 23 and rest == 0 and a < 0x10000 else real(a)
    M.u32 = u32
    T.session = lambda wait=0: FAKE
    T.set_opposition = lambda o: orders.update(o) or dict(orders)
    T.apply_changes = lambda: None
    now = {"mentality": 11, "tempo": 11, "closing_down": 15, "defensive_line": 16, "time_wasting": 10, "width": 17}
    T.show = lambda: dict(now)
    T.set_team = lambda v, why="", apply=True: (now.update(v), print("   ползунки", v, "|", why[:110]))
    MA.scoreboard = lambda: (d["home"], d["away"], 0, 0, "00:00")
    MA.PRE.clear()
    step("указания до свистка", MA.prematch_orders)
    print("   поставлено:", dict(MA.PRE))
    # ход матча
    MA.open_tactics = lambda: True
    MA.resume = lambda: None
    MA.U.shown_screen = lambda: ("MATCH_SCREEN", 0)
    visits, mem = [], M.mem
    MA.confirm_tactics = lambda: visits.append(1) or "keep these changes"
    MA.prematch_roles = lambda title="": print("   роли:", title)
    MA.substitute = lambda o, i, why="", confirm=True: print("   замена:", why)
    M.mem = lambda a, n: bytes([3]) * n if a < 0x10000 else mem(a, n)
    MA.condition_subs_plan = lambda: [(3, 13, "Уходящий", "Входящий", "проверка")] if len(MB.REC["frames"]) > 3 else []
    MA.BRAIN.update(level=0, at=None, base=None, orders=dict(MA.PRE), orders_at=0 if MA.PRE else None)
    done = {"prep"} if MA.PRE else set()
    MB.REC.clear()
    MB.REC.update({**copy.deepcopy({k: v for k, v in d.items() if k != "frames"}), "frames": [], "actions": [], "checks": [], "live": True})
    time.sleep = lambda s: None
    fields = d["fields"]
    seen_sub = set()
    for fr in d["frames"]:
        MB.REC["frames"].append(fr)
        b = (d["home"], d["away"], fr["score"][0], fr["score"][1], f"{fr['min']:02d}:00")
        n = len(MB.REC["checks"])
        step_ok = None
        try:
            step_ok = MA.in_match_decision(b, done)
        except Exception as e:
            bad.append(f"решение {fr['min']}′")
            print("   СБОЙ", fr["min"], repr(e))
        for c in MB.REC["checks"][n:]:
            print(f"   {c['min']}′ {fr['score']} {c['text']} | {c['why'][:130]}")
        us_row = fr["rows"][us]
        slot = fr["min"] // 5
        if fr["min"] >= 30 and slot not in seen_sub and not seen_sub.add(slot):
            for s, r in enumerate(us_row[:11]):
                row = dict(zip(fields, r))
                gf, ga = fr["score"][us], fr["score"][1 - us]
                avg = sum(dict(zip(fields, q))["rating"] or 0 for q in us_row[:11]) / 11
                w = MB.sub_reason(row, MB.SLOTS[s], fr["min"], gf - ga, avg, 0)
                if w:
                    print(f"   {fr['min']}′ менять {d['people'][str(r[0])][0]}: {w}")
    M.mem = mem
    print("заходов в тактику по ходу матча:", len(visits))
    last = d["frames"][-1]["score"]
    step("разбор после матча", lambda: LR.after(day, last[us], last[1 - us]))
    print("ИТОГ:", "сбоев нет" if not bad else f"сбои: {bad}")
    return bad


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(bool(main(*sys.argv[1:2])))
