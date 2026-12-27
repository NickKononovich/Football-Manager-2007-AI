"""Тактика через API: установки команды (Team Instructions) в сессии правки тактики матча — без кликов.

  python -I tactics.py show                  — текущие установки команды из сессии
  python -I tactics.py set mentality=20 tempo=15 ...   — записать и применить (Back To Match → keep changes → Yes)
  python -I tactics.py attacking             — стиль пользователя
  python -I tactics.py map                   — сверка порядка полей: разные значения → чтение ползунков панели → откат
Нужен экран тактики матча (до матча, в перерыве или по ходу) с TACTIC_PANEL.

Найдено 14.12.2026 (уточнено 29.04 — см. set_team): сессия [TACTIC_PANEL+0x70]; Mentality = +0x5ED (Normal 11, Attacking 20 — проверено отладочным
сдвигом ползунка и probe_session diff). 9 байтов +0x5EC..+0x5F4 — ползунки Team Instructions; порядок FIELDS —
ГИПОТЕЗА (кроме mentality), подтверждается `map`. Шкала 1..20.
"""
import struct
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "fmhook"))
sys.path.insert(0, str(HERE))
import fmapi  # noqa: E402
import fmmem as M  # noqa: E402
import fmui as U  # noqa: E402

BASE = 0x5EC
# Порядок байтов сессии (по 0x70B290, проверено 29.04): id ползунка панели → байт
FIELDS = {0: "creative_freedom", 1: "mentality", 2: "closing_down", 3: "defensive_line", 4: "tempo",
          5: "width", 6: "passing_style", 7: "time_wasting", 8: "mprr"}
# defensive_line: ползунок хранит −N → «выше линия» = МЕНЬШЕ N (проверено 03.05: 2 = «Push Up», 7 и 11 = «Normal»).
# Подписи 03.05: mentality 18 Attacking, creative_freedom 16 Much, tempo 16 Quick, width 16 Wide, closing_down 15 Often,
# time_wasting 1 Rarely. Ползунок не перерисовывается после записи — подписи видны при новом открытии панели.
ATTACKING = {"mentality": 18, "creative_freedom": 16, "passing_style": 12, "tempo": 16, "width": 16,
             "closing_down": 15, "time_wasting": 1, "defensive_line": 4}


# Флажки панели (id → кэш в панели, пара битов в сессии+0x5E0: младший = выкл, старший = вкл). Состояние флажка —
# u32 CHECK_BOX+0xF0 (1 = отмечен; свойство 'slct' читает его, 0xE76360). Из 0x70B290; ctup/ctut — гипотеза имён.
ATTACKING_FLAGS = {"play_offside": True, "counter_attack": False}   # высокая линия (Push Up) + ловушка офсайда
FLAGS = {"tight_marking": (0xA0, 0x4000), "use_playmaker": (0xA4, 0x400000), "use_target_man": (0xA8, 0x1000000),
         "play_offside": (0xAC, 0x40000), "counter_attack": (0xB0, 0x100000)}


def flags():
    """Флажки из сессии: пара битов (выкл, вкл)."""
    v = M.u32(session() + 0x5E0)
    return {n: (True if v & (bit << 1) else False if v & bit else None) for n, (_, bit) in FLAGS.items()}


def set_flags(values, why="Тактика: флажки", apply=True):
    s = session()
    pn = _panel()
    _cache_ready(pn, [FLAGS[n][0] for n in values])
    for name, on in values.items():
        w = M.u32(pn + FLAGS[name][0])
        M.write(w + 0xF0, struct.pack("<I", 1 if on else 0))
    _panel_apply(pn)
    got = flags()
    bad = {n: (v, got[n]) for n, v in values.items() if got[n] != bool(v)}
    fmapi.log({"type": "alert" if bad else "decision", "text": why if not bad else "Тактика: флажки не встали",
               "detail": ", ".join(f"{k}={v}" for k, v in values.items()) + (f" | расхождение {bad}" if bad else "")})
    if apply and not bad:
        apply_changes()
    return got


def in_match_plan(goals_for, goals_against, minute, strength_diff=0.0, base=None):
    """strength_diff — разница CA наш XI − соперник, % (opponent.plan diff["ca"])."""
    """Правило без ИИ: поправки по ходу матча от счёта и минуты — ОТНОСИТЕЛЬНО базы матча (план под соперника,
    engine/opponent.py), а не абсолютные 19–20. 15.12 (diagnose): самый слабый состав лиги с настроем 20 при 0:1
    пропускал второй — рисковать «ва-банк» только в концовке. Возвращает {установка: значение} или {}."""
    b = {**ATTACKING, **(base or {})}
    m, t = b["mentality"], b["tempo"]
    diff = goals_for - goals_against
    plan = {}
    if diff < 0 and minute >= 75:                      # проигрываем в концовке — ва-банк
        plan = {"mentality": min(20, m + 6), "tempo": min(19, t + 4), "closing_down": 17, "defensive_line": 3}
    elif diff < 0 and minute >= 55:
        plan = {"mentality": min(18, m + 3), "tempo": min(18, t + 2)}
    elif diff < 0:
        plan = {"mentality": min(16, m + 1)}
    elif diff == 0 and minute >= 75:
        plan = {"mentality": min(17, m + 3), "tempo": min(17, t + 2)}
    elif diff == 1 and minute >= 75:                   # удержать минимальное преимущество
        plan = {"mentality": min(m, 9), "tempo": min(t, 10), "time_wasting": 15, "defensive_line": 9}
    elif diff == 1 and minute >= 55 and strength_diff <= -5:    # 15.12: соперник сильнее по CA (≥5%) — держать сразу
        plan = {"mentality": min(m, 9), "defensive_line": 9, "closing_down": 11}
    elif diff == 1 and minute >= 65:                             # равные/слабее — держать с 65'
        plan = {"mentality": min(m, 10), "defensive_line": 8}
    elif diff >= 2 and minute >= 65:                   # уверенно — беречь силы, мяч у себя
        plan = {"mentality": min(m, 10), "tempo": min(t, 11), "closing_down": 11, "time_wasting": 12}
    return {k: v for k, v in plan.items() if b.get(k) != v}


def verify_labels():
    """Отладка: подписи справа от ползунков открытой панели (Normal/Attacking/Deep/Push Up…) → смысл шкал."""
    pn = _panel()
    out = {}
    texts = [t for t in U.screen_texts(("TEXT",)) if t[1] > 880]
    for name, off in PANEL_SLIDERS.items():
        w = M.u32(pn + off)
        if w in (0, 0xFFFFFFFF):
            continue
        y = U.widget_info(w)["pos"][1]
        out[name] = (struct.unpack("<i", M.mem(w + 0xBC, 4))[0], [t[3] for t in texts if abs(t[0] - y) <= 4])
    return out

# TEAM_INSTRUCTIONS_PANEL: кэш указателей ползунков (заполняется 0x70B290) и id
PANEL_SLIDERS = {"mentality": 0x78, "creative_freedom": 0x7C, "passing_style": 0x80, "tempo": 0x84, "width": 0x88,
                 "closing_down": 0x8C, "defensive_line": 0x90, "time_wasting": 0xBC}
NEGATED = {"defensive_line"}       # у ползунка обратная шкала: значение −N
PANEL_APPLY = 0x0070B290           # TEAM_INSTRUCTIONS_PANEL fastcall(this): ползунки → TEAM_INSTRUCTIONS → сессия


SHOW_TAB = 0x00704AE0    # TACTIC_PANEL thiscall(FourCC): вкладка справа на экране тактики (вместо меню «Instructions»)
TABS = {"positions": None, "team": "tetb", "player": "pltb", "captains": "cptb", "playmakers": "plmt",
        "target_men": "tmtb", "penalty": "pktb", "corners": "cktb", "throw_ins": "titb"}


def show_tab(name="team"):
    """Открыть вкладку меню «Instructions» без клика: 0x704AE0(this=TACTIC_PANEL, FourCC пункта)."""
    pan = U.widgets("TACTIC_PANEL")
    if not pan:
        raise RuntimeError("нет TACTIC_PANEL")
    code = struct.unpack(">I", TABS[name].encode("latin-1"))[0] if TABS[name] else 0x4E4F4E45   # 'NONE' — расстановка
    M.get("/call", fn=hex(SHOW_TAB), this=hex(pan[0]), args=hex(code))
    time.sleep(1)


def session(wait=0):
    t0 = time.time()
    while True:
        pan = U.widgets("TACTIC_PANEL")
        if (pan and M.u32(pan[0] + 0x70)) or time.time() - t0 >= wait:
            break
        time.sleep(0.3)
    s = M.u32(pan[0] + 0x70) if pan else 0
    if not s:
        raise RuntimeError("нет сессии тактики — нужен экран тактики матча")
    return s


def show():
    s = session()
    raw = M.mem(s + BASE, 9)
    return {FIELDS[i]: raw[i] for i in range(9)}


# Указания против игроков соперника (30.09): 0x69F470(сессия, запись) — запись 0x12 байт: два vptr, +8 место в заявке соперника 0..22, +0xA флаги.
# Проверяет [сессия +0xFA0 + место*0x68] (игрок есть) и кладёт в TACTICS (сессия +0x100) +0x492; уходит в матч вместе с «Back To Match».
# 18.10: у нашей сессии ([TACTIC_PANEL+0x70]) TACTICS лежит на +0x168 (ползунки 0x168+0x484 = 0x5EC), а 0x69F470 ждёт его на +0x100 → this =
# сессия + 0x68. Раньше передавали саму сессию: исключение в игре («Bad Request»), указания не вставали.
OPP_SET, OPP_VT = 0x69F470, (0x12C7E84, 0x12C7E78)
OPP_SHIFT, OPP_ARRAY, OPP_ARRAY_VT = 0x68, 0x168 + 0x492, 0x1319BF4
OPP = {"mark_never": 1, "mark_always": 2, "close_never": 4, "close_always": 8, "tackle_normal": 0x10, "tackle_easy": 0x20, "tackle_hard": 0x40,
       "foot_left": 0x80, "foot_right": 0x100, "foot_weak": 0x200}


def opposition():
    """Действующие указания сессии: {место: флаги}."""
    a = session() + OPP_ARRAY
    n, data = M.mem(a + 8, 1)[0], M.u32(a + 4)
    out = {}
    for i in range(n if n < 24 else 0):
        e = M.u32(data + 4 * i)
        if e:
            out[M.mem(e + 8, 1)[0]] = struct.unpack("<I", M.mem(e + 0xA, 4))[0]
    return out


def set_opposition(orders):
    """orders: {место в заявке соперника: флаги}. Экран тактики должен быть открыт. → что встало."""
    s = session()
    if M.u32(s + OPP_ARRAY) != OPP_ARRAY_VT:          # не тот адрес — лучше отказаться, чем писать в чужую память
        raise RuntimeError(f"массив указаний не на месте: {M.u32(s + OPP_ARRAY):#x}")
    for idx, flags in orders.items():
        if not 0 <= idx < 23 or not M.u32(s + OPP_SHIFT + 0xFA0 + idx * 0x68):
            continue
        buf = int(M.get("/alloc", size=32)["addr"], 16)
        M.write(buf, struct.pack("<2IbbII", *OPP_VT, idx, 0, flags, 0)[:18])
        M.get("/call", fn=hex(OPP_SET), this=hex(s + OPP_SHIFT), args=hex(buf))
    return opposition()


# Личные указания (13.06.2007): TACTICS (сессия +0x168) +0x3A + место*0x62 — PLAYER_TACTICS (0x9FB6E0); +0x42 — 64 бита инструкций, те же, что в файле .tac.
# Наша заявка: сессия +0x6B0 + номер*0x68 — указатель на игрока, там же +0x2E — место на поле (0..10; на скамейке больше).
SLOT0, SLOT_SIZE, SLOT_BITS, ROWS, ROW_SIZE, ROW_SLOT = 0x168 + 0x3A, 0x62, 0x42, 0x6B0, 0x68, 0x2E
RU_INS = {"forward_runs": "рывки вперёд", "run_with_ball": "ведение", "through_balls": "пас вразрез", "long_shots": "дальние удары", "cross_ball": "навесы",
          "cross_from": "навес", "hold_up_ball": "держит мяч"}


def on_slots(team):
    """{место на поле: указатель игрока} из открытой тактики; team — указатели игроков клуба."""
    s = session()
    who = {}
    for p in team:
        who[p], who[p + 0xD4] = p, p
    out = {}
    for k in range(23):
        row = M.mem(s + ROWS + k * ROW_SIZE, ROW_SIZE)
        p, slot = struct.unpack_from("<I", row, 0)[0], row[ROW_SLOT]
        if p in who and slot < 11:
            out[slot] = who[p]
    return out


STYLE_FIELDS = {1: {"cross_ball", "cross_from", "long_shots"}, 2: {"cross_ball", "cross_from", "long_shots"},
                5: {"cross_ball", "cross_from", "long_shots"}, 6: {"cross_ball", "cross_from", "long_shots"},
                7: {"forward_runs", "through_balls"}, 8: {"forward_runs", "through_balls"},
                9: {"forward_runs", "run_with_ball"}, 10: {"forward_runs", "run_with_ball"}}      # их держит манера (engine/play_style)


def set_roles(players, style, keep_back=(), like=None, styled=False):
    """Роли под тех, кто сейчас на поле: {место: игрок (attrs, hidden, name)}. style — attack / balanced / defence / counter; keep_back — места, которым рывки
    вперёд не возвращаем (прикрываем край). Правила — engine/tac_build.instructions. → [(игрок, что, было, стало)]."""
    sys.path.insert(0, str(HERE.parent / "engine"))
    import tac_build as B
    import tac_file as F
    s, log = session(), []
    rev = {1: 0, 2: 1, 4: 2}
    for slot, p in sorted(players.items()):
        if not 1 <= slot <= 10:
            continue
        at = s + SLOT0 + slot * SLOT_SIZE + SLOT_BITS
        was = bits = struct.unpack("<Q", M.mem(at, 8))[0]
        if any((was >> sh & 7) not in rev for sh, _ in F.FIELDS.values()):        # не похоже на инструкции — не тот адрес, ничего не пишем
            raise RuntimeError(f"место {slot}: биты {was:016x} не разобраны")
        ins, hold, _ = B.instructions((like or {}).get(slot, slot), p, style)      # like: место играет не свою роль (5-4-1: вместо нападающего защитник)
        for k, v in ins.items():
            sh, names = F.FIELDS[k]
            old = names[rev[was >> sh & 7]]
            if old == v or (k == "forward_runs" and slot in keep_back):
                continue
            if styled and k in STYLE_FIELDS.get(slot, ()):      # 18.12.2026, пользователь — роли ставили
                continue                                         # навесы «часто», манера тут же «иногда», и так после каждой замены
            bits = bits & ~(7 << sh) | B.CODE[v] << sh
            log.append((p["name"], RU_INS[k], old, v))
        if hold is not None and bool(bits & B.HOLD_ON) != hold and not (styled and slot in (9, 10)):      # «держать мяч» у нападающих — тоже манера
            bits = bits & ~(B.HOLD_ON | B.HOLD_OFF) | (B.HOLD_ON if hold else B.HOLD_OFF)
            log.append((p["name"], RU_INS["hold_up_ball"], "нет" if hold else "да", "да" if hold else "нет"))
        if bits != was:
            M.write(at, struct.pack("<Q", bits))
            if struct.unpack("<Q", M.mem(at, 8))[0] != bits:
                raise RuntimeError(f"место {slot}: запись не встала")
    return log


SLOT_OWN = 0x52              # личные ползунки места: творчество, настрой, пас, прессинг, отбор (−11 — «как у команды»)
SUPPLY_POPUP, FOCUS_POPUP = 0xC4, 0x98        # кэш списков панели Team Instructions (0x70B290): «mtms» — подача на таргетмена, «mfps» — куда играть


def _pick(pn, off, iid):
    """Выбрать пункт списка панели по id."""
    w = M.u32(pn + off)
    text = next(t for t, i, _ in U.popup_items(w) if i == iid)
    U.choose(w, text)
    time.sleep(0.15)


def set_style(on, st, base_pass=None, like=None):
    """Манера игры (engine/play_style.choose) на открытом экране тактики: флажок таргетмена, подача на него, куда играть, длина паса, навесы и указания нападающих.
    Команду — через панель (прямая запись не держится), личные указания — в сессию. → ([что изменилось], [что не встало])"""
    sys.path.insert(0, str(HERE.parent / "engine"))
    import play_style as P
    import tac_build as B
    import tac_file as F
    s, log, bad = session(wait=5), [], []
    want = P.flags(M.u32(s + 0x5E0), st)
    if M.u32(s + 0x5E0) != want:
        pn = _panel()
        _cache_ready(pn, [FLAGS["use_target_man"][0], SUPPLY_POPUP, FOCUS_POPUP])
        M.write(M.u32(pn + FLAGS["use_target_man"][0]) + 0xF0, struct.pack("<I", int(st["use"])))
        _pick(pn, SUPPLY_POPUP, P.SUPPLY[st["supply"]])
        _pick(pn, FOCUS_POPUP, P.FOCUS[st["focus"]])
        _panel_apply(pn, lambda: M.u32(s + 0x5E0) == want, 6)
        now = M.u32(s + 0x5E0)
        log.append(f"таргетмен {'да' if st['use'] else 'нет'}, подача {st['supply']}, игра {st['focus']}")
        if now != want:
            bad.append(f"флажки {now:08x}, ждали {want:08x}")
    if base_pass:
        idx = {v: k for k, v in FIELDS.items()}["passing_style"]
        val = max(1, min(20, base_pass + st["passing"]))
        if M.mem(s + BASE + idx, 1)[0] != val:
            set_team({"passing_style": val}, why=f"Манера «{st['name']}»: пас {val}", apply=False)
    gk = s + SLOT0 + SLOT_OWN + F.SLIDERS_P.index("passing_style")      # место 0 — вратарь
    own, val = struct.unpack("<b", M.mem(gk, 1))[0], P.keeper_pass(on[0], st) if 0 in on else -11
    if own != val and (own == -11 or 1 <= own <= 20):
        M.write(gk, struct.pack("<b", val))
        log.append(f"вратарь пас {'командный' if own == -11 else own}→{val}")
    elif own != val:
        bad.append(f"ползунок вратаря не разобран: {own}")
    for slot, p in on.items():
        if not 1 <= slot <= 10:
            continue
        at = s + SLOT0 + slot * SLOT_SIZE + SLOT_BITS
        was = bits = struct.unpack("<Q", M.mem(at, 8))[0]
        role = (like or {}).get(slot, slot)
        ins, hold = P.orders(role, p, st, slot)
        for k, v in ins.items():
            sh = F.FIELDS[k][0]
            bits = bits & ~(7 << sh) | B.CODE[v] << sh
        if role in (1, 2, 5, 6):
            bits = bits & ~P.MASK_AIM | 1 << P.AIM[st["aim"]]
        if hold is not None:
            bits = bits & ~(B.HOLD_ON | B.HOLD_OFF) | (B.HOLD_ON if hold else B.HOLD_OFF)
        if bits != was:
            M.write(at, struct.pack("<Q", bits))
            log.append(p["name"].split()[-1])
            if struct.unpack("<Q", M.mem(at, 8))[0] != bits:
                bad.append(f"место {slot}")
    uid = lambda p: struct.unpack("<i", M.mem(p["ptr"] + 0xEC, 4))[0]
    if st["target"] in on:
        ids = [uid(on[st["target"]])] + [uid(p) for x, p in on.items() if (like or {}).get(x, x) in (9, 10) and x != st["target"]]
        bad += [f"список {k}" for k in write_lists({9: ids}) or ()]
    return log, bad


SLOT_PLACES, TAKERS, LIST_IN, LIST_OUT = 0x4A, 0xCC, 0x9FE4D0, 0xA00820


def lists(at=None):
    """Списки исполнителей: {номер: [id игроков]}. at — TACTIC_ROLES (10 массивов по 12 байт с +8); без него — открытая тактика (сессия +0xCC).
    У команды вне экрана: выбор состава 0x84EAE0(команда, −1) + 0x64."""
    at, out = at or session() + TAKERS, {}
    for k in range(10):
        _, p, n = struct.unpack("<IIh", M.mem(at + 8 + 12 * k, 10))
        out[k] = [M.u32(p + 4 * i) for i in range(n)] if 0 < n < 40 else []
    return out


def write_lists(want, at=None, skip=()):
    """Заполнить списки: want — {номер: [id]}. Возвращает номера, которые не встали."""
    at = at or session() + TAKERS
    have = lists(at)
    for k, ids in want.items():
        if k in skip or not ids or have[k] == ids:
            continue
        for i in have[k]:
            M.safe_call(LIST_OUT, at, [k, i])
        for i in ids:
            M.safe_call(LIST_IN, at, [k, 0xFFFFFFFF, i, 1])
    now = lists(at)
    return [k for k, ids in want.items() if ids and k not in skip and now[k] != ids]


def set_places(on, spare=(), captain=True, real=None):
    """Стандарты под тех, кто на поле (engine/set_pieces.py): кто бьёт и кто где стоит. → (списки, [(игрок, что, было, стало)])."""
    sys.path.insert(0, str(HERE.parent / "engine"))
    import set_pieces as S
    s, log = session(), []
    want = S.takers(on, spare)
    bad = write_lists({k: [M.u32(p["ptr"] + 0xEC) for p in v] for k, v in want.items()}, skip=() if captain else (7,))
    if bad:
        raise RuntimeError(f"списки не встали: {[S.LISTS[k] for k in bad]}")
    for slot, place in S.places(on, want).items():
        at = s + SLOT0 + (real or {}).get(slot, slot) * SLOT_SIZE + SLOT_PLACES      # real — чей блок, если играет на чужом месте
        was = struct.unpack("<Q", M.mem(at, 8))[0]
        if not S.valid(was):
            raise RuntimeError(f"место {slot}: стандарты {was:016x} не разобраны")
        bits = S.encode(was, place)
        if bits != was:
            old = S.decode(was)
            M.write(at, struct.pack("<Q", bits))
            log += [(on[slot]["name"], S.RU[g], old[g], n) for g, n in place.items() if old[g] != n]
    return want, log


# Личный разговор (17.12.2026): строка заявки сессии +0x6A8 + k*0x68, +0x58 — выбранные фразы (0x8000 — «как всей команде»); 0x6998C0(k, фраза, 0) ставит свою
TALK_SET, TALK_CAN, TALK_AT = 0x6998C0, 0x69D3A0, 0x58
TALK = {"зол": 0x10000, "разочарован": 0x20000, "верю в тебя": 0x40000, "доволен": 0x80000, "в восторге": 0x100000}


def talk_players(want):
    """Сказать игрокам лично: want — {указатель игрока: слово из TALK}. Вызывать после общих слов, до Confirm. → {указатель: встало}."""
    s, got = session(), {}
    who = {}
    for p in want:
        who[p], who[p + 0xD4] = p, p
    for k in range(23):
        ptr = who.get(M.u32(s + ROWS + k * ROW_SIZE))
        if ptr is None or not M.safe_call(TALK_CAN, s, [k]) & 0xFF:
            continue
        bit = TALK[want[ptr]]
        M.get("/call", fn=hex(TALK_SET), this=hex(s), args=f"{k},{bit},0")           # ret 0xC — три аргумента (сверено по коду)
        got[ptr] = bool(M.u32(s + ROWS - 8 + k * ROW_SIZE + TALK_AT) & bit)
    return got


EASY, HOW_TACKLE = 1 << 30, (1 << 29, 1 << 30, 1 << 31, 1 << 32)          # отбор игрока: как у команды, аккуратно, обычно, жёстко (0x9FC780)


def set_easy(slots):
    """Аккуратный отбор тем, у кого жёлтая; кто вышел вместо такого игрока — снова «как у команды». slots — места 1..10. → места, где поменяли."""
    s, out = session(), []
    for slot in range(1, 11):
        at = s + SLOT0 + slot * SLOT_SIZE + SLOT_BITS
        was = struct.unpack("<Q", M.mem(at, 8))[0]
        if sum(bool(was & b) for b in HOW_TACKLE) != 1:
            raise RuntimeError(f"место {slot}: отбор {was:016x} не разобран")
        if (slot in slots) == bool(was & EASY):
            continue
        M.write(at, struct.pack("<Q", was & ~sum(HOW_TACKLE) | (EASY if slot in slots else HOW_TACKLE[0])))
        out.append(slot)
    return out


def apply_changes():
    """Back To Match → «You have made tactical changes… keep these changes» → Yes."""
    import match as MA
    U.press_addr(MA._button_ev("CONT", "Back To Match"), None, "Back To Match (тактика)")
    time.sleep(2)
    if "YES_NO_DIALOG" in U.current_dialogs():
        y = [b for b in U.buttons(["ACTION_BUTTON"]) if b.get("text") == "Yes" and U.action_fields(b["addr"], span=0xF0)]
        U.press_addr(y[0]["addr"], None, "Yes: сохранить тактику") if y else M.get("/key", vk="0x0D")
        time.sleep(2)


def _panel():
    """Панель установок ТЕКУЩЕЙ сессии (+0x70 = сессия): в памяти бывают старые панели прошлых экранов (06.05: кэш −1)."""
    ses = session()
    p = [o for o in M.objects("TEAM_INSTRUCTIONS_PANEL")[0]
         if M.rtti(o) == ".?AVTEAM_INSTRUCTIONS_PANEL@@" and M.u32(o + 0x70) == ses]
    if not p:
        raise RuntimeError("нет TEAM_INSTRUCTIONS_PANEL текущей сессии — нужен экран тактики матча")
    return p[0]


def _cache_ready(pn, offs, wait=6):
    t0 = time.time()
    ready = lambda: all(M.u32(pn + o) not in (0, 0xFFFFFFFF) for o in offs)
    while not ready():
        if time.time() - t0 > wait:
            raise RuntimeError(f"кэш ползунков панели не заполнился: {[hex(M.u32(pn + o)) for o in offs]}")
        _panel_apply(pn, ready)


def _panel_apply(pn, done=None, limit=16):
    """Применить ползунки. 12.08.2006: ответа хука ждали все 15 с каждый раз (6 раз из 6), хотя значения встают сразу → ждём сами значения."""
    try:
        M.get("/call", fn=hex(PANEL_APPLY), this=hex(pn), wait="400")
    except Exception:
        pass                                  # хук отвечает «main thread timeout», а вызов всё равно выполняется
    t0 = time.time()
    while time.time() - t0 < (limit if done else 1):
        if done and done():
            time.sleep(0.2)
            return True
        time.sleep(0.1)
    return False


def set_team(values, why="Тактика", apply=True):
    """Установки команды так же, как ползунки панели Team Instructions: значение в ползунок (+0xBC) → 0x70B290.
    Прямая запись в сессию не держится — игра переписывает её из ползунков. Проверено 29.04: менталитет 18 →
    сессия → Back To Match → TEAM_TACTICS +0x11 = 18."""
    s = session()
    pn = _panel()
    _cache_ready(pn, [PANEL_SLIDERS[n] for n in values])   # вызов 0x70B290 находит ползунки и заполняет кэш
    for name, val in values.items():
        val = max(1, min(20, int(val)))
        w = M.u32(pn + PANEL_SLIDERS[name])
        M.write(w + 0xBC, struct.pack("<i", -val if name in NEGATED else val))
    idx = {v: k for k, v in FIELDS.items()}
    _panel_apply(pn, lambda: all(M.mem(s + BASE + idx[n], 1)[0] == max(1, min(20, int(v))) for n, v in values.items()))
    got = {n: M.mem(s + BASE + idx[n], 1)[0] for n in values}
    bad = {n: (v, got[n]) for n, v in values.items() if got[n] != max(1, min(20, int(v)))}
    if bad:
        fmapi.log({"type": "alert", "text": "Тактика: установки не встали", "detail": str(bad)})
    fmapi.decision(why, "установки команды (1..20): " + ", ".join(f"{k}={v}" for k, v in values.items()),
                   inputs={k: v for k, v in values.items()}, status="executed" if not bad else "failed")
    if apply:
        apply_changes()


def map_fields():
    """Сверка: записать 2,4,..18 в 9 байтов, прочитать ползунки открытой панели установок команды (по строкам), откатить."""
    s = session()
    old = M.mem(s + BASE, 9)
    M.write(s + BASE, bytes(range(2, 20, 2)))
    U.select_section("Tactics")
    time.sleep(1.5)
    show_tab("team")
    pans = [o for o in M.objects("TEAM_INSTRUCTIONS_PANEL")[0]
            if M.rtti(o) == ".?AVTEAM_INSTRUCTIONS_PANEL@@" and U.widget_info(o)["pos"] != (0, 0)]
    rows = []
    for pn in pans:
        sl = [o for o in M.objects("SLIDER_HORIZONTAL")[0] if M.rtti(o) == ".?AVSLIDER_HORIZONTAL@@" and pn in U.ancestors(o)]
        rows = sorted((U.widget_info(o)["abs"][1] if "abs" in U.widget_info(o) else U.widget_info(o)["pos"][1],
                       M.u32(o + 0xBC)) for o in sl)
    M.write(s + BASE, old)
    return rows


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    cmd = sys.argv[1] if len(sys.argv) > 1 else "show"
    if cmd == "show":
        print(show())
    elif cmd == "set":
        set_team({a.split("=")[0]: a.split("=")[1] for a in sys.argv[2:]}, why="Тактика (вручную через API)")
    elif cmd == "attacking":
        set_team(ATTACKING, why="Тактика: открытый атакующий футбол (стиль пользователя)")
    elif cmd == "tab":
        show_tab(sys.argv[2] if len(sys.argv) > 2 else "team")
    elif cmd == "map":
        print(map_fields())
