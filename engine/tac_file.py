"""Полная расшифровка тактики .tac (FM2007), без игры.  python tac_file.py [часть имени] — таблицы; без аргумента — сводка.

Формат (15.12, из кода игры: файл 0xA04740, PLAYER_TACTICS 0x9FA030, TEAM_TACTICS 0x9FB330): заголовок, 3 строки, u32, байт,
затем 11 блоков по 81 байту и блок команды 21 байт (считаем от конца файла).
Игрок: [0:48] точки (x, y): 2 фазы × 3 полосы мяча × 4 глубины мяча; x 0..120, y 0..120; [48:52] маски позиций; [52] ?;
  [53:61] 64 бита личных инструкций; [61:65] персональная опека и пр. (255 — нет); [65:73] стандарты; [73:76] ?;
  [76:81] личные ползунки: творчество, настрой, пас, прессинг, отбор (245 = −11 — «как у команды»).
Команда: u32 флажки; 8 байт стандарты/списки; творчество, настрой, линия (меньше = выше), темп, ширина, пас, прессинг, отбор, затяжка.
Биты инструкций (тройки «редко/иногда/часто») сверены с записями пользователя в 30_tactics/tactic_versions.md."""
import struct
import sys
from pathlib import Path

TACTICS = (Path(__import__("os").environ.get("FM2007_DIR", r"C:\fm2007_mod")) / r"userdata\Sports Interactive\Football Manager 2007\tactics")
PB, TB, N = 81, 21, 11
SLIDERS_P = ("creative_freedom", "mentality", "passing_style", "closing_down", "tackling")
SLIDERS_T = ("creative_freedom", "mentality", "defensive_line", "tempo", "width", "passing_style", "closing_down", "tackling", "time_wasting")
RMO = ("редко", "иногда", "часто")
FIELDS = {"forward_runs": (6, RMO), "run_with_ball": (9, RMO), "through_balls": (12, RMO), "long_shots": (15, RMO),   # порядок сверен с экраном 06.09 (Богуш)
         
          "cross_ball": (18, RMO), "cross_from": (21, ("смешанно", "из глубины", "с лицевой"))}
FLAGS_T = {"tight_marking": 0x4000, "play_offside": 0x40000, "counter_attack": 0x100000, "use_playmaker": 0x400000, "use_target_man": 0x1000000}


def team_off(b):                                  # последний байт файла — служебный 0
    return len(b) - 1 - TB


def player_off(b, i):
    return team_off(b) - PB * (N - i)


def decode(path):
    b = Path(path).read_bytes()
    out = {"name": Path(path).stem, "players": []}
    t = team_off(b)
    fl = struct.unpack_from("<I", b, t)[0]
    out["team"] = dict(zip(SLIDERS_T, struct.unpack_from("<9b", b, t + 12)))
    out["flags"] = {n: bool(fl & (bit << 1)) if fl & (bit | bit << 1) else None for n, bit in FLAGS_T.items()}
    out["flags_raw"], out["team_raw"] = f"{fl:08x}", b[t + 4:t + 12].hex(" ")
    for i in range(N):
        o = player_off(b, i)
        pts = [tuple(b[o + 2 * k:o + 2 * k + 2]) for k in range(24)]
        bits = struct.unpack_from("<Q", b, o + 53)[0]
        ins = {}
        for n, (s, names) in FIELDS.items():
            v = bits >> s & 7
            ins[n] = {1: names[0], 2: names[1], 4: names[2]}.get(v, f"?{v}")
        out["players"].append({"without_ball": pts[:12], "with_ball": pts[12:], "mask": b[o + 48:o + 52].hex(), "bits": f"{bits:016x}",
                               "marking": b[o + 61:o + 65].hex(), "set_pieces": b[o + 65:o + 73].hex(" "), "instructions": ins,
                               "sliders": {n: (None if v == -11 else v) for n, v in zip(SLIDERS_P, struct.unpack_from("<5b", b, o + 76))}})
    return out


def mean(pts):
    return tuple(round(sum(p[k] for p in pts) / len(pts)) for k in (0, 1))


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    key = sys.argv[1].lower() if len(sys.argv) > 1 else ""
    for f in sorted(TACTICS.glob("*.tac")):
        if key and key not in f.name.lower():
            continue
        d = decode(f)
        print("==", d["name"])
        print("  ", " ".join(f"{k}={v}" for k, v in d["team"].items()), "|", " ".join(k for k, v in d["flags"].items() if v) or "без флажков",
              "|", d["flags_raw"], d["team_raw"])
        if key:
            for i, p in enumerate(d["players"]):
                own = {k: v for k, v in p["sliders"].items() if v is not None}
                print(f"   {i:2} без мяча {mean(p['without_ball'])} с мячом {mean(p['with_ball'])} {p['mask']} {p['bits']}",
                      " ".join(f"{k}:{v}" for k, v in p["instructions"].items()), own or "", "| ст.", p["set_pieces"], "|", p["marking"])
