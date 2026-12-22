@echo off
rem Lastwaechter twin: replay of the Python model. Not connected to a PLC.
cd /d "%~dp0"
if not exist "LocalDemo\Lastwaechter.exe" (
  echo LocalDemo\Lastwaechter.exe is missing. Extract Lastwaechter-Twin-Windows.zip from the Releases page into LocalDemo,
  echo or build it in Unity with Twin, Build Windows demo.
  pause
  exit /b 1
)
start "" /D "%CD%\LocalDemo" "%CD%\LocalDemo\Lastwaechter.exe" -screen-fullscreen 0
