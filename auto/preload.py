"""Весь код прогона — в память при запуске. 28.07.2010, первый матч второго раунда отбора ЛЧ: правку положили на диск при идущем прогоне,
новый opponent.py подхватился рядом со старым rating.py («module 'rating' has no attribute 'unavailable'») — тактика перед матчем не выставилась.
Половина модулей импортируется в момент первого вызова, поэтому прогон мог собрать смесь старого и нового. Теперь правки на диске видит
только следующий запуск.
  python preload.py  → список модулей и сколько секунд"""
import ast
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
DIRS = [HERE, HERE.parent / "engine", HERE.parent / "fmhook"]


def files():
    return {f.stem: f for d in reversed(DIRS) for f in d.glob("*.py")}


def names(tree):
    """Имена всех импортируемых модулей: import x, from x import, __import__("x")."""
    for n in ast.walk(tree):
        if isinstance(n, ast.Import):
            yield from (a.name.split(".")[0] for a in n.names)
        elif isinstance(n, ast.ImportFrom) and n.module and not n.level:
            yield n.module.split(".")[0]
        elif isinstance(n, ast.Call) and getattr(n.func, "id", "") == "__import__" and n.args and isinstance(n.args[0], ast.Constant):
            yield str(n.args[0].value).split(".")[0]


def runs(tree):
    """Файл при импорте что-то делает сам (замер, а не модуль): цикл или вызов print на верхнем уровне."""
    return any(isinstance(n, (ast.For, ast.While)) or isinstance(n, ast.Expr) and isinstance(n.value, ast.Call) and getattr(n.value.func, "id", "") == "print"
               for n in tree.body)


def needed(start="advance"):
    """Модули проекта, до которых прогон может дойти от start, в порядке обхода."""
    have, seen, queue, out, back = files(), {start}, [start], [], False
    while queue:
        name = queue.pop(0)
        tree = ast.parse(have[name].read_text(encoding="utf-8-sig"))
        if name != start and runs(tree):
            continue
        out.append(name)
        for m in names(tree):
            back = back or m == start and name != start      # прогон запущен как __main__: «import advance» из модуля — отдельная копия, её тоже сразу
            if m in have and m not in seen:
                seen.add(m)
                queue.append(m)
    return [m for m in out if m != start or back]


def load():
    """→ (загружено, {модуль: ошибка})"""
    for d in DIRS:
        if str(d) not in sys.path:
            sys.path.append(str(d))
    bad, ok = {}, 0
    for m in needed():
        try:
            __import__(m)
            ok += 1
        except Exception as e:
            bad[m] = f"{type(e).__name__}: {e}"[:120]
    return ok, bad


if __name__ == "__main__":
    t = time.time()
    print(load(), round(time.time() - t, 1), "с")
