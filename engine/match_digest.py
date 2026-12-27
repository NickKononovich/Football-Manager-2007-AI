"""Выжимка из записей матчей (data/match_live/*.json) с памятью по файлу.
22.12.2026: записей 199 (180 МБ), и после каждого матча каждое правило перечитывало их все: tactic_learn 6,9 с, сила защитников и
нападающих (rating) 3,3 с — подготовка к матчу росла с каждым сыгранным матчем. Записи не меняются → файл разбираем один раз.
24.12.2026: память была только в процессе — после каждой загрузки правок все записи (уже 312) разбирались заново для каждого правила, ≈25 с.
Теперь выжимка лежит и на диске: data/match_digest/<правило>.<код>.pkl, дописывается по одной; <код> — отпечаток кода разбора: сменился — считаем заново."""
import hashlib
import json
import os
import pickle
from pathlib import Path

HERE = Path(__file__).resolve().parent
STORE = HERE.parent / "data" / "match_digest"
SHARED = ("match_brain.py", "ten_men.py")            # на них опирается разбор записей
_BOOK, _FILE = {}, {}


def _store(tag, fn):
    """Файл правила; при первом обращении читаем всё, что в нём накоплено."""
    if tag in _FILE:
        return _FILE[tag]
    _FILE[tag] = None
    try:
        h = hashlib.sha1()
        for p in (fn.__code__.co_filename, *(HERE / n for n in SHARED)):
            h.update(Path(p).read_bytes())
        STORE.mkdir(exist_ok=True)
        f = STORE / f"{tag}.{h.hexdigest()[:10]}.pkl"
        for old in STORE.glob(f"{tag}.*.pkl"):
            if old != f:
                old.unlink(missing_ok=True)
        if f.exists():
            with open(f, "rb") as d:
                while True:
                    try:
                        path, stamp, res = pickle.load(d)
                    except EOFError:
                        break
                    except Exception:                 # оборванная запись: дальше не верим, файл начнём заново
                        d.close()
                        f.unlink(missing_ok=True)
                        break
                    _BOOK[(tag, path)] = (stamp, res)
        _FILE[tag] = f
    except OSError:                                   # без диска работаем как раньше
        pass
    return _FILE[tag]


def get(path, tag, fn):
    """fn(запись) для файла path; результат помним, пока файл не изменился. Сбой чтения или разбора → None."""
    path = str(path)
    try:
        s = os.stat(path)
    except OSError:
        return None
    f = _store(tag, fn)
    key, stamp = (tag, path), (s.st_mtime_ns, s.st_size)
    hit = _BOOK.get(key)
    if hit and hit[0] == stamp:
        return hit[1]
    try:
        with open(path, encoding="utf-8") as d:
            res = fn(json.load(d))
    except (OSError, ValueError, KeyError, IndexError, TypeError):
        res = None
    _BOOK[key] = (stamp, res)
    if f:
        try:
            with open(f, "ab") as d:
                d.write(pickle.dumps((path, stamp, res)))
        except (OSError, pickle.PicklingError, TypeError, AttributeError):
            pass
    return res
