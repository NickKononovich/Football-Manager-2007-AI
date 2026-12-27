"""Снимок экрана игры через хук (/shot), без вывода окна на передний план.

  python -I fmshot.py out.png [--scale 1.5]

Окно игры DPI-unaware: внутри оно 1024x768 (логические пиксели). Координаты для /click —
логические. Со --scale 1.5 картинка растягивается до 1536x1152, как старые скриншоты fm2.ps1.
"""
import io
import sys
import urllib.request

from PIL import Image


def shot(port=8706):
    with urllib.request.urlopen(f"http://127.0.0.1:{port}/shot", timeout=20) as r:
        return Image.open(io.BytesIO(r.read())).convert("RGB")


def main():
    out = sys.argv[1]
    scale = float(sys.argv[sys.argv.index("--scale") + 1]) if "--scale" in sys.argv else 1.0
    im = shot()
    if scale != 1.0:
        im = im.resize((round(im.width * scale), round(im.height * scale)), Image.LANCZOS)
    im.save(out)
    print(f"{out} {im.width}x{im.height}")


if __name__ == "__main__":
    main()
