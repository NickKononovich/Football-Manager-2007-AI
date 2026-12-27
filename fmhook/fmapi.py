"""Управление игрой ТОЛЬКО через API хука, с автоматическим журналом.

Каждое действие пишется в fmmod/data/events.jsonl (журнал пульта) с причиной.
Координаты — логические (снимок /shot 1024x768).

  python -I fmapi.py shot <имя>
  python -I fmapi.py key <space|enter|esc|tab|up|down|left|right|f1..f12|0x..> "<зачем>"
  python -I fmapi.py type "<текст>" "<зачем>"
  python -I fmapi.py wheel <x> <y> <delta> "<зачем>"
  python -I fmapi.py note <plan|decision|system|action> "<текст>" ["<почему>"]
Модуль журнала: переменная окружения FMAPI_MODULE (по умолчанию «Новая игра»).
"""
import io
import json
import os
import sys
import time
import urllib.parse
import urllib.request
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
DATA = HERE.parent / "data"
SHOTS = DATA / "shots"
API = "http://127.0.0.1:8706"
VK = {"space": 0x20, "enter": 0x0D, "esc": 0x1B, "tab": 0x09, "back": 0x08, "up": 0x26, "down": 0x28,
      "left": 0x25, "right": 0x27, "home": 0x24, "end": 0x23, "pgup": 0x21, "pgdn": 0x22, "del": 0x2E,
      **{f"f{i}": 0x6F + i for i in range(1, 13)}}


def call(path, **params):
    q = urllib.parse.urlencode(params)
    with urllib.request.urlopen(f"{API}{path}?{q}", timeout=60) as r:
        data = r.read()
    return data


def game_date():
    try:
        sys.path.insert(0, str(HERE))
        import fmmem
        v = fmmem.u32(0x016325B4)
        y, d = v >> 16, v & 0xFFFF
        if 1900 < y < 2200 and d < 367:
            from datetime import date, timedelta
            return (date(y, 1, 1) + timedelta(days=d)).isoformat()
    except Exception:
        pass
    return None


def log(ev):
    ev.setdefault("ts", datetime.now().isoformat(timespec="seconds"))
    ev.setdefault("module", os.environ.get("FMAPI_MODULE", "Новая игра"))
    gd = game_date()
    if gd:
        ev.setdefault("game_date", gd)
    DATA.mkdir(parents=True, exist_ok=True)
    with open(DATA / "events.jsonl", "a", encoding="utf-8") as f:
        f.write(json.dumps(ev, ensure_ascii=False) + "\n")


def decision(action, reason, alternatives=None, inputs=None, status="executed", **extra):
    """15.12: единый формат решения для ленты пульта: action (что сделано), reason (почему), alternatives
    [{option, score, chosen}] (что ещё рассматривалось), inputs {ключ: значение} (на чём основано). Пишет и text/detail
    — для старых читателей событий."""
    ev = {"type": "decision", "action": action, "reason": reason, "text": action, "detail": reason, "status": status}
    if alternatives:
        ev["alternatives"] = alternatives
    if inputs:
        ev["inputs"] = inputs
    ev.update(extra)
    log(ev)


def shot(name):
    from PIL import Image
    SHOTS.mkdir(parents=True, exist_ok=True)
    n = len(list(SHOTS.glob("*.png"))) + 1
    im = Image.open(io.BytesIO(call("/shot"))).convert("RGB")
    p = SHOTS / f"{n:04d}_{name}.png"
    im.save(p)
    return p


def act(kind, detail, why, **params):
    call(f"/{kind}", **params)
    log({"type": "action", "text": why, "detail": f"API {kind} {detail}"})


def main():
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    a = sys.argv[1:]
    cmd = a[0]
    if cmd == "shot":
        print(shot(a[1] if len(a) > 1 else "shot"))
    elif cmd in ("click", "drag"):
        raise SystemExit("ЗАПРЕЩЕНО: клики/перетаскивания по координатам (решение пользователя 14.12.2026). "
                         "Действия — только через элементы из памяти (fmui) или вызовы функций игры.")
    elif cmd == "key":
        vk = VK.get(a[1].lower(), None)
        vk = vk if vk is not None else int(a[1], 0)
        act("key", a[1], a[2], vk=hex(vk))
    elif cmd == "type":
        act("type", repr(a[1]), a[2], text=a[1])
    elif cmd == "wheel":
        act("wheel", f"({a[1]},{a[2]}) {a[3]}", a[4], x=a[1], y=a[2], delta=a[3])
    elif cmd == "note":
        ev = {"type": a[1], "text": a[2]}
        if len(a) > 3:
            ev["why"] = a[3]
        log(ev)
    else:
        raise SystemExit(__doc__)
    if cmd in ("click", "key", "type", "wheel", "drag"):
        time.sleep(0.3)
    print("ok")


if __name__ == "__main__":
    main()
