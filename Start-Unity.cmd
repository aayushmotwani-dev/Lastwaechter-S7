@echo off
rem Lastwaechter twin: replay of the Python model. Not connected to a PLC.
cd /d "%~dp0"
if not exist "LocalDemo\Lastwaechter.exe" (
  echo LocalDemo\Lastwaechter.exe is missing. Build it in Unity with Twin, Build Windows demo.
  pause
  exit /b 1
)
start "" /D "%CD%\LocalDemo" "%CD%\LocalDemo\Lastwaechter.exe" -screen-fullscreen 0 -screen-width 1280 -screen-height 720
