@echo off
setlocal
set HOST=127.0.0.1
set PORT=8765
if /I "%~1"=="--lan" set HOST=0.0.0.0
if not "%~2"=="" set PORT=%~2
echo Starting AI Team Hub on http://%HOST%:%PORT% ...
python "%~dp0cli.py" serve --host %HOST% --port %PORT%
endlocal
