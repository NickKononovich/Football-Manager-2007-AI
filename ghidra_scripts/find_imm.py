"""Где в функции стоит число: python find_imm.py 0x765DD0 9340 3500000"""
import struct
import sys
import who_creates as W

b, B = W.b, W.B
a, n, v = (int(x, 0) for x in sys.argv[1:4])
p, q = struct.pack("<I", v), a - B
while True:
    q = b.find(p, q, a - B + n)
    if q < 0:
        break
    print(hex(q + B), b[q - 4:q + 10].hex(" "))
    q += 1
