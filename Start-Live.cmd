@echo off
setlocal
cd /d "%~dp0"
set "TWIN_TEST=0"
if /I "%~1"=="test" set "TWIN_TEST=1"
echo Starting CODESYS integrated simulation and Unity. Allow time for the IDE to load.
"%ProgramFiles%\CODESYS 3.5.22.30\CODESYS\Common\CODESYS.exe" --profile="CODESYS V3.5 SP22 Patch 3" --noUI --runscript="%CD%\codesys\session.py"
if "%TWIN_TEST%"=="1" (type codesys\closed-loop-test.log) else (type codesys\live.log)
if errorlevel 1 pause

