@echo off
call "%~dp0start.cmd" --gui %*
if errorlevel 1 pause
