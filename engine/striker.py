"""Забивной нападающий (пользователь 16.12).
  python striker.py → data/striker.json; только чтение и расчёт интереса самой игрой, ничего не предлагает
  python striker.py run → купить: один готовый сразу и один молодой с отличным ударом (до двух за окно)

Мерка — не общий уровень, а качества, с которыми форварды игры забивают больше (измерено attr_effect.py): Finishing, Anticipation, Decisions ×4 и ещё семь.
Показываем рядом наших: новый нужен, только если заметно точнее лучшего своего. Легионеры — наравне (мод M11 снял лимит)."""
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

OUT = HERE.parent / "data" / "striker.json"
WEIGHTS = {"Finishing": 4, "Anticipation": 4, "Decisions": 4, "Stamina": 2, "Balance": 2, "Concentration": 2, "Heading": 1, "Strength": 1, "OffTheBall": 2, "Composure": 1}      # attr_effect: голы за матч, 8 682 форварда
AGE, CA_MIN, CA_MAX, BETTER = (18, 29), 85, 150, 0.5


def sharp(p):
    """Убойность 1..20."""
    a = p.get("attributes") or p.get("attrs") or p
    return round(sum(a.get(k, 0) * w for k, w in WEIGHTS.items()) / sum(WEIGHTS.values()), 2)


def line(p, **more):
    a = p.get("attributes") or p.get("attrs") or p
    return {"name": p["name"], "age": p.get("age"), "ca": p["ca"], "pa": p["pa"], "sharp": sharp(p), "finishing": a.get("Finishing"), "composure": a.get("Composure"),
            "off_ball": a.get("OffTheBall"), **more}


def find(top=40):
    M.attach()
    gd, sq = R.squad(mode="fast", reserves=True)
    ours = sorted((line(p) for p in sq if R.familiarity(p["position_raw"], "FC") >= 0.9 and p["ca"] >= 60), key=lambda x: -x["sharp"])
    best = ours[0]["sharp"] if ours else 0
    mine = {p["ptr"] for p in sq}
    free, hold = SC.free_or_leaving(), __import__("transfers").fees_hold()
    pool = []
    for pv in SC.all_players():
        ca, pa = struct.unpack("<hh", M.mem(pv + 0x14, 4))
        if pv in mine or hold and pv not in free or not CA_MIN <= ca <= CA_MAX or not W.sane(pv):
            continue
        pool.append((pv, ca, pa))
    cand = []
    for pv, ca, pa in pool:
        try:
            p = R.ES.read_player(pv, gd)
        except Exception:
            continue
        if not AGE[0] <= (p.get("age") or 99) <= AGE[1] or R.familiarity(p["position_raw"], "FC") < 0.9:
            continue
        p["ca"], p["pa"] = ca, pa
        if sharp(p) >= best + BETTER:
            cand.append((pv, p))
    marks = []
    for k in range(0, len(cand), 200):
        marks += W.ask([c[0] for c in cand[k:k + 200]])
    out = []
    for (pv, p), i in zip(cand, marks):
        if i is None or i < W.MIN_INTEREST:
            continue
        s = {r: R.ca_score(p, r) for r in R.ROLE_POS}
        try:
            nation = M.fm_string(M.u32(pv + 0x128) + 0x20)
        except Exception:
            nation = None
        p.update(nation=nation, scores_ca=s, scores=dict(s), best=max(s.values()), best_role=max(s, key=s.get))
        out.append(line(p, uid=struct.unpack("<i", M.mem(pv + 0xEC, 4))[0], nation=nation, free=pv in free, interest=i, team_gain=W.team_gain(sq, p),
                        value_gbp=struct.unpack("<i", M.mem(pv + 0x24, 4))[0]))
    out.sort(key=lambda x: (-x["free"], -(x["sharp"] + x["team_gain"] / 2)))
    res = {"date": gd, "ours": ours, "pool": len(pool), "sharper": len(cand), "agree": len(out), "list": out[:top]}
    __import__("safe_json").dump(res, OUT)
    return res



PER_WINDOW, EVERY, READY_CA, YOUNG, YOUNG_PA, YOUNG_FIN = 2, 25, 100, 22, 120, 15


def _needed(xs, key, look=8):
    """Лучший из первых look, кто пригодится составу (value_audit.not_needed); молча взять «самого точного» = деньги на скамейку."""
    import value_audit as V
    return next((x for x in sorted(xs, key=key, reverse=True)[:look] if not V.not_needed(x["uid"])), None)


def choose(r):
    """Готовый: уровень от READY_CA, самый убойный. Молодой: до YOUNG лет, потолок от YOUNG_PA, Finishing от YOUNG_FIN."""
    ready = [x for x in r["list"] if x["ca"] >= READY_CA]
    young = [x for x in r["list"] if x["age"] <= YOUNG and x["pa"] >= YOUNG_PA and (x["finishing"] or 0) >= YOUNG_FIN]
    out = []
    b = _needed(ready, lambda x: x["sharp"] + (x["ca"] - 100) / 25)
    if b:
        out.append((b, "забивной сразу в основу"))
    b = _needed(young, lambda x: x["finishing"] + x["pa"] / 20)
    if b:
        if not out or b["uid"] != out[0][0]["uid"]:
            out.append((b, "молодой с отличным ударом"))
    return out


def run(send=True):
    import datetime
    import fmapi
    import money_plan
    import transfers as T
    gd = R.ES.fm_date_to_iso(M.u32(R.ES.CURRENT_DATE))
    today = datetime.date.fromisoformat(gd)
    sent = json.load(open(T.SENT, encoding="utf-8")) if T.SENT.exists() else {}
    age = lambda v: (today - datetime.date.fromisoformat(v["date"])).days
    mine = [v for v in sent.values() if v.get("striker") and 0 <= age(v) < 150]
    if sum(bool(v.get("sent")) and not v.get("over") for v in mine) >= PER_WINDOW or any(0 <= age(v) < EVERY for v in mine):
        return []                                        # уже ищем или недавно спрашивали
    done = []
    for x, why in choose(find()):
        if str(x["uid"]) in sent and 0 <= age(sent[str(x["uid"])]) < T.AGAIN:
            continue
        if send and not T.fits(x["uid"], sent, x["name"]):
            continue
        usd = 0 if x["free"] else T.bid(round(x["value_gbp"] * 1.9))
        if not money_plan.can_spend(gain=2, cost_usd=usd) or (usd and not T.allow(usd)):
            fmapi.log({"type": "review", "text": f"Нападающий {x['name']}: денег не выделяем", "detail": f"${usd:,}"})
            continue
        line_ = f"Покупка: FC {x['name']} ({x['age']}, {x['nation']}) — {why}: точность {x['finishing']}, хладнокровие {x['composure']}, выбор места {x['off_ball']}, уровень {x['ca']}/{x['pa']}, ${usd:,}"
        r = T.approach(x, usd, send, line_, max_wage=T.pay("team") * 2)
        if r.get("over_budget"):
            fmapi.log({"type": "review", "text": f"Нападающий {x['name']}: пока не берём", "detail": str(r["error"])[:200]})
            continue
        print(x["name"], r)
        if not send:
            continue
        # gain — потолок торга в transfers: до двух цен игры
        sent[str(x["uid"])] = {"name": x["name"], "date": gd, "usd": usd, "gain": round(max(2 * usd, 4000) / (T.PER_GAIN * T.wealth()), 2), "sent": r.get("sent"), "error": r.get("error"), "free": x["free"], "striker": True, "max_wage": 2500}
        T.save_sent(sent)
        if r.get("sent"):
            done.append(x["name"])
        else:
            fmapi.log({"type": "review" if r.get("skipped") else "alert", "text": f"Нападающий {x['name']}: предложение не ушло", "detail": str(r)[:300]})
    import fmui as U
    U.open_menu_link("Manager", "Baranovichi Tactics")
    return done


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    if sys.argv[1:2] == ["run"]:
        print(run())
        sys.exit()
    r = find()
    print(r["date"], "уровень подходит:", r["pool"], "| точнее наших:", r["sharper"], "| согласны:", r["agree"])
    print("наши:")
    for x in r["ours"][:6]:
        print("  ", x)
    for x in r["list"][:25]:
        print(x)
