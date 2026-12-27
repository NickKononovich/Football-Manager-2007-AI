"""Взятые в аренду, без которых мы заметно слабее: выкупить до конца аренды. 12.09.2006: сильнейший игрок (Сорочинский, 93) — наш только до
01.12.2006, контракт с «Динамо» Брест до 2008; после выхода в Высшую лигу соперник по дивизиону в аренду уже не отдаст.
Договариваемся заранее (переход — в ближайшее окно), это не поиск новых игроков, поэтому окна поиска не ждём. Письма клуба и контракт
ведёт engine/transfers.py (answers, decisions, retry) — как у обычной покупки.
  python keep_loans.py        — кого и за сколько стоило бы выкупить (без отправки)"""
import datetime
import json
import struct
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "fmhook"), str(HERE.parent / "auto")]
import fmmem as M            # noqa: E402
import rating as R           # noqa: E402

AHEAD, LOSS, AGAIN = 90, 1.0, 30      # за сколько дней до конца аренды; потеря силы основы, с которой выкупаем; повтор отказавшему клубу
WAGE_SHARE = 0.35                     # не больше этой доли потолка зарплат на одного


def parent(ptrs):
    """Контракт с хозяином: {адрес игрока: (клуб, $ в месяц, конец)} — FULL_CONTRACT другого клуба."""
    want, out = {p + 0xD4: p for p in ptrs}, {}
    for o in M.objects("FULL_CONTRACT", limit=300000)[0] if want else ():
        b = M.try_mem(o, 0x28)
        p = want.get(struct.unpack_from("<I", b, 4)[0]) if b else None
        if p:
            club = struct.unpack_from("<I", b, 8)[0]
            d, y = struct.unpack_from("<2H", b, 0x20)
            if M.rtti(club) == ".?AVCLUB@@" and 1900 < y < 2200:
                out[p] = (M.fm_string(club + 0x20), round(struct.unpack_from("<i", b, 0x10)[0] * 8.2), datetime.date(y, 1, 1) + datetime.timedelta(days=d))
    return out


def plan():
    """[{name, uid, ca, loss, until, club, wage, value}] — самые нужные первыми."""
    import contracts as C
    import transfers as T
    import willing as W
    gd, pl = R.squad(reserves=True)
    today, mem = datetime.date.fromisoformat(gd), C.read_memory()
    loans = [p for p in pl if (mem.get(p["name"]) or {}).get("kind") == "LOAN_CONTRACT" and mem[p["name"]].get("end")
             and 0 <= (datetime.date.fromisoformat(mem[p["name"]]["end"]) - today).days <= AHEAD]
    own = parent([p["ptr"] for p in loans])
    out = []
    for p in loans:
        loss = W.team_gain([q for q in pl if q["name"] != p["name"]], p)
        club, wage, _ = own.get(p["ptr"], (None, 0, None))
        if loss >= LOSS and club:
            uid = struct.unpack("<i", M.mem(p["ptr"] + 0xEC, 4))[0]
            out.append({"name": p["name"], "uid": uid, "ptr": p["ptr"], "age": p["age"], "ca": p["ca"], "pa": p["pa"], "role": p["best_role"], "loss": loss, "until": mem[p["name"]]["end"],
                        "club": club, "wage": wage, "value": T.price(uid, p["ptr"]).get("value") or 0})
    return sorted(out, key=lambda x: -x["loss"])


def better_use(money, loss):
    """Кого взяли бы на эти деньги из свободных, согласных к нам (data/willing.json, последнее окно): (имена, прирост) или None, если выкуп выгоднее.
    14.10.2006: Сорочинский (−2,5 основе без него) стоит ≈$1 600–2 150 в месяц, а Пинто (ML 108) и Родригес (MC 96) — $1 748 на двоих и +5,9."""
    import scout as SC
    import wage_ask as A
    import wage_guess as G
    import willing as W
    try:
        items = []
        for c in json.load(open(W.OUT, encoding="utf-8"))["list"]:
            if len(items) >= 25:                      # список уже по пользе: дальше приросты меньше
                break
            pv = SC.by_uid(c["uid"]) if c["fills"] and (c["team_gain"] or 0) >= W.KEY_GAIN else None
            if not pv or M.u32(pv + 0x38):            # нашёл клуб
                continue
            ask, like = A.ask(pv), W.ask([pv])[0]
            if ask and like is not None and like >= W.MIN_INTEREST:
                items.append({"name": c["name"], "value": c["team_gain"], "wage": ask, "role": c["fills"]})
        best = G.best_set(items, money)
    except Exception:
        return None
    gain = sum(x["value"] for x in best)
    return ([x["name"] for x in best], round(gain, 1)) if gain > loss else None


def reserve():
    """Сколько $ в месяц придержать под них в зарплатах (contracts.spare_room)."""
    import transfer_list as TL
    return sum(min(x["wage"], WAGE_SHARE * TL.budget()[1]) for x in plan())


def run(send=True):
    import fmapi
    import transfer_list as TL
    import transfers as T
    gd = R.ES.fm_date_to_iso(M.u32(R.ES.CURRENT_DATE))
    sent = json.load(open(T.SENT, encoding="utf-8")) if T.SENT.exists() else {}
    done = []
    for x in plan():
        old = sent.get(str(x["uid"]))
        if old and "не прочитан" in str(old.get("over")):      # не отказ, а наш сбой — можно сразу снова
            old = None
        # 14.09.2006: клуб Сорочинского согласился, а он сам — «not interested in a move». Согласие считает игра (0x9960F0) — спрашиваем до
        # предложения; отказал сам игрок — ждём не 30 дней, а перемены его мнения (выход в Высшую лигу, репутация): аренда может кончиться раньше
        import willing as W
        like = W.ask([x["ptr"]])[0] if send else None
        if send and (like is None or like < W.MIN_INTEREST):
            fmapi.log({"type": "review", "text": f"Выкуп {x['name']}: сам пока не хочет к нам", "detail": f"интерес {like}, нужно от {W.MIN_INTEREST}; аренда до {x['until']}, спросим через две недели"})
            continue
        if old and "не хочет" in str(old.get("over") or old.get("error") or ""):
            old = None
        if old and old["date"] >= x["until"][:4] and 0 <= (datetime.date.fromisoformat(gd) - datetime.date.fromisoformat(old["date"])).days < AGAIN:
            continue
        top = round(WAGE_SHARE * TL.budget()[1])
        usd = T.bid(x["value"])
        why = f"Выкуп из аренды: {x['role']} {x['name']} ({x['age']}, {x['club']}) — уровень {x['ca']}, без него основа −{x['loss']}, ${usd:,}"
        if not send:
            print(why, "| зарплата у хозяина", x["wage"], "| предел", top)
            done.append(x["name"])
            continue
        # 09.09.2006: Сорочинский ждал $2 152 при свободных $1 982, хотя разовая выплата при подписании опускает зарплату до ≈$1 530
        import wage_guess as G
        full = min(top, round(x["wage"] * 1.05))
        need, room = min(full, round(G.lowest(full, datetime.date.fromisoformat(gd), 2.5) * 1.05)), T.open_room(sent)
        other = better_use(need, x["loss"])
        if other:
            fmapi.log({"type": "review", "text": f"Выкуп {x['name']} отложен: на эти деньги лучше {', '.join(other[0])}", "detail": f"их прирост {other[1]} против потери {x['loss']}; ${need:,} в месяц; аренда до {x['until']}"})
            continue
        if room < need:                               # 30.09.2006: клуб согласился, а места в зарплатах нет → зря дёргали
            fmapi.log({"type": "review", "text": f"Выкуп {x['name']} ждёт: в зарплатах свободно ${room:,.0f}, а нужно ${need:,}", "detail": f"аренда до {x['until']}; совет поднимет потолок или кто-то уйдёт — повторим"})
            continue
        if not T.allow(usd):
            continue
        r = T.buy(x["uid"], usd, send=True, why=why)
        sent = json.load(open(T.SENT, encoding="utf-8")) if T.SENT.exists() else {}
        sent[str(x["uid"])] = {"name": x["name"], "date": gd, "usd": usd, "gain": round(2 * x["loss"], 1), "role": x["role"], "market": True, "keep": True,
                               "max_wage": top, "paid": x["wage"], "sent": bool(r.get("sent")), "error": r.get("error")}
        T.save_sent(sent)
        if r.get("sent"):
            done.append(x["name"])
        else:
            fmapi.log({"type": "review" if r.get("skipped") else "alert", "text": f"Выкуп {x['name']}: предложение не ушло", "detail": str(r)[:250]})
    return done


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    M.attach()
    print(run(send=False) or "выкупать некого")
