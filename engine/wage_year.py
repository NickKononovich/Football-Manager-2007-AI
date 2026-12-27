"""Годовой бюджет зарплат: игра считает его раз в год, 13–14 февраля, от денег на счету (22.12.2026, код 0x9AE790 и 0x9AE000).

Богатство клуба: счёт больше репутация²/6 → «+1» (бюджет сразу выше), иначе «0». Проверено 19.11.2009 на паузе: £0,1–0,7 млн → $54 тыс.
в месяц, £1,4 млн → $63 тыс., £1,45 млн → $69 тыс., £1,69 млн → $75 тыс., £2 млн → $84 тыс. Февраль 2009: письмо о бюджете $45,5 тыс.
Поэтому крупная трата, которую можно сделать и после 14 февраля (стадион, обычная покупка), до этого дня ждёт: иначе потолок зарплат
ниже на весь год. Тренировочных баз не касается (решение пользователя: базы первыми, ноябрь–январь).

  python wage_year.py [трата $]   — бюджет сейчас и после траты (только на паузе прогона)"""
import datetime
import struct
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "fmhook")]
import export_state as E  # noqa: E402
import fmmem as M  # noqa: E402

BUDGET, BUDGET_SIZE = 0x9AE790, 6665        # CLUB_FINANCE слот 50: бюджет зарплат, £ в неделю
MONTH_USD = 7.6                              # £/нед → $/мес, как на экране
ROOM = 3                                     # бюджет после траты втрое больше нынешних зарплат — ждать февраля незачем
LOSS_USD = 2000                              # потеря потолка в месяц, ради которой стоит подождать


def finance(club_name="FC Baranovichi"):
    fin = M.u32(E.find_club(club_name) + 0x118)
    if "CLUB_FINANCE" not in (M.rtti(fin) or ""):
        raise ValueError("не CLUB_FINANCE")
    return fin


def pending(fin, today):
    """Бюджет этого сезона ещё не пересчитан? +0x2D0/+0x2D2 — день и год последнего годового обзора (44, 2009)."""
    if today.month in (11, 12):
        return True
    return today.month in (1, 2) and struct.unpack("<H", M.mem(fin + 0x2D2, 2))[0] < today.year


def budget(fin, balance_gbp=None):
    """Сколько игра дала бы на зарплаты ($ в месяц) при таком счёте. Счёт подменяется на время вызова и сразу возвращается."""
    raw = M.mem(fin + 4, 4)
    try:
        if balance_gbp is not None:
            M.write(fin + 4, struct.pack("<i", int(balance_gbp)))
        return round(M.safe_ask(BUDGET, fin, (0,), size=BUDGET_SIZE) * MONTH_USD)
    finally:
        if balance_gbp is not None:
            M.write(fin + 4, raw)


def loss(cost_usd, club_name="FC Baranovichi"):
    """→ (потеря потолка $ в месяц, бюджет без траты, бюджет с тратой); (0, None, None) — пересчёт уже прошёл или не скоро."""
    fin = finance(club_name)
    today = datetime.date.fromisoformat(E.fm_date_to_iso(M.u32(E.CURRENT_DATE)))
    if cost_usd <= 0 or not pending(fin, today):
        return 0, None, None
    bal = struct.unpack("<i", M.mem(fin + 4, 4))[0]
    full, less = budget(fin, bal), budget(fin, bal - cost_usd / 1.9)
    return max(0, full - less), full, less


def wait(cost_usd, club_name="FC Baranovichi"):
    """Причина подождать с тратой до пересчёта (строка) или None. Не посчиталось — не запрещаем."""
    pro = __import__("pro_status").wait(cost_usd)          # 06.05.2010: миллион фунтов к 14 февраля — профессиональный статус
    if pro:
        return pro
    try:
        d, full, less = loss(cost_usd, club_name)
    except Exception as e:
        print("wage_year:", e)
        return None
    if d < LOSS_USD:
        return None
    try:                                                  # 24.12.2026: фонд $1,94 млн, платим $312 тыс. — потолок не жмёт, стройка его не ждёт
        paid = __import__("json").load(open(HERE.parent / "data" / "money_plan.json", encoding="utf-8"))["players_month"]
        if less >= ROOM * paid:
            return None
    except (OSError, ValueError, KeyError):
        pass
    return f"до 14 февраля ждём: игра считает бюджет зарплат от счёта, трата ${cost_usd:,.0f} опустит его с ${full:,} до ${less:,} в месяц на весь год"


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    assert (HERE.parent / "data" / "pause_state.json").exists(), "только на паузе прогона"
    M.attach()
    for c in [float(x) for x in sys.argv[1:]] or [380000.0]:
        print(f"трата ${c:,.0f}:", loss(c), "|", wait(c))
