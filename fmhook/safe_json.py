"""Атомарная запись json (20.12.2026): прогон, остановленный посреди json.dump(obj, open(path, "w")), оставлял пустой файл —
transfers_sent.json обнулился, и все покупки встали. Пишем во временный файл рядом и подменяем одним вызовом."""
import json
import os
from pathlib import Path


def dump(obj, path, **kw):
    path = Path(path)
    tmp = path.with_name(path.name + ".tmp")
    kw.setdefault("ensure_ascii", False)
    kw.setdefault("indent", 1)
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(obj, f, **kw)
    # 21.12.2026 (07.09.2014): WinError 5 на подмене season_review.json — файл в этот миг читал другой процесс (пульт/check.py).
    # Windows не даёт заменить открытый файл → несколько попыток с паузой
    import time
    for k in range(6):
        try:
            os.replace(tmp, path)
            return
        except PermissionError:
            if k == 5:
                raise
            time.sleep(0.3 * (k + 1))
