# Цикл разработки хука на ТЕСТОВОЙ копии игры:
# закрыть её (без сохранения), собрать и поставить свежую DLL, запустить, загрузить сейв.
#   dev_restart.ps1 [-Row 4] [-NoBuild]
# -Row: номер строки сейва в окне Load Game (1 = верхняя). 4 = "Baranovichi Vysshaya" на 14.12.2026.
# Клики идут через хук (/click, логические координаты 1024x768) — реальная мышь и фокус не трогаются.
param([int] $Row = 4, [switch] $NoBuild, [switch] $NoLoad)
$ErrorActionPreference = 'Stop'
$game = if ($env:FM2007_DIR) { $env:FM2007_DIR } else { 'C:\fm2007_mod' }
$here = $PSScriptRoot
$api = 'http://127.0.0.1:8706'

Get-Process fm -ErrorAction SilentlyContinue | Where-Object { $_.Path -like "$game\*" } | ForEach-Object {
    Stop-Process -Id $_.Id -Force -Confirm:$false
    "остановлена тестовая копия pid $($_.Id)"
}
Start-Sleep -Milliseconds 800
if (-not $NoBuild) {
    cmd /c "`"$here\build.bat`" 2>nul" | Select-String 'error|OK:'
    if ($LASTEXITCODE) { throw 'сборка не удалась' }
}
& "$here\install.ps1" -GameDir $game
$p = Start-Process -FilePath "$game\fm.exe" -WorkingDirectory $game -PassThru
"запущена тестовая копия pid $($p.Id)"

for ($i = 0; $i -lt 60; $i++) {
    Start-Sleep -Seconds 1
    try { $ping = Invoke-RestMethod "$api/ping" -TimeoutSec 1; break } catch {}
}
"хук: $($ping.fmhook) порт $($ping.port)"
python -I "$here\skip_splash.py"
if ($NoLoad) { "главное меню (без загрузки сейва)"; return }
# Клики по координатам запрещены (14.12.2026). Загрузка сейва будет через элементы из памяти / вызов функции игры.
throw "Загрузка сейва без координат ещё не реализована: используйте -NoLoad"
"сейв загружен"
