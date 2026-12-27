"""Лучшие в мире по местам. 29.06.2013, пользователь."""
import json
import struct
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
for p in (HERE, HERE.parent / "fmhook", HERE.parent / "auto"):
    sys.path.insert(0, str(p)) if str(p) not in sys.path else None
import fmmem as M
import rating as R

FILE = HERE.parent / "data" / "world.json"
TOP, DAYS, FROM_CA = 10, 30, 150      # «лучший в мире» — десятка на своём месте (число выбрал я); пересчёт раз в месяц; слабее 150 в десятках нет


def _score(pv, gd, roles):
    p = R.ES.read_player(pv, gd)
    ca, pa = struct.unpack("<2h", M.mem(pv + 0x14, 4))
    p.update(ca=ca, pa=pa)
    return p, {r: round(R.ca_score(p, r), 2) for r in roles if R.familiarity(p["position_raw"], r) >= 0.9}


def best(force=False):
    """{место: [[сила, id, имя, уровень], …]} — TOP сильнейших в мире на каждом месте; сила — та же мерка, что у нашей основы."""
    import datetime
    import scout as SC
    gd = R.ES.fm_date_to_iso(M.u32(R.ES.CURRENT_DATE))
    try:
        d = json.load(open(FILE, encoding="utf-8"))
        if not force and 0 <= (datetime.date.fromisoformat(gd) - datetime.date.fromisoformat(d["date"])).days < DAYS:
            return d["best"]
    except (OSError, ValueError, KeyError):
        pass
    out = {r: [] for r in dict.fromkeys(R.SLOTS_442)}
    for pv in SC.all_players():
        b = M.try_mem(pv + 0x14, 2)
        if not b or not FROM_CA <= struct.unpack("<h", b)[0] <= 200:
            continue
        try:
            p, s = _score(pv, gd, out)
        except Exception:
            continue
        uid = struct.unpack("<i", M.mem(pv + 0xEC, 4))[0]
        for r, v in s.items():
            out[r].append([v, uid, p.get("name"), p["ca"]])
    out = {r: sorted(v, key=lambda x: -x[0])[:TOP] for r, v in out.items()}
    if any(len(v) < TOP for v in out.values()):
        raise RuntimeError(f"десятки мира не набрались: { {r: len(v) for r, v in out.items()} }")
    json.dump({"date": gd, "best": out}, open(FILE, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    return out


def super_role(uid):
    """Место, на котором игрок сейчас в десятке мира, или None."""
    import scout as SC
    try:
        gd = R.ES.fm_date_to_iso(M.u32(R.ES.CURRENT_DATE))
        tops = best()
        # 25.06.2014 (сорванное: Шарбини, девятый в мире на DR — ставку сделали с пределом $194 000, а через миг его сила «сейчас» стала на 0,09 ниже
        # порога, предел упал до $28 382, предложение отозвали): кто в десятке, тот в ней до следующего пересчёта списка
        listed = next((r for r, v in tops.items() if any(int(x[1]) == int(uid) for x in v)), None)
        if listed:
            return listed
        _, s = _score(SC.by_uid(int(uid)), gd, tops)
        return next((r for r, v in sorted(s.items(), key=lambda t: -t[1]) if v >= tops[r][-1][0]), None)
    except Exception as e:
        __import__("fmapi").log({"type": "alert", "text": f"Место в мире не посчитано (uid {uid})", "detail": repr(e)[:150]})
        return None


def pay_limit(uid):
    """Супер-игроку — сколько просит: предел один, что разрешает совет и что клуб потянет (money_plan.wage_room). Не супер → None."""
    if not super_role(uid):
        return None
    import money_plan
    import transfers as T
    lims = [x for x in (T.board_cap(uid=int(uid)), money_plan.wage_room()) if x is not None]
    return max(0, min(lims)) if lims else None


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    M.attach()
    for r, v in best(force=True).items():
        print(f"{r:3} порог {v[-1][0]:5}  " + ", ".join(f"{x[2]} {x[0]}" for x in v[:3]))
    import scout as SC
    for x in R.squad(mode="fast", reserves=True)[1]:
        if (x.get("ca") or 0) >= 150 and x.get("uid"):
            print(x["name"], x["ca"], super_role(x["uid"]))
