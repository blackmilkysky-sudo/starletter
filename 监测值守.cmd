@echo off
chcp 65001 >nul
call "%~dp0start.cmd" --watch-service
if errorlevel 1 pause
