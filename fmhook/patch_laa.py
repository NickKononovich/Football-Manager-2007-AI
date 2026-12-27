"""Флаг Large Address Aware для fm.exe: 32-битной игре становится доступно 4 ГБ вместо 2 ГБ (на 64-битной Windows).

  python -I patch_laa.py <путь к fm.exe>            — поставить (оригинал -> fm.exe.orig)
  python -I patch_laa.py <путь к fm.exe> --restore  — вернуть оригинал

Меняется один бит IMAGE_FILE_LARGE_ADDRESS_AWARE (0x20) в поле Characteristics заголовка PE.
Контрольная сумма PE для обычных exe не проверяется, поэтому не пересчитывается.
"""
import hashlib
import shutil
import struct
import sys
from pathlib import Path

ORIG_SHA256 = "1592c41a088f5f2379561910cb4cb412b3403a78ab33460a5813ec3f9705a9aa"   # fm.exe v7.2.1


def characteristics_offset(data):
    pe = struct.unpack_from("<I", data, 0x3C)[0]
    if data[pe:pe + 4] != b"PE\0\0":
        raise ValueError("не PE-файл")
    return pe + 4 + 18   # IMAGE_FILE_HEADER.Characteristics


def main():
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    exe = Path(sys.argv[1])
    orig = exe.with_name(exe.name + ".orig")
    if "--restore" in sys.argv:
        if not orig.exists():
            raise SystemExit(f"нет {orig}")
        shutil.copy2(orig, exe)
        print(f"восстановлен оригинал {exe}")
        return
    data = bytearray(exe.read_bytes())
    off = characteristics_offset(data)
    ch = struct.unpack_from("<H", data, off)[0]
    if ch & 0x20:
        print(f"уже Large Address Aware (Characteristics 0x{ch:04x})")
        return
    sha = hashlib.sha256(data).hexdigest()
    if sha != ORIG_SHA256:
        raise SystemExit(f"fm.exe не совпадает с ожидаемой версией 7.2.1 (sha256 {sha}) — не трогаю")
    if not orig.exists():
        shutil.copy2(exe, orig)
        print(f"оригинал сохранён: {orig}")
    struct.pack_into("<H", data, off, ch | 0x20)
    exe.write_bytes(bytes(data))
    print(f"Large Address Aware выставлен: Characteristics 0x{ch:04x} -> 0x{ch | 0x20:04x}")
    print(f"новый sha256 {hashlib.sha256(data).hexdigest()}")


if __name__ == "__main__":
    main()
