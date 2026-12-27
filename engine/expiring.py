"""Белорусские игроки других клубов, чей контракт скоро кончается (16.12.2026): свой, не легионер, и без платы за переход.
  python expiring.py [дней]   → data/expiring.json; только чтение и расчёт интереса игрой, ничего не предлагает

Контракт — как в contracts.read_memory: персона, vfunc +0xFC → команда, vfunc +0x174(команда) → контракт, конец +0x20/+0x22 (день года, год)."""
import datetime
import json
import struct
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "fmhook"), str(HERE.parent / "auto")]
import fmmem as M            # noqa: E402
import rating as R           # noqa: E402
import scout as SC           # noqa: E402
import willing as W          # noqa: E402

OUT = HERE.parent / "data" / "expiring.json"


def contract(pv):
    call = lambda vb, off, a="": int(M.get("/call", ro=1, fn=hex(M.u32(M.u32(vb) + off)), this=hex(vb), args=a)["ret"], 16)
    vb = pv + M.u32(M.u32(pv + 4) + 4) + 4
    team = call(vb, 0xFC)
    c = call(vb, 0x174, hex(team)) if team else 0
    if not c or M.rtti(c) != ".?AVFULL_CONTRACT@@":
        return None
    b = M.mem(c, 0x40)
    day, year = struct.unpack_from("<2H", b, 0x20)
    if not 2000 < year < 2100 or day > 366:
        return None
    return (datetime.date(year, 1, 1) + datetime.timedelta(days=day)).isoformat(), round(struct.unpack_from("<i", b, 0x10)[0] * 7.6), team


def find(days=200):
    gd, sq = R.squad()
    today = datetime.date.fromisoformat(gd)
    ours = {p["ptr"] for p in sq}
    xi, _ = R.pick_442([{**p, "condition": 100.0, "sharp": 100.0, "injured": False} for p in sq])
    have = {}
    for i, p in enumerate(xi):
        r = R.SLOTS_442[i]
        have[r] = min(have.get(r, 99), p["scores_ca"][r])
    median = sorted(p["ca"] for p in sq)[len(sq) // 2]
    pool = []
    for pv in SC.all_players():
        ca = struct.unpack("<h", M.mem(pv + 0x14, 2))[0]
        if pv in ours or not median <= ca <= 200 or not M.u32(pv + 0x38):
            continue
        n = M.u32(pv + 0x128)
        try:
            if n > 0x10000 and M.fm_string(n + 0x20) == R.HOME_NATION:
                pool.append((pv, ca))
        except Exception:
            continue
    out = []
    for pv, ca in pool:
        try:
            c = contract(pv)
            if not c or not 0 <= (datetime.date.fromisoformat(c[0]) - today).days <= days:
                continue
            p = R.ES.read_player(pv, gd)
            p["ca"], p["pa"] = ca, struct.unpack("<h", M.mem(pv + 0x16, 2))[0]
            s = {r: R.ca_score(p, r) for r in R.ROLE_POS}
            p.update(nation=R.HOME_NATION, scores_ca=s, scores=dict(s), best=max(s.values()), best_role=max(s, key=s.get))
            role, gain = max(((r, round(s[r] - have[r], 1)) for r in have), key=lambda x: x[1])
            if gain < 0.5 or (p.get("age") or 99) > W.MAX_AGE:
                continue
            out.append({"name": p["name"], "uid": struct.unpack("<i", M.mem(pv + 0xEC, 4))[0], "age": p["age"], "ca": ca, "pa": p["pa"], "role": role,
                        "gain": gain, "team_gain": W.team_gain(sq, p), "club": M.fm_string(M.u32(c[2] + 0x38) + 0x30), "end": c[0], "wage": c[1], "_pv": pv})
        except Exception:
            continue
    marks = W.ask([c["_pv"] for c in out]) if out else []
    for c, i in zip(out, marks):
        c["interest"] = i
        del c["_pv"]
    out.sort(key=lambda c: -(c["team_gain"] or 0))
    res = {"date": gd, "seen": len(pool), "list": out}
    __import__("safe_json").dump(res, OUT)
    return res


def free_now(today):
    """Кто из списка остался без контракта за последние 10 дней: поиск свободных игроков нужен сегодня, а не через неделю. Сам список — раз в 30 дней."""
    today = datetime.date.fromisoformat(str(today))
    r = json.load(open(OUT, encoding="utf-8")) if OUT.exists() else None
    if not r or not 0 <= (today - datetime.date.fromisoformat(r["date"])).days < 30:
        old = [c for c in (r or {}).get("list", []) if 0 <= (today - datetime.date.fromisoformat(c["end"])).days <= 10]
        r = find()
        r["list"] += [c for c in old if c["uid"] not in {x["uid"] for x in r["list"]}]
        __import__("safe_json").dump(r, OUT)
    return [c["name"] for c in r["list"] if 0 <= (today - datetime.date.fromisoformat(c["end"])).days <= 10]


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    r = find(int(sys.argv[1]) if len(sys.argv) > 1 else 200)
    print(r["date"], "белорусов нашего уровня и выше:", r["seen"], "с кончающимся контрактом и усилением:", len(r["list"]))
    for c in r["list"][:25]:
        print(f"{c['name']:24}{c['age']:3} CA {c['ca']:3} PA {c['pa']:3} {c['role']:3} +{c['gain']} команде +{c['team_gain']} {c['club'] or '?':18} до {c['end']} ${c['wage']} интерес {c['interest']}")
