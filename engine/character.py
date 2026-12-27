"""Характер человека: 8 чисел 1..20 в PERSON_DATA (игрок +0x1A4) +0x1C..+0x23 — раздаются при создании (0xBED810).
Что из этого ускоряет рост, измерено 18.04.2007 на 38 593 игроках до 24 лет за год (data/probe/pers_growth.py), при равных уровне, запасе,
возрасте, матчах и базе: +1 профессионализма = +0,052 уровня в год (t=8), +1 к устойчивости под давлением = +0,039 (t=5,6),
честолюбие +0,009 (t=2,2); решительность — ноль (t=−1,4), трудолюбие — не помогает (−0,011). Один матч = +0,040 уровня (t=36).
  python character.py — характеры наших"""
import struct
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "fmhook")]
import fmmem as M            # noqa: E402

KEYS = ("приспособляемость", "честолюбие", "верность", "давление", "профессионализм", "спортивность", "темперамент", "скандальность")
GROW = {"профессионализм": 0.052, "давление": 0.039, "честолюбие": 0.009}      # уровня в год за пункт
PER_MATCH = 0.04


def of(ptr):
    d = M.u32(ptr + 0x1A4)
    if M.rtti(d) != ".?AVPERSON_DATA@@":
        return {}
    v = struct.unpack("<8b", M.mem(d + 0x1C, 8))
    return dict(zip(KEYS, v)) if all(1 <= x <= 20 for x in v) else {}


def growth(ptr):
    """Прибавка к росту уровня в год против среднего характера (все по 10)."""
    c = of(ptr)
    return round(sum(k * (c[n] - 10) for n, k in GROW.items()), 2) if c else 0.0


if __name__ == "__main__":
    import rating as R
    sys.stdout.reconfigure(encoding="utf-8")
    M.attach()
    for p in sorted(R.squad(reserves=True)[1], key=lambda p: -growth(p["ptr"])):
        print(f"{p['name']:26} {p['age']} {p['ca']}/{p['pa']} рост {growth(p['ptr']):+.2f} в год", of(p["ptr"]))
