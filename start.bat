@echo off
rem Windows: double-click this file. On its own it downloads the project first; inside the project it starts it.
setlocal
cd /d "%~dp0"
if exist start.py goto find
echo This downloads the Workload Behavior Analyzer into your user folder and starts it.
powershell -NoProfile -ExecutionPolicy Bypass -Command "irm https://raw.githubusercontent.com/samK777/hpe-workload-behavior-analyzer/main/install.ps1 | iex"
if errorlevel 1 pause
exit /b

:find
set "PY="
set "ASKED="
:look
for %%v in (3.12 3.13 3.11 3.10) do if not defined PY (
  py -%%v -c "import venv, ensurepip" >nul 2>&1 && set "PY=py -%%v"
)
if defined PY goto run
python -c "import sys, venv, ensurepip; sys.exit(not (3, 10) <= sys.version_info[:2] <= (3, 13))" >nul 2>&1 && set "PY=python"
if defined PY goto run
rem just installed: this window does not know the new program by name yet
set "NEW=%LocalAppData%\Programs\Python\Python312\python.exe"
if exist "%NEW%" set PY="%NEW%"
if defined PY goto run
if defined ASKED goto page

echo This needs Python, which is not on this computer yet.
set "ASKED=yes"
if not "%~1"=="" goto page
where winget >nul 2>&1 || goto page
choice /c YN /m "Install Python 3.12 now, for your user only"
if errorlevel 2 goto page
winget install --exact --id Python.Python.3.12 --source winget --scope user
goto look

:page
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
