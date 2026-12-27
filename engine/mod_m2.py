"""Мод M2: спонсоры белорусских клубов растут вместе с лигой (пользователь 15.12).

  python mod_m2.py show   — формула против живых контрактов: сколько клуб получает и сколько получил бы сегодня
  python mod_m2.py        — поставить / обновить

Формула игры (0xC01E00), сверена с контрактами 28 клубов: x = репутация клуба · рейтинг дивизиона (COMP+0x6C) / 20 + удача (+1000, +500
или два раза из четырёх −500), 500..12 500; сумма — по ступеням base(x); для Беларуси: статус клуба 1 → (base − 12 500)·10 + 12 500,
статус 2 → (base − 2 500)·4,5 + 2 500. Контракт на 2–5 лет, до конца срока сумма не меняется.
Что было не так:
1. Рейтинг лиги страны (+0xE7) в формуле есть, но не действует: множитель min(20, репутация/рейтинг·дивизион) всегда упирается в 20.
   → рейтинг дивизиона следует за рейтингом страны: так же устроена сама база (Беларусь 6 → 9, Россия 12 → 13, Англия 18 → 18).
   Этот же рейтинг·500 — потолок репутации клуба за титул, то есть сильная лига поднимает и клубы.
2. Клуб вырос (вышел в Высшую лигу, стал чемпионом), а спонсор старый до конца срока → при росте x в GROW раз контракт кончается в этом
   году, и игра сама подписывает новый при ближайшей выплате.
3. Сумма бывает отрицательной (Локомотив Минск −£25 000): клуб платит спонсору → не ниже £12 500, дна самой формулы."""
import datetime
import json
import struct
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "fmhook")]
import export_state as E  # noqa: E402
import fmmem as M  # noqa: E402
import league_rating as L  # noqa: E402

SEEN = HERE.parent / "data" / "sponsor_base.json"
DIVISIONS = {"Belarusian Highest League": 9, "Belarusian First League": 5, "Belarusian Cup": 8}      # рейтинг в базе игры при рейтинге страны 6
GROW, FLOOR = 1.3, 12_500
FOLLOW_ELSEWHERE = True      # 23.12.2026: рейтинг дивизионов — league_rating.leagues_follow


def division_rating(base, country):
    """9 при рейтинге страны 6 и 19 при 19 (Испания) — прямая по базе игры; остальные турниры — в той же пропорции."""
    top = 9 + (country - 6) * 10 / 13
    return max(1, min(20, round(base * top / 9)))


def base(x):
    if x <= 500:
        return 500 * 25
    if x <= 1500:
        return (x - 450) * 50
    if x <= 3000:
        return (x - 875) * 100
    if x <= 4250:
        return (x - 2150) * 250
    if x <= 5750:
        return (x - 2575) * 500
    if x <= 7250:
        return x * 1000 - 0x416C0C
    return min(x, 12_500) * 2000 - 0xB00C5C


def deal(x, status, luck=0):
    m = base(x + luck)
    return round((m - 12_500) * 10 + 12_500) if status == 1 else round((m - 2_500) * 4.5 + 2_500)


def mean(x, status):
    """Средняя сумма нового договора: удача +1000 и +500 — по четверти, −500 — половина."""
    return round(sum(max(FLOOR, deal(x, status, k)) * w for k, w in ((1000, .25), (500, .25), (-500, .5))))


def comps():
    t = M.fixed("?$DATABASE_TABLE@VCOMP@@")[0][0]
    arr = M.u32(t + 4)
    out = {}
    for p in struct.unpack(f"<{M.u32(arr + 8)}I", M.mem(M.u32(arr + 4), 4 * M.u32(arr + 8))):
        for off in (0x20, 0x2C, 0x24, 0x28, 0x30):
            try:
                n = M.fm_string(p + off)
            except Exception:
                n = None
            if n in DIVISIONS:
                out[n] = p
                break
    return out


def clubs(nation):
    out = []
    for c in M.club_table():
        try:
            s = M.u32(c + 0x11C)
            if M.u32(c + 0xDC) != nation or s < 0x10000:
                continue
            lg = int(M.get("/call", ro=1, fn=hex(M.u32(M.u32(c) + 0x9C)), this=hex(c), args="")["ret"], 16)
            rep = struct.unpack("<h", M.mem(M.u32(M.u32(c + 0x68)) + 0x6C, 2))[0]
            div = struct.unpack("<h", M.mem(lg + 0x6C, 2))[0] if lg else 5
            out.append({"club": M.fm_string(c + E.L.CLUB["name_long"]), "rep": rep, "div": div, "status": M.mem(c + 0xEA, 1)[0], "deal": s,
                        "now": struct.unpack("<i", M.mem(s + 4, 4))[0], "until": struct.unpack("<H", M.mem(s + 0xE, 2))[0], "x": rep * div / 20})
        except Exception:
            continue
    return sorted(out, key=lambda r: -r["rep"])


def install():
    import fmapi
    nat = L.nations()["Belarus"]
    note = []
    # 23.12.2026: рейтинги дивизионов теперь ставит одно правило — league_rating.leagues_follow (все лиги всех стран за страной,
    # Беларусь: Высшая = страна + 3). Здесь своя формула давала 11, там 12 — переписывали друг друга (Высшая 12 → 11 → 12)
    for n, p in ({} if FOLLOW_ELSEWHERE else comps()).items():
        want, now = division_rating(DIVISIONS[n], nat["rating"]), struct.unpack("<h", M.mem(p + 0x6C, 2))[0]
        if now != want:
            M.write(p + 0x6C, struct.pack("<h", want))
            note.append(f"{n} {now} → {want}")
    today = datetime.date.fromisoformat(E.fm_date_to_iso(M.u32(E.CURRENT_DATE)))
    seen = json.load(open(SEEN, encoding="utf-8")) if SEEN.exists() else {}
    import economy
    import sponsors                                   # 24.12.2026: суммы — по одной шкале для всех стран, а не ×10 для Беларуси
    tier, rows = economy.home(), clubs(nat["ptr"])
    note += sponsors.sign(rows, today, tier)
    for r in rows:
        old = seen.get(r["club"])
        if r["now"] < FLOOR:
            M.write(r["deal"] + 4, struct.pack("<i", FLOOR))
            note.append(f"{r['club']}: спонсор £{r['now']:,} → £{FLOOR:,}")
        if not old or old["until"] != r["until"] or old["date"] > str(today):      # новый контракт или откат сейва — новая точка отсчёта
            seen[r["club"]] = {"x": round(r["x"]), "until": r["until"], "date": str(today), "tier": tier}
        # 13.01.2009 (пользователь): после калибровки лиг (Высшая 9 → 5) новые договоры втрое-вдесятеро
        # меньше старых; клуб в 1,3 раза вырос — а мы рвали ему выгодный старый (наш £213 325 → в среднем £125 000). Рвём, только если
        # новый в среднем лучше нынешнего
        # страна стала богаче (economy) — тоже повод: старый договор заключён по прежней экономике
        elif (r["x"] >= old["x"] * GROW or tier < old.get("tier", tier)) and r["until"] > today.year and sponsors.mean(r["x"], r["status"], tier) > r["now"]:
            M.write(r["deal"] + 0xE, struct.pack("<H", today.year))
            seen[r["club"]] = {"x": round(r["x"]), "until": today.year, "date": str(today), "tier": tier}
            note.append(f"{r['club']}: вырос, новый спонсор при ближайшей выплате (был до {r['until']})")
    for v in seen.values():
        v.setdefault("tier", tier)                    # записи до 24.12.2026
    __import__("safe_json").dump(seen, SEEN)
    if note:
        fmapi.log({"type": "system", "text": "Мод M2: спонсоры белорусских клубов", "detail": "; ".join(note)})
    return note or "без изменений"


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    if sys.argv[1:] == ["show"]:
        hit = 0
        rows = clubs(L.nations()["Belarus"]["ptr"])
        for r in rows:
            v = [deal(r["x"], r["status"], k) for k in (1000, 500, -500)]
            ok = any(abs(r["now"] - z) <= max(15_000, 0.1 * abs(z)) for z in v)
            hit += ok
            print(f"{'+' if ok else ' '} {r['club']:22} реп {r['rep']} див {r['div']} статус {r['status']} сейчас £{r['now']:>9,} до {r['until']}  расчёт {v}")
        print(f"совпало {hit} из {len(rows)}")
        for c in (6, 8, 10, 14, 20):
            d = division_rating(9, c)
            print(f"рейтинг страны {c}: Высшая {d}, Первая {division_rating(5, c)}; клуб с репутацией {min(d * 500, 4500)}: £{deal(4500 * d / 20, 1, 500):,} (обычная удача +500)")
    else:
        print(install())
