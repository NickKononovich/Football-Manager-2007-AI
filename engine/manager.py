"""Все действия менеджера — каталог по разделам «Игроки» и «Персонал»: что движок умеет через API,
что рекомендует сейчас и почему. Детерминированно, без ИИ.

  python -I manager.py        — печать + data/manager.json (для пульта)

Статусы API: «готово» — выполняется скриптом и проверяется по данным игры; «найдено» — нужный код/элемент
найден, скрипт не написан; «нет» — ещё не исследовано. Рекомендации строятся из engine/rating.py.
"""
import json
import struct
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "fmhook"))
sys.path.insert(0, str(HERE))
import fmmem as M  # noqa: E402
import rating as R  # noqa: E402

DATA = HERE.parent / "data"

# ACTUAL_NON_PLAYER: +0x2C NON_PLAYING_DATA, +0x60/+0x64 PERSON_NAME (имя/фамилия), +0xA8 TEAM.
# NON_PLAYING_DATA +0x1C.. — ~30 характеристик 1..20 (названия ещё не сопоставлены с экраном персонала).
STAFF_ATTRS_OFF, STAFF_ATTRS_N = 0x1C, 30


def staff(team):
    """Персонал команды: поиск ACTUAL_NON_PLAYER, у которых +0xA8 = TEAM (скан указателей)."""
    r = M.scan(hex_=struct.pack("<I", team).hex(), limit=4000)
    hits = r[0] if isinstance(r, tuple) else r
    out = []
    for h in hits:
        a = int(h, 16) if isinstance(h, str) else h
        o = a - 0xA8
        if M.rtti(o) != ".?AVACTUAL_NON_PLAYER@@":
            continue
        npd = M.u32(o + 0x2C)
        raw = list(M.mem(npd + STAFF_ATTRS_OFF, STAFF_ATTRS_N))
        out.append({"name": f"{M.fm_string(M.u32(o + 0x60) + 0x1C)} {M.fm_string(M.u32(o + 0x64) + 0x1C)}",
                    "attrs_raw": raw, "addr": hex(o)})
    return out


def catalog(players, xi, subs, staff_list):
    by_v = lambda v: [p["name"] for p in players if p.get("verdict") == v]
    off_pos = [f"{R.SLOTS_442[i]}: {p['name']} ({p['scores'][R.SLOTS_442[i]]:.1f} при лучшей роли {p['best_role']} {p['best']:.1f})"
               for i, p in enumerate(xi) if p["scores"][R.SLOTS_442[i]] < p["best"] - 1.5]
    weakest = sorted(((R.SLOTS_442[i], p["scores"][R.SLOTS_442[i]], p["name"]) for i, p in enumerate(xi)), key=lambda x: x[1])[:3]
    plyr = [
        {"action": "Состав на матч", "api": "готово",
         "rec": "4-4-2: " + ", ".join(f"{R.SLOTS_442[i]} {p['name']}" for i, p in enumerate(xi)),
         "why": "rating.py --xi → lineup.py командами игры; проверка 11 на поле по данным матча"},
        {"action": "Капитан", "api": "нет", "rec": "—", "why": "игра ставит по умолчанию (Свирков)"},
        {"action": "Тактика: схема, роли, установки", "api": "нет", "rec": "открытый атакующий футбол",
         "why": "TACTIC_SCREEN ещё не разобран"},
        {"action": "Разговор с командой (до, перерыв, после)", "api": "найдено",
         "rec": "по счёту/форме: pleased при ведении, disappointment при проигрыше",
         "why": "POPUP «Set Overall Team Talk» (событие cttt): None/anger/disappointment/pleased/thrilled"},
        {"action": "Замены и установки по ходу матча", "api": "нет", "rec": "—", "why": "нужны физсостояние и оценки в матче"},
        {"action": "Скорость/режим показа матча", "api": "готово", "rec": "только комментарий",
         "why": "match.py fast(): MATCH_CONTROLLER 0x6BF0E0(3), матч ~10× быстрее"},
        {"action": "Усилить позиции (трансферы)", "api": "готово: scout + signing.auto (раз в неделю)",
         "rec": "; ".join(off_pos) or ("слабейшие: " + ", ".join(f"{s} {n} {v:.1f}" for s, v, n in weakest)),
         "why": "игроки не на своих позициях / низкая сила в слоте"},
        {"action": "Развивать молодых (практика, инд. тренировки)", "api": "нет",
         "rec": ", ".join(by_v("развивать")) or "—", "why": "вердикт «развивать»: ≤21 год и большой запас роста"},
        {"action": "Продать / освободить", "api": "нет", "rec": ", ".join(by_v("продать / освободить")) or "—",
         "why": "возраст ≥29 и сила ниже медианы состава"},
        {"action": "Контракты (продление, зарплаты)", "api": "готово: contracts.auto (раз в месяц)",
         "rec": "полный контракт 3.5 г. перспективным: " + (", ".join(by_v("развивать")) or "—"), "why": "удержать таланты (правило пользователя)"},
        {"action": "Тренировки (расписания, нагрузка)", "api": "готово: training v2 по линиям (ensure_v2 каждое обновление)",
         "rec": "защита / полузащита / атака: сила, выносливость, тактика, завершение у атаки", "why": "решение пользователя 14.12"},
    ]
    stf = [
        {"action": "Состав персонала", "api": "готово (чтение)", "rec": f"{len(staff_list)}: " + ", ".join(s["name"] for s in staff_list),
         "why": "ACTUAL_NON_PLAYER с TEAM = основная команда; должности и названия характеристик — сверить с экраном"},
        {"action": "Нанять тренеров", "api": "готово: staff_hire (scan / hire)",
         "rec": "де Оливейра — предложение отправлено; Вуден, Жиба — заинтересованы", "why": "1 тренер на 9 категорий → 1★"},
        {"action": "Зарплаты персонала", "api": "готово: мод M3 v2 (хук)", "rec": "лимит совета для персонала ≥ $3 000/мес",
         "why": "баг лимита зарплат персонала исправлен в CLUB_FINANCE::vfunc+0x28"},
        {"action": "Скауты (поиск игроков)", "api": "нет", "rec": "позиции из «Усилить позиции»", "why": "—"},
        {"action": "Физиотерапевты", "api": "нет", "rec": "—", "why": "травмы ещё не читаются"},
        {"action": "Распределение тренеров по тренировкам", "api": "нет", "rec": "после найма тренеров",
         "why": "назначение тренер→категория ещё не разобрано (TRAINING_COACHES_PANEL)"},
    ]
    return {"players": plyr, "staff": stf}


def plan(players, xi, staff_list, table=None):
    """Главные цели сейчас — по приоритету, с причиной и статусом (done / doing / todo / blocked)."""
    weak = sorted(((R.SLOTS_442[i], p["scores"][R.SLOTS_442[i]], p["name"]) for i, p in enumerate(xi)), key=lambda x: x[1])[:3]
    talents = [p["name"] for p in players if p.get("verdict") == "развивать"]
    items = [
        {"text": "Выйти из Первой лиги в Высшую, затем стать 1-м в Высшей",
         "why": "цель пользователя; сейчас Барановичи в Первой лиге Беларуси (сезон 2006, март — товарищеские)", "status": "doing"},
        {"text": "Тактика: открытый атакующий футбол, схема под состав, изменения по ходу матча",
         "why": "СЕЙЧАС НЕ УПРАВЛЯЕТСЯ: команда играет тактикой по умолчанию (4-4-2), по ходу матча — только замены при травме",
         "status": "todo"},
        {"text": "Усилить слабые позиции: " + ", ".join(f"{s} ({n} {v:.1f})" for s, v, n in weak),
         "why": "слабейшие слоты состава движка; покупка через API ещё не написана", "status": "todo"},
        {"text": "Развивать таланты: " + (", ".join(talents) or "—"),
         "why": "≤21 год и большой запас роста (CA→PA); нужны тренировки и игровая практика — API ещё нет", "status": "todo"},
        {"text": f"Усилить тренерский штаб (сейчас {len(staff_list)} чел.)",
         "why": "качество тренеров = рост игроков; найм и баги персонала (потолок зарплат, «один тренер») — не сделано",
         "status": "todo"},
        {"text": "Состав и замены — движок сам перед каждым матчем, травмированные исключаются", "why": "работает (проверено 21–24.03)",
         "status": "done"},
        {"text": "Экономика лиги: найти ТВ/призовые/спонсоров и сделать мод «деньги растут с силой лиги»",
         "why": "прогон к 01.04 — какие доходы начисляются в начале месяца", "status": "doing"},
    ]
    return {"goal": "Барановичи — 1-е место в Высшей лиге, открытый атакующий футбол, самый богатый клуб",
            "horizon": "сезон 2006", "items": items}


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    gd, pl = R.squad()
    xi, subs = R.pick_442(pl)
    R.verdicts(pl, xi, subs)
    club = R.ES.find_club("FC Baranovichi")
    team = struct.unpack("<I", M.mem(M.u32(club + 0x68), 4))[0]
    st = staff(team)
    cat = catalog(pl, xi, subs, st)
    for sect, items in (("ИГРОКИ", cat["players"]), ("ПЕРСОНАЛ", cat["staff"])):
        print(f"\n== {sect} ==")
        for a in items:
            print(f"[{a['api']:>15s}] {a['action']}: {a['rec']}  — {a['why']}")
    DATA.mkdir(exist_ok=True)
    json.dump({"date": gd, "weights": R.WEIGHTS_VERSION, **cat, "staff_list": st, "plan": plan(pl, xi, st),
               "verdicts": [{"name": p["name"], "verdict": p["verdict"], "why": p["verdict_why"]} for p in pl]},
              open(DATA / "manager.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    # оценки с вердиктами — тоже на пульт
    json.dump({"date": gd, "mode": "full", "weights": R.WEIGHTS_VERSION, "players": pl,
               "xi_442": [p["name"] for p in xi], "subs": [p["name"] for p in subs]},
              open(DATA / "ratings.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)


if __name__ == "__main__":
    main()
