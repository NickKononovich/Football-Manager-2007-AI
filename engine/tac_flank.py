"""Варианты тактик с прикрытым краем (16.12; пользователь о Слониме).
  python tac_flank.py build   → рядом с тактиками пользователя новые файлы; его файлы не меняются

R — наш правый защитник (место 1) не убегает вперёд, L — левый (место 2). Меняется одна инструкция: Forward Runs «часто» → «редко».
Когда: край соперника по разведке (opp_scout) опасен (≥ DANGER) и заметно сильнее другого (≥ RATIO раз)."""
import struct
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "fmhook"), str(HERE.parent / "auto")]
import tac_build as B        # noqa: E402
import tac_file as T         # noqa: E402

SIDE = {"R": 1, "L": 2}
DANGER, RATIO = 5.0, 1.8


def sources():
    """{имя тактики в игре: файл}: гостевые пользователя, домашние — его же и доработанные v3."""
    import user_tactics as U
    out = {}
    for n in ("HOME Attack", "HOME Balanced", "HOME Defence", "AWAY Balanced", "AWAY Counter"):
        out[n] = T.TACTICS / (U.SET[n.lower().replace(" ", "_")] + ".tac")
        v3 = T.TACTICS / f"{n} v3 (Baranovichi).tac"
        if n.startswith("HOME") and v3.exists():
            out[f"{n} v3"] = v3
    return out


def variant(src, name, side):
    b = bytearray(src.read_bytes())
    o = T.player_off(b, SIDE[side]) + 53
    s = T.FIELDS["forward_runs"][0]
    bits = struct.unpack_from("<Q", b, o)[0]
    struct.pack_into("<Q", b, o, bits & ~(7 << s) | B.CODE["редко"] << s)
    return B.rename(bytes(b), f"{name} {side}")


def build():
    made = []
    for name, src in sources().items():
        old = T.decode(src)
        for side in SIDE:
            out = T.TACTICS / f"{name} {side} (Baranovichi).tac"
            out.write_bytes(variant(src, name, side))
            new = T.decode(out)
            diff = [(i, k, a["instructions"][k], b["instructions"][k]) for i, (a, b) in enumerate(zip(old["players"], new["players"]))
                    for k in a["instructions"] if a["instructions"][k] != b["instructions"][k]]
            same = old["team"] == new["team"] and all(a[k] == b[k] for a, b in zip(old["players"], new["players"]) for k in a if k not in ("instructions", "bits"))
            if not same or any(i != SIDE[side] or k != "forward_runs" for i, k, *_ in diff):
                out.unlink()
                raise RuntimeError(f"{out.name}: изменилось лишнее {diff}")
            made.append((out.name, diff))
    return made


def choose(name, zones):
    """Имя варианта или та же тактика, если оба края соперника обычные. → (имя, почему)"""
    left, right = zones.get("их левый край", 0), zones.get("их правый край", 0)
    side = "R" if left >= DANGER and left >= RATIO * max(right, 0.1) else "L" if right >= DANGER and right >= RATIO * max(left, 0.1) else None
    if not side or not (T.TACTICS / f"{name} {side} (Baranovichi).tac").exists():
        return name, ""
    return f"{name} {side}", f"; у соперника опасен {'левый' if side == 'R' else 'правый'} край ({left} против {right}): наш {'правый' if side == 'R' else 'левый'} защитник не убегает вперёд"


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    if sys.argv[1:] == ["build"]:
        for n, d in build():
            print(n, d)
    else:
        import json
        r = json.load(open(HERE.parent / "data" / "opp_scout.json", encoding="utf-8"))
        print(r["club"], r["zones"], choose("AWAY Balanced", r["zones"]))
