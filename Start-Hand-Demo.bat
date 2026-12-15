@echo off
setlocal
cd /d "%~dp0"
set "VPY=m55_hub\.venv\Scripts\python.exe"
if not exist "%VPY%" (
    if exist ".venv\Scripts\python.exe" (
        ".venv\Scripts\python.exe" -c "import serial" >nul 2>nul
        if not errorlevel 1 set "VPY=.venv\Scripts\python.exe"
    )
)
if not exist "%VPY%" (
    where py >nul 2>nul
    if errorlevel 1 (
        python -m venv m55_hub\.venv
    ) else (
        py -3 -m venv m55_hub\.venv
    )
    if errorlevel 1 goto failed
)
"%VPY%" -c "import serial" >nul 2>nul
if errorlevel 1 (
    "%VPY%" -m pip install --disable-pip-version-check pyserial
    if errorlevel 1 goto failed
)
"%VPY%" m55_hub\0_virtual\web_demo.py %*
if not errorlevel 1 exit /b 0
:failed
echo Please check Python 3.9+ and pyserial.
pause
exit /b 1
