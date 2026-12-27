# Ставит/снимает fmhook в папке игры.
#   install.ps1 -GameDir C:\fm2007_mod            # поставить
#   install.ps1 -GameDir C:\fm2007_mod -Uninstall # вернуть оригинал
param(
    [Parameter(Mandatory)] [string] $GameDir,
    [switch] $Uninstall
)
$ErrorActionPreference = 'Stop'
$dll = Join-Path $GameDir 'dbghelp.dll'
$orig = Join-Path $GameDir 'dbghelp_orig.dll'
$built = Join-Path $PSScriptRoot 'build\dbghelp.dll'
$origHash = '412F6C0ED936316275E68E21DF7255E4E35FAD14E114E479E8C5C9D75ECAC88C'

if (Get-Process fm -ErrorAction SilentlyContinue | Where-Object { $_.Path -and $_.Path.StartsWith($GameDir, 'OrdinalIgnoreCase') }) {
    throw "Игра из $GameDir запущена — закройте её перед установкой."
}

if ($Uninstall) {
    if (-not (Test-Path $orig)) { throw "Нет $orig — нечего восстанавливать." }
    Copy-Item $orig $dll -Force
    Remove-Item $orig
    "Восстановлен оригинальный dbghelp.dll"
    return
}

if (-not (Test-Path $orig)) {
    $h = (Get-FileHash $dll -Algorithm SHA256).Hash
    if ($h -ne $origHash) { throw "dbghelp.dll в $GameDir не оригинальный (sha256 $h) — не трогаю." }
    Copy-Item $dll $orig
    "Оригинал сохранён как dbghelp_orig.dll"
}
Copy-Item $built $dll -Force
"fmhook установлен в $GameDir"
