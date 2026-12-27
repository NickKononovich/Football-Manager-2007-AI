"""Крыша и подогрев поля: есть ли у нас, сколько стоят и чего не хватает, чтобы совет их построил (код игры 0x765DD0, 30.09.2007).
  python stadium_extras.py

STADIUM +0x34: бит 1 — раздвижная крыша, бит 2 — подогрев. Подогрев £1 500 000/k, крыша £8 000 000/k (k = NATION+0xE4).
Подогрев совет ставит сам: на счету от £7 500 001, репутация от 4751, стадион от 25 001 места — или если его требует турнир.
Крыша в этом коде появляется только при постройке НОВОГО стадиона: репутация выше 8000, жребий 1 из 3 (подогрев там же — с репутации выше 3000)."""
import struct
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "fmhook")]
import fmmem as M            # noqa: E402
import rating as R           # noqa: E402

ROOF, HEAT = 1, 2
NEED = {"cash": 7_500_001, "reputation": 4751, "seats": 25_001}
USD = 1.9                    # £ → $ как на пульте (club_card)


def state(name="FC Baranovichi"):
    club = R.ES.find_club(name)
    team = M.u32(M.u32(club + 0x68))
    st = M.u32(team + 0x68)
    if M.rtti(st) != ".?AVSTADIUM@@":
        raise RuntimeError("стадион не найден")
    k = max(1, M.mem(M.u32(club + 0xDC) + 0xE4, 1)[0])
    flags = M.mem(st + 0x34, 1)[0]
    return {"roof": bool(flags & ROOF), "heating": bool(flags & HEAT), "seats": M.u32(st + 0x38),
            "reputation": struct.unpack("<h", M.mem(team + 0x6C, 2))[0],
            "heating_gbp": 1_500_000 // k, "roof_gbp": 8_000_000 // k, "need": NEED}


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    M.attach()
    for n in sys.argv[1:] or ["FC Baranovichi", "Dinamo Minsk"]:
        s = state(n)
        print(n, s, f"подогрев ${s['heating_gbp'] * USD:,.0f}, крыша ${s['roof_gbp'] * USD:,.0f}")
