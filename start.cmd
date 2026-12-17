@echo off
setlocal
set PYTHONUTF8=1
if exist "%~dp0.venv\Scripts\python.exe" goto venv
where py >nul 2>nul
if errorlevel 1 goto fallback
py -3 "%~dp0app.py" %*
exit /b %ERRORLEVEL%
:fallback
python "%~dp0app.py" %*
exit /b %ERRORLEVEL%

:venv
"%~dp0.venv\Scripts\python.exe" "%~dp0app.py" %*
exit /b %ERRORLEVEL%
