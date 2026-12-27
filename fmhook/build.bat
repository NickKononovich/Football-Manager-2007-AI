@echo off
rem Build fmhook as x86 dbghelp.dll proxy. Output: build\dbghelp.dll
setlocal
set "HERE=%~dp0"
if "%FM2007_ORIG%"=="" set "FM2007_ORIG=C:\fm2007"
set "ORIG=%FM2007_ORIG%\dbghelp.dll"
if not exist "%HERE%build" mkdir "%HERE%build"
python -I "%HERE%gen_def.py" "%ORIG%" "%HERE%build\exports.h" || exit /b 1
call "C:\Program Files (x86)\Microsoft Visual Studio\2022\BuildTools\VC\Auxiliary\Build\vcvars32.bat" >nul || exit /b 1
cl /nologo /O2 /W3 /MT /LD /D_CRT_SECURE_NO_WARNINGS /I"%HERE%build" "%HERE%fmhook.c" /Fo"%HERE%build\\" /Fe"%HERE%build\dbghelp.dll" /link ws2_32.lib user32.lib gdi32.lib || exit /b 1
echo OK: %HERE%build\dbghelp.dll
