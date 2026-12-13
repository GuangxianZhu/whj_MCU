@echo off
setlocal EnableDelayedExpansion
cd /d "%~dp0"

echo === M55M1 6-way hub: test tools ===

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
set VENV=%~dp0m55_hub\.venv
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
cd /d "%~dp0m55_hub"

:menu
echo.
echo ---------------------------------------------------------------
echo  No hardware needed:
echo    1  Simulator self-test ^(pretend M55M1 + 5 boards + 15 servos, wrist board off^)
echo    2  Simulator loopback test ^(as if TX is wired to RX^)
echo    3  Start the simulator and leave it running ^(for orca_core^)
echo  Real M55M1 board:
echo    4  Status   ^(is the M55M1 alive?^)
echo    5  Loopback ^(each UART: jumper wire TX to RX^)
echo    6  Scan     ^(which servo IDs are behind which board^)
echo    7  Stress   ^(1000 rounds of reading all servos^)
echo    Q  Quit
echo ---------------------------------------------------------------
set CHOICE=
set /p CHOICE=Choose: 
if /i "%CHOICE%"=="Q" goto end
if "%CHOICE%"=="1" goto sim_all
if "%CHOICE%"=="2" goto sim_loop
if "%CHOICE%"=="3" goto sim_run
if "%CHOICE%"=="4" set WHAT=status& goto real
if "%CHOICE%"=="5" set WHAT=loopback& goto real
if "%CHOICE%"=="6" set WHAT=scan& goto real
if "%CHOICE%"=="7" set WHAT=stress& goto real
goto menu

:sim_all
start "M55 simulator" /min %VPY% 0_virtual\sim_hub.py --tcp 7656
timeout /t 2 /nobreak >nul
%VPY% 1_phase1_pc_control\pc\hub_test.py --port socket://127.0.0.1:7656 all
taskkill /fi "WINDOWTITLE eq M55 simulator*" /f >nul 2>nul
goto menu

:sim_loop
start "M55 simulator" /min %VPY% 0_virtual\sim_hub.py --tcp 7656 --loopback
timeout /t 2 /nobreak >nul
%VPY% 1_phase1_pc_control\pc\hub_test.py --port socket://127.0.0.1:7656 loopback
taskkill /fi "WINDOWTITLE eq M55 simulator*" /f >nul 2>nul
goto menu

:sim_run
start "M55 simulator (port 7655)" %VPY% 0_virtual\sim_hub.py --tcp 7655
echo The simulator runs in its own window on socket://127.0.0.1:7655
echo Close that window to stop it.
goto menu

:real
if not defined COMPORT (
  echo.
  echo COM ports on this PC:
  %VPY% -m serial.tools.list_ports -v
  echo.
  set /p COMPORT=COM port of the M55M1 ^(for example COM7^): 
)
%VPY% 1_phase1_pc_control\pc\hub_test.py --port !COMPORT! %WHAT%
goto menu

:end
endlocal
