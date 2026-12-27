"""Снимок всех футболистов мира: уровень, потолок, возраст, 47 навыков — чтобы через месяцы увидеть настоящий рост на десятках тысяч игроков.
  python world_snapshot.py        → data/world/<дата>.npz (раз в 60 игровых дней)
  python world_snapshot.py diff   — первый и последний снимок: кто как вырос"""
import datetime
import struct
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "fmhook")]
import export_state as E     # noqa: E402
import fmlayout as L         # noqa: E402
import fmmem as M            # noqa: E402
import scout as SC           # noqa: E402

DIR = HERE.parent / "data" / "world"
KEYS = sorted(L.ATTR)
EVERY = 60


def take(force=False):
    M.attach()
    gd = E.fm_date_to_iso(M.u32(E.CURRENT_DATE))
    DIR.mkdir(exist_ok=True)
    old = sorted(p.stem for p in DIR.glob("*.npz"))
    if old and not force and (datetime.date.fromisoformat(gd) - datetime.date.fromisoformat(old[-1])).days < EVERY:
        return None
    uid, meta, at = [], [], []
    for pv in SC.all_players():
        b = M.try_mem(pv, 0x130)
        if not b:
            continue
        ca, pa = struct.unpack_from("<hh", b, 0x14)
        if not 0 < ca <= 200 or not 0 < pa <= 200:
            continue
        raw = M.try_mem(struct.unpack_from("<I", b, L.PLAYER["playing_data"])[0], 0x6C)
        dob = struct.unpack_from("<I", b, L.PLAYER["dob"])[0]
        if not raw:
            continue
        uid.append(struct.unpack_from("<i", b, 0xEC)[0])
        meta.append((ca, pa, dob >> 16))                    # год рождения — старшие 16 бит даты игры
        at.append([L.inner(raw[L.ATTR[k]]) for k in KEYS])           # внутренняя шкала 1..100
    np.savez_compressed(DIR / f"{gd}.npz", uid=np.array(uid, np.int32), meta=np.array(meta, np.int32), attrs=np.array(at, np.uint8), keys=np.array(KEYS))
    return gd, len(uid)


def diff():
    fs = sorted(DIR.glob("*.npz"))
    if len(fs) < 2:
        return print("снимков", len(fs), "— нужен второй")
    a, b = np.load(fs[0]), np.load(fs[-1])
    _, ia, ib = np.intersect1d(a["uid"], b["uid"], return_indices=True)
    A, B, ma, mb = a["attrs"][ia].astype(int), b["attrs"][ib].astype(int), a["meta"][ia], b["meta"][ib]
    gap = ma[:, 1] - ma[:, 0]
    print(fs[0].stem, "→", fs[-1].stem, "игроков", len(ia), "потолок изменился у", int((ma[:, 1] != mb[:, 1]).sum()))
    for t, sel in (("у потолка (запас 0–1)", gap <= 1), ("запас 2–20", (gap > 1) & (gap <= 20)), ("запас больше 20", gap > 20)):
        d = (B - A)[sel]
        print(f"{t}: {int(sel.sum())}, уровень {np.mean((mb[:, 0] - ma[:, 0])[sel]):+.2f}; навык вырос на 5+ (видимый пункт) хотя бы один у {np.mean((d >= 5).any(1)):.0%}, упал у {np.mean((d <= -5).any(1)):.0%}; сумма навыков {np.mean(d.sum(1)) / 5:+.2f}")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    print(diff() if sys.argv[1:] == ["diff"] else take())
