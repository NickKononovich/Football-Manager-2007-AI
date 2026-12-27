"""Сверка настроек в каждом матче (пользователь 22.07.2006). Уходя с экрана тактики, save() одним чтением памяти запоминает всё, что поставили: кто на каком
месте, личные указания (64 бита), личные ползунки, 9 установок команды, флажки, указания против соперника, исполнителей стандартов. При следующем
заходе сессия тактики собирается игрой заново из самого матча — check() сверяет её с запомненным и сразу ставит на место то, что не дошло.
  python tactic_check.py — проверка самой сверки на выдуманных данных, без игры"""
import struct
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "fmhook"), str(HERE.parent / "engine")]
import fmmem as M  # noqa: E402

SAVED = {"snap": None, "day": None, "said": False, "at": 0.0, "done": True, "look": 0.0}
MANAGER_TACTICS, TEAM_AT, FLAGS_AT = 0xA30, 0x484, 0x478       # GAME_MATCH_MANAGER +0xA30 — TACTICS команды в идущем матче (29.07.2006)
LATE = 20                    # секунд: обычно смена видна в матче через 1–2


def snap():
    """Всё, что стоит в открытой тактике."""
    import tactics as T
    import tac_file as F
    s = T.session()
    out = {"at": s, "slots": {}, "team": T.show(), "flags": M.u32(s + 0x5E0), "opp": T.opposition(), "lists": T.lists()}
    seat = {}
    for k in range(23):
        row = M.mem(s + T.ROWS + k * T.ROW_SIZE, T.ROW_SIZE)
        p, slot = struct.unpack_from("<I", row, 0)[0], row[T.ROW_SLOT]
        if p and slot < 11:
            seat[slot] = p
    for i in range(11):
        at = s + T.SLOT0 + i * T.SLOT_SIZE
        out["slots"][i] = {"who": seat.get(i), "bits": struct.unpack("<Q", M.mem(at + T.SLOT_BITS, 8))[0],
                           "own": M.mem(at + T.SLOT_OWN, len(F.SLIDERS_P)).hex()}
    return out


def diff(was, now):
    """Что в матче не так, как оставляли: {раздел: …}. Место, где сменился игрок, не сравниваем: ему указания дадут заново."""
    out = {}
    same = [i for i in range(11) if was["slots"][i]["who"] == now["slots"][i]["who"]]
    for k in ("bits", "own"):
        bad = {i: was["slots"][i][k] for i in same if was["slots"][i][k] != now["slots"][i][k]}
        if bad:
            out[k] = bad
    team = {k: v for k, v in was["team"].items() if now["team"].get(k) != v}
    if team:
        out["team"] = team
    if was["flags"] != now["flags"]:
        out["flags"] = was["flags"]
    # соперник мог провести замену: его место занял другой — указание снимает сама игра; сверяем только оставшиеся
    opp = {k: v for k, v in was["opp"].items() if k in now["opp"] and now["opp"][k] != v}
    if opp:
        out["opp"] = opp
    here = {i["who"] for i in now["slots"].values()} == {i["who"] for i in was["slots"].values()}
    lists = {k: v for k, v in was["lists"].items() if v and now["lists"].get(k) != v} if here else {}
    if lists:
        out["lists"] = lists
    return out


def save(day):
    try:
        SAVED.update(snap=snap(), said=SAVED["said"] and SAVED["day"] == day, day=day, at=time.time(), done=False)
    except Exception as e:
        SAVED["snap"] = None
        __import__("fmapi").log({"type": "alert", "text": "Настройки матча не запомнены для сверки", "detail": repr(e)[:150]})


def arrived():
    """Дошла ли последняя оставленная тактика до матча — чтением самого матча, без захода на экран. True / False / None (не видно нашей команды)."""
    import tactics as T
    was, near = SAVED["snap"], 0
    want = {T.FIELDS[i]: None for i in range(9)} | was["team"]
    for o in M.objects("GAME_MATCH_MANAGER")[0]:
        t = o + MANAGER_TACTICS
        raw = M.try_mem(t, 0x490)
        if not raw or M.rtti(t) != ".?AVTACTICS@@":
            continue
        same = sum(struct.unpack_from("<Q", raw, 0x3A + i * T.SLOT_SIZE + T.SLOT_BITS)[0] == was["slots"][i]["bits"] for i in range(11))
        if same < 8:                                  # соперник или другой матч тура
            continue
        near += 1
        if same == 11 and all(raw[TEAM_AT + i] == want[T.FIELDS[i]] for i in range(9)) and struct.unpack_from("<I", raw, FLAGS_AT)[0] == was["flags"]:
            return True
    return False if near else None


THEIRS = {"day": None, "at": 0.0, "last": {}, "who": {}}
THEIR_EVERY = 25             # секунд между чтениями


def theirs(day, clock=None, score=None):
    """Установки соперника по ходу матча → data/their_tactics.jsonl (08.2012: спад с мая только в чемпионате — проверяем, смелее ли против нас играют).
    Только чтение; пишем строку, когда установки сменились. who — команда по указателям объекта (для разбора, чей это матч)."""
    now = time.time()
    if now - THEIRS["at"] < THEIR_EVERY:
        return
    THEIRS["at"] = now
    if THEIRS["day"] != str(day):
        THEIRS.update(day=str(day), last={}, who={})
    import json
    import tactics as T
    was = SAVED["snap"]
    for o in M.objects("GAME_MATCH_MANAGER")[0]:
        raw = M.try_mem(o + MANAGER_TACTICS, 0x490)
        if not raw or M.rtti(o + MANAGER_TACTICS) != ".?AVTACTICS@@":
            continue
        bits = [struct.unpack_from("<Q", raw, 0x3A + i * T.SLOT_SIZE + T.SLOT_BITS)[0] for i in range(11)]
        ours = bool(was) and sum(bits[i] == was["slots"][i]["bits"] for i in range(11)) >= 8
        # 08.08.2012: у матча 4–6 таких объектов (копии сервера и экрана), и местами они меняются → пишем только новое содержание, один раз
        key = raw[TEAM_AT:TEAM_AT + 9].hex() + "".join(f"{b:x}," for b in bits)
        if key in THEIRS["last"]:
            continue
        THEIRS["last"][key] = o
        if o not in THEIRS["who"]:
            head, who = M.try_mem(o, MANAGER_TACTICS) or b"", []
            for i in range(0, len(head) - 3, 4):
                v = struct.unpack_from("<I", head, i)[0]
                if v > 0x100000 and v % 4 == 0 and M.rtti(v) in (".?AVTEAM@@", ".?AVCLUB@@", ".?AVGAME_MATCH@@"):
                    who.append([hex(i), M.rtti(v)[4:-2], hex(v)])
            THEIRS["who"][o] = who[:8]
        row = {"date": str(day), "clock": clock, "score": score, "ours": ours, "obj": hex(o), "who": THEIRS["who"][o],
               "team": {T.FIELDS[i]: raw[TEAM_AT + i] for i in range(9)}, "flags": struct.unpack_from("<I", raw, FLAGS_AT)[0], "raw": raw.hex()}
        with open(HERE.parent / "data" / "their_tactics.jsonl", "a", encoding="utf-8") as fh:
            fh.write(json.dumps(row, ensure_ascii=False) + "\n")


def lost():
    """Раз в 4 секунды после ухода с экрана тактики, пока не дошло. → True один раз: прошло LATE секунд, а в матче всё ещё старая тактика."""
    now = time.time()
    if SAVED["done"] or not SAVED["snap"] or now - SAVED["at"] < 3 or now - SAVED["look"] < 4:
        return False
    SAVED["look"] = now
    ok = arrived()
    if ok:
        SAVED["done"] = True
        if SAVED.get("live") != SAVED["day"]:         # раз за матч — чтобы в журнале было видно, что сверка по самому матчу работает
            SAVED["live"] = SAVED["day"]
            __import__("fmapi").log({"type": "system", "text": "Тактика дошла до матча: сверено по самому матчу", "detail": f"через {now - SAVED['at']:.0f} с после ухода с экрана"})
        return False
    if now - SAVED["at"] < LATE:
        return False
    SAVED["done"] = True                              # одна попытка на каждый заход
    if ok is None:                                    # не узнали свою команду — это не повод останавливать матч
        __import__("fmapi").log({"type": "review", "text": "Тактика в матче не найдена — сверим при следующем заходе", "detail": "GAME_MATCH_MANAGER: нашей расстановки нет"})
        return False
    __import__("fmapi").log({"type": "review", "text": f"Тактика не дошла до матча за {LATE} с — заходим и ставим снова", "detail": str(SAVED["snap"]["team"])})
    return True


def repair(bad):
    """Поставить как было. → что так и не встало."""
    import tactics as T
    s = T.session()
    for i, v in bad.get("bits", {}).items():
        M.write(s + T.SLOT0 + i * T.SLOT_SIZE + T.SLOT_BITS, struct.pack("<Q", v))
    for i, v in bad.get("own", {}).items():
        M.write(s + T.SLOT0 + i * T.SLOT_SIZE + T.SLOT_OWN, bytes.fromhex(v))
    team = {k: v for k, v in (bad.get("team") or {}).items() if k in T.PANEL_SLIDERS}     # 03.11.2012: разошёлся mprr — ползунка у него нет, KeyError срывал всю сверку
    if team:
        T.set_team(team, why="Сверка: установки команды вернули", apply=False)
    if bad.get("opp"):
        T.set_opposition(bad["opp"])
    if bad.get("lists"):
        T.write_lists(bad["lists"])
    return diff(SAVED["snap"], snap())


RU = {"bits": "личные указания", "own": "личные ползунки", "team": "установки команды", "flags": "флажки команды", "opp": "опека соперника", "lists": "исполнители стандартов"}


def check(day, minute=None):
    """Сверить матч с тем, что оставили. → разница (пусто — всё на месте)."""
    import fmapi
    was = SAVED["snap"]
    if not was or SAVED["day"] != day:
        return {}
    t = time.time()
    try:
        now = snap()
        bad = diff(was, now)
        left = repair(bad) if bad else {}
    except Exception as e:
        fmapi.log({"type": "alert", "text": "Настройки матча не сверены", "detail": repr(e)[:200]})
        return {}
    sec, at = round(time.time() - t, 2), f" {minute}′" if minute is not None else ""
    if bad:
        what = "; ".join(f"{RU[k]}: " + (f"места {sorted(v)}" if k in ("bits", "own") else str(v)[:90]) for k, v in bad.items())
        fmapi.log({"type": "alert" if left else "review", "text": f"Настройки{at}: в матче стояло не то, что поставили — " + ("вернули не всё" if left else "исправлено"),
                   "detail": f"{what} | {sec} с" + (f" | не встало: {', '.join(RU[k] for k in left)}" if left else "")})
    elif not SAVED["said"]:
        SAVED["said"] = True
        fmapi.log({"type": "system", "text": f"Настройки{at} сверены: в матче стоит всё, что поставили", "detail":
                   f"11 мест, указания и ползунки, 9 установок, {len(was['opp'])} указаний против соперника, стандарты; {sec} с" + ("" if now["at"] != was["at"] else "; сессия та же")})
    return bad


if __name__ == "__main__":
    import copy
    a = {"at": 1, "slots": {i: {"who": 100 + i, "bits": i, "own": "f5f5f5f5f5"} for i in range(11)}, "team": {"tempo": 11}, "flags": 5, "opp": {9: 8, 10: 4}, "lists": {0: [1, 2], 1: []}}
    assert diff(a, copy.deepcopy(a)) == {}
    b = copy.deepcopy(a); b["slots"][5]["bits"] = 77; b["team"]["tempo"] = 14; b["lists"][0] = [2, 1]; b["opp"] = {9: 1}
    assert diff(a, b) == {"bits": {5: 5}, "team": {"tempo": 11}, "opp": {9: 8}, "lists": {0: [1, 2]}}
    b["slots"][5]["who"] = 999                        # на месте другой игрок: его указания и списки не сверяем
    assert diff(a, b) == {"team": {"tempo": 11}, "opp": {9: 8}}
    print("ok")
