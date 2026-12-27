"""Замер времени в живом прогоне: пока есть файл data/profile_on, работы пишут сводку в data/probe/prof_<имя>.pstats (копится)."""
import cProfile
import pstats
import sys
from pathlib import Path

DATA = Path(__file__).resolve().parent.parent / "data"


def call(name, fn, *a, **k):
    if not (DATA / "profile_on").exists():
        return fn(*a, **k)
    p = cProfile.Profile()
    try:
        return p.runcall(fn, *a, **k)
    finally:
        try:
            f = DATA / "probe" / f"prof_{name}.pstats"
            s = pstats.Stats(p)
            if f.exists():
                s.add(str(f))
            s.dump_stats(str(f))
        except Exception:
            pass


if __name__ == "__main__":                      # python prof.py имя [строк] — что съело время
    sys.stdout.reconfigure(encoding="utf-8")
    s = pstats.Stats(str(DATA / "probe" / f"prof_{sys.argv[1]}.pstats"))
    rows = sorted(((ct, tt, nc, f"{Path(f).name}:{ln} {fn}") for (f, ln, fn), (cc, nc, tt, ct, _) in s.stats.items() if "fmmod" in f or fn in ("<built-in method time.sleep>",)), reverse=True)
    for ct, tt, nc, n in rows[:int(sys.argv[2]) if len(sys.argv) > 2 else 45]:
        print(f"{ct:8.1f} с  сама {tt:6.1f}  ×{nc:<6} {n}")
