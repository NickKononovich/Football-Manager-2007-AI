"""Атрибуты нашего менеджера-человека (17..22 из 0xBB2A40), чтение прямо из памяти.

0xBB2A40 для индексов 17..22: person->vfunc+0x298 (0xBAE280: this - [this-4] - 0x25C) → байты +0x240..+0x245.
Наш менеджер = TRAINING_HUMAN_INFO+8 (подобъект HUMAN_NON_PLAYER). CLI: python manager_attrs.py
"""
import sys, os
sys.path.insert(0, os.path.dirname(__file__)); sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "fmhook"))
import fmmem as M

NAMES = ["Financial Control", "Squad Discipline", "Club Player Loyalty",
         "Tactical Consistency", "Domestic Player Bias", "Hands-On Approach"]


def manager_ptr():
    import training as T
    return M.u32(T.schedule_list() - 0x20 + 8)


def human_attrs(h=None):
    h = h or manager_ptr()
    c = (h - M.u32(h - 4)) & 0xFFFFFFFF
    base = c - 0x25C
    return dict(zip(NAMES, M.mem(base + 0x240, 6)))


if __name__ == "__main__":
    for k, v in human_attrs().items():
        print(f"{k:22s} {v}")
