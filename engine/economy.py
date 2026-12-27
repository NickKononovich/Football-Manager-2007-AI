"""Экономика страны (NATION +0xE4: 1 богатая, 2 средняя, 3 бедная). Правило пользователя (24.12.2026), одно для всех стран: рейтинг 8 — страна
средняя, 16 — богатая (STEPS). Достигнутое остаётся навсегда, даже если рейтинг потом упадёт ().
Сама игра это поле не меняет (записи не найдено), а от него зависят:
  согласие игроков (0x9960F0): из более богатой страны в более бедную под контрактом не идут — жёсткий отказ;
  доля ТВ Лиги чемпионов (0xCBD240): не богатым — половина;
  цена стадиона (0x765DD0) и содержание баз (honest.monthly) — делятся на это число.
Почему 16: в базе все страны с рейтингом 16+ уже богатые, Россия, Украина, Румыния, Бразилия — 14–15 и средние.
Почему 8: слово пользователя; в день включения (июнь 2014) поднимаются Нигерия, Кот-д'Ивуар и Гана (рейтинг 8, были бедные).
Кого и когда подняли — data/economy.json: по нему богатство держится, даже если сейв его не сохранит. Откат сейва раньше этого дня снимает запись.
  python economy.py          — показать, что изменилось бы; ничего не пишет"""
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "fmhook"), str(HERE.parent / "auto")]
import fmmem as M  # noqa: E402

ECONOMY, RATING = 0xE4, 0xE7
STEPS = ((16, 1), (8, 2))                              # (с какого рейтинга, какой экономике быть не хуже); меньше число — богаче
BOOK = HERE.parent / "data" / "economy.json"          # {страна: [{"date", "was", "to"}]} — подняли мы, по порядку


def level(rating, now, lifts=()):
    """Какой экономике быть: rating — рейтинг, now — сейчас, lifts — что уже поднимали. Вниз не бывает никогда."""
    return min([now] + [k for r, k in STEPS if rating >= r] + [x["to"] for x in lifts])


def _nations():
    import league_rating as L
    L.nations()                                        # заполняет список стран
    for o in L._NAT["all"]:
        if M.rtti(o) == ".?AVNATION@@":
            name = M.fm_string(o + 0x20)
            now, rating = M.mem(o + ECONOMY, 1)[0], M.mem(o + RATING, 1)[0]
            if name and now in (1, 2, 3) and 1 <= rating <= 20:
                yield o, name, now, rating


def _today():
    import export_state as E
    return E.fm_date_to_iso(M.u32(E.CURRENT_DATE))


def apply(write=True):
    """Привести экономику стран к правилу. → [«страна: было→стало (рейтинг)»]. Повторный вызов ничего не меняет."""
    today = _today()
    was_book = json.load(open(BOOK, encoding="utf-8")) if BOOK.exists() else {}
    book = {n: [x for x in v if x["date"] <= today] for n, v in was_book.items()}       # откат на сейв до подъёма
    book = {n: v for n, v in book.items() if v}
    out = []
    for o, name, now, rating in _nations():
        new = level(rating, now, book.get(name, ()))
        if new == now:
            continue
        if all(x["to"] > new for x in book.get(name, ())):
            book.setdefault(name, []).append({"date": today, "was": now, "to": new})
        if write:
            M.write(o + ECONOMY, bytes([new]))
        out.append(f"{name}: {now}→{new} (рейтинг {rating})")
    if write and book != was_book:
        __import__("safe_json").dump(book, BOOK)
    if write and out:
        import fmapi
        fmapi.log({"type": "decision", "text": "Экономика стран: " + ", ".join(out)[:180],
                   "detail": "правило: с рейтинга 8 страна навсегда средняя, с 16 — богатая; " + "; ".join(out)})
    return out


def home():
    """Экономика Беларуси сейчас: на неё делятся стройка и содержание."""
    try:
        import export_state as E
        k = M.mem(M.u32(E.find_club("FC Baranovichi") + 0xDC) + ECONOMY, 1)[0]
        return k if k in (1, 2, 3) else 2
    except Exception:
        return 2


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    M.attach()
    print("изменилось бы:", apply(write=False) or "ничего", "| Беларусь:", home())
