"""Все сыгранные матчи из памяти игры: объекты RESULT (найдено 12.11.2006; раньше считали, что сыгранные не хранятся).
  python results.py  → data/results.json: белорусские лиги, по дате

RESULT: +0x08 турнир, +0x1C TEAM хозяев, +0x28 TEAM гостей, +0x3C дата, +0x84 зрители (u32, предположительно), +0x88 голы хозяев,
+0x89 они же к перерыву, +0x8E голы гостей, +0x8F к перерыву. Счёт сверен на шести наших матчах. Копий одного матча бывает несколько."""
import json
import struct
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "fmhook")]
import export_state as E     # noqa: E402
import fixtures as F         # noqa: E402
import fmmem as M            # noqa: E402

OUT = HERE.parent / "data" / "results.json"


_MEMO = {}


def results(comps=("BLR_FIRST", "BLR_HIGHEST")):
    """Сыгранные матчи (см. _results); ответ помним минуту того же игрового дня: новые результаты появляются только с новым днём или после матча."""
    import time
    key = (M._pid, M.u32(E.CURRENT_DATE))
    hit = _MEMO.get(comps)
    if not hit or hit[0] != key or time.time() - hit[1] > 60:
        hit = _MEMO[comps] = (key, time.time(), _results(comps))
    return [dict(r) for r in hit[2]]


def _results(comps):
    out, kind = {}, {}
    for o in M.steady("RESULT", limit=300000)[0]:
        b = M.try_mem(o, 0x90)
        if not b:
            continue
        c, h, a = (struct.unpack_from("<I", b, k)[0] for k in (0x08, 0x1C, 0x28))
        if c not in kind:
            try:
                kind[c] = (M.rtti(c) or "?").replace(".?AV", "").rstrip("@")
            except Exception:
                kind[c] = "?"
        d = E.fm_date_to_iso(struct.unpack_from("<I", b, 0x3C)[0])
        if kind[c] not in comps or not d or max(b[0x88], b[0x8E]) > 20:
            continue
        out[(d, h, a)] = {"date": d, "comp": kind[c], "home": F.team_name(h), "away": F.team_name(a), "hg": b[0x88], "ag": b[0x8E], "ht": [b[0x89], b[0x8F]]}
    return sorted(out.values(), key=lambda r: (r["date"], r["home"]))


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    r = results()
    __import__("safe_json").dump(r, OUT)
    from collections import Counter
    print(len(r), Counter(x["comp"] for x in r), r[0]["date"] if r else "", r[-1]["date"] if r else "")
