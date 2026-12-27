"""Поиск тренеров среди свободных агентов — детерминированно, без ИИ.

  python -I staff_scout.py        → data/staff_scout.json + журнал

Найдено 14.12.2026: атрибут персонала i (0..22, имена — aspects/staff.STAFF_ATTR_NAMES) = вызов 0xBB2A40(this=
ACTUAL_NON_PLAYER, i) (виртуальная +0x1C; сверено с экраном Training → Coaches у Омелюсика: Gk 3, Att 2, Def 8, Fit 14,
Men 17, Tec 5, Tac 8). Свободный — ACTUAL_NON_PLAYER (vt 0x013453DC) без FULL_CONTRACT; объект для функций = указатель таблицы + 0x110.
Оценка тренера: среднее Attacking, Defending, Technical, Tactical, Fitness, Mental (что тренирует 9 категорий);
лучшая категория — для назначения.
"""
import json
import struct
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "fmhook"))
import fmapi  # noqa: E402
import fmmem as M  # noqa: E402
import scout  # noqa: E402

DATA = HERE.parent / "data"
NON_PLAYER_VT = 0x013453DC
GET_ATTR = 0x00BB2A40
IDX = {"Goalkeepers": 0, "Youngsters": 1, "Attacking": 3, "Defending": 4, "Fitness": 5, "Mental": 6, "Technical": 7,
       "Tactical": 8, "Determination": 11, "Motivating": 15, "Adaptability": 10, "Man Management": 2, "Tactical Knowledge": 9, "Judging Ability": 12, "Judging Potential": 13, "Discipline": 14,
       "Physiotherapy": 16}   # 14.12: сверено с профилем Omelyusik (все 8 тренерских + ментальные совпали)
COACH = ["Attacking", "Defending", "Technical", "Tactical", "Fitness", "Mental"]
MAX_CHECK = 3000


def attr(o, name):
    r = M.get("/call", ro=1, fn=hex(GET_ATTR), this=hex(o), args=str(IDX[name]))
    return int(r["ret"], 16) & 0xFF


_ALL_STAFF = {"key": None, "list": []}


def free_staff(contracted=False):
    """contracted=True — весь персонал, включая работающих в клубах (пользователь 22.09)."""
    key = (M._pid, M.u32(0x016325B4))                  # 24.02.2008: за один набор тренеров мир перебирали трижды по 4–5 с → раз в игровой день
    if contracted and _ALL_STAFF["key"] == key:
        return list(_ALL_STAFF["list"])
    have = set() if contracted else scout.contracted_persons()
    tb = M.fixed("?$DATABASE_TABLE@VPERSON@@")[0][0]
    arr = M.u32(tb + 4)
    data, n = M.u32(arr + 4), M.u32(arr + 8)
    out = []
    for p in struct.unpack(f"<{n}I", M.mem(data, n * 4)):
        r = M.try_mem(p, 4)
        if r and struct.unpack("<I", r)[0] == NON_PLAYER_VT and p not in have:
            out.append(p + 0x110)   # «рабочая» часть объекта (как у игроков): там +0x2C NON_PLAYING_DATA, +0x60/+0x64 имя.
            # 14.12: вызов 0xBB2A40 с указателем из таблицы (без +0x110) уронил игру (c00000fd)
    if contracted:
        _ALL_STAFF.update(key=key, list=list(out))
    return out


def main(limit=40):
    sys.stdout.reconfigure(encoding="utf-8")
    # 14.12: массовый вызов уронил игру (c00000fd) → теперь только объекты с настоящим NON_PLAYING_DATA (+0x2C),
    # не больше MAX_CHECK за запуск, проверка, что игра отвечает, каждые 100 вызовов; сейв перед запуском — вызывающему
    fs = free_staff()
    cands, checked = [], 0
    for o in fs:
        npd = M.u32(o + 0x2C)
        if not npd or M.rtti(npd) != ".?AVNON_PLAYING_DATA@@":
            continue
        t = M.u32(o + 0xA8)                       # команда (14.12: Илиев «свободен» по FULL_CONTRACT, но главный тренер
        if t and M.rtti(t) == ".?AVTEAM@@":        # «Берое» — у менеджеров контракт хранится иначе) → только без команды
            continue
        checked += 1
        if checked > MAX_CHECK:
            break
        if checked % 100 == 0:
            M.get("/ping")
        try:
            # быстрый отсев: тактика и техника — по одному вызову; дальше только сильным
            tac, tec = attr(o, "Tactical"), attr(o, "Technical")
            if max(tac, tec) < 10:
                continue
            a = {k: attr(o, k) for k in COACH + ["Goalkeepers", "Youngsters", "Determination", "Motivating"]}
            name = f"{M.fm_string(M.u32(o + 0x60) + 0x1C)} {M.fm_string(M.u32(o + 0x64) + 0x1C)}"
        except Exception:
            continue
        score = round(sum(a[k] for k in COACH) / len(COACH), 2)
        try:                                       # 15.12: гражданство — NATION* в объекте таблицы +0x54 (= рабочая −0xBC)
            nation = M.fm_string(M.u32(o - 0x110 + 0x54) + 0x20)
        except Exception:
            nation = None
        cands.append({"name": name, "addr": hex(o), "uid": M.u32(o + 0x4C), "nation": nation, "tier": scout.tier(nation),
                      "score": score, "best": max(COACH, key=lambda k: a[k]), "attrs": a})
    cands.sort(key=lambda c: -c["score"])
    # 15.12 (пользователь): сохраняем топ + всех из
    # ближнего круга/региона (tier ≤ 1) со средним ≥ 8 — они идут в план найма первыми
    near = [c for c in cands if c["tier"] <= 1 and c["score"] >= 8]
    keep = cands[:limit] + [c for c in near if c not in cands[:limit]]
    json.dump({"free_staff": len(fs), "candidates": keep}, open(DATA / "staff_scout.json", "w", encoding="utf-8"),
              ensure_ascii=False, indent=1)
    fmapi.log({"type": "review", "text": f"Поиск тренеров: свободного персонала {len(fs)}, сильных кандидатов {len(cands)}",
               "detail": "; ".join(f"{c['name']} {c['score']} ({c['best']} {c['attrs'][c['best']]})" for c in cands[:8])})
    return fs, cands


if __name__ == "__main__":
    fs, cands = main()
    print("свободного персонала:", len(fs), "кандидатов:", len(cands))
    for c in cands[:20]:
        print(f"  {c['name'][:24]:24} {c['score']:5}  " + " ".join(f"{k[:3]} {c['attrs'][k]}" for k in COACH))
