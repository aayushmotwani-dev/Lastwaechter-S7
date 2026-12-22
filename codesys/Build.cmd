@echo off
rem Rebuilds both .project files from src. Close them in the IDE first.
"%ProgramFiles%\CODESYS 3.5.22.30\CODESYS\Common\CODESYS.exe" --profile="CODESYS V3.5 SP22 Patch 3" --noUI --runscript="%~dp0build.py"
type "%~dp0build.log"
