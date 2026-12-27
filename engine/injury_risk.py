"""Риск травм от программы тренировок — формула игры (0x784F40 → 0x779B60), 21.07.2007.
Каждый вид травмы привязан к типу нагрузки (INJURY +0x41, 1..9); шанс = INJURY +0x3C × множитель(ползунки, часы).
Мышечные (пах, икра, задняя бедра — тип 5) = (3·выносливость + владение)/4; с 15 множитель растёт по 0,8 за пункт.
  python injury_risk.py → риск наших программ против «спокойной» (все ползунки по 8, 95 ч)"""
import struct
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "fmhook")]
import fmmem as M  # noqa: E402

CATS = ["Strength", "Aerobic", "Goalkeeping", "Tactics", "Ball Control", "Defending", "Attacking", "Shooting", "Set Pieces"]


def level(kind, c):
    """Нагрузка типа kind по ползункам c[0..8] (1..20)."""
    return {1: (c[2] + 1.5 * c[5] + 0.5 * (c[4] + c[6])) * 2 / 7, 2: (c[1] + 0.5 * c[4] + 1.5 * c[5] + 2 * c[2]) / 5, 3: 1.5 * c[0],
            4: (c[7] + 2 * c[1] + c[5] + c[4]) / 5, 5: (3 * c[1] + c[4]) / 4, 6: (3 * c[1] + c[5] + c[2]) / 5,
            7: (c[5] + 2 * (c[1] + c[0]) + c[2]) / 6, 8: (c[8] + 2 * (c[7] + c[6])) / 5, 9: c[2]}[kind]


def multiplier(x, hours):
    x *= (hours / 100) ** 2 if hours > 100 else hours / 100
    return x * 0.1 if x <= 10 else (x - 11) / 3 + 1 if x < 15 else (x - 15) * 0.8 + 2


def kinds():
    """[(название, тип нагрузки, шанс, средний срок)] — все травмы базы, которые бывают на тренировке."""
    import injuries as I
    out = []
    for o in M.objects("INJURY", limit=400)[0]:
        if M.rtti(o) != ".?AVINJURY@@":
            continue
        b = M.mem(o, 0x50)
        k, chance = b[0x41], struct.unpack_from("<f", b, 0x3C)[0]
        if 1 <= k <= 9 and 0 < chance < 100:
            m, s = struct.unpack_from("<2H", b, 0x4C)
            out.append((I._name(o), k, chance, m + s * 0.5))
    return out


def risk(c, hours, table):
    """(травм, дней простоя) в условных единицах и множитель по типам."""
    mult = {k: multiplier(level(k, c), hours) for k in range(1, 10)}
    return sum(ch * mult[k] for _, k, ch, _ in table), sum(ch * mult[k] * d for _, k, ch, d in table), mult


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    import training as T
    M.attach()
    t = kinds()
    base = risk([8, 8, 0, 8, 8, 8, 8, 8, 8], 95, t)
    print("видов травм", len(t))
    for n, s in enumerate(T.schedules()):                  # только память: экран тренировок посреди прогона не открывать
        if not s["addr"]:
            continue
        c = [s["values"].get(k, 0) for k in T.CATS]
        h = struct.unpack("<h", M.mem(int(s["addr"], 16) + 0x18, 2))[0]
        r = risk(c, h, t)
        print(f"{n:2} {s['name'][:20]:20} {h:4} ч {c} травм ×{r[0] / base[0]:.1f} простой ×{r[1] / base[1]:.1f} | мышцы ×{r[2][5]:.1f} стопа ×{r[2][6]:.1f} связки ×{r[2][4]:.1f} сила ×{r[2][3]:.1f}")
