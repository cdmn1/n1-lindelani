@echo off
setlocal
pushd "%~dp0"

set "PY="
py -3 --version >nul 2>&1
if not errorlevel 1 set "PY=py -3"
if not defined PY (
    python --version >nul 2>&1
    if not errorlevel 1 set "PY=python"
)
if not defined PY (
    echo ERROR: Python 3 is required. Install Python for Windows, then run this file again.
    goto :failed
)

%PY% -c "import sys; sys.exit(0 if sys.version_info >= (3,7) else 1)"
if errorlevel 1 (
    echo ERROR: Python 3.7 or newer is required.
    goto :failed
)

%PY% -c "import naomi" >nul 2>&1
if errorlevel 1 (
    echo Installing the small Naomi ROM-header helper package...
    %PY% -m pip install --user naomiutils==0.5.4
    if errorlevel 1 goto :failed
)

if not exist "mwalk.zip" (
    echo ERROR: Place your own mwalk.zip in this folder.
    goto :failed
)

if not exist "roms\moonwalker" (
    echo Extracting and validating the local ROM archive...
    %PY% "prepare-local-romset.py" "mwalk.zip" "roms\moonwalker"
    if errorlevel 1 goto :failed
) else (
    echo Checking the existing local ROM directory...
    %PY% "check-romset.py" "roms\moonwalker"
    if errorlevel 1 goto :failed
)

if not exist "naomi-core.bin" (
    echo ERROR: naomi-core.bin is missing.
    echo Download the ROM-independent NAOMI core binary from the project release
    echo and place it beside this batch file.
    goto :failed
)

echo Creating the final NAOMI NetDIMM image...
%PY% "package-image.py" --core "naomi-core.bin" --rom-dir "roms\moonwalker" --output "lindelani.bin"
if errorlevel 1 goto :failed

echo.
echo SUCCESS: lindelani.bin is ready for Flycast / NetDIMM testing.
echo The ROM archive and extracted ROM files stayed on this PC.
popd
pause
exit /b 0

:failed
echo.
echo Build did not complete. No ROM data has been uploaded.
popd
pause
exit /b 1
