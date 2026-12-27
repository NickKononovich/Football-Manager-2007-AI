"""Скрытые качества личности игрока (геттеры виртуальной базы ACTUAL_PLAYER).

vb = ptr + [[ptr+4]+4] + 4 (ptr из M.team_players); слот vtable vb → байт.
Проверено 14.12: 0x210 = Determination (совпало с профилем у 10 игроков). Остальные — гипотеза
«алфавитный порядок» (FM): (0x208 ненадёжен — не байт-геттер), 0x20C Ambition, 0x214 Loyalty, 0x218 Pressure,
0x21C Professionalism, 0x220 Sportsmanship, 0x224 Temperament. Формула цели тренировки 0x867AB0 читает
0x20C/0x214/0x218/0x21C/0x224 (±0.05..0.1 к фактору тренера). CLI: python personality.py
"""
import sys, os
sys.path.insert(0, os.path.dirname(__file__)); sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "fmhook"))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import fmmem as M

SLOTS = {0x20C: "Ambition?", 0x210: "Determination", 0x214: "Loyalty?",
         0x218: "Pressure?", 0x21C: "Professionalism?", 0x220: "Sportsmanship?", 0x224: "Temperament?"}


def _call(fn, this):
    return int(M.get("/call", ro=1, fn=hex(fn), this=hex(this), args="")["ret"], 16) & 0xFF


def personality(ptr):
    vb = (ptr + M.u32(M.u32(ptr + 4) + 4) + 4) & 0xFFFFFFFF
    vv = M.u32(vb)
    return {name: _call(M.u32(vv + s), vb) for s, name in SLOTS.items()}


if __name__ == "__main__":
    import rating as R
    ES = R.ES
    team = M.u32(M.u32(ES.find_club("FC Baranovichi") + 0x68))
    gd = ES.fm_date_to_iso(M.u32(ES.CURRENT_DATE))
    print("Игрок".ljust(22) + "".join(n[:5].rjust(7) for n in SLOTS.values()))
    for ptr in M.team_players(team):
        p = ES.read_player(ptr, gd)
        print(p["name"][:21].ljust(22) + "".join(str(v).rjust(7) for v in personality(ptr).values()))
