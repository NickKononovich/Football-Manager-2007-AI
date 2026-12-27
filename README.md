# Football Manager 2007 AI

A scripted manager that runs a whole career in **Football Manager 2007** on its own: line-ups, tactics, substitutions, training, transfers, contracts, staff, scouting, finances, press and board.

It does not guess from screenshots and does not move the mouse. A small DLL inside the game gives it access to the game's own data and screens over a local HTTP interface, and every decision is made by plain rules in Python. **No language model is asked while the game is running.**

> For your own copy of the game, offline, single player.

## What it has done

One career with FC Baranovichi of Belarus, from March 2006 to June 2014 in game time:

| | |
|---|---|
| Start | second division, lowest manager experience ("Sunday League Footballer") |
| League | champions in 2009, 2011 and 2013 |
| Cup of Belarus | won in 2012 and 2014 |
| Matches | 332 played: 200 won, 79 drawn, 53 lost |

**Read this with care:** the career was played with modifications of the game (see below). They applied to every club of the country and not only to ours, but it was not the unmodified game. The goal, the Champions League, was not reached. The project is on hold since December 2026.

## How it works

```
fmhook/fmhook.c     DLL loaded in place of dbghelp.dll, HTTP on 127.0.0.1:8706
fmhook/fmmem.py     reads the memory of the game     fmhook/fmui.py   presses the game's own buttons
fmhook/fmlayout.py  where things lie in memory
auto/advance.py     the career: day by day, mail, match days, saves
auto/match.py       a live match: watching, changes of tactics, substitutions
engine/             the decisions, one subject per file: rating, transfers, contracts, training,
                    staff, prep, match_brain, squad_plan, euro_table, money_plan ...
engine/aspects/     the same as a list of 28 parts of the game: read, decide, act
dashboard/          a local page: what was decided and why, squad, club, live match
data/               numbers measured in the game: what a skill is worth in a role, cost of training
ghidra_scripts/     helpers for questions to a Ghidra project of fm.exe
```

The comments, the dashboard and the log are in **Russian**. Dates in comments such as `23.01.2007` are days in the game, dates of December 2026 are real ones. Most long comments describe a concrete mistake and the reason for the rule that came out of it.

## Modifications

The files `engine/mod_*.py`, `engine/league_rating.py`, `engine/economy.py` and `engine/honest.py` change values or code of the **running** game: reputation of leagues grows with results, sponsors and television money follow it, other clubs develop their grounds, some limits of the board are corrected. `engine/honest.py` holds the rules meant to keep this fair: the same prices and upkeep for all clubs of the country.

`auto/advance.py` applies them as part of the daily routine. If you want the original game, take them out there first.

## What you need

- Windows and your own copy of **Football Manager 2007**. All addresses belong to one `fm.exe`: 18,972,672 bytes, file version 7.0.1, SHA-256 `1592c41a088f5f2379561910cb4cb412b3403a78ab33460a5813ec3f9705a9aa`. Another version will not work.
- Python 3 (used with 3.14) and `pip install -r requirements.txt`
- Visual Studio 2022 Build Tools with C++ (x86), to build the DLL

The game itself is not included, and nothing here helps to get or to unlock it.

## Setup

1. **Make a copy of the game folder and work only on the copy.** Back up your saves as well.
2. Tell the scripts where both are, for example in PowerShell:
   ```powershell
   $env:FM2007_ORIG = 'C:\fm2007'      # the untouched game
   $env:FM2007_DIR  = 'C:\fm2007_mod'  # the copy
   ```
3. Build and install the DLL. The installer keeps the original as `dbghelp_orig.dll`; `-Uninstall` puts it back.
   ```powershell
   cmd /c fmhook\build.bat
   ```
   ```powershell
   fmhook\install.ps1 -GameDir C:\fm2007_mod
   ```
4. Optional: `python -I fmhook\patch_laa.py C:\fm2007_mod\fm.exe` lets the 32-bit game use 4 GB. Long careers run out of memory without it. `--restore` undoes it.
5. Start the copy of the game. `python -I auto\new_game.py` sets up a career from `auto/new_game.json`.
6. `python -I auto\advance.py continue --days 30` plays on.
7. `python dashboard\server.py` shows the page at <http://127.0.0.1:8707/>. With `--lan` devices in your home network can look at it too, without a password and without the possibility to change anything.

## Honest limits

- It has run on **one** computer. This is a cleaned copy of the working folder: every module compiles, and nearly all of them load without the game, but the copy itself has not played a career.
- A good part of it is made for Baranovichi and Belarus: the name of the club, the calendar, the rules of the league and of European registration. Another club needs work.
- The files of the career itself, with the names and values of players, are not included. The scripts create theirs while they run; some analysis scripts need a season of data first.
- The scripts expect certain settings and an English game with the window of the game open.

## Not affiliated

This is a fan project, not connected with Sports Interactive or SEGA. The code and this text were written with [Claude Code](https://claude.com/claude-code), directed by the owner of this repository.

## License

[MIT](LICENSE). It covers the code of this project, not the game.
