"""Пропуск заставки FM2007 без мыши: флаг «пропустить» в объекте DISPLAY_LOGO_THREAD.

Цикл потока (fm.exe 0x0045BCF0): +0x40 номер логотипа (последний 4), +0x3C пропуск, +0x2C «игра загрузилась».
Выход, когда загрузка закончена и логотипы пройдены. Ставим +0x3C=1 и +0x40=4 — анимация логотипов
пропускается, остаётся только реальное время загрузки. Готовность — объект исчез.
"""
import struct
import sys
import time
import os

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fmmem as M  # noqa: E402


def skip(timeout=60):
    t0 = time.time()
    done = set()
    while time.time() - t0 < timeout:
        try:
            objs, _ = M.objects("DISPLAY_LOGO_THREAD", limit=10)
        except Exception:
            objs = []
        objs = [o for o in objs if M.rtti(o) == ".?AVDISPLAY_LOGO_THREAD@@"]
        if not objs and done:
            return time.time() - t0
        for o in objs:
            if o not in done:
                M.write(o + 0x3C, b"\x01")
                M.write(o + 0x40, struct.pack("<I", 4))
                done.add(o)
        if not objs and time.time() - t0 > 5:
            return time.time() - t0
        time.sleep(0.2)
    raise TimeoutError("заставка не закончилась")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    print(f"заставка пропущена, меню через {skip():.1f} с")
