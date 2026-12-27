"""Матч: выход, старт, режим показа (×10), перерыв, конец, Continue — и быстрые решения по ходу."""
from . import _paths  # noqa: F401
from .base import Aspect, Decision, READY, FOUND, TODO

import match as MA


class Match(Aspect):
    key, title, group, when = "match", "Ведение матча", "Матч", "матч"
    status = {"read": READY, "decide": READY, "act": READY}
    scripts = ["auto/match.py go/start/run/fast/board/check", "auto/advance.py play_match()"]
    memory = ["MATCH_CONTROLLER [MATCH_CONTROLS_PANEL+0x70], режим показа +0x2850 (0x6BF0E0)",
              "табло — TEXT в верхней полосе", "Play/Pause — одна кнопка, выбирать по тексту"]
    todo = ["установки по ходу (менталитет при счёте/минуте)", "скорость/повторы — готово: set_speed (sped/2dsp + valu), Replays None (0x6BF010)"]

    def read(self):
        return {"board": MA.scoreboard()}

    def decide(self, state):
        b = state.get("board")
        if not b:
            return []
        return [Decision(self.key, "Вести матч до конца", f"табло {b}", priority=30)]

    def act(self, d):
        MA.fast()
        MA.run_to_end()
        return True
