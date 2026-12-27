"""Защита от испорченных настроек экранов и от окон Windows, которых нет в окне игры.

31.08.2006: в Settings/…/TEAM_SCREEN.xml (игра пишет его сама при каждом открытии состава) испортился один байт → «XML parsing error! mismatched
tag at line 832» отдельным окном Windows; игра ждала ответа, скрипт видел только «Continue не двигает дату», перезапуск не помогал.
  python settings_guard.py   — проверить и починить файлы"""
import ctypes
import re
import shutil
import sys
import time
import xml.parsers.expat as X
from ctypes import wintypes
from pathlib import Path

HERE = Path(__file__).resolve().parent
DIR = (Path(__import__("os").environ.get("FM2007_DIR", r"C:\fm2007_mod")) / r"appdata\Sports Interactive\Football Manager 2007\Settings\Version 705")      # только тестовая копия
GOOD, BROKEN = HERE.parent / "data" / "settings_good", HERE.parent / "data" / "settings_broken"
_u = ctypes.WinDLL("user32", use_last_error=True)
_CB = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)


def valid(b):
    try:
        X.ParserCreate().Parse(b, True)
        return True
    except X.ExpatError:
        return False


def mend(b):
    """Испорченная буква: старший байт у символа не нулевой → обнулить (в этих файлах внутри тегов только латиница)."""
    if b[:2] != b"\xff\xfe":
        return None
    t = b[2:].decode("utf-16-le", "replace")
    t2 = re.sub(r"<[^>]*>", lambda m: "".join(chr(ord(c) & 0xFF) if ord(c) > 0x7F else c for c in m[0]), t)
    out = b"\xff\xfe" + t2.encode("utf-16-le")
    return out if valid(out) else None


def check():
    """Целые файлы — в копию, битые — починить, иначе вернуть копию, иначе убрать (игра создаст заново). → [что сделано]"""
    GOOD.mkdir(exist_ok=True)
    done = []
    for f in DIR.glob("*.xml"):
        try:
            b = f.read_bytes()
        except OSError:
            continue
        if b and valid(b):
            g = GOOD / f.name
            if not g.exists() or g.stat().st_mtime < f.stat().st_mtime:
                shutil.copy2(f, g)
            continue
        BROKEN.mkdir(exist_ok=True)
        shutil.copy2(f, BROKEN / f"{time.strftime('%Y%m%d_%H%M%S')}_{f.name}")
        new, how = mend(b), "исправлена буква"
        if not new and (GOOD / f.name).exists():
            new, how = (GOOD / f.name).read_bytes(), "возвращена прошлая целая копия"
        if new:
            f.write_bytes(new)
        else:
            f.unlink()
            how = "убран, игра создаст заново"
        done.append(f"{f.name}: {how}")
    if done:
        sys.path.insert(0, str(HERE.parent / "fmhook"))
        import fmapi
        fmapi.log({"type": "system", "text": "Настройки экранов починены", "detail": "; ".join(done)})
    return done


def press_ok(pid):
    """Нажать «OK» в окне Windows, которое показала игра (сообщением кнопке, без мыши). → закрылось ли"""
    btn = []

    def top(h, _):
        p, c = wintypes.DWORD(), ctypes.create_unicode_buffer(64)
        _u.GetWindowThreadProcessId(h, ctypes.byref(p))
        if p.value == pid and _u.IsWindowVisible(h):
            _u.GetClassNameW(h, c, 64)
            if c.value == "#32770":
                def kid(k, _l):
                    s = ctypes.create_unicode_buffer(64)
                    _u.GetWindowTextW(k, s, 64)
                    if s.value.replace("&", "").strip().upper() == "OK":
                        btn.append(k)
                    return True
                _u.EnumChildWindows(h, _CB(kid), 0)
        return True
    _u.EnumWindows(_CB(top), 0)
    for k in btn:
        _u.PostMessageW(wintypes.HWND(k), 0x00F5, 0, 0)      # BM_CLICK
    time.sleep(0.6)
    return bool(btn) and native_dialog(pid) is None


def native_dialog(pid):
    """Текст окна Windows (сообщения), которое показала игра, или None."""
    found = []

    def text(h):
        s = ctypes.create_unicode_buffer(1000)
        _u.GetWindowTextW(h, s, 1000)
        return s.value.strip()

    def top(h, _):
        p, c = wintypes.DWORD(), ctypes.create_unicode_buffer(64)
        _u.GetWindowThreadProcessId(h, ctypes.byref(p))
        if p.value == pid and _u.IsWindowVisible(h):
            _u.GetClassNameW(h, c, 64)
            if c.value == "#32770":
                kids = []
                _u.EnumChildWindows(h, _CB(lambda k, _l: kids.append(text(k)) or True), 0)
                found.append(text(h) + ": " + " | ".join(x for x in kids if x))
        return True
    _u.EnumWindows(_CB(top), 0)
    return found[0] if found else None


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    print(check() or "все файлы целые")
