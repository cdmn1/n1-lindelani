@echo off
setlocal
pushd "%~dp0"

set "ROM_ZIP=%~dp0mwalk.zip"
set "ROM_DIR=%~dp0roms\moonwalker"
set "SOURCE_DIR=%~dp0deps\moondancer"
set "HEADLESS=%~dp0mwalk_headless.exe"
set "RECOMPILER=%~dp0mwalk_recompiler.exe"
set "SOURCE_ARCHIVE=%~dp0moondancer-naomi-sources-20261224-v3.zip"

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
    echo ERROR: Missing moondancer-naomi-sources-20261224-v3.zip.
    echo Download the v3 source bundle from the project release.
    goto :failed
)

echo Checking source archive markers...
powershell -NoProfile -ExecutionPolicy Bypass -Command "$ErrorActionPreference='Stop'; Add-Type -AssemblyName System.IO.Compression.FileSystem; $z=[IO.Compression.ZipFile]::OpenRead('%SOURCE_ARCHIVE%'); try { $r=$z.GetEntry('moondancer/.lindelani-upstream-revision'); $p=$z.GetEntry('moondancer/.lindelani-patchset'); if (!$r -or !$p) { throw 'The ZIP is missing one or both pinned source markers.' }; $sr=[IO.StreamReader]::new($r.Open()); $rv=$sr.ReadToEnd().Trim(); $sr.Dispose(); $sp=[IO.StreamReader]::new($p.Open()); $pv=$sp.ReadToEnd().Trim(); $sp.Dispose(); if ($rv -ne 'edcb1d4a3da8756f5899f7050578bfe8d191c82d') { throw ('Wrong upstream revision in ZIP: ' + $rv) }; if ($pv -ne '19') { throw ('Wrong patchset in ZIP: ' + $pv) }; Write-Host 'Archive markers verified: pinned revision, patchset 19.' } finally { $z.Dispose() }"
if errorlevel 1 goto :failed

set "SOURCE_VALID="
if exist "%SOURCE_DIR%\.lindelani-patchset" if exist "%SOURCE_DIR%\.lindelani-upstream-revision" (
    powershell -NoProfile -ExecutionPolicy Bypass -Command "$r=(Get-Content -Raw -LiteralPath '%SOURCE_DIR%\.lindelani-upstream-revision').Trim(); $p=(Get-Content -Raw -LiteralPath '%SOURCE_DIR%\.lindelani-patchset').Trim(); if ($r -eq 'edcb1d4a3da8756f5899f7050578bfe8d191c82d' -and $p -eq '19') { exit 0 } else { exit 1 }"
    if not errorlevel 1 set "SOURCE_VALID=1"
)
if not defined SOURCE_VALID (
    if exist "%SOURCE_DIR%" rmdir /s /q "%SOURCE_DIR%"
    if not exist "%~dp0deps" mkdir "%~dp0deps"
    echo Extracting the verified MoonDancer source bundle...
    powershell -NoProfile -ExecutionPolicy Bypass -Command "Expand-Archive -LiteralPath '%SOURCE_ARCHIVE%' -DestinationPath '%~dp0deps' -Force"
    if errorlevel 1 goto :failed
)

powershell -NoProfile -ExecutionPolicy Bypass -Command "$r=(Get-Content -Raw -LiteralPath '%SOURCE_DIR%\.lindelani-upstream-revision').Trim(); $p=(Get-Content -Raw -LiteralPath '%SOURCE_DIR%\.lindelani-patchset').Trim(); if ($r -ne 'edcb1d4a3da8756f5899f7050578bfe8d191c82d') { Write-Host ('ERROR: Extracted revision is: ' + $r); exit 1 }; if ($p -ne '19') { Write-Host ('ERROR: Extracted patchset is: ' + $p); exit 1 }; Write-Host 'Extracted source markers verified.'"
if errorlevel 1 goto :failed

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
