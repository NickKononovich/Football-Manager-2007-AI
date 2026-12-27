"""Интерфейс игры из памяти — без скриншотов.

Текущий экран = живой объект *_SCREEN. От него по указателям вниз — дерево элементов
(GROUP_BOX, WIDGET_LIST, ACTION_BUTTON, TEXT_BUTTON, ...). У элемента-виджета:
  +0x04  родитель (виджет)
  +0x34  позиция (s16 x, s16 y), абсолютная в окне 1024x768
  +0x38  размер  (s16 w, s16 h)
  +0x7C  STRING путь ресурса, например 'main menu/buttons/new game/button'
Проверено на ACTION_BUTTON главного меню (New Game = (198,313) 60x60, центр совпал с кликом).

  python -I fmui.py            — текущий экран и его кнопки
  python -I fmui.py "new game" — найти элемент по подстроке пути
  python -I fmui.py click "new game" "<зачем>" — нажать (пишется в журнал)
"""
import collections
import struct
import sys

import os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fmmem as M  # noqa: E402

WIDGET_HINTS = ("BUTTON", "BOX", "LIST", "LABEL", "TEXT", "PANEL", "PICTURE", "MENU", "TABLE", "SLIDER", "TICK")
SKIP = ("STRING", "ATTACHMENT", "PROPERTY", "RESOURCE", "PICTURE_PROXY", "IMAGE", "HEAP", "FONT", "SYNC_EVENT")


BRIEF = [False]      # память об окнах включает только цикл advance между днями; в матче окна меняются сами — там всегда смотрим заново


def _brief(f):
    """Помнить ответ 0,4 с, пока мы ничего не нажали: за один круг цикла окна ищут больше десяти раз по 0,26 с (16.12: «можно ускорить чтение новостей»)."""
    import functools
    import time
    box = {}

    @functools.wraps(f)
    def g():
        v = box.get("v")
        if BRIEF[0] and v and v[0] == M.ACTS[0] and time.time() - v[1] < 0.4:
            return list(v[2])
        acts, r = M.ACTS[0], f()
        box["v"] = (acts, time.time(), list(r)) if acts == M.ACTS[0] else None
        return r
    return g


def wait(cond, limit=4.0, settle=0.15, step=0.08):
    """Ждать само событие, а не положенные секунды: cond() → истина. Возвращает её значение или None по истечении limit."""
    import time
    end = time.time() + limit
    while time.time() < end:
        try:
            v = cond()
        except (OSError, LookupError, RuntimeError):
            v = None
        if v:
            time.sleep(settle)
            return v
        time.sleep(step)
    return None


def _top_node():
    """Верхний узел окна игры (проверенный) или None."""
    g, t = _top
    if not t or M.try_mem(t + 4, 4) != struct.pack("<I", g) or M.rtti(g) != ".?AVGAME_SCREEN_CLIENT@@":
        if not _find_top():
            return None
        t = _top[1]
    return t


def widgets(cls):
    """Живые виджеты класса на показанном экране — обходом дерева (0,02 с вместо 0,36 с поиска по всей памяти). Нет в дереве → поиск по памяти."""
    t, want = _top_node(), f".?AV{cls}@@"
    hit = [a for a in tree(t) if M.rtti(a) == want] if t else []
    return hit or [o for o in M.objects(cls)[0] if M.rtti(o) == want and _live_widget(o)]


def _tree_names(end):
    """Имена окон, оканчивающиеся на end («_DIALOG», «_SCREEN»), в дереве показанного окна: [(имя, адрес)] или None, если дерево не видно.
    12.08.2006: 150 сверок со старым поиском по памяти — диалоги совпали все, быстрее в 20 раз."""
    t = _top_node()
    nodes = tree(t) if t else []
    if len(nodes) < 20:                               # окно ещё не построено
        return None
    return [(n[4:-2], a) for a in nodes if (n := M.rtti(a) or "").endswith(end + "@@")]


@_brief
def current_screens():
    """Показанный экран — первым; NOTES_SCREEN живёт всегда, в дереве его нет."""
    hit = _tree_names("_SCREEN")
    if hit:
        names = list(dict.fromkeys(n for n, _ in hit))
        return names + ([] if "NOTES_SCREEN" in names else ["NOTES_SCREEN"])
    return _screens_by_memory()


def _screens_by_memory():
    d = M.get("/census", filter="_SCREEN")
    names = [c["name"][4:-2] for c in d["classes"]]
    return [n for n in names if n.endswith("_SCREEN") and not n.startswith("SCREEN_")]


def _s16pair(v):
    a, b = v & 0xFFFF, v >> 16
    a = a - 0x10000 if a & 0x8000 else a
    b = b - 0x10000 if b & 0x8000 else b
    return a, b


def widget_info(a):
    b = M.try_mem(a, 0x84)
    if not b:
        return None
    pos = _s16pair(struct.unpack_from("<I", b, 0x34)[0])
    size = _s16pair(struct.unpack_from("<I", b, 0x38)[0])
    path = None
    sp = struct.unpack_from("<I", b, 0x7C)[0]
    if 0x10000 < sp < 0xFFFE0000 and M.rtti(sp) == ".?AVSTRING@@":
        path = M.fm_string(sp)
    parent = struct.unpack_from("<I", b, 0x04)[0]
    cls = M.rtti(a)
    info = {"addr": a, "class": cls, "pos": pos, "size": size, "path": path, "parent": parent,
            "text": widget_text(a)}
    if cls == ".?AVCHECK_BOX@@":
        info["checked"] = bool(M.mem(a + 0xF0, 1)[0])   # проверено на списке наций и опциях новой игры
    return info


ICONS = {"yes": "Yes", "no": "No", "ok": "Ok", "cancel": "Cancel"}


def widget_text(a):
    """Текст элемента; у кнопок без подписи (картинка button/custom/yes/button) — по имени картинки.
    31.08.2006: вопрос «Accept contract offer from FC Baranovichi?» — «Yes» и «No» без текста, прогон встал."""
    t = _widget_text(a)
    if t is None and M.rtti(a) == ".?AVACTION_BUTTON@@":
        sp = M.u32(a + 0x7C)
        if 0x10000 < sp < 0xFFFE0000 and M.rtti(sp) == ".?AVSTRING@@":
            w = (M.fm_string(sp) or "").split("/")
            if len(w) == 4 and w[:2] == ["button", "custom"]:
                return ICONS.get(w[2])
    return t


def _widget_text(a):
    """LINE_LIST в +0xC0 (кнопки) или +0x90 (TEXT) -> [vptr][STRING**][count] -> строки."""
    ll = 0
    for off in (0xC0, 0x90):
        b = M.try_mem(a + off, 4)
        if b:
            v = struct.unpack("<I", b)[0]
            if 0x10000 < v < 0xFFFE0000 and M.rtti(v) == ".?AVLINE_LIST@@":
                ll = v
                break
    if not ll:
        return None
    arr, n = M.u32(ll + 4), M.u32(ll + 8)
    if not arr or n > 50:
        return None
    lines = []
    for j in range(n):
        so = M.u32(arr + j * 4)
        if so and M.rtti(so) == ".?AVSTRING@@":
            lines.append(M.fm_string(so) or "")
    return " ".join(lines) if lines else None


WIDGET_CLASSES = ["ACTION_BUTTON", "TEXT_BUTTON", "POPUP_BUTTON", "RADIO_BUTTON", "TICK_BOX", "CHECK_BOX",
                  "NATION_BUTTON", "QUICK_FLICK_BUTTON", "EDIT_BOX", "EDITABLE_TEXT", "TEXT"]


def _live_widget(o):
    """Живой виджет, а не остаток vtable в освобождённой памяти: родитель — объект с RTTI, размеры разумные."""
    par = M.u32(o + 4)
    if not par or not M.try_mem(par, 4) or not M.rtti(M.u32(par)) and not M.rtti(par):
        return False
    w, h = struct.unpack("<hh", M.mem(o + 0x38, 4))
    return 0 <= w <= 4096 and 0 <= h <= 4096


@_brief
def current_dialogs():
    hit = _tree_names("_DIALOG")
    if hit is not None:
        return list(dict.fromkeys(n for n, _ in hit))
    return _dialogs_by_memory()


def _dialogs_by_memory():
    d = M.get("/census", filter="DIALOG")
    out = []
    for c in d["classes"]:
        n = c["name"]
        if not (n.startswith(".?AV") and "?$" not in n and n.endswith("_DIALOG@@")):
            continue
        objs = [o for o in M.objects(n[4:-2])[0] if M.rtti(o) == n]
        if any(_live_widget(o) for o in objs):   # 14.12.2026: мусорный PERSON_FILTER_DIALOG останавливал Continue
            out.append(n[4:-2])
    return out


BACKGROUND_SCREENS = {"INTRO_SCREEN", "HUMAN_CHANGE_SCREEN", "NOTES_SCREEN"}


def kids(a):
    """Дети виджета: +0x58 → контейнер {vptr, массив указателей, count} (найдено 23.09)."""
    c = M.u32(a + 0x58)
    b = M.try_mem(c, 12) if c > 0x10000 else None
    if not b:
        return []
    _, arr, n = struct.unpack("<3I", b)
    n &= 0xFFFF
    b = M.try_mem(arr, 4 * n) if 0 < n < 5000 and arr > 0x10000 else None
    return [x for x in struct.unpack(f"<{n}I", b) if x > 0x10000] if b else []


def tree(root):
    """Все виджеты под root обходом детей: ~0 с вместо просмотра всей кучи (0,26 с на каждый класс)."""
    out, seen, todo = [], {root}, [root]
    while todo:
        a = todo.pop()
        out.append(a)
        for k in kids(a):
            if k not in seen and M.try_mem(k + 4, 4) == struct.pack("<I", a):
                seen.add(k)
                todo.append(k)
    return out


_top = [0, 0]      # (GAME_SCREEN_CLIENT, верхний GROUP_BOX под ним) — один раз на процесс, дальше только проверка


def _find_top():
    """Верхний узел окна — от любого живого виджета (боковых меню всего 3–4). 23.09: раньше брали от первого экрана из списка, а
    им мог оказаться остаток закрытого окна контракта без родителей → и имя экрана неверное, и чтение медленное."""
    for cls in ("MODAL_MENU", "ACTION_BUTTON"):
        for o in M.objects(cls)[0]:
            up = ancestors(o)
            if len(up) > 1 and M.rtti(up[-1]) == ".?AVGAME_SCREEN_CLIENT@@":
                _top[:] = [up[-1], up[-2]]
                return True
    return False


def shown_screen():
    """Показанный экран из дерева окна: (имя, адрес) или (None, None), если верхний узел ещё не известен."""
    g, t = _top
    if not t or M.try_mem(t + 4, 4) != struct.pack("<I", g) or M.rtti(g) != ".?AVGAME_SCREEN_CLIENT@@":
        if not _find_top():
            return None, None
        g, t = _top
    hits = [(M.rtti(a)[4:-2], a) for a in tree(t) if (M.rtti(a) or "").endswith("_SCREEN@@")]
    hits = [h for h in hits if h[0] not in BACKGROUND_SCREENS] or hits
    return hits[0] if len(hits) == 1 else (None, None)          # несколько или ни одного — решает прежний способ


def screen_root():
    """Верхний уровень интерфейса: открытый диалог, иначе экран (фоновые экраны — в последнюю очередь)."""
    dlg = current_dialogs()
    if not dlg:
        hit = shown_screen()
        if hit[1]:
            return hit
    scr = current_screens()
    scr = [s for s in scr if s not in BACKGROUND_SCREENS] + [s for s in scr if s in BACKGROUND_SCREENS]
    for sc in dlg + scr:
        objs = widgets(sc)
        if objs:
            up = ancestors(objs[0])
            if len(up) > 1 and M.rtti(up[-1]) == ".?AVGAME_SCREEN_CLIENT@@":
                _top[:] = [up[-1], up[-2]]
            return sc, objs[0]
    return None, None


def ancestors(a, limit=16):
    chain, cur = [], a
    for _ in range(limit):
        b = M.try_mem(cur + 4, 4)
        if not b:
            break
        cur = struct.unpack("<I", b)[0]
        if not cur:
            break
        chain.append(cur)
    return chain


def buttons(classes=None, root=None):
    """root=(имя, адрес) — читать известное окно сразу, без поиска экрана. Обычный экран читается деревом, прочее — по-старому."""
    sc, addr = root or screen_root()
    if not addr:
        return []
    g, t = _top
    if not t or t not in ancestors(addr) and (sc.endswith("_DIALOG") or not root):
        return _buttons_scan(classes, (sc, addr))
    if sc.endswith("_DIALOG"):                        # у окна берём только его кнопки
        root = (sc, addr)
    mine, want, out = set(tree(addr)), {f".?AV{c}@@": i for i, c in enumerate(classes or WIDGET_CLASSES)}, []
    for a in (mine if root else tree(t)):
        c = M.rtti(a)
        info = widget_info(a) if c in want else None
        if info:
            (x, y), (w, h) = info["pos"], info["size"]
            info.update(screen=sc if a in mine else "FRAME", abs=(x, y), center=(x + w // 2, y + h // 2))
            out.append((want[c], a, info))
    return [i for _, _, i in sorted(out, key=lambda o: o[:2])]


def _buttons_scan(classes=None, root=None):
    """Элементы текущего экрана: все объекты нужных классов, чей родитель по цепочке +0x04 — экран.
    Позиция в +0x34 абсолютная (проверено на главном меню)."""
    sc, root = root or screen_root()
    if not root:
        return []
    roots = {root: sc}
    if not sc.endswith("_DIALOG"):   # рамка окна (верхняя панель Continue/Create Game, нижняя строка)
        frame, _ = M.objects("GAME_SCREEN_CLIENT", limit=3)
        for f in frame:
            roots.setdefault(f, "FRAME")
    out = []
    for cls in classes or WIDGET_CLASSES:
        try:
            objs, _ = M.objects(cls)
        except Exception:
            continue
        for a in objs:
            anc = ancestors(a)
            owner = next((roots[r] for r in roots if r in anc), None)
            if not owner:
                continue
            info = widget_info(a)
            if not info:
                continue
            (x, y), (w, h) = info["pos"], info["size"]
            info.update(screen=owner, abs=(x, y), center=(x + w // 2, y + h // 2))
            out.append(info)
    return out


def find(substr):
    """По подстроке пути ресурса или текста элемента."""
    s = substr.lower()
    return [b for b in buttons() if (b["path"] and s in b["path"].lower()) or (b["text"] and s in b["text"].lower())]


def click_widget(substr, why=None):
    hits = find(substr)
    if not hits:
        raise LookupError(f"нет элемента «{substr}»: экран {current_screens()}, диалоги {current_dialogs()}")
    b = hits[0]
    x, y = b["center"]
    M.get("/click", x=x, y=y)
    if why:
        import fmapi
        fmapi.log({"type": "action", "text": why,
                   "detail": f"API click «{b['text'] or b['path']}» {b['center']} на {b['screen']}"})
    return b


def main():
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    if len(sys.argv) > 2 and sys.argv[1] == "click":
        b = click_widget(sys.argv[2], sys.argv[3] if len(sys.argv) > 3 else None)
        print("нажато:", b["text"] or b["path"], b["center"])
        return
    print("экран:", current_screens(), "диалоги:", current_dialogs())
    items = find(sys.argv[1]) if len(sys.argv) > 1 else [b for b in buttons() if b["abs"] != (0, 0)]
    for b in sorted(items, key=lambda b: (b["abs"][1], b["abs"][0])):
        mark = "" if "checked" not in b else ("[x] " if b["checked"] else "[ ] ")
        print(f"{b['class'][4:-2]:16s} {str(b['abs']):11s} {str(b['size']):10s} {mark}«{b['text'] or ''}»  {b['path'] or ''}")


if __name__ == "__main__":
    main()


# ---------- выпадающие списки ----------
ROW_H = 20   # высота строки меню (меню на 3 пункта = 61 px)


def open_menus():
    """Видимые MODAL_MENU: (адрес, x, y, w, h)."""
    objs, _ = M.objects("MODAL_MENU")
    out = []
    for m in objs:
        w = widget_info(m)
        if w and w["size"][0] > 0 and w["size"][1] > 0:
            out.append((m, *w["pos"], *w["size"]))
    return out


def _find_one(locator, classes=None):
    """locator: подстрока текста/пути или (x, y) — левый верхний угол элемента."""
    items = [b for b in buttons(classes) if b["abs"] != (0, 0)]
    if isinstance(locator, tuple):
        hits = [b for b in items if b["abs"] == locator]
    else:
        s = locator.lower()
        hits = [b for b in items if (b["text"] and s == b["text"].lower())] or \
               [b for b in items if (b["text"] and s in b["text"].lower()) or (b["path"] and s in b["path"].lower())]
    if not hits:
        raise LookupError(f"нет элемента {locator!r}")
    return hits[0]


def popup_text(pos):
    return _find_one(pos, ["POPUP_BUTTON"])["text"]


def select_popup(pos, target, why=None, max_rows=40):
    """Выбрать в выпадающем списке (левый верхний угол pos) пункт с текстом target."""
    import time
    import fmapi
    if (popup_text(pos) or "").lower() == target.lower():
        return True
    before = {m[0] for m in open_menus()}
    for row in range(max_rows):
        p = _find_one(pos, ["POPUP_BUTTON"])
        M.get("/click", x=p["center"][0], y=p["center"][1])
        time.sleep(0.6)
        menus = [m for m in open_menus() if m[0] not in before] or open_menus()
        if not menus:
            raise RuntimeError(f"меню списка {pos} не открылось")
        _, mx, my, mw, mh = menus[-1]
        rows = max(1, mh // ROW_H)
        if row >= rows:
            M.get("/key", vk=0x1B)
            break
        M.get("/click", x=mx + min(60, mw // 2), y=my + 1 + row * ROW_H + ROW_H // 2)
        time.sleep(0.6)
        txt = popup_text(pos) or ""
        if txt.lower() == target.lower():
            if why:
                fmapi.log({"type": "action", "text": why, "detail": f"API select «{target}» в списке {pos} (строка {row})"})
            return True
    raise LookupError(f"в списке {pos} нет пункта «{target}» (сейчас «{popup_text(pos)}»)")


def set_checkbox(pos_or_text, value, why=None):
    import time
    import fmapi
    b = _find_one(pos_or_text, ["CHECK_BOX"])
    if b.get("checked") == value:
        return False
    M.get("/click", x=b["center"][0], y=b["center"][1])
    time.sleep(0.5)
    if why:
        fmapi.log({"type": "action", "text": why, "detail": f"API checkbox {b['abs']} -> {value}"})
    return True


def popup_options(pos, max_rows=60):
    """Все пункты списка: перебор строк меню с чтением текста; исходный выбор восстанавливается."""
    import time
    orig = popup_text(pos)
    opts = []
    for row in range(max_rows):
        p = _find_one(pos, ["POPUP_BUTTON"])
        M.get("/click", x=p["center"][0], y=p["center"][1])
        time.sleep(0.6)
        menus = open_menus()
        if not menus:
            break
        _, mx, my, mw, mh = max(menus, key=lambda m: (m[1] != 0, m[2]))
        if row >= max(1, mh // ROW_H):
            M.get("/key", vk=0x1B)
            time.sleep(0.3)
            break
        M.get("/click", x=mx + min(60, mw // 2), y=my + 1 + row * ROW_H + ROW_H // 2)
        time.sleep(0.6)
        opts.append(popup_text(pos))
    if orig and popup_text(pos) != orig:
        select_popup(pos, orig)
    return opts


def _multi_values(pos):
    t = popup_text(pos) or ""
    if not t or t.lower().startswith("no additional"):
        return []
    return [x.strip() for x in t.split(",") if x.strip()]


def toggle_menu_item(pos, name):
    """Открыть список и выбрать пункт набором названия (поиск по первым буквам) + Enter."""
    import time
    p = _find_one(pos, ["POPUP_BUTTON"])
    M.get("/click", x=p["center"][0], y=p["center"][1])
    time.sleep(0.8)
    # пробел в открытом меню отмечает подсвеченный пункт — вводим только до первого пробела
    M.get("/type", text=name.split(" ")[0])
    time.sleep(0.4)
    M.get("/key", vk=0x0D)
    time.sleep(0.8)


def set_multi(pos, names, why=None):
    """Список с множественным выбором (например «Load all players from»): привести к набору names."""
    import fmapi
    want = {n.lower() for n in names}
    for _ in range(4):
        cur = _multi_values(pos)
        extra = [c for c in cur if c.lower() not in want]
        missing = [n for n in names if n.lower() not in {c.lower() for c in cur}]
        if not extra and not missing:
            if why:
                fmapi.log({"type": "action", "text": why, "detail": f"API multi {pos} = {names}"})
            return True
        for n in extra + missing:
            toggle_menu_item(pos, n)
    raise RuntimeError(f"не удалось выставить {names}: сейчас {_multi_values(pos)}")


# ---------- пункты меню из памяти ----------
# MODAL_MENU +0x5C -> MENU_ITEM_SOURCE +0x24 -> MENU_ITEM_LIST [vptr][item**][count].
# MENU_ITEM_BASIC: +0x0C массив узлов свойств (count u16 в +0x10); узел — тройки [значение][TRAITS*][ключ FourCC]:
#   'text' (STRING), 'id  ' (число), 'tick' (младший бит = отмечен). Прямоугольник пункта: +0x18 (x,y), +0x1C (w,h).
def _node_props(node):
    b = M.try_mem(node, 0x60)
    out = {}
    if not b:
        return out
    for k in range(8, len(b) - 3, 4):
        key = b[k:k + 4][::-1]
        if not all(32 <= c < 127 for c in key):
            continue
        val, tr = struct.unpack_from("<II", b, k - 8)
        tn = M.rtti(tr) if 0x10000 < tr < 0xFFFE0000 else None
        if tn and "TRAITS" in tn and key.decode() not in out:
            out[key.decode()] = M.fm_string(val) if "STRING" in tn else val
    return out


def menu_items(menu_addr):
    src = M.u32(menu_addr + 0x5C)
    mil = M.u32(src + 0x24)
    arr, n = M.u32(mil + 4), M.u32(mil + 8)
    out = []
    for i, it in enumerate(struct.unpack(f"<{n}I", M.mem(arr, 4 * n)) if n else []):
        cls = M.rtti(it) or ""
        if "BASIC" not in cls:
            out.append({"i": i, "sep": True})
            continue
        props = item_props(it)   # точный разбор: узлы по 12 байт (старый _node_props читал внахлёст)
        xy, wh = M.u32(it + 0x18), M.u32(it + 0x1C)
        out.append({"i": i, "sep": False, "addr": it, "text": props.get("text"), "id": props.get("id  "),
                    "tick": (props["tick"] & 1) if "tick" in props else None,
                    "y": xy >> 16, "h": wh >> 16})
    return out


def _tick_of(item_addr):
    data, cnt = M.u32(item_addr + 0x0C), M.u16(item_addr + 0x10)
    for k in range(cnt):
        p = _node_props(M.u32(data + 12 * k))
        if "tick" in p:
            return p["tick"] & 1
    return None


def set_multi_menu(pos, names, why=None):
    """Список с галочками: отметить ровно names (или все при names == "ALL").
    Клавиатура (Home, Down, Space) + проверка каждого шага по памяти."""
    import time
    import fmapi
    p = _find_one(pos, ["POPUP_BUTTON"])
    M.get("/click", x=p["center"][0], y=p["center"][1])
    time.sleep(1.0)
    menus = [m for m in open_menus() if m[4] > 0]
    menu = max(menus, key=lambda m: m[4])[0]
    items = menu_items(menu)
    selectable = [it for it in items if not it["sep"]]
    # пункты с галочкой (страны); «Clear All» и верхний блок недавних без 'tick' не трогаем
    tickable = [it for it in selectable if it["tick"] is not None and it["text"] != "Clear All"]
    if names == "ALL":
        want = {it["text"] for it in tickable}
    else:
        want = set(names)
        unknown = want - {it["text"] for it in tickable}
        if unknown:
            M.get("/key", vk=0x1B)
            raise LookupError(f"в списке нет: {sorted(unknown)}")
    M.get("/key", vk=0x24)   # Home -> первый пункт
    time.sleep(0.2)
    changed = 0
    for idx, it in enumerate(selectable):
        if idx > 0:
            M.get("/key", vk=0x28)   # Down
            time.sleep(0.03)
        if it["tick"] is None or it["text"] == "Clear All":
            continue
        need = it["text"] in want
        if _tick_of(it["addr"]) != need:
            M.get("/key", vk=0x20)   # Space
            time.sleep(0.08)
            if _tick_of(it["addr"]) != need:
                M.get("/key", vk=0x1B)
                raise RuntimeError(f"рассинхрон на пункте {idx} «{it['text']}»: Space не переключил его")
            changed += 1
    M.get("/key", vk=0x1B)
    time.sleep(0.5)
    if why:
        fmapi.log({"type": "action", "text": why,
                   "detail": f"API multi-menu {pos}: отмечено {len(want)}, переключено {changed}"})
    return len(want), changed


# ---------- списки свойств (PROPERTY_VALUE_LIST) ----------
# [vptr 0x013CF770][node** data][count][cap]; узел = 12 байт: [значение][TRAITS*][ключ FourCC]
PVL_VPTR = 0x013CF770


def fourcc(v):
    b = struct.pack(">I", v)
    return b.decode("latin-1") if all(32 <= c < 127 for c in b) else hex(v)


def pvl(addr):
    """Свойства из PROPERTY_VALUE_LIST: список (ключ, значение) в порядке хранения."""
    if not addr or M.u32(addr) != PVL_VPTR:
        return []
    data, n = M.u32(addr + 4), M.u32(addr + 8) & 0xFFFF     # старшие 16 бит +8 — не число (14.12: dref, пункты меню)
    out = []
    for node in (struct.unpack(f"<{n}I", M.mem(data, 4 * n)) if 0 < n < 200 else ()):
        raw = M.try_mem(node, 12) if node else None      # 22.12.2026 (06.06.2016 «read 0x0+12 failed», прогон прервался): список
        if not raw:                                        # меняется, пока читаем (виджет перестраивается) — пустой узел пропускаем
            continue
        val, tr, key = struct.unpack("<3I", raw)
        tn = M.rtti(tr) or ""
        if "STRING" in tn:
            val = M.fm_string(val)
        elif fourcc(val)[0] != "0" and key in (0x65766964, 0x65767467, 0x65766964):   # evid/evtg — FourCC
            val = fourcc(val)
        out.append((fourcc(key), val))
    return out


# ---------- нажатие без мыши ----------
FIRE_EVENT = 0x00E432A0        # thiscall(this=&поле_действия, источник, свойства, char 0) — отправить событие действия
HOVER_EVIDS = {"inte", "intx"}  # показ/скрытие подсказки при наведении — это не действие
_empty_pvl = None


def _empty_props():
    global _empty_pvl
    if _empty_pvl is None:
        _empty_pvl = int(M.get("/alloc", size=64)["addr"], 16)
        M.write(_empty_pvl, struct.pack("<4I", PVL_VPTR, 0, 0, 0))
    return _empty_pvl


def action_fields(a, span=0x200):
    """Поля элемента, указывающие на список свойств с evid (кроме подсказок): [(смещение, свойства)]."""
    out = []
    b = M.try_mem(a, span) or b""
    for off in range(0, len(b) - 3, 4):
        v = struct.unpack_from("<I", b, off)[0]
        if 0x10000 < v < 0xFFFE0000 and M.try_mem(v, 4) and M.u32(v) == PVL_VPTR:
            props = dict(pvl(v))
            if "evid" in props and props["evid"] not in HOVER_EVIDS:
                out.append((off, props))
    return out


def press_addr(a, why=None, label=None, evid=None):
    """Выполнить действие элемента по адресу вызовом функции игры (без мыши). evid — какое из событий элемента
    (26.07.2008: у «Confirm» вопроса прессы первым стало 'cttt', своё 'nwsr' — второе; прогон 128 раз «отвечал» впустую)."""
    fields = action_fields(a)
    if evid:
        fields = [f for f in fields if f[1].get("evid") == evid] or fields
    if not fields:
        raise LookupError(f"у элемента {hex(a)} нет действия (evid)")
    # 03.07.2006: у «Yes» бывает чужое первое событие «tspb» (+0x24, осталось от строки списка), своё — второе (+0x58: cfts, set) →
    # прогон вставал на номерах игроков и на «Accept Demands»
    fields = [f for f in fields if f[1].get("evid") != "tspb"] or fields
    # 23.12.2026 (08.03.2006, новая карьера: «Offer Contract» письма о Комаче не открывал окно, прогон встал): первым у кнопки стояло
    # чужое 'lpfl' (+0x24, id/slct от строки списка), своё — 'grsc' (+0x58). Чужие события строк списка пропускаем
    fields = [f for f in fields if f[1].get("evid") != "lpfl"] or fields
    # 26.07.2008: у «Save» и у «Confirm» вопроса прессы первым встало чужое 'cttt' (id 6, slct 6, +0x1c) — сейв не записался,
    # ответ прессе не уходил 128 раз. Есть своё событие — 'cttt' с 'slct' пропускаем
    fields = [f for f in fields if not (f[1].get("evid") == "cttt" and "slct" in f[1])] or fields
    # 19.12.2026: у «Save» окна сохранения первым встало 'itsl' от строки списка файлов («Untitled», есть 'slct') — окно висело,
    # сейв пропал (16.07.2012). Своё событие — 'slct' на +0x58
    fields = [f for f in fields if not (f[1].get("evid") == "itsl" and "slct" in f[1] and "text" in f[1])] or fields
    off, props = fields[0]
    r = M.get("/call", fn=hex(FIRE_EVENT), this=hex(a + off), args=f"{hex(a)},{hex(_empty_props())},0")
    if why:
        import fmapi
        fmapi.log({"type": "action", "text": why,
                   "detail": f"API press «{label or hex(a)}»: событие {props.get('evid')} -> {props.get('evtg')} (поле +{off:#x})"})
    return props, r


def press(locator, why=None, classes=None):
    """Нажать элемент текущего экрана/диалога по тексту или пути ресурса — вызовом функции игры."""
    b = _find_one(locator, classes)
    return press_addr(b["addr"], why, b["text"] or b["path"])


# ---------- пункты меню (боковые меню, списки) без мыши ----------
def item_props(it):
    """Свойства MENU_ITEM_BASIC: встроенный список свойств в +0x08 (vptr PVL), узлы по 12 байт."""
    if M.u32(it + 0x08) != PVL_VPTR:
        return {}
    return dict(pvl(it + 0x08))


def _maybe_text(objs, text):
    """Пункты, у которых среди свойств есть строка text: память читаем страницами, а не по полю. 22.12.2026: пунктов в памяти 94 440, и поиск
    одного шёл 18 с (растёт вместе с памятью игры). Что прочитать не вышло — оставляем на полную проверку."""
    pages, want, size = {}, text.encode("utf-16-le"), 0x10000

    def rd(a, n):
        o = a & (size - 1)
        if o + n > size:
            return M.mem(a, n)
        p = pages.get(a - o)
        if p is None:
            p = pages[a - o] = M.try_mem(a - o, size) or b""
        return p[o:o + n] if p else M.mem(a, n)

    for it in objs:
        try:
            v, data, n = struct.unpack("<3I", rd(it + 0x08, 12))
            if v != PVL_VPTR or not 0 < n & 0xFFFF < 200:
                continue
            for node in struct.unpack(f"<{n & 0xFFFF}I", rd(data, 4 * (n & 0xFFFF))):
                if not node:
                    continue
                val, _, key = struct.unpack("<3I", rd(node, 12))
                if key != 0x74657874:                 # text
                    continue
                rec = struct.unpack("<I", rd(val + 8, 4))[0]
                ln, txt = struct.unpack("<H2xI", rd(rec + 4, 8)) if rec else (0, 0)
                if 2 * ln == len(want) and txt and rd(txt, 2 * ln) == want:
                    yield it
                    break
        except (OSError, struct.error):
            yield it


def find_menu_item(text):
    objs, _ = M.objects("MENU_ITEM_BASIC")
    hits = []
    for it in _maybe_text(objs, text):
        try:
            p = item_props(it)
        except OSError:
            continue
        if p.get("text") == text:
            hits.append((it, p))
    return hits


def _screen_child():
    """Элемент, чей родитель — корень текущего экрана: источник для адресатов по имени ('ntlp' и т.п.)."""
    sc, root = screen_root()
    for cls in ("GROUP_BOX", "ACTION_BUTTON", "TEXT_BUTTON", "POPUP_BUTTON"):
        objs, _ = M.objects(cls)
        for a in objs:
            if M.try_mem(a + 4, 4) and M.u32(a + 4) == root:
                return a
    return root


def press_menu_item(text, why=None, source=None):
    """Выполнить пункт меню по тексту: событие из его свойств, источник — элемент экрана."""
    # 22.12.2026: источник — выпадающий список, и пункт уже в нём: перебирать все пункты в памяти игры (18 с) незачем
    try:
        own = [(it, item_props(it)) for t, _, it in popup_items(source) if t == text] if source else []
    except (OSError, struct.error):
        own = []
    hits = [h for h in own or find_menu_item(text) if h[1].get("disa", 0) in (0, None) or not (h[1].get("disa", 0) & 1)]
    if not hits:
        raise LookupError(f"пункт меню «{text}» не найден или выключен")
    it, props = hits[-1]
    cell = int(M.get("/alloc", size=16)["addr"], 16)
    M.write(cell, struct.pack("<I", it + 0x08))          # E432A0 ждёт адрес поля с указателем на список свойств
    src = source or _screen_child()
    r = M.get("/call", fn=hex(FIRE_EVENT), this=hex(cell), args=f"{hex(src)},{hex(_empty_props())},0")
    if why:
        import fmapi
        fmapi.log({"type": "action", "text": why,
                   "detail": f"API menu «{text}»: событие {props.get('evid')} -> {props.get('evtg')}"})
    return props, r


def clone_pvl(src_pvl, overrides, extra=None):
    """Копия списка свойств с заменой значений: overrides = {'rgrp': 0x...}. Узлы копируются целиком (тип тот же).
    extra = {'sltd': (значение, 'isck')} — добавить свойство с типом, взятым у существующего свойства."""
    data, n = M.u32(src_pvl + 4), M.u32(src_pvl + 8) & 0xFFFF   # у части списков в старших битах +8 — другое (dref)
    nodes = list(struct.unpack(f"<{n}I", M.mem(data, 4 * n)))
    triples = [struct.unpack("<3I", M.mem(node, 12)) for node in nodes]
    traits = {fourcc(k): tr for _, tr, k in triples}
    for key, (val, like) in (extra or {}).items():
        tr = like if isinstance(like, int) else traits[like]
        key_i = struct.unpack(">I", key.encode("latin-1"))[0]
        triples = [t for t in triples if t[2] != key_i]
        triples.append((val, tr, key_i))
    n = len(triples)
    base = int(M.get("/alloc", size=64 + 16 * n)["addr"], 16)
    new_nodes = []
    for i, (v, tr, key) in enumerate(triples):
        k = fourcc(key)
        if k in overrides:
            v = overrides[k]
        addr = base + 64 + 12 * i
        M.write(addr, struct.pack("<3I", v, tr, key))
        new_nodes.append(addr)
    arr = base + 16
    M.write(arr, struct.pack(f"<{n}I", *new_nodes))
    M.write(base, struct.pack("<4I", PVL_VPTR, arr, n, n))
    return base


def fire_pvl(pvl_addr, source):
    cell = int(M.get("/alloc", size=16)["addr"], 16)
    M.write(cell, struct.pack("<I", pvl_addr))
    return M.get("/call", fn=hex(FIRE_EVENT), this=hex(cell), args=f"{hex(source)},{hex(_empty_props())},0")


def nation_rule_groups():
    """{страна: rgrp} — объект страны с лигами в экране новой игры (ARRAY<ACTUAL_COMP*> + NATION* в +0x0C)."""
    arrs, _ = M.objects("?$ARRAY@PAVACTUAL_COMP@@D")
    res = {}
    for a in arrs:
        b = M.try_mem(a + 0x0C, 4)
        nat = struct.unpack("<I", b)[0] if b else 0
        if nat and M.rtti(nat) == ".?AVNATION@@":
            res[M.fm_string(nat + 0x20)] = a
    return res



# ---------- выпадающие списки без мыши ----------
def popup_items(popup_addr):
    """Пункты выпадающего списка (даже закрытого): MENU_ITEM_SOURCE в +0x13C. [(текст, id, адрес пункта)]."""
    src = M.u32(popup_addr + 0x13C)
    if M.rtti(src) != ".?AVMENU_ITEM_SOURCE@@":
        return []
    mil = M.u32(src + 0x24)
    arr, n = M.u32(mil + 4), M.u32(mil + 8)
    out = []
    for it in (struct.unpack(f"<{n}I", M.mem(arr, 4 * n)) if 0 < n < 400 else ()):
        if "BASIC" in (M.rtti(it) or ""):
            pr = item_props(it)
            if pr.get("text") is not None:
                out.append((pr["text"], pr.get("id  "), it))
    return out


def _traits_of(item_addr, key):
    data, n = M.u32(item_addr + 0x0C), M.u32(item_addr + 0x10) & 0xFFFF
    for node in struct.unpack(f"<{n}I", M.mem(data, 4 * n)):
        v, tr, k = struct.unpack("<3I", M.mem(node, 12))
        if fourcc(k) == key:
            return tr
    raise KeyError(key)


def choose(popup_addr, item_text, why=None, source=None):
    """Выбрать пункт выпадающего списка: событие списка + id/slct пункта — вызовом функции игры."""
    items = popup_items(popup_addr)
    hit = [x for x in items if x[0] == item_text]
    if not hit:
        raise LookupError(f"нет пункта «{item_text}»: есть {[x[0] for x in items]}")
    text, iid, it = hit[0]
    fields = action_fields(popup_addr, span=0x160)
    if not fields:
        raise LookupError("у списка нет события")
    off, props = fields[0]
    tr = _traits_of(it, "id  ")
    new = clone_pvl(M.u32(popup_addr + off), {}, {"id  ": (iid, tr), "slct": (iid, tr)})
    r = fire_pvl(new, source or popup_addr)
    if why:
        import fmapi
        fmapi.log({"type": "action", "text": why,
                   "detail": f"API choose «{item_text}» (id {iid}): событие {props.get('evid')}"})
    return props.get("evid"), iid, r



def modal_menu_of(item_text):
    """MODAL_MENU (боковое меню действий экрана, например «Auto Number») с пунктом item_text → (меню, пункт, id).
    23.09: от меню к пунктам (меню 3–4), а не перебором всех 27 тысяч пунктов в памяти: 11 с → доли секунды."""
    return _modal_menu_in(widgets("MODAL_MENU"), item_text) or _modal_menu_in(M.objects("MODAL_MENU")[0], item_text)


def _modal_menu_in(menus, item_text):
    found = None
    for o in menus:
        try:
            src = M.u32(o + 0x5C)
            if M.rtti(src) != ".?AVMENU_ITEM_SOURCE@@" or not _live_widget(o):
                continue
            mil = M.u32(src + 0x24)
            arr, n = M.u32(mil + 4), M.u32(mil + 8)
            for it in struct.unpack(f"<{n}I", M.mem(arr, 4 * n)) if 0 < n < 100 else ():
                if "BASIC" in (M.rtti(it) or "") and (p := item_props(it)).get("text") == item_text:
                    if not found or not (p.get("disa") or 0) & 1:        # включённый пункт важнее выключенного тёзки
                        found = (o, it, p.get("id  "))
        except OSError:
            continue
    return found


def choose_modal(item_text, why=None):
    """Пункт бокового меню действий (MODAL_MENU) — как щелчок: событие меню ('tams' → this) + id/slct пункта,
    источник — само меню. 15.12: send_event('ausn','scrn') с кнопки Go To Match падал (HTTP 400, исключение в игре)."""
    hit = modal_menu_of(item_text)
    if not hit:
        raise LookupError(f"пункт «{item_text}» в MODAL_MENU не найден")
    menu, it, iid = hit
    fields = action_fields(menu, span=0x200)
    if not fields:
        raise LookupError("у меню нет события")
    # 14.04.2007: у меню бывает два события, «conc» и «tams»; действует только «tams» — с «conc» номера не раздавались, 7 минут по кругу
    off, props = next((f for f in fields if f[1].get("evid") == "tams"), fields[0])
    tr = _traits_of(it, "id  ")
    new = clone_pvl(M.u32(menu + off), {}, {"id  ": (iid, tr), "slct": (iid, tr)})
    r = fire_pvl(new, menu)
    if why:
        import fmapi
        fmapi.log({"type": "action", "text": why,
                   "detail": f"API modal menu «{item_text}» (id {fourcc(iid)}): событие {props.get('evid')}"})
    return r

PERSON_ACTIONS_VT, PERSON_ACTION = 0x1093590, 0x5384F0


def person_action(item_text, why=None):
    """Действие бокового меню ПРОФИЛЯ («Player Interaction», «Offer To Clubs ») настоящим обработчиком игры.
    15.12: событие меню 'itsl' на PERSON_SCREEN до действий НЕ доходит (0x54ABD0 → 0x5023B0 его не знают) — choose_modal
    на профиле молча ничего не делал. Рабочий путь: PERSON_ACTIONS::handle 0x5384F0(this, evid пункта, его свойства);
    объект с +0x14 == открытый PERSON_SCREEN. id пунктов — порядковые, у каждого игрока свои: только по тексту."""
    name, scr = screen_root()
    if name != "PERSON_SCREEN":
        raise RuntimeError(f"нужен профиль игрока, открыт {name}")
    hit = modal_menu_of(item_text)
    if not hit:
        raise LookupError(f"пункта «{item_text}» нет в меню профиля")
    _, it, _ = hit
    evid = item_props(it).get("evid")
    objs = [scr + 0x1260]                                # встроен в PERSON_SCREEN; поиск по памяти — запасной (медленно)
    if M.u32(objs[0]) != PERSON_ACTIONS_VT or M.u32(objs[0] + 0x14) != scr:
        objs = [int(a, 16) for a in M.get("/scan", hex=struct.pack("<I", PERSON_ACTIONS_VT).hex(), limit="50")["hits"]]
        objs = [a for a in objs if M.u32(a + 0x14) == scr]
    if not objs or not evid:
        raise LookupError("PERSON_ACTIONS открытого профиля не найден")
    r = M.get("/call", fn=hex(PERSON_ACTION), this=hex(objs[0]),
              args=f"{int.from_bytes(evid.encode('latin-1'), 'big'):#x},{it + 8:#x}")
    ok = int(r["ret"], 16) & 0xFF == 1
    if why:
        import fmapi
        fmapi.log({"type": "action", "text": why, "detail": f"PERSON_ACTIONS «{item_text}» ({evid}): {'принято' if ok else 'ОТКЛОНЕНО'}"})
    return ok


def person_submenu(parent, item_text, why=None):
    """Пункт ПОДМЕНЮ профиля («Move To» → «Reserve Squad»): событие родителя ('mvsq'), свойства родителя (Ttea — команда) + свойства
    пункта ('type': 0 основа, 1 резерв). Разобрано 04.04.2007 по 0x5384F0, ветка 0x6D767371."""
    name, scr = screen_root()
    if name != "PERSON_SCREEN":
        raise RuntimeError(f"нужен профиль игрока, открыт {name}")
    src = None
    for o in widgets("MODAL_MENU"):
        if not _live_widget(o):
            continue
        s0 = M.u32(o + 0x5C)
        if M.rtti(s0) != ".?AVMENU_ITEM_SOURCE@@":
            continue
        mil = M.u32(s0 + 0x24)
        for i in struct.unpack(f"<{M.u32(mil + 8)}I", M.mem(M.u32(mil + 4), 4 * M.u32(mil + 8))):
            if M.rtti(i) == ".?AVMENU_ITEM_SOURCE@@" and dict(pvl(i + 8)).get("text") == parent:
                src = i
    if not src:
        raise LookupError(f"подменю «{parent}» нет в профиле")
    mil = M.u32(src + 0x24)
    item = next((i for i in struct.unpack(f"<{M.u32(mil + 8)}I", M.mem(M.u32(mil + 4), 4 * M.u32(mil + 8)))
                 if "BASIC" in (M.rtti(i) or "") and item_props(i).get("text") == item_text), None)
    if not item:
        raise LookupError(f"в «{parent}» нет «{item_text}»")
    p = item_props(item)
    act = scr + 0x1260
    if M.u32(act) != PERSON_ACTIONS_VT or M.u32(act + 0x14) != scr:
        raise LookupError("PERSON_ACTIONS открытого профиля не найден")
    if p.get("evid"):                                  # у пункта своё событие («Release» → «Mutual Termination» rctr, «Release On A Free» free)
        evid, ev = p["evid"], item + 8
    else:
        evid = dict(pvl(src + 8))["evid"]
        ev = clone_pvl(src + 8, {}, {"type": (p["type"], _traits_of(item, "type"))})
    if evid == "mvsq" and not _os.path.exists(_SAMPLE):            # 20.05.2007: рабочий образец для вызова без экрана (engine/squad_move.py)
        import json as _j
        with open(_SAMPLE, "w", encoding="utf-8") as h:
            _j.dump({"act": M.mem(act, 0x400).hex(), "at": act, "ev": [[fourcc(k), v, tr, M.rtti(v) if 0x10000 < v < 0xFFFE0000 else None] for v, tr, k in (
                struct.unpack("<3I", M.mem(n, 12)) for n in struct.unpack(f"<{M.u32(ev + 8) & 0xFFFF}I", M.mem(M.u32(ev + 4), 4 * (M.u32(ev + 8) & 0xFFFF))))]}, h)
    r = M.get("/call", fn=hex(PERSON_ACTION), this=hex(act), args=f"{int.from_bytes(evid.encode('latin-1'), 'big'):#x},{ev:#x}")
    ok = int(r["ret"], 16) & 0xFF == 1
    if why:
        import fmapi
        fmapi.log({"type": "action", "text": why, "detail": f"PERSON_ACTIONS «{parent} → {item_text}» ({evid}): {'принято' if ok else 'ОТКЛОНЕНО'}"})
    return ok


def confirm_screen(expect, item="Confirm"):
    """Подтвердить экран expect пунктом бокового меню («Confirm» 'set ', «Make Proposal» 'fini'): обработчик самого экрана,
    vtable+0x14, с событием и свойствами пункта (15.12: OWN_PLAYER_INT_SCREEN, OFFER_TO_CLUBS_SCREEN)."""
    name, scr = screen_root()
    if name != expect:
        raise RuntimeError(f"ожидался {expect}, открыт {name}")
    hit = modal_menu_of(item)
    p = item_props(hit[1]) if hit else {}
    if not p.get("evid") or (p.get("disa") or 0) & 1:
        raise LookupError(f"«{item}» недоступен")
    r = M.get("/call", fn=hex(M.u32(M.u32(scr) + 0x14)), this=hex(scr),
              args=f"{int.from_bytes(p['evid'].encode('latin-1'), 'big'):#x},{hit[1] + 8:#x}")
    return int(r["ret"], 16) & 0xFF == 1


def screen_texts(classes=("TEXT", "CLICKABLE_TEXT", "TEXT_BUTTON", "ACTION_BUTTON", "POPUP_BUTTON"), root=None):
    """Весь видимый текст текущего экрана/диалога: [(y, x, класс, текст)], по позиции."""
    out = []
    for b in buttons(list(classes), root):
        if b["abs"] != (0, 0) and b.get("text"):
            out.append((b["abs"][1], b["abs"][0], b["class"][4:-2], b["text"]))
    return sorted(out)


def _template_pvl():
    """Образец списка свойств события (evid/evtg/evfl) — берём у любой кнопки с адресатом."""
    for b in buttons(["ACTION_BUTTON", "TEXT_BUTTON"]):
        for off, props in action_fields(b["addr"], span=0xF0):
            if "evtg" in props and "evid" in props:
                return M.u32(b["addr"] + off)
    raise LookupError("нет образца события")


def make_pvl(props):
    """Чистый список свойств только с заданными ключами {'evid': 'apps', 'evtg': 'scrn'} (FourCC-строки или числа);
    типы узлов берутся у образца. 14.12: send_event копировал ВСЕ свойства кнопки-образца (на профиле — флаг страны с
    dref) → обработчик 'apps' получал чужие данные и падал внутри (ok false)."""
    tpl = _template_pvl()
    data, n = M.u32(tpl + 4), M.u32(tpl + 8) & 0xFFFF
    traits = {}
    for node in struct.unpack(f"<{n}I", M.mem(data, 4 * n)):
        v, tr, k = struct.unpack("<3I", M.mem(node, 12))
        traits[fourcc(k)] = tr
    to_i = lambda x: struct.unpack(">I", x.encode("latin-1"))[0] if isinstance(x, str) else x
    items = [(to_i(v), traits.get(k, traits.get("evfl", traits["evid"])), to_i(k)) for k, v in props.items()]
    base = int(M.get("/alloc", size=64 + 16 * len(items))["addr"], 16)
    nodes = []
    for i, (v, tr, k) in enumerate(items):
        a = base + 64 + 12 * i
        M.write(a, struct.pack("<3I", v, tr, k))
        nodes.append(a)
    M.write(base + 16, struct.pack(f"<{len(nodes)}I", *nodes))
    M.write(base, struct.pack("<4I", PVL_VPTR, base + 16, len(nodes), len(nodes)))
    return base


def send_event(evid, target="scrn", source=None, why=None):
    """Отправить событие с кодом evid адресату ('scrn' — текущий экран, 'this' — источник, и т.п.).
    Так работают пункты боковых меню: код события = id пункта (например 'pkfr' — Pick For Friendly)."""
    ev = make_pvl({"evid": evid, "evtg": target})
    src = source or screen_root()[1]
    r = fire_pvl(ev, src)
    if why:
        import fmapi
        fmapi.log({"type": "action", "text": why, "detail": f"API event {evid} -> {target}"})
    return r


TREE_SELECT = 0x00E81EA0   # TREE_MENU thiscall(узел MENU_ITEM_BASIC, 0, 0): выбрать пункт и отправить событие +0x80


def tree_items(tree):
    """Пункты дерева разделов: выбранный узел (+0x60) лежит в массиве MENU_ITEM_LIST — соседи по массиву.
    (Поиск по куче find_menu_item находит не все пункты.)"""
    sel = M.u32(tree + 0x60)
    if not sel:
        return []
    r = M.scan(hex_=struct.pack("<I", sel).hex(), limit=20)
    refs = [int(x, 16) if isinstance(x, str) else x for x in (r[0] if isinstance(r, tuple) else r)]
    is_item = lambda v: 0x10000 < v < 0xFFFE0000 and M.try_mem(v, 4) and M.rtti(v) == ".?AVMENU_ITEM_BASIC@@"
    for a in refs:
        s_, e_ = a, a
        while is_item(M.u32(s_ - 4)):
            s_ -= 4
        while is_item(M.u32(e_ + 4)):
            e_ += 4
        if e_ > s_:
            return [M.u32(x) for x in range(s_, e_ + 4, 4)]
    return [sel]


def select_section(text, why=None):
    """Открыть раздел бокового меню-дерева (TREE_MENU), например «Player Ratings», «Match Stats», «Information».
    Найдено 14.12.2026: клик по дереву = 0xE82580 → 0xE81EA0(this=TREE_MENU, узел, 0, 0); узлы — сами пункты
    MENU_ITEM_BASIC (props text/sect), выбранный — TREE_MENU+0x60; повторный выбор того же узла ничего не делает.
    Содержимое раздела — таблицы (TABLE), их чтение — отдельно."""
    trees = [o for o in M.objects("TREE_MENU")[0] if M.rtti(o) == ".?AVTREE_MENU@@" and _live_widget(o)]
    hidden = lambda p: isinstance(p.get("hidn"), int) and p.get("hidn") & 0xFF == 1   # скрытые дубли (24.03: «Tactics»)
    hits = [(it, item_props(it)) for t in trees for it in tree_items(t)
            if item_props(it).get("text") == text and not hidden(item_props(it))] or find_menu_item(text)
    if not trees or not hits:
        raise LookupError(f"нет дерева разделов или пункта «{text}»")
    for tree in trees:
        for it, props in hits:
            if M.u32(tree + 0x60) == it:
                return True                      # уже выбран
            M.get("/call", fn=hex(TREE_SELECT), this=hex(tree), args=f"{hex(it)},0,0")
            if M.u32(tree + 0x60) == it:
                if why:
                    import fmapi
                    fmapi.log({"type": "action", "text": why, "detail": f"раздел «{text}» (sect {props.get('sect')})"})
                return True
    return False


def visit(what):
    """Записать, кто открыл экран, → data/screens.jsonl (пользователь 17.12.2026).
    Сводка — auto/screen_audit.py."""
    import json as _j
    import sys as _s
    import time as _t
    f, who = _s._getframe(2), []
    while f and len(who) < 4:
        n = f.f_code.co_filename.replace("\\", "/").rsplit("/", 1)[-1]
        if n != "fmui.py":
            who.append(f"{n[:-3]}.{f.f_code.co_name}")
        f = f.f_back
    try:
        with open(_VISITS, "a", encoding="utf-8") as h:
            h.write(_j.dumps({"at": round(_t.time(), 1), "what": str(what), "who": who}, ensure_ascii=False) + "\n")
    except OSError:
        pass


import os as _os  # noqa: E402
_SAMPLE = _os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "..", "data", "probe", "mvsq_sample.json")
_VISITS = _os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "..", "data", "screens.jsonl")


def open_menu_link(popup_text, item_text, why=None):
    """Пункт верхнего меню с собственным событием (evid LINK → scrn, dref/sect — раздел): отправить PVL пункта (+8).
    Так открываются Manager → Player Search / Scouting / Training и т.п. (choose() с id «NULL» не работает). 14.12."""
    p = [b for b in buttons(["POPUP_BUTTON"]) if b.get("text") == popup_text]
    if not p:
        raise LookupError(f"нет меню {popup_text}")
    it = [x for x in popup_items(p[0]["addr"]) if x[0] == item_text]
    if not it:
        raise LookupError(f"нет пункта {item_text}")
    r = fire_pvl(it[0][2] + 8, p[0]["addr"])
    visit(item_text)
    if why:
        import fmapi
        fmapi.log({"type": "action", "text": why, "detail": f"API меню {popup_text} → {item_text} (событие пункта)"})
    return r


DREF_PERSON = 0x01          # ссылка на объект базы: dref = (тип << 24) | уникальный id; 0x01 персона, 0x09 страна,
                            # 0x19 турнир (14.12, проверено перебором на ссылке «First League»)


def open_link(dref_value, why=None, settle=1.2):
    """Открыть экран объекта базы без мыши: событие LINK любой ссылки-образца с подменённым dref."""
    import time
    src = None
    # образец: сначала текстовые ссылки (как до 14.12 — с ними 'apps' на профиле работает), флаги стран — в последнюю
    # очередь (их событие несёт свойства страны → экран игрока строится «не тот», 'apps' падает)
    cand = sorted(buttons(["TEXT_BUTTON", "CLICKABLE_TEXT", "NATION_BUTTON"]), key=lambda b: "NATION" in b["class"])
    for b in cand:
        for off, p in action_fields(b["addr"], span=0x80):
            if p.get("evid") == "LINK" and p.get("dref"):
                src = (b["addr"], M.u32(b["addr"] + off), p["dref"])
                break
        if src:
            break
    if not src:
        raise LookupError("нет ссылки-образца (LINK c dref) на экране")
    addr, ev, d = src
    nd = clone_pvl(d, {"dref": dref_value})
    r = fire_pvl(clone_pvl(ev, {"dref": nd}), addr)
    time.sleep(settle)
    if why:
        import fmapi
        fmapi.log({"type": "action", "text": why, "detail": f"API ссылка dref {hex(dref_value)}"})
    return r


def shown_uid():
    """Чей профиль открыт: PERSON_SCREEN +0x1260 (PERSON_ACTIONS) +8 → персона таблицы, +0x18 — уникальный id (игроки и персонал)."""
    name, scr = shown_screen()
    if name != "PERSON_SCREEN" or M.u32(scr + 0x1260) != PERSON_ACTIONS_VT:
        return None
    p = M.u32(scr + 0x1260 + 8)
    return M.u32(p + 0x18) if p > 0x10000 else None


def open_person(uid, why=None):
    """Профиль игрока/персонала по уникальному id (игрок +0xEC, персонал +0x110+0x4C). Проверяет, что профиль сменился:
    14.12 без проверки событие 'apps' ушло на чужой экран (профиль сотрудника) и упало внутри игры."""
    import time
    if shown_uid() == uid:
        return None                                # этот профиль уже открыт
    visit(f"профиль {uid}")
    r = open_link((DREF_PERSON << 24) | uid, why, settle=0.3)       # дальше ждём сам профиль
    end = time.time() + 3
    while time.time() < end:
        if shown_uid() == uid:
            return r
        time.sleep(0.1)
    home = [b for b in buttons(["ACTION_BUTTON"]) if b.get("path") and "quick links/home" in b["path"]]
    if home:                                       # тот же заголовок: уйти домой и открыть снова — так видно, что открылся
        press_addr(home[0]["addr"])
        time.sleep(1.5)
        r = open_link((DREF_PERSON << 24) | uid, why)
        if shown_uid() == uid:
            return r
    # 23.12.2026: с 2014 г. десятки срывов «профиль N не открылся (PERSON_SCREEN, uid 309412)» — застревали на профиле нашего менеджера:
    # ссылка-образец там не ведёт на игрока, а «домой» не помогало. Так не ушли предложения свободным Зиу, Смирновсу, Игнятовичу
    # (апрель 2017, усиливали основу на 2–3). Третий заход — со страницы своего состава, где ссылки на игроков точно есть
    try:
        open_menu_link("Manager", "Baranovichi")
        time.sleep(1.5)
        r = open_link((DREF_PERSON << 24) | uid, why)
        end = time.time() + 3
        while time.time() < end:
            if shown_uid() == uid:
                return r
            time.sleep(0.1)
    except Exception:
        pass
    # 23.12.2008: 13 срывов за декабрь «на экране TEAM_SCREEN, uid None»; 23.12 поверх висел OK_DIALOG («only selected ten outfield players»)
    # и ссылок на экране не было вовсе. Верхнее окно и его текст — в сообщение, чтобы видеть, что держит экран
    try:
        root = screen_root()
        top = f"; поверх {root[0]}: {next((t[3][:90] for t in screen_texts(('TEXT',))), '')}" if root and root[0] != shown_screen()[0] else ""
    except Exception:
        top = ""
    raise RuntimeError(f"профиль {uid} не открылся (на экране {shown_screen()[0]}, uid {shown_uid()}{top})")
