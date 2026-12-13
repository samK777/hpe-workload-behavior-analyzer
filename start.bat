@echo off
rem Windows: double-click this file. It finds Python and runs start.py.
setlocal
cd /d "%~dp0"
set "PY="
for %%v in (3.12 3.13 3.11 3.10) do if not defined PY (
  py -%%v -c "import venv, ensurepip" >nul 2>&1 && set "PY=py -%%v"
)
if defined PY goto run
python -c "import sys, venv, ensurepip; sys.exit(not (3, 10) <= sys.version_info[:2] <= (3, 13))" >nul 2>&1 && set "PY=python"
if defined PY goto run

echo This needs Python 3.10 to 3.13, which is not on this computer yet.
echo Its official page is opening. Install "Windows installer (64-bit)", then start this again.
start "" https://www.python.org/downloads/release/python-31210/
if "%~1"=="" pause
exit /b 1

:run
%PY% start.py %*
set "CODE=%ERRORLEVEL%"
rem keep the window open so the reason can be read
if not "%CODE%"=="0" if "%~1"=="" pause
exit /b %CODE%
