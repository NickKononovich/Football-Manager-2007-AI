#!/bin/bash
# Загрузить правки в прогон: пауза между матчами → остановить свой прогон → запустить новый. bash auto/swap_run.sh ИМЯ_ЖУРНАЛА
# (правило fm2007-stop-run-safely: сначала user_pause → pause_state, посреди работы не убиваем)
cd "$(dirname "$0")/.." || exit 1
log="data/probe/new_$1.log"; [ -n "$1" ] && [ ! -e "$log" ] || { echo "нужно новое имя журнала"; exit 1; }
echo 1 > data/user_pause
for i in $(seq 1 450); do [ -f data/pause_state.json ] && break; sleep 2; done
[ -f data/pause_state.json ] || { rm -f data/user_pause; echo "за 15 минут паузы не было — прогон не тронут"; exit 1; }
cat data/pause_state.json
powershell -NoProfile -Command "Get-CimInstance Win32_Process -Filter \"Name='python.exe'\" | ? { \$_.CommandLine -match 'advance\.py continue' } | % { Stop-Process -Id \$_.ProcessId }"
sleep 1; rm -f data/user_pause data/pause_state.json; echo " ОСТАНОВЛЕН, запускаю"
PYTHONIOENCODING=utf-8 python -u auto/advance.py continue --days 90 > "$log" 2>&1; echo "ПРОГОН ЗАВЕРШЁН $?" >> "$log"
