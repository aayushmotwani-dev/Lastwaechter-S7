@echo off
"%ProgramFiles%\CODESYS 3.5.22.30\CODESYS\Common\CODESYS.exe" --profile="CODESYS V3.5 SP22 Patch 3" --noUI --runscript="%~dp0test_simulation.py"
type "%~dp0last-test.log"
pause
