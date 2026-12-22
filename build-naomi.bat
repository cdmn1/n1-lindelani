@echo off
setlocal
set "ROOT=%~dp0"
if "%ROOT:~-1%"=="\" set "ROOT=%ROOT:~0,-1%"

if not exist "%ROOT%naomi\mwalk.zip" (
  echo Missing ROM archive: naomi\mwalk.zip
  echo Place your locally obtained mwalk.zip in the naomi folder.
  pause
  exit /b 2
)

where docker >nul 2>nul
if errorlevel 1 (
  echo Docker Desktop is required for this Windows build helper.
  echo No Linux installation or Linux commands are required on Windows.
  pause
  exit /b 2
)

docker info >nul 2>nul
if errorlevel 1 (
  echo Docker Desktop is installed but its engine is not running.
  echo Start Docker Desktop and run this file again.
  pause
  exit /b 2
)

docker info --format "{{.OSType}}" | findstr /i /x "linux" >nul
if errorlevel 1 (
  echo Docker Desktop must be switched to Linux containers.
  echo Change the container mode in the Docker Desktop tray menu, then retry.
  pause
  exit /b 2
)

echo Building the local NAOMI build container...
docker build -f "%ROOT%Dockerfile" -t n1-lindelani-builder "%ROOT%"
if errorlevel 1 (
  echo Docker image build failed.
  pause
  exit /b 1
)

docker volume create n1-lindelani-toolchain >nul
echo.
echo Starting the build. The first run builds the cross-toolchains and takes significantly longer.
echo Later runs reuse the toolchain stored in Docker's persistent volume.
echo.

docker run --rm --init ^
  --mount "type=bind,source=%ROOT%,target=/work" ^
  --mount "type=volume,source=n1-lindelani-toolchain,target=/opt/toolchains" ^
  n1-lindelani-builder
if errorlevel 1 (
  echo.
  echo Build failed. Review the error above.
  pause
  exit /b 1
)

echo.
echo SUCCESS: %ROOT%naomi\lindelani.bin
echo Load this single BIN through your existing NetDIMM workflow.
pause
