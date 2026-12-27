"""Проверка постановки состава: ставит XI+запасных из json по одному и печатает, что принял «сервер» игры.

  python -I lineup_check.py lineup.json      (нужен экран состава — событие GCMS)
Источник истины — слоты сессии после обработки команды, не черновик.
"""
import json
import struct
import sys

import os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, __import__("os").path.join(__import__("os").path.dirname(__import__("os").path.dirname(__import__("os").path.abspath(__file__))), "fmhook"))
sys.stdout.reconfigure(encoding="utf-8")
import fmmem as M  # noqa: E402
import lineup as L  # noqa: E402


def main():
    cfg = json.load(open(sys.argv[1], encoding="utf-8"))
    team = L.first_team()
    L.open_squad()
    ids = L.players(team)
    by = {v: k for k, v in ids.items()}
    s = L.session(team)
    order = cfg["xi"] + cfg.get("subs", [])
    bad = 0
    for i, nm in enumerate(order):
        L.place(team, nm, i, pause=float(cfg.get("pause", 0.5)))
        sl = struct.unpack("<23i", M.mem(s + 0x20, 92))
        ok = sl[i] == ids[nm]
        bad += not ok
        print(i, nm, "OK" if ok else f"НЕТ (в слоте {by.get(sl[i], sl[i])})", flush=True)
    print("итог:", len(order) - bad, "из", len(order))


if __name__ == "__main__":
    main()
