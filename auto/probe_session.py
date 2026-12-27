"""Отладка: снимок сессии правки тактики матча ([TACTIC_PANEL+0x70]) и разница — так найдены замены, так ищутся установки.

  python -I probe_session.py save before        — сохранить снимок (scratch/session_before.bin)
  python -I probe_session.py diff before        — сравнить текущую сессию со снимком: смещение, было → стало,
                                                  для смещений в записях игроков (+0x6DC + k*0x68) — номер игрока k и поле
Только чтение памяти. Нужен открытый экран тактики (TACTIC_SCREEN) с TACTIC_PANEL.
"""
import struct
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "fmhook"))
sys.path.insert(0, str(HERE))
import fmmem as M  # noqa: E402

SIZE = 0x5A00
OUT = HERE.parent / "data" / "probe"
REC0, REC_SZ, NREC = 0x6DC, 0x68, 23


def session():
    pan = [o for o in M.objects("TACTIC_PANEL")[0] if M.rtti(o) == ".?AVTACTIC_PANEL@@"]
    if not pan:
        raise SystemExit("нет TACTIC_PANEL — откройте экран тактики")
    return M.u32(pan[0] + 0x70)


def where(off):
    if REC0 <= off < REC0 + REC_SZ * NREC:
        k, f = divmod(off - REC0, REC_SZ)
        return f"игрок {k} поле +0x{f:X}"
    if 0x61C <= off < 0x61C + 12 * 11:
        return f"замена {(off - 0x61C) // 12} байт +{(off - 0x61C) % 12}"
    return ""


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    cmd, name = sys.argv[1], sys.argv[2]
    OUT.mkdir(parents=True, exist_ok=True)
    s = session()
    cur = M.mem(s, SIZE)
    path = OUT / f"session_{name}.bin"
    if cmd == "save":
        path.write_bytes(cur)
        print("сохранено", path, hex(s))
        return
    old = path.read_bytes()
    for off in range(0, SIZE):
        if old[off] != cur[off]:
            print(f"+0x{off:04X}: {old[off]:3d} → {cur[off]:3d}   {where(off)}")


if __name__ == "__main__":
    main()
