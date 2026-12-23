@echo off
setlocal
pushd "%~dp0"

set "ROM_ZIP=%~dp0mwalk.zip"
set "PACKAGER=%~dp0naomi_packager.exe"
set "BUILDER=%~dp0build-optimized-image.py"
set "GENERATED=%~dp0deps\moondancer\src\generated_game.c"

if not exist "%ROM_ZIP%" (
    echo ERROR: Place your own mwalk.zip beside this batch file.
    goto :failed
)
if not exist "%PACKAGER%" (
    echo ERROR: Download naomi_packager.exe from the latest naomi-windows-tools release and place it here.
    goto :failed
)
if not exist "%BUILDER%" (
    echo ERROR: build-optimized-image.py is missing. Update your project checkout.
    goto :failed
)
if not exist "%GENERATED%" (
    echo ERROR: Translated game code has not been generated yet.
    echo Run generate-recompiler.bat first, then run this script again.
    goto :failed
)

python "%BUILDER%" --rom-zip "%ROM_ZIP%" --output "%~dp0lindelani.bin"
if errorlevel 1 goto :failed

echo.
echo SUCCESS: optimized %~dp0lindelani.bin is ready for Flycast / NetDIMM testing.
popd
pause
exit /b 0

:failed
echo.
echo Optimized image build did not complete.
popd
pause
exit /b 1
