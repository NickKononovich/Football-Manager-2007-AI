"""Кто ответит на «Offer To Clubs» и сколько даст — те же условия, что проверяет сама игра (0x842910, разобрано 24.12.2026, дата игры 08–19.06.2013).

Предложение уходит всем клубам мира; отвечает тот, у кого открыта потребность: позиция, уровень не ниже нужного, игрок согласен перейти, хватает бюджета
и предела, зарплата по силам, страна допускает, до перехода не больше WAIT дней. Если до конца контракта FREE дней (183 по правилам лиги клуба) и меньше,
клуб платить не станет — подпишет даром. 26.05.2013 шестерых предложили за 188 дней до конца: ставок не было. Только чтение и вопросы игре.
Уровень игрока для клуба пишет в буфер сама функция предела (0xB54E30). Функцию 0x842910 не вызывать: она меняет цели клубов.

  python engine/fax.py → таблица (на паузе)"""
import datetime
import json
import struct
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "fmhook"), str(HERE.parent / "auto")]
import fmmem as M            # noqa: E402

OUT = HERE.parent / "data" / "fax.json"
FRESH = 7                    # дней действует опрос
WAIT = 119                   # 0x77: до ближайшего окна дальше — клубы не отвечают (февраль 2012: 0 ответов из 21)
FREE = 183                   # столько дней до конца контракта — уже даром (0xC4D690: 183 у всех опрошенных лиг)
MIN_BUDGET = 50_000          # £: беднее — не спрашиваем
GBP = 1.9
KNOWN = 0x9A64A0             # 19.06.2013: слышал ли клуб об игроке — репутация > 7 000, интерес к нашей лиге или разведка в стране его паспорта
POSITION, SCORE_NONE, WAGE, GEO, MOVE, FREE_FN, RULES = 0xB8FA20, 0xC4653600, 0x885E30, 0x8334D0, 0xC4FCD0, 0xC4D690, 0x877130
_BUF = {}


def _s32(v):
    return v - 2 ** 32 if v >= 2 ** 31 else v


def _buf():
    if _BUF.get("pid") != M._pid:
        _BUF.update(pid=M._pid, a=int(M.get("/alloc", size=64)["addr"], 16))
    return _BUF["a"]


def needs():
    """Открытые потребности клубов ИИ с деньгами. → [{club, name, rec, mask, kind, role, level, money £}]"""
    import price as PR
    clubs = {M.u32(c + 0x18): c for c in M.fixed("CLUB")[0] if M.rtti(c) == ".?AVCLUB@@"}
    arr, n = M.u32(PR.WANTS + 0xB4), M.u32(PR.WANTS + 0xB8)
    tab, out = M.mem(arr, n * 0x20), []
    for i in range(n):
        k, at = struct.unpack_from("b", tab, i * 32 + 1)[0], struct.unpack_from("<I", tab, i * 32 + 4)[0]
        if k <= 0 or i not in clubs:
            continue
        b = M.mem(at, k * PR.WANT_SIZE)
        recs = [(struct.unpack_from("<8i", b, j * PR.WANT_SIZE), b[j * PR.WANT_SIZE + 0x20:j * PR.WANT_SIZE + 0x28]) for j in range(k)]
        opened = [j for j, (r, t) in enumerate(recs) if t[4] & 1 and r[7] < 0 and not (r[4] >= 0 and r[4] == r[6]) and t[7] != 5]
        fin = M.u32(clubs[i] + 0x118) if opened else 0
        if not fin:
            continue
        money = max(0, struct.unpack("<i", M.mem(fin + 4, 4))[0])
        money -= sum(r[3] for r, t in recs if t[4] & 1 and r[7] < 0 and r[4] >= 0 and r[4] != r[6] and t[6] == 4)      # уже под другие цели
        name = M.fm_string(clubs[i] + 0x20)
        if money >= MIN_BUDGET and name != "FC Baranovichi":
            out += [{"club": clubs[i], "name": name, "rec": at + j * PR.WANT_SIZE, "mask": struct.unpack("<H", recs[j][1][:2])[0], "kind": recs[j][1][4],
                     "role": recs[j][1][7], "level": recs[j][0][1], "money": money} for j in opened]
    return out


def ask(pl, ends, gd):
    """Опрос игры. pl — игроки, ends — {имя: дата конца контракта}. → {имя: [[предел $, клуб], …] по убыванию}"""
    import price as PR
    import staff_interest as I
    import willing as W
    day, buf, want = datetime.date.fromisoformat(gd), _buf(), needs()
    pl = [p for p in pl if ends.get(p["name"]) and (datetime.date.fromisoformat(ends[p["name"]][:10]) - day).days > FREE]
    out, fit, teams = {p["name"]: {} for p in pl}, {}, {}
    if not pl:
        return {}
    for p in pl:
        for m in {w["mask"] for w in want}:
            fit[p["name"], m] = M.safe_ask(POSITION, p["ptr"], (m,)) & 0xFF
    for w in want:
        who = [p for p in pl if fit[p["name"], w["mask"]]]
        if not who:
            continue
        c = w["club"]
        if c not in teams:
            team = M.u32(M.u32(c + 0x68))
            teams[c] = team, M.safe_ask(RULES, M.u32(PR.WANTS + 0xCC), (team,), 42), dict(zip((p["name"] for p in pl), I.player_interest([p["ptr"] for p in pl], club=c)))
        team, rules, likes = teams[c]
        for p in who:
            like = likes[p["name"]]
            if like < W.MIN_INTEREST or not M.safe_ask(0xB55090, c, (p["ptr"],)) & 0xFF:
                continue
            if not M.safe_ask(KNOWN, c, (p["ptr"],), 537) & 0xFF:      # клуб о нём не слышал: мало известен и разведки в его стране нет
                continue
            M.write(buf, struct.pack("<I", SCORE_NONE))
            cap = _s32(M.safe_ask(PR.CAP_FN, c, (p["ptr"], w["rec"], buf)))
            if struct.unpack("<i", M.mem(buf, 4))[0] < w["level"] or cap <= 0:
                continue
            person = p["ptr"] + 4 + M.u32(M.u32(p["ptr"] + 4) + 4)
            if not M.safe_ask(GEO, PR.WANTS, (person, team, 1, 0), 1502) & 0xFF:
                continue
            M.write(buf + 16, b"\0" * 8)
            M.safe_ask(MOVE, rules, (buf + 16, team, person, 0, 0, 0, 1), 1208)
            d, y = struct.unpack_from("<2H", M.mem(buf + 16, 8), 4)
            if not 2000 < y < 2100 or (datetime.date(y, 1, 1) + datetime.timedelta(d) - day).days > WAIT:
                continue
            left = (datetime.date.fromisoformat(ends[p["name"]][:10]) - day).days
            if left <= _s32(M.safe_ask(FREE_FN, rules, (person,), 118)):
                continue
            if not M.safe_ask(WAGE, PR.WANTS, (c, person, w["kind"], w["role"], like & 0xFFFFFFFF, 1, buf + 32, 0), 608) & 0xFF:
                continue
            usd = round(min(cap / PR.strain(c), w["money"]) * GBP)
            out[p["name"]][w["name"]] = max(usd, out[p["name"]].get(w["name"], 0))
    # клубы, у которых он уже в целях (26.06.2013: «Локомотив» — Мусави, потолок $3,8 млн; ЦСКА — Монтейру): их выбор сделан, потребность «открытой» не числится
    for p in pl:
        for b in PR.buyers(p):
            c = PR.buyer_cap(p, b["name"]) if b["name"] != "FC Baranovichi" else None
            if c and min(c["cap"], c["money"]) >= MIN_BUDGET * GBP and PR._would_go(p, b["club"]):
                out[p["name"]][b["name"]] = max(min(c["cap"], c["money"]), out[p["name"]].get(b["name"], 0))
    return {n: sorted(([v, k] for k, v in x.items()), reverse=True) for n, x in out.items()}


def answers(pl, ends, gd):
    """ask() не чаще раза в FRESH дней; новых игроков доспрашивает."""
    try:
        d = json.load(open(OUT, encoding="utf-8"))
        if not 0 <= (datetime.date.fromisoformat(gd) - datetime.date.fromisoformat(d["date"])).days < FRESH:
            d = {}
    except (OSError, ValueError, KeyError):
        d = {}
    got = d.get("players") or {}
    new = [p for p in pl if p["name"] not in got]
    if new:
        got = {**got, **{p["name"]: [] for p in new}, **ask(new, ends, gd)}
        __import__("safe_json").dump({"date": d.get("date") or gd, "players": got}, OUT)
    return {p["name"]: got[p["name"]] for p in pl}


SURE = 0.9                   # предел клуба меняется от недели к неделе (Атуи и «Бремен» за 10 дней), просим чуть меньше


def price(offers):
    """Какую цену поставить: по ней ответят хотя бы двое (торг между ними), а если желающий один — чуть ниже его предела. → $ или None"""
    return round(SURE * offers[min(1, len(offers) - 1)][0]) if offers else None


if __name__ == "__main__":
    import outgrown as G
    import rating as R
    sys.stdout.reconfigure(encoding="utf-8")
    M.attach()
    gd_, sq = R.squad(reserves=True)
    info = json.load(open(G.OUT, encoding="utf-8"))["players"]
    t0 = datetime.datetime.now()
    sq = [p for p in sq if (info.get(p["name"]) or {}).get("end")]
    got_ = ask(sq, {n: x["end"] for n, x in info.items()}, gd_)
    print(gd_, "секунд", round((datetime.datetime.now() - t0).total_seconds(), 1))
    for n, o in sorted(got_.items(), key=lambda kv: -(price(kv[1]) or 0)):
        print(f"{n:26}{info[n]['ca']:4} до {info[n]['end'][:7]} игра ${info[n]['usd']:>8,} цена ${price(o) or 0:>10,}", o[:4])
