"""Проверка вставки M9 на паузе: белорусский клуб → всегда −1, иностранный → случайное 0..39. Запускать только на паузе."""
import struct, sys
from pathlib import Path
H = Path(__file__).resolve().parent
sys.path[:0] = [str(H), str(H.parent / "fmhook"), str(H.parent / "auto")]
sys.stdout.reconfigure(encoding="utf-8")
import fmmem as M, mod_m9 as X, staff_interest as I, export_state as E
M.attach()
print(X.install()); at = X._cave()
# push esi; mov esi,ecx; push 40; mov ecx,генератор; mov eax,вставка; call eax; pop esi; ret
door = I._install(bytes.fromhex("568bf16a28b938c28301b8") + struct.pack("<I", at) + bytes.fromhex("ffd05ec3"), 0x280)
def foreign():
    """Клуб другой страны: бывшие клубы игроков состава."""
    import rating as R
    for n in ("Amkar", "Chelsea", "Arsenal", "Dynamo Kyiv", "Spartak Moscow", "Legia Warszawa"):
        try: yield n, E.find_club(n)
        except LookupError: pass
for n, c in [(n, E.find_club(n)) for n in ("BATE Borisov", "FC Gomel", "Lokomotiv-96 Vitebsk")] + list(foreign())[:3]:
    r = [struct.unpack("<i", struct.pack("<I", int(M.get("/call", fn=hex(door), this=hex(c), args="")["ret"], 16)))[0] for _ in range(6)]
    print(n, "страна", M.u32(M.u32(c + 0xDC) + 0x14), r)
print("начнут строить:", X.ready())
