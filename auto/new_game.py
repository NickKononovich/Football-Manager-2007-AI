"""Создание новой игры FM2007 по конфигу — только через API, без ИИ, без мыши и без скриншотов.

  python -I new_game.py [new_game.json] [--no-start]

Интерфейс читается из памяти (fmui). Действия — события игры (evid/свойства) и вызовы её функций:
  кнопки       — fmui.press(...)            : действие из списка свойств кнопки (E432A0)
  пункты меню  — fmui.press_menu_item(...)  : свойства пункта (MENU_ITEM_BASIC+0x08)
  списки       — fmui.choose(...)           : событие списка + id/slct пункта (пункты из MENU_ITEM_SOURCE+0x13C)
  страны       — событие 'rule' с rgrp страны и sltd
Обработчик событий экрана новой игры — NATION_LEAGUE_PANEL (vfunc 5 = 0x974F40), адресат 'ntlp'.
Каждое действие пишется в журнал пульта (fmmod/data/events.jsonl).
"""
import json
import struct
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "fmhook"))
import fmapi  # noqa: E402
import fmmem as M  # noqa: E402
import fmui as U  # noqa: E402

ARRAY_BOOL_VPTR = 0x010766A8   # ARRAY<bool> «Load all players from», по индексу (id пункта списка)


def log(kind, text, why=None):
    ev = {"type": kind, "text": text}
    if why:
        ev["why"] = why
    fmapi.log(ev)
    print(f"[{kind}] {text}")


def wait_for(pred, what, timeout=120, step=0.4):
    t0 = time.time()
    while time.time() - t0 < timeout:
        try:
            if pred():
                return True
        except (OSError, LookupError):
            pass
        time.sleep(step)
    raise TimeoutError(f"не дождался: {what}")


def on(name):
    return name in U.current_screens() or name in U.current_dialogs()


def panel():
    objs = [o for o in M.objects("NATION_LEAGUE_PANEL")[0] if M.rtti(o) == ".?AVNATION_LEAGUE_PANEL@@"]
    if not objs:
        raise LookupError("нет NATION_LEAGUE_PANEL")
    return objs[0]


def popup_at(pos):
    hits = [b for b in U.buttons(["POPUP_BUTTON"]) if b["abs"] == pos]
    if not hits:
        raise LookupError(f"нет списка в {pos}")
    return hits[0]


def option_popups():
    """23.12.2026: три списка настроек под таблицей стран (дата старта, размер базы, «Load all players from») — по порядку сверху вниз;
    координаты зависят от ширины окна (были 620/596…636, стали 661/612…652)."""
    return sorted((b for b in U.buttons(["POPUP_BUTTON"]) if b["abs"][1] > 450 and b["abs"][0] > 400), key=lambda b: b["abs"][1])[:3]


def row_popups(y):
    return sorted((b for b in U.buttons(["POPUP_BUTTON"]) if b["abs"][1] == y and b["abs"][0] > 400), key=lambda b: b["abs"][0])


def popup_by_label_row(y, x):
    return popup_at((x, y))


# ---------- шаги ----------
def open_setup(cfg):
    if on("START_NEW_GAME_SCREEN") and not U.current_dialogs():
        return
    if on("INTRO_SCREEN") and not U.current_dialogs():
        U.press("new game/button", "Главное меню → New Game")
        wait_for(lambda: on("DATABASE_SELECTION_DIALOG"), "диалог выбора базы")
    if on("DATABASE_SELECTION_DIALOG"):
        db = [b for b in U.buttons(["POPUP_BUTTON"])][0]
        if db["text"] != cfg["database"]:
            U.choose(db["addr"], cfg["database"], f"База: {cfg['database']}")
        U.press("custom/ok", f"База «{cfg['database']}» → OK")
        wait_for(lambda: on("START_NEW_GAME_SCREEN") and not on("DATABASE_SELECTION_DIALOG"), "экран новой игры")
    # Экран достраивается: объекты стран появляются раньше мастера, мастер открывается следом.
    # Ждём таблицу стран; если по пути открылся мастер — закрываем его через «Advanced Options».
    t0 = time.time()
    while time.time() - t0 < 120:
        if on("WIZARD_DIALOG"):
            U.press("Advanced Options", "Мастер → Advanced Options")
            wait_for(lambda: not on("WIZARD_DIALOG"), "закрытие мастера")
        try:
            if len(U.nation_rule_groups()) > 10 and selected_rows() and not U.current_dialogs():
                time.sleep(1.0)
                if not on("WIZARD_DIALOG"):
                    return
        except (OSError, LookupError):
            pass
        time.sleep(0.5)
    raise TimeoutError("не дождался таблицы стран")


def selected_rows():
    """Строки таблицы выбранных стран: {страна: y}."""
    return {b["text"]: b["abs"][1] for b in U.buttons(["NATION_BUTTON"])
            if b["abs"][0] == 412 and b["abs"][1] >= 150 and b["text"]}


def rule_carrier():
    """Видимая галочка списка стран: её список свойств — образец события 'rule'."""
    cbs = [b for b in U.buttons(["CHECK_BOX"]) if b["abs"] != (0, 0) and 180 <= b["abs"][0] <= 200]
    if not cbs:
        raise LookupError("нет видимых галочек стран")
    return cbs[0]["addr"]


def set_nation_selected(rgrp, selected):
    cb = rule_carrier()
    ev = U.clone_pvl(M.u32(cb + 0x58), {"rgrp": rgrp}, {"sltd": (1 if selected else 0, "isck")})
    return U.fire_pvl(ev, cb)


def set_nations(cfg):
    rg = U.nation_rule_groups()
    want = [n["name"] for n in cfg["nations"]]
    missing = [w for w in want if w not in rg]
    if missing:
        raise LookupError(f"нет стран с лигами: {missing}")
    for name in set(selected_rows()) - set(want):
        set_nation_selected(rg[name], False)
        log("action", f"Нации: снята {name} (нет в конфиге)")
    for n in cfg["nations"]:
        if n["name"] not in selected_rows():
            set_nation_selected(rg[n["name"]], True)
            time.sleep(0.4)
            log("action", f"Нации: выбрана {n['name']}")
    src = panel()
    for n in cfg["nations"]:
        y = selected_rows()[n["name"]]
        # 23.12.2026: ширина окна другая — столбцы сдвинулись (555/841 → 596/964). Берём списки строки по высоте: левый — лига, правый — режим
        row = sorted((b for b in U.buttons(["POPUP_BUTTON"]) if b["abs"][1] == y and b["abs"][0] > 400), key=lambda b: b["abs"][0])
        if len(row) < 2:
            raise LookupError(f"нет списков в строке {n['name']} (y={y})")
        league, mode = row[0], row[-1]
        if league["text"] != n["lowest_league"]:
            U.choose(league["addr"], n["lowest_league"], f"{n['name']}: нижняя лига {n['lowest_league']}", source=src)
        if mode["text"] != n["mode"]:
            U.choose(mode["addr"], n["mode"], f"{n['name']}: режим {n['mode']}", source=src)
        set_nation_selected(rg[n["name"]], True)   # перерисовка строки из данных
        time.sleep(0.3)
    for n in cfg["nations"]:
        y = selected_rows()[n["name"]]
        rp = row_popups(y)
        got = (rp[0]["text"], rp[-1]["text"])
        if got != (n["lowest_league"], n["mode"]):
            raise RuntimeError(f"{n['name']}: ожидалось {n['lowest_league']}/{n['mode']}, на экране {got}")


def set_option_checkbox(text, value):
    b = [x for x in U.buttons(["CHECK_BOX"]) if x["text"] == text][0]
    if b["checked"] == value:
        return
    off, _ = U.action_fields(b["addr"], span=0xF0)[0]
    M.write(b["addr"] + 0xF0, b"\x01" if value else b"\x00")   # как при клике: сначала состояние галочки
    bool_traits = dict((U.fourcc(k), tr) for _, tr, k in
                       (struct.unpack("<3I", M.mem(nd, 12)) for nd in
                        struct.unpack(f"<{M.u32(M.u32(rule_carrier() + 0x58) + 8)}I",
                                      M.mem(M.u32(M.u32(rule_carrier() + 0x58) + 4),
                                            4 * M.u32(M.u32(rule_carrier() + 0x58) + 8)))))["isck"]
    ev = U.clone_pvl(M.u32(b["addr"] + off), {}, {"sltd": (1 if value else 0, bool_traits)})
    U.fire_pvl(ev, panel())
    log("action", f"{text}: {value}")


def players_from_array():
    h, _ = M.scan(hex_=struct.pack("<I", ARRAY_BOOL_VPTR).hex(), limit=5000)
    cands = []
    for a in h:
        b = M.try_mem(a, 16)
        if b:
            _, data, count, cap = struct.unpack("<4I", b)
            if 150 <= count <= 400 and cap >= count and data:
                cands.append((a, data, count))
    if len(cands) != 1:
        raise RuntimeError(f"ожидался один массив «Load all players from», найдено {len(cands)}")
    return cands[0]


def set_players_from(cfg):
    want = cfg["load_all_players_from"]
    pop = option_popups()[2]
    items = [x for x in U.popup_items(pop["addr"]) if x[0] not in ("Clear All", "Select All")]
    ids = {t: i for t, i, _ in items}
    target = set(ids.values()) if want == "ALL" else {ids[n] for n in want}
    src = panel()
    _, data, count = players_from_array()
    cur = M.mem(data, count)
    toggled = 0
    for text, iid, _ in items:
        if iid is None or iid >= count:
            continue
        if bool(cur[iid]) != (iid in target):
            U.choose(pop["addr"], text, None, source=src)
            toggled += 1
    _, data, count = players_from_array()
    on_now = {i for i, v in enumerate(M.mem(data, count)) if v}
    if on_now != target:
        raise RuntimeError(f"«Load all players from»: ожидалось {len(target)}, отмечено {len(on_now)}")
    log("action", f"Load all players from: {'ВСЕ' if want == 'ALL' else want} — {len(on_now)} стран "
                  f"(переключено событиями: {toggled})")


def set_options(cfg):
    src = panel()
    for k, value, label in ((0, cfg["start_date"], "Дата старта"), (1, cfg["database_size"], "Размер базы")):
        p = option_popups()[k]
        if p["text"] != value:
            U.choose(p["addr"], value, f"{label}: {value}", source=src)
    set_option_checkbox("Use Real Players", cfg["use_real_players"])
    set_option_checkbox("Enable Player Attribute Masking", cfg["attribute_masking"])


def start(cfg):
    U.press_menu_item("Start Game", "Боковое меню → Start Game", source=panel())
    wait_for(lambda: on("YES_NO_DIALOG"), "подтверждение запуска")
    U.press("custom/yes", "Подтвердить запуск")


def add_manager(cfg):
    """Мастер менеджера после загрузки базы: профиль → клуб → Add Manager. Всё событиями."""
    wait_for(lambda: on("GAME_SCREEN") and on("WIZARD_DIALOG"), "мастер менеджера", timeout=900, step=2)
    time.sleep(1)
    m = cfg["manager"]
    full = f"{m['first_name']} {m['last_name']}"
    # 23.12.2026: окно шире — координаты мастера сдвинулись (341,433 → 402,441). Профиль — единственный список мастера на этом шаге
    prof = [b for b in U.buttons(["POPUP_BUTTON"]) if b["abs"] != (0, 0) and 380 < b["abs"][1] < 500]
    if not prof:
        raise LookupError("нет списка профилей менеджера")
    if prof[0]["text"] != full:
        U.choose(prof[0]["addr"], full, f"Профиль менеджера: {full}")
    U.press("Next", f"Мастер менеджера: профиль {full} → Next")
    time.sleep(1)
    club_nation = cfg["club_nation"]
    club_league = cfg["club_league"]

    def club_row():                                   # три списка в одной строке (страна, лига, клуб), слева направо; координаты от ширины окна
        pops = [b for b in U.buttons(["POPUP_BUTTON"]) if b["abs"] != (0, 0) and 380 < b["abs"][1] < 520]
        ys = sorted({b["abs"][1] for b in pops}, key=lambda y: -sum(1 for b in pops if b["abs"][1] == y))
        return sorted((b for b in pops if ys and b["abs"][1] == ys[0]), key=lambda b: b["abs"][0])[:3]
    for k, want, label in ((0, club_nation, "Страна клуба"), (1, club_league, "Лига клуба"), (2, cfg["club"], "Клуб")):
        cur = club_row()[k]
        if cur["text"] != want:
            U.choose(cur["addr"], want, f"{label}: {want}")
            time.sleep(0.6)
    got = tuple(b["text"] for b in club_row())
    if got != (club_nation, club_league, cfg["club"]):
        raise RuntimeError(f"клуб: ожидалось {(club_nation, club_league, cfg['club'])}, на экране {got}")
    U.press("Next", f"Мастер менеджера: {cfg['club']} → Next")
    time.sleep(1)
    U.press("Add Manager", f"Add Manager: {full} → {cfg['club']}")
    wait_for(lambda: not on("WIZARD_DIALOG"), "закрытие мастера менеджера")
    log("system", f"Менеджер {full} назначен в {cfg['club']}")


def main():
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    cfg = json.loads(Path(args[0] if args else HERE / "new_game.json").read_text(encoding="utf-8"))
    log("plan", f"Новая игра по конфигу: нации {[n['name'] for n in cfg['nations']]}, база {cfg['database_size']}, "
                f"все игроки из {cfg['load_all_players_from']}, клуб {cfg['club']}")
    open_setup(cfg)
    set_nations(cfg)
    set_options(cfg)
    set_players_from(cfg)
    if "--no-start" in sys.argv:
        log("system", "Настройки выставлены, запуск пропущен (--no-start)")
        return
    start(cfg)
    log("system", "Игра запущена — загрузка базы")
    add_manager(cfg)
    log("system", "Новая игра готова: первый экран менеджера")


if __name__ == "__main__":
    main()
