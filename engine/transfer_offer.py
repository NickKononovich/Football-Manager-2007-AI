"""Трансферное предложение игроку другого клуба — штатно через API (14.12–15.12).

Профиль цели → пункт бокового меню «Make An Offer» (evid 'aptb') → TRANSFER_OFFER_SCREEN (обработчик 0x587A30).
Сумма — событие 'chch' со свойством 'valu' (£), прямой вызов обработчика; проверка — строка «… value of transfer is $X» (£·1.9, округл.).
Отправка — пункт меню «Make Offer» {evid 'fini', trde 5}. По умолчанию send=False: только подготовка и сверка, затем уход.
CLI: python -I transfer_offer.py <uid> <сумма £> [--send]
"""
import re, struct, sys, time
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "fmhook"), str(HERE.parent)]
import fmapi
import fmmem as M
import fmui as U

HANDLER, MODE_OFF = 0x587A30, 0x1270   # [+0x1270] = тип предложения (ttyc), 1 = Transfer
GBP_TO_USD = 1.9


def _screen():
    sc, o = U.screen_root()
    return o if sc == "TRANSFER_OFFER_SCREEN" else None


def texts():
    return [t[3] for t in U.screen_texts(("TEXT",)) if len(t[3]) > 3]


def offer(uid, fee_gbp, send=False, why=""):
    U.open_person(uid)
    time.sleep(1.2)
    name = (texts() or ["?"])[0]
    U.press_menu_item("Make An Offer", why=f"Трансфер: открыть предложение ({name})")
    time.sleep(2)
    o = _screen()
    if not o:
        return {"error": "экран предложения не открылся", "screens": U.current_screens()[:3]}
    ev = int.from_bytes(b"chch", "big")     # 15.12: для типа «Transfer» сумма — ветка 'chch' (проверено по тексту экрана)
    M.get("/call", fn=hex(HANDLER), this=hex(o), args=f"{ev:#x},{U.make_pvl({'valu': int(fee_gbp)}):#x}")
    time.sleep(0.8)
    tx = texts()
    line = next((t for t in tx if "value of transfer is" in t), "")
    m = re.search(r"\$([\d,]+)", line)
    shown = int(m.group(1).replace(",", "")) if m else None
    want = fee_gbp * GBP_TO_USD
    ok = shown is not None and abs(shown - want) <= max(1000, 0.15 * want)     # экран округляет (до тысяч)
    valued = next((t for t in tx if "valued at" in t), "")
    res = {"name": name, "type": M.mem(o + MODE_OFF, 1)[0], "fee_gbp": fee_gbp, "shown_usd": shown, "ok": ok,
           "line": line.strip(), "valued": valued.strip()[:200], "sent": False}
    if send and ok:
        U.press_menu_item("Make Offer", why=f"Трансфер: предложение {name} £{fee_gbp}. {why}")
        time.sleep(2)
        res.update({"sent": True, "after_screens": U.current_screens()[:2], "dialogs": U.current_dialogs()})
        fmapi.log({"type": "decision", "text": f"Трансферное предложение: {name} £{fee_gbp}", "detail": why})
    else:
        U.open_menu_link("Manager", "Scouting")          # уйти без подтверждения
        time.sleep(1)
    return res


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    print(offer(int(sys.argv[1]), int(sys.argv[2]), send="--send" in sys.argv))
