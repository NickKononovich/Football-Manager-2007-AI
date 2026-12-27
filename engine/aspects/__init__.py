"""Все аспекты игры, которые движок уже видит, — один реестр. Порядок — порядок вызова в оркестраторе.

Добавить аспект: модуль с подклассом base.Aspect + строка в ALL. Статус частей (готово/найдено/нет)
показывается на пульте (data/aspects.json) и в `python -I day.py --status`.
"""
from .availability import Availability
from .board import Board
from .calendar import Calendar
from .contracts import Contracts
from .finances import Finances
from .inbox import Inbox
from .league_table import LeagueTable
from .lineup import Lineup
from .match import Match
from .match_report import MatchReport
from .mods import ForeignLimit, LeagueEconomy, LeagueReputation, PlayableLeagues, StaffBugs
from .player_plan import PlayerPlan
from .save_game import SaveGame
from .scouting import Scouting
from .season_review import SeasonReview
from .squad import Squad
from .staff import Staff
from .substitutions import Substitutions
from .tactics import Tactics
from .team_talk import TeamTalk
from .training import Training
from .transfer_offers import TransferOffers
from .transfers_buy import TransfersBuy
from .youth import Youth

ALL = [
    # по событию — сначала то, что блокирует Continue
    TransferOffers(), Inbox(),
    # ежедневно
    Squad(), Availability(), Finances(), Calendar(),
    # неделя / месяц
    PlayerPlan(), Training(), Contracts(), TransfersBuy(), Scouting(), Staff(), Youth(), Board(),
    # день матча → матч → после матча
    Lineup(), Tactics(), TeamTalk(), Match(), Substitutions(), MatchReport(), LeagueTable(),
    # разбор и служебное
    SeasonReview(), SaveGame(),
    # моды
    LeagueEconomy(), LeagueReputation(), ForeignLimit(), StaffBugs(), PlayableLeagues(),
]
BY_KEY = {a.key: a for a in ALL}
