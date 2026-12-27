"""Проверка перестроения без игры: память сессии подменяется файлом тактики, удаляем по очереди каждого.  python test_ten_men.py"""
import struct
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "fmhook"), str(HERE.parent / "auto")]
import fmapi                 # noqa: E402
import fmmem as M            # noqa: E402
import match as MA           # noqa: E402
import rating as R           # noqa: E402
import tac_file as F         # noqa: E402
import tactics as T          # noqa: E402
import ten_men as TM         # noqa: E402

SES, SIZE = 0x7F000000, 0x1200


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    M.attach()
    gd, pl = R.squad()
    xi, subs = R.pick_442(pl)
    squad = list(xi) + list(subs)
    raw = next(F.TACTICS.glob("AWAY Balanced (*")).read_bytes()
    real_mem, real_write, real_u32 = M.mem, M.write, M.u32
    log = []
    fmapi.log = lambda e: log.append(e)
    T.session = lambda wait=0: SES
    R.squad = lambda *a, **k: (gd, pl)
    MA._brain().action = lambda *a, **k: None
    uid = [struct.unpack("<i", real_mem(p["ptr"] + 0xEC, 4))[0] for p in squad]
    bad = 0
    for gone in range(1, 11):
        for score in ((1, 1), (0, 1)):
            buf = bytearray(SIZE)
            for i in range(11):
                o = F.player_off(raw, i)
                at = T.SLOT0 + i * T.SLOT_SIZE
                buf[at + 8:at + 8 + 52] = raw[o:o + 52]
            for k in range(18):
                buf[0x6DC + k * 0x68 + 2] = k if k < 11 else 0xFF
            inside = lambda a: SES <= a < SES + SIZE
            M.mem = lambda a, n: bytes(buf[a - SES:a - SES + n]) if inside(a) else real_mem(a, n)
            M.u32 = lambda a: struct.unpack_from("<I", buf, a - SES)[0] if inside(a) else real_u32(a)

            def write(a, b):
                assert inside(a) and inside(a + len(b) - 1), hex(a)
                buf[a - SES:a - SES + len(b)] = b
            M.write = write
            rows = [{"id": u, "condition": 90, "on_min": None, "off_min": 61 if k == gone else None, "sent_off": k == gone} for k, u in enumerate(uid)]
            board = ("Baranovichi", "X", *score, "61:00")
            MA.LAST_PLAYER_STATS.update(teams=[rows, [{"on_min": None, "off_min": None}] * 11], board=board)
            MA.BRAIN.update(reds=set(), scheme=None, want=None, scheme_at=None, follow=None, slot_of={}, seat={}, like=None, blocks=None, subbed={})
            short = MA._short(board, 61)
            MA.reshape(61, short)
            seat = MA.BRAIN["seat"]
            mine = {seat.get(buf[0x6DC + k * 0x68 + 2], buf[0x6DC + k * 0x68 + 2]): buf[0x6DC + k * 0x68 + 2] for k in range(18) if buf[0x6DC + k * 0x68 + 2] < 11 and k != gone}
            at = mine
            xs = {s: TM._pts(bytes(buf[T.SLOT0 + r * T.SLOT_SIZE + 8:T.SLOT0 + r * T.SLOT_SIZE + 56])) for s, r in at.items()}
            mid = sorted(round(sum(p[0] for p in xs[s][4:8]) / 4) for s in at if s in TM.MID)
            fw = sorted(round(sum(p[0] for p in xs[s][4:8]) / 4) for s in at if s in TM.FWD)
            masks = [bytes(buf[T.SLOT0 + r * T.SLOT_SIZE + 0x38:T.SLOT0 + r * T.SLOT_SIZE + 0x3C]) for r in range(11)]
            twins = 11 - len(set(masks))
            ok = not twins and len(at) == 10 and all(s in at for s in range(5)) and log[-1]["type"] == "decision"
            bad += not ok
            print("да " if ok else "НЕТ", score, "удалён", R.SLOTS_442[gone], squad[gone]["name"].split()[-1], "|", log[-1]["text"], "|", log[-1]["detail"][:150],
                  "| полузащита x", mid, "нападение x", fw, "| затем замена" if MA._follow_sub(62) else "")
            again = MA._short(board, 62)
            if again["due"]:
                bad += 1
                print("   НЕТ: просит перестроиться второй раз")
    print("сбоев", bad)


if __name__ == "__main__":
    main()
