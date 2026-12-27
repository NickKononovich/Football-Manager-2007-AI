"""Какие экраны скрипт открывал и кто именно (data/screens.jsonl пишет fmui.visit). Возврат на «Baranovichi Tactics» не считаем.
  python screen_audit.py [часов]"""
import collections
import json
import sys
import time
from pathlib import Path

LOG = Path(__file__).resolve().parent.parent / "data" / "screens.jsonl"


def top(hours=3.0):
    """→ [(сколько раз, кто, что)]"""
    if not LOG.exists():
        return []
    c, what = collections.Counter(), {}
    for x in open(LOG, encoding="utf-8"):
        d = json.loads(x)
        if d["at"] < time.time() - 3600 * hours or d["what"] == "Baranovichi Tactics":
            continue
        k = " ← ".join(d["who"][:2])
        c[k] += 1
        what.setdefault(k, set()).add(d["what"].split()[0] if d["what"].startswith("профиль") else d["what"])
    return [(n, k, ", ".join(sorted(what[k]))) for k, n in c.most_common()]


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    for n, k, w in top(float(sys.argv[1]) if len(sys.argv) > 1 else 3.0) or [(0, "экранов не открывали", "")]:
        print(f"{n:4} {k} | {w}")
