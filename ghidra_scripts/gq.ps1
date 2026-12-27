# Запросы к Ghidra-проекту fm.exe.  gq.ps1 -Queries "decompile 0x401000","vtable CLUB" [-Out file]
param([Parameter(Mandatory)][string[]] $Queries, [string] $Out = "", [int] $Slot = 0)
# 21.12.2026: -Slot 1..8 — своя копия проекта fm2007_sN (Ghidra не пускает двоих в один проект: LockException)
$proj = if ($Slot -gt 0) { "fm2007_s$Slot" } else { "fm2007" }
# 21.12.2026: свои файлы на каждый вызов — для параллельных агентов (общие fm_gq_in/out затирались)
$tag = [guid]::NewGuid().ToString('N').Substring(0, 8)
if (-not $Out) { $Out = "$env:TEMP\fm_gq_out_$tag.txt" }
$ErrorActionPreference = 'Stop'
$qf = "$env:TEMP\fm_gq_in_$tag.txt"
[IO.File]::WriteAllLines($qf, $Queries, (New-Object Text.UTF8Encoding $false))
& 'C:\tools\ghidra_headless.bat' 'C:\tools\ghidra_projects' $proj -process fm.exe -noanalysis -readOnly `
    -scriptPath $PSScriptRoot -postScript FmQuery.java $qf $Out *>&1 |
    Select-String -Pattern 'ERROR|Exception' | Select-Object -First 5
Get-Content $Out -Encoding UTF8
