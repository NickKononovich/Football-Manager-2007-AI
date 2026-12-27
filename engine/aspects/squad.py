"""Игроки: оценка силы по ролям, CA/PA, потолок, вердикты (основа/развивать/ротация/продать/резерв)."""
from . import _paths  # noqa: F401
from .base import Aspect, Decision, READY

import rating as R


class Squad(Aspect):
    key, title, group, when = "squad", "Оценка игроков", "Игроки", "ежедневно"
    status = {"read": READY, "decide": READY, "act": READY}
    scripts = ["engine/rating.py", "engine/manager.py"]
    memory = ["ACTUAL_PLAYER/PLAYING_DATA: 47 атрибутов, позиции (MEMORY_MAP «Игроки»)",
              "CA/PA: указатель игрока команды +0x14/+0x16 (кандидат, сверить)"]
    todo = ["веса ролей по формулам матчевого движка (Ghidra)", "сверить CA/PA с внешним источником",
            "форма, мораль, физсостояние в оценке"]

    def read(self):
        gd, pl = R.squad()
        xi, subs = R.pick_442(pl)
        R.verdicts(pl, xi, subs)
        return {"date": gd, "players": pl}

    def decide(self, state):
        return [Decision(self.key, "Обновить оценки на пульте", "ежедневный пересчёт", priority=90)]

    def act(self, d):
        import manager
        manager.main()            # пишет data/ratings.json и data/manager.json
        return True
