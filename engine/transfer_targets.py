"""Трансферные цели с контрактом (к окну 1.07–30.08): регион (scout.tier ≤ 1), 17–30 лет, прирост к нашему XI ≥ 1,
цена ≈ стоимость (ptr+0x24, £) ≤ трансферного бюджета клуба; ранжирование по «приросту на £1000» и по приросту.
Только чтение. CLI: python -I transfer_targets.py → data/transfer_targets.json
"""
import json, struct, sys, time
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "fmhook"), str(HERE.parent)]
import fmmem as M
import rating as R
import scout as SC
import fmlayout as L

DATA = HERE.parent / "data"
MIN_GAIN = 1.0


def budget_gbp():
    club = R.ES.find_club("FC Baranovichi")
    fin = M.u32(club + L.CLUB["finance"])
    return M.u32(fin + L.CLUB_FINANCE["transfer_budget_season_gbp"]), M.u32(fin + L.CLUB_FINANCE["balance_gbp"])


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    t0 = time.time()
    gd, squad = R.squad()
    unav = R.unavailable()
    xi, _ = R.pick_442(squad, exclude=list(unav))
    ours = [(R.SLOTS_442[i], p["name"], p["scores"][R.SLOTS_442[i]]) for i, p in enumerate(xi)]
    our_team = M.u32(M.u32(R.ES.find_club("FC Baranovichi") + 0x68))
    budget, balance = budget_gbp()
    cap = budget if budget > 0 else balance // 2        # 14.12: в сезоне бюджет £0 — план к лету от половины баланса
    out = []
    for pv in SC.all_players():
        try:
            nation = M.fm_string(M.u32(pv + 0x128) + 0x20)
        except Exception:
            continue
        if SC.tier(nation) > 1:
            continue
        team = M.u32(pv + 0x38)
        if not team or team == our_team:                 # без команды — свободные агенты (их ищет scout.py)
            continue
        value = struct.unpack("<i", M.mem(pv + 0x24, 4))[0]
        if value <= 0 or value > cap:
            continue
        try:
            p = R.ES.read_player(pv, gd)
        except Exception:
            continue
        age = p.get("age") or 0
        if not 17 <= age <= 30:
            continue
        scores = {r: R.role_score(p, r) for r in R.ROLE_POS}
        gains = [(round(scores[s] - have, 2), s, who, round(have, 2)) for s, who, have in ours if scores[s] - have >= MIN_GAIN]
        if not gains:
            continue
        g = max(gains)
        try:
            club = M.fm_string(M.u32(team + L.TEAM["club"]) + L.CLUB["name_short"])
        except Exception:
            club = "?"
        out.append({"name": p["name"], "age": age, "nation": nation, "club": club, "slot": g[1], "replaces": g[2],
                    "gain": g[0], "value_gbp": value, "price_usd": round(value * L.GBP_TO_DISPLAY),
                    "gain_per_k": round(g[0] / value * 1000, 3), "ca": p.get("ca"), "pa": p.get("pa"), "addr": hex(pv)})
    out.sort(key=lambda c: -c["gain_per_k"])
    by_slot = {}
    for c in sorted(out, key=lambda c: -c["gain"]):
        by_slot.setdefault(c["slot"], []).append(c)
    res = {"date": gd, "budget_gbp": budget, "cap_gbp": cap, "balance_gbp": balance, "count": len(out), "seconds": round(time.time() - t0, 1),
           "best_value": out[:30], "by_slot": {k: v[:10] for k, v in by_slot.items()}}
    __import__("safe_json").dump(res, DATA / "transfer_targets.json")
    print(f"{gd}: бюджет £{budget}, баланс £{balance}, потолок £{cap}; целей {len(out)} за {res['seconds']} с")
    for c in out[:15]:
        print(f"  {c['slot']:3} {c['name'][:22]:22} {c['age']:2} {c['nation'][:10]:10} {c['club'][:14]:14} +{c['gain']:<5} £{c['value_gbp']:<6} {c['gain_per_k']}/£1k")


if __name__ == "__main__":
    main()
