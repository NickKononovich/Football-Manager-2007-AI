"""Разбор каждого официального матча — и побед, и потерь (пользователь 21.12.2026).

Скрипт только собирает факты из записей матча (data/match_live/<дата>.json) и журнала решений (events.jsonl) и ставит пометки по
правилам ниже; причины и исправления разбирает человек/ассистент — раз за матчем и целиком в конце сезона.
  python -I match_audit.py [год]   — пересобрать data/season_audit_<год>.md
"""
import glob
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
DATA = HERE.parent / "data"

LOW_MORALE, LOW_FACTOR = 7, 0.95       # мораль из 20 и множитель состояния в выборе состава — ниже отмечаем
AFTER_CHANGE = 10                      # пропустили в пределах стольких минут после решения скрипта — отмечаем
ON_TARGET_LOW, SAVES_LOW = 0.35, 0.60  # доля ударов в створ / отбитых вратарём ниже — отмечаем


def _events(day):
    out = []
    with open(DATA / "events.jsonl", encoding="utf-8", errors="replace") as f:
        for ln in f:
            if f'"game_date": "{day}"' not in ln:
                continue
            try:
                out.append(json.loads(ln))
            except ValueError:
                pass
    return out


def _txt(e):
    return (e.get("text") or e.get("action") or ""), (e.get("detail") or e.get("reason") or "")


def one(path):
    d = json.load(open(path, encoding="utf-8"))
    if "FRIENDLY" in str(d.get("comp")) or not d.get("frames"):
        return None
    fl, us = d["fields"], d["us"]
    th = 1 - us
    fr = d["frames"]
    col = lambda k: fl.index(k)
    s = lambda side, k: sum((r[col(k)] or 0) for r in fr[-1]["rows"][side])
    gf, ga = s(us, "goals"), s(th, "goals")
    opp = d["away"] if us == 0 else d["home"]
    venue = "дома" if us == 0 else "в гостях"
    res = "победа" if gf > ga else "ничья" if gf == ga else "поражение"
    name = lambda i: ((d.get("people") or {}).get(str(i)) or ["?"])[0]
    # голы по минутам
    goals, prev = [], (0, 0)
    # 22.12.2026 (аудит 2016): голы по столбцу игроков теряли последний кадр «90:00+» — 7 из 42 матчей со счётом неверно (4:3 → 3:2,
    # Локо Пловдив 0:1 → 0:0). Счёт — с табло кадра (score [хозяева, гости]); отменённый гол (счёт уменьшился) снимаем
    for f in fr:
        sc = f.get("score")
        if not sc:
            continue
        g = (sc[us], sc[th])
        for k, who in ((0, "мы"), (1, "они")):
            for _ in range(g[k] - prev[k]):
                goals.append((f["min"], who))
            for _ in range(prev[k] - g[k]):
                i = max((j for j, x in enumerate(goals) if x[1] == who), default=None)
                if i is not None:
                    goals.pop(i)
        prev = g
    if fr and fr[-1].get("score"):
        gf, ga = fr[-1]["score"][us], fr[-1]["score"][th]
        res = "победа" if gf > ga else "ничья" if gf == ga else "поражение"
    acts = [a for a in (d.get("actions") or []) if a.get("kind") in ("tactic", "sub", "shape")]
    flags, lines = [], []
    sh, on, sh_t, on_t = s(us, "shots"), s(us, "shots_on"), s(th, "shots"), s(th, "shots_on")
    if sh and on / sh < ON_TARGET_LOW:
        flags.append(f"в створ мало: {on} из {sh}")
    if on_t >= 3 and (1 - ga / on_t) < SAVES_LOW:
        gk = fr[-1]["rows"][us][0]
        flags.append(f"вратарь {name(gk[0])}: отбил {on_t - ga} из {on_t}")
    if gf <= ga and sh > sh_t * 1.5:
        flags.append(f"владели, но не забили: удары {sh}:{sh_t}")
    for m, who in goals:
        if who != "они":
            continue
        # 22.12.2026 (аудит 2016): «через 0′ после» в 14 из 16 случаев — скрипт уже отвечал на гол в ту же минуту. Помечаем, только если решение раньше гола
        before = [a for a in acts if 0 < m - a["min"] <= AFTER_CHANGE]
        if before:
            a = before[-1]
            flags.append(f"пропустили на {m}′ через {m - a['min']}′ после «{a['text']}» ({a['min']}′)")
    reds = [name(r[0]) for r in fr[-1]["rows"][us] if r[col("sent_off")]]
    if reds:
        flags.append("удаление: " + ", ".join(reds))
    ev = _events(d["date"])
    lineup = next((x for t, x in map(_txt, ev) if t.startswith("Состав на матч: 4-4-2")), "")
    low = [p.strip() for p in lineup.split(";") if "(мораль" in p and any(f"мораль {k})" in p for k in range(1, LOW_MORALE + 1))]
    if low:
        flags.append("низкая мораль в составе: " + "; ".join(x[:40] for x in low))
    weak = []
    for part in lineup.split("Вне основы:")[0].split(";"):
        try:
            k = float(part.split("×")[1].split()[0].rstrip(";)("))
            if k < LOW_FACTOR:
                weak.append(part.strip()[:40])
        except (IndexError, ValueError):
            pass
    if weak:
        flags.append("в составе не в лучшем состоянии: " + "; ".join(weak))
    out_xi = lineup.split("Вне основы:")[1].split("Не в заявке")[0].strip()[:220] if "Вне основы:" in lineup else ""
    why = next((x for t, x in map(_txt, ev) if t.startswith("Почему не выиграли")), "")
    plan = next((x for t, x in map(_txt, ev) if t.startswith("Подготовка к")), "")
    lines.append(f"### {d['date']} {d.get('comp')} — {venue} {opp} {gf}:{ga} ({res})")
    lines.append(f"- Тактика: {d.get('tactic')}; перевес состава {float(d.get('strength') or 0):+.0f}%" + (f"; подготовка: {plan[:220]}" if plan else ""))
    lines.append(f"- Удары {sh} (в створ {on}) — у соперника {sh_t} ({on_t}); голы: " + (", ".join(f"{m}′ {w}" for m, w in goals) or "нет"))
    if acts:
        lines.append("- Решения скрипта: " + "; ".join(f"{a['min']}′ {a['text']}" for a in acts)[:600])
    if out_xi:
        lines.append(f"- Вне основы: {out_xi}")
    if why:
        lines.append(f"- Разбор скрипта: {why[:700]}")
    lines.append("- Пометки: " + ("; ".join(flags) if flags else "нет"))
    return {"date": d["date"], "res": res, "home": us == 0, "flags": flags, "md": "\n".join(lines)}


def build(year=None, force=False):
    files = sorted(glob.glob(str(DATA / "match_live" / "20??-??-??.json")))
    year = year or (Path(files[-1]).stem[:4] if files else None)
    # 23.12.2026 (аудит времени: «Разбор матчей сезона» по 25,8 с каждый день в межсезонье): пересобираем, только если появился новый матч
    out = DATA / f"season_audit_{year}.md"
    newest = max((Path(f).stat().st_mtime for f in files if Path(f).stem.startswith(str(year))), default=0)
    if not force and out.exists() and out.stat().st_mtime >= newest:
        return []
    rows = [r for r in (one(f) for f in files if Path(f).stem.startswith(str(year))) if r]
    head = [f"# Разбор матчей {year} (официальные)", ""]
    for venue in (True, False):
        xs = [r for r in rows if r["home"] == venue]
        w, dr, l = (sum(r["res"] == k for r in xs) for k in ("победа", "ничья", "поражение"))
        head.append(f"- {'Дома' if venue else 'В гостях'}: {w}–{dr}–{l}, очков {3 * w + dr} из {3 * len(xs)}")
    cnt = {}
    for r in rows:
        if r["res"] != "победа":
            for f in r["flags"]:
                k = f.split(":")[0].split(" на ")[0]
                cnt[k] = cnt.get(k, 0) + 1
    head.append("- Пометки в матчах без победы: " + ("; ".join(f"{k} ×{v}" for k, v in sorted(cnt.items(), key=lambda t: -t[1])) or "нет"))
    md = "\n".join(head) + "\n\n" + "\n\n".join(r["md"] for r in rows) + "\n"
    (DATA / f"season_audit_{year}.md").write_text(md, encoding="utf-8")
    return rows


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    rs = build(sys.argv[1] if len(sys.argv) > 1 else None)
    print(len(rs), "матчей")
    print(next((r["md"] for r in reversed(rs)), ""))
