"""Номера игроков — каждый день, без экрана (пользователь 22.12.2026). Номер — байт +0x31 контракта (contracts.read_memory → "number", None — нет номера). Без номера игрока не заявить на
матч лиги и в еврозаявку. Тревога, если без номера кто-то из NUMBER_TOP сильнейших или из квоты белорусов; перед еврокубком — срочно.
  python -I numbers_audit.py
"""
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "fmhook"), str(HERE.parent / "auto")]

NUMBER_TOP = 25            # заявка еврокубка — до 25; лига — 22 сильнейших с номерами
EURO_SOON = 45             # дней до еврокубкового матча, когда отсутствие номера — срочная тревога


def run(log=True, fix=True):
    import datetime
    import fmapi
    import rating as R
    import contracts as C
    import fixtures as FX
    import squad_plan as S
    gd, pl = R.squad(mode="fast", reserves=True)
    cons = C.read_memory()
    strength = lambda p: max((p.get("scores_ca") or p["scores"]).values())
    top = [p for p in sorted((p for p in pl if (p.get("age") or 0) >= 16), key=strength, reverse=True)[:NUMBER_TOP]]
    # 20.04.2010 (пользователь): запасной Монтейру слабее 25 сильнейших —
    # номера не было, подали 30.03 без него, и перед 1-м туром игра открыла экран номеров. Номер нужен каждому в основной команде
    first = {p["name"] for p in R.squad(mode="fast")[1]}
    need = {p["name"] for p in top} | set(S.quota_keep(pl)) | first
    missing = sorted(n for n in need if n in cons and cons[n].get("kind") != "LOAN_CONTRACT" and cons[n].get("number") is None)
    nums = {n: c.get("number") for n, c in cons.items() if c.get("number") is not None}
    today = datetime.date.fromisoformat(gd)
    euro = [f for f in FX.fixtures() if f.get("comp") and not str(f["comp"]).startswith(("BLR_", "FRIENDLY"))
            and 0 <= (datetime.date.fromisoformat(f["date"]) - today).days <= EURO_SOON]
    gk1 = max((p for p in pl if p.get("best_role") == "GK"), key=lambda p: (p.get("scores_ca") or p["scores"])["GK"], default=None)
    res = {"date": gd, "missing": missing, "numbers": nums, "euro_soon": [f["date"] + " " + str(f["comp"]) for f in euro],
           "gk1": gk1["name"] if gk1 else None, "gk1_number": nums.get(gk1["name"]) if gk1 else None}
    known = sorted(missing) == sorted((_last() or {}).get("left") or [])      # 22.12.2026: Auto Number этому не даёт (Жук) — уже известно, не тревога
    __import__("safe_json").dump(res, HERE.parent / "data" / "numbers.json")
    # 22.12.2026: Auto Number не даёт номер, если считает игрока лишним (Жук, 05.07.2016) — не открываем экран каждый день впустую:
    # тот же набор «без номера» — повтор не раньше чем через FIX_AGAIN дней
    tried = (_last() or {})
    # 01.02.2012 (Атуи после отката): в прошлый раз номер дали (left пуст), а он снова без номера — ждать 14 дней нечего; ждём, только если не вышло
    same = sorted(missing) == sorted(tried.get("left") or []) and tried.get("date") and \
        0 <= (today - datetime.date.fromisoformat(tried["date"])).days < FIX_AGAIN
    if missing and fix and not same:
        res["fixed"] = fix_now(missing)
        __import__("safe_json").dump({"date": gd, "missing": missing, "left": res["fixed"]}, HERE.parent / "data" / "numbers_fix.json")
    # 01.06.2009: тревога — только о тех, кому номер не удалось дать (раньше писалась до попытки, и Мирный с номером числился в тревоге)
    missing = res.get("fixed", missing)
    if log and missing:
        fmapi.log({"type": "review" if known else "alert", "text": ("СРОЧНО перед еврокубком: " if euro else "") + f"без номера {len(missing)}: " + ", ".join(missing),
                   "detail": f"основная команда, сильнейшие {NUMBER_TOP} и квота белорусов должны иметь номер (контракт +0x31); "
                             + (f"еврокубок {res['euro_soon']}" if euro else "номера дадим на экране номеров (match._numbers_scheme)")})
    return res


FIX_AGAIN = 14


def _last():
    import json
    f = HERE.parent / "data" / "numbers_fix.json"
    try:
        return json.load(open(f, encoding="utf-8")) if f.exists() else None
    except ValueError:
        return None


def give(missing):
    """Свободный номер прямо в контракт тем, у кого его нет. → [кому не вышло]"""
    import fmapi
    import fmmem as M
    import contracts as C
    # 23.12.2026: Auto Number не только даёт новичкам, но и снимает номера «лишним» (02.01.2017: второй прогон за день снял у Ковальчука и
    # Жука, 05.07.2016 — у Жука). Поэтому сначала — свободный номер прямо в контракт (+0x31, то же поле, что пишет Submit), без экрана
    cons = C.read_memory()
    used = {c.get("number") for c in cons.values() if c.get("number") is not None}
    done = []
    for n in missing:
        c = cons.get(n) or {}
        if not c.get("addr") or c.get("number") is not None:
            continue
        gk = any(p["name"] == n and p.get("best_role") == "GK" for p in __import__("rating").squad(mode="fast", reserves=True)[1])
        order = [1, 12, 13, 21, 30, 31] + list(range(32, 100)) if gk else [k for k in range(2, 100) if k not in (12, 13)]     # 1 — вратарский
        free = next((k for k in order if k not in used), None)
        if free is None:
            break
        M.write(c["addr"] + 0x31, bytes([free]))
        if M.mem(c["addr"] + 0x31, 1)[0] == free:
            used.add(free)
            done.append(f"{n} {free}")
    if done:
        C._MEM["key"] = None                      # перечитать контракты
        left = [n for n in missing if (C.read_memory().get(n) or {}).get("number") is None]
        fmapi.log({"type": "alert" if left else "decision", "text": "Номера: свободный номер в контракт — " + ", ".join(done) + (f"; без номера {', '.join(left)}" if left else ""),
                   "detail": "контракт +0x31 (255 — нет номера); Auto Number не жмём — он снимает номера у других"})
        return left
    return [n for n in missing if (C.read_memory().get(n) or {}).get("number") is None]


def fix_now(missing):
    """22.12.2026 (Абдулазиз, DL, без номера перед Кубком УЕФА 14.07.2016): экран команды → боковое меню «Squad Numbers» → «Auto Number»
    (уже поданные номера игра не трогает, новичкам даёт свободные) → «Submit Numbers» → Yes; потом сверка по памяти (контракт +0x31).
    Проверено вживую 05.07.2016: Абдулазиз получил 5. → [кому номер так и не дали]"""
    import time
    import fmapi
    import fmui as U
    import fmmem as M
    import contracts as C
    left = give(missing)
    if not left:
        return []
    missing = left
    U.open_menu_link("Manager", "Baranovichi")
    time.sleep(1.5)
    U.choose_modal("Squad Numbers", why="Номера: экран номеров (новичкам без номера)")
    time.sleep(1.5)
    U.choose_modal("Auto Number", why="Номера: Auto Number")
    time.sleep(1.5)
    U.choose_modal("Submit Numbers", why="Номера: Submit Numbers")
    time.sleep(1.5)
    if "YES_NO_DIALOG" in U.current_dialogs():
        y = [b for b in U.buttons(["ACTION_BUTTON"]) if b.get("text") == "Yes" and b["abs"] != (0, 0)]
        U.press_addr(y[0]["addr"], None, "Yes: подать номера") if y else M.get("/key", vk="0x0D")
        time.sleep(1.5)
    cons = C.read_memory()
    left = [n for n in missing if (cons.get(n) or {}).get("number") is None]
    fmapi.log({"type": "alert" if left else "decision", "text": "Номера новичкам: " + ("без номера остались " + ", ".join(left) if left else "даны — " + ", ".join(f"{n} {cons[n]['number']}" for n in missing if n in cons)),
               "detail": "экран команды → Squad Numbers → Auto Number → Submit Numbers; сверка по контракту +0x31"})
    try:
        U.open_menu_link("Manager", "Baranovichi Tactics")
    except Exception:
        pass
    return left


if __name__ == "__main__":
    import json
    sys.stdout.reconfigure(encoding="utf-8")
    import fmmem as M
    M.attach()
    print(json.dumps(run(log=False, fix=False), ensure_ascii=False, indent=1))
