@echo off
setlocal
pushd "%~dp0"

set "ROM_ZIP=%~dp0mwalk.zip"
set "CORE=%~dp0naomi-core-interpreter.bin"
set "PACKAGER=%~dp0naomi_packager.exe"
set "ROM_DIR=%~dp0roms\moonwalker"
set "OUTPUT=%~dp0lindelani.bin"

if not exist "%ROM_ZIP%" (
    echo ERROR: Place your own mwalk.zip beside this batch file.
    goto :failed
)
if not exist "%CORE%" (
    echo ERROR: Download naomi-core-interpreter.bin from the project release and place it here.
    goto :failed
)
if not exist "%PACKAGER%" (
    echo ERROR: Download naomi_packager.exe from the project release and place it here.
    goto :failed
)

echo.
echo Validating your local ROM archive, creating ROMFS and packaging the NAOMI image...
echo All ROM processing stays on this PC.
echo.
"%PACKAGER%" --rom-zip "%ROM_ZIP%" --rom-dir "%ROM_DIR%" --core "%CORE%" --output "%OUTPUT%"
if errorlevel 1 goto :failed

echo.
echo SUCCESS: %OUTPUT% is ready for Flycast / NetDIMM testing.
echo This first image uses the interpreter fallback; translated-code optimization is a separate step.
popd
pause
exit /b 0

:failed
echo.
echo Image packaging did not complete.
popd
pause
exit /b 1
