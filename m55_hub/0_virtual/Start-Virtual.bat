@echo off
setlocal EnableDelayedExpansion
cd /d "%~dp0"

echo === Virtual M55M1: try both phases with no hardware ===

rem ---- 1. update from GitHub (main) ----
where git >nul 2>nul
if errorlevel 1 (
  echo [update] git not found, skip update check.
  goto python
)
for /f "delims=" %%b in ('git rev-parse --abbrev-ref HEAD 2^>nul') do set BRANCH=%%b
git fetch origin main
if errorlevel 1 (
  echo [update] cannot reach GitHub, using local copy.
  goto python
)
if /i "%BRANCH%"=="main" (
  git pull --ff-only origin main
  if errorlevel 1 echo [update] pull failed ^(local changes?^), using local copy.
) else (
  echo [update] not on main, skip pull.
)

:python
rem ---- 2. Python + pyserial in a private folder ----
set PY=
where py >nul 2>nul && set PY=py -3
if not defined PY (
  where python >nul 2>nul && set PY=python
)
if not defined PY (
  echo [ERROR] Python not found. Install Python 3 from https://www.python.org/downloads/
  echo         ^(tick "Add python.exe to PATH"^), then double-click this file again.
  pause
  exit /b 1
)
set VENV=%~dp0..\.venv
if not exist "%VENV%\Scripts\python.exe" (
  echo [setup] creating %VENV%
  %PY% -m venv "%VENV%"
  if errorlevel 1 (
    echo [ERROR] could not create the Python environment.
    pause
    exit /b 1
  )
)
set VPY="%VENV%\Scripts\python.exe"
%VPY% -c "import serial" >nul 2>nul
if errorlevel 1 (
  echo [setup] installing pyserial
  %VPY% -m pip install --disable-pip-version-check -q pyserial
  if errorlevel 1 (
    echo [ERROR] pip install pyserial failed. Check the network and try again.
    pause
    exit /b 1
  )
)
cd /d "%~dp0"
%VPY% virtual_menu.py
if errorlevel 1 pause
endlocal
