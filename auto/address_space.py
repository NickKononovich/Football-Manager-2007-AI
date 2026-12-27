"""Сколько свободных адресов у 32-битной fm.exe (предел 4 ГБ). 01.02.2014 они кончились: хук на каждую мелочь занимал 64 КБ (fmmem.alloc).
Только чтение карты памяти.  python auto/address_space.py"""
import ctypes as C
import ctypes.wintypes as W
import subprocess
import sys

LOW = 800        # МБ: сейв и экраны просят большие куски, перезапуск планируем заранее


class MBI(C.Structure):
    _fields_ = [("Base", C.c_ulonglong), ("ABase", C.c_ulonglong), ("AProt", W.DWORD), ("a", W.DWORD), ("Size", C.c_ulonglong),
                ("State", W.DWORD), ("Prot", W.DWORD), ("Type", W.DWORD), ("b", W.DWORD)]


def scan(pid):
    """→ (свободно МБ, мелких выделений по 4 КБ)"""
    k = C.WinDLL("kernel32", use_last_error=True)
    k.OpenProcess.restype = C.c_void_p
    k.CloseHandle.argtypes = [C.c_void_p]
    k.VirtualQueryEx.argtypes = [C.c_void_p, C.c_void_p, C.c_void_p, C.c_size_t]
    p, a, top, m, free, used = k.OpenProcess(0x0400, False, pid), 0x10000, 0xFFFF0000, MBI(), 0, {}
    while a < top and k.VirtualQueryEx(p, a, C.byref(m), C.sizeof(m)):
        if m.State == 0x10000:
            free += min(m.Base + m.Size, top) - m.Base
        else:
            used[m.ABase] = used.get(m.ABase, 0) + m.Size
        a = m.Base + m.Size
    k.CloseHandle(p)
    return free >> 20, sum(v == 4096 for v in used.values())


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    out = subprocess.run(["tasklist", "/FI", "IMAGENAME eq fm.exe", "/FO", "CSV", "/NH"], capture_output=True, text=True, errors="ignore").stdout
    for r in out.splitlines():
        if r.count('","') >= 4:
            free, small = scan(int(r.split('","')[1]))
            print(f"Свободных адресов {free} МБ из 4096, мелких кусков {small}" + (" — МАЛО: перезапустить игру до дня без матча" if free < LOW else ""))
