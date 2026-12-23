@echo off
setlocal
cd /d "%~dp0"
if not exist "LocalDemo\Lastwaechter.exe" (
  echo LocalDemo\Lastwaechter.exe is missing. Extract Lastwaechter-Twin-Windows.zip from the Releases page into LocalDemo.
  pause
  exit /b 1
)
if not exist "%ProgramFiles%\CODESYS 3.5.22.30\CODESYS\Common\CODESYS.exe" (
  echo CODESYS V3.5 SP22 Patch 3 was not found in its default folder.
  pause
  exit /b 1
)
set "TWIN_TEST=0"
if /I "%~1"=="test" set "TWIN_TEST=1"
echo Starting CODESYS integrated simulation and Unity. Allow time for the IDE to load.
"%ProgramFiles%\CODESYS 3.5.22.30\CODESYS\Common\CODESYS.exe" --profile="CODESYS V3.5 SP22 Patch 3" --noUI --runscript="%CD%\codesys\session.py"
set "RESULT=%errorlevel%"
if "%TWIN_TEST%"=="1" (type codesys\closed-loop-test.log) else (type codesys\live.log)
if not "%RESULT%"=="0" pause
exit /b %RESULT%
