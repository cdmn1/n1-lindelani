@echo off
setlocal
pushd "%~dp0"

set "ROM_ZIP=%~dp0mwalk.zip"
set "ROM_DIR=%~dp0roms\moonwalker"
set "SOURCE_DIR=%~dp0deps\moondancer"
set "HEADLESS=%~dp0mwalk_headless.exe"
set "RECOMPILER=%~dp0mwalk_recompiler.exe"
set "SOURCE_ARCHIVE=%~dp0moondancer-naomi-sources-20261224-v2.zip"

if not exist "%ROM_ZIP%" (
    echo ERROR: Place your own mwalk.zip beside this batch file.
    goto :failed
)
if not exist "%HEADLESS%" (
    echo ERROR: Download mwalk_headless.exe from the project release and place it here.
    goto :failed
)
if not exist "%RECOMPILER%" (
    echo ERROR: Download mwalk_recompiler.exe from the project release and place it here.
    goto :failed
)

if not exist "%SOURCE_ARCHIVE%" (
    echo ERROR: Download moondancer-naomi-sources.zip from the project release and place it here.
    goto :failed
)
set "SOURCE_VALID="
if exist "%SOURCE_DIR%\.lindelani-patchset" if exist "%SOURCE_DIR%\.lindelani-upstream-revision" (
    findstr /x /c:"edcb1d4a3da8756f5899f7050578bfe8d191c82d" "%SOURCE_DIR%\.lindelani-upstream-revision" >nul && findstr /x /c:"19" "%SOURCE_DIR%\.lindelani-patchset" >nul && set "SOURCE_VALID=1"
)
if not defined SOURCE_VALID (
    if not exist "%SOURCE_ARCHIVE%" (
        echo ERROR: Download the refreshed moondancer-naomi-sources.zip from the project release and place it here.
        goto :failed
    )
    if exist "%SOURCE_DIR%" rmdir /s /q "%SOURCE_DIR%"
    if not exist "%~dp0deps" mkdir "%~dp0deps"
    echo Extracting the pinned, patched MoonDancer source bundle...
    powershell -NoProfile -ExecutionPolicy Bypass -Command "Expand-Archive -LiteralPath '%SOURCE_ARCHIVE%' -DestinationPath '%~dp0deps' -Force"
    if errorlevel 1 goto :failed
)

if not exist "%SOURCE_DIR%\.lindelani-upstream-revision" (
    echo ERROR: Source bundle is missing its pinned revision marker.
    goto :failed
)
findstr /x /c:"edcb1d4a3da8756f5899f7050578bfe8d191c82d" "%SOURCE_DIR%\.lindelani-upstream-revision" >nul
if errorlevel 1 (
    echo ERROR: The downloaded source bundle is outdated or incomplete.
    echo Expected MoonDancer revision: edcb1d4a3da8756f5899f7050578bfe8d191c82d
    echo Please download the refreshed moondancer-naomi-sources.zip from the release.
    goto :failed
)
findstr /x /c:"19" "%SOURCE_DIR%\.lindelani-patchset" >nul
if errorlevel 1 (
    echo ERROR: MoonDancer patchset mismatch.
    goto :failed
)

echo.
echo This step reads your local mwalk.zip and generates ROM-derived C code locally.
echo No ROM files or generated code are uploaded.
echo.
"%RECOMPILER%" --rom-zip "%ROM_ZIP%" --rom-dir "%ROM_DIR%" --source-dir "%SOURCE_DIR%" --headless "%HEADLESS%"
if errorlevel 1 goto :failed

echo.
echo SUCCESS: generated_game.c is ready at:
echo %SOURCE_DIR%\src\generated_game.c
echo Keep this ROM-derived file private and out of Git.
popd
pause
exit /b 0

:failed
echo.
echo Recompiler generation did not complete.
popd
pause
exit /b 1
