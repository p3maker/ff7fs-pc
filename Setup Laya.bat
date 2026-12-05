@echo off
setlocal
chcp 65001 >nul
title Laya AI - Final Fantasy VII: The First Soldier

set "FF7FS_ROOT=%~dp0"
set "PY_EXE=%~dp0runtime\python\python.exe"
set "PIP_EXE=%~dp0runtime\python\Scripts\pip.exe"

echo ====================================================================
echo   Laya AI (optional, CPU only)
echo   Installs the neural model convaiinnovations/laya-multilingual
echo ====================================================================
echo.

if not exist "%PY_EXE%" goto :bootstrap_py
if not exist "%PIP_EXE%" goto :bootstrap_py
goto :install_laya

:bootstrap_py
echo [0/3] Preparing portable Python 3.12 in runtime\python\...
powershell.exe -NoProfile -ExecutionPolicy Bypass -Command ^
  "$ErrorActionPreference='Stop'; [Net.ServicePointManager]::SecurityProtocol=[Net.SecurityProtocolType]::Tls12; " ^
  "$root=$env:FF7FS_ROOT; $rt=Join-Path $root 'runtime'; $pyDir=Join-Path $rt 'python'; $pyExe=Join-Path $pyDir 'python.exe'; " ^
  "if (-not (Test-Path $pyExe)) { " ^
  "  $zip=Join-Path $env:TEMP ('ff7fs_py_' + $PID + '.zip'); $stage=Join-Path $env:TEMP ('ff7fs_py_stage_' + $PID); " ^
  "  Invoke-WebRequest -Uri 'https://www.python.org/ftp/python/3.12.8/python-3.12.8-embed-amd64.zip' -OutFile $zip -UseBasicParsing; " ^
  "  New-Item -ItemType Directory -Force $stage | Out-Null; " ^
  "  if (Get-Command tar.exe -ErrorAction SilentlyContinue) { & tar.exe -xf $zip -C $stage } else { Expand-Archive -Path $zip -DestinationPath $stage -Force }; " ^
  "  Remove-Item $zip -Force -ErrorAction SilentlyContinue; " ^
  "  Get-ChildItem $stage -Filter 'python*._pth' | ForEach-Object { " ^
  "    $l = Get-Content $_.FullName | ForEach-Object { if ($_ -eq '#import site') { 'import site' } else { $_ } }; " ^
  "    if ($l -notcontains 'Lib\site-packages') { $l += 'Lib\site-packages' }; " ^
  "    Set-Content -Path $_.FullName -Value $l -Encoding ASCII " ^
  "  }; " ^
  "  New-Item -ItemType Directory -Force $rt | Out-Null; " ^
  "  if (Test-Path $pyDir) { Remove-Item $pyDir -Recurse -Force -ErrorAction SilentlyContinue }; " ^
  "  Move-Item -Path $stage -Destination $pyDir -Force " ^
  "}; " ^
  "$pipExe=Join-Path $pyDir 'Scripts\pip.exe'; " ^
  "if (-not (Test-Path $pipExe)) { " ^
  "  $gp=Join-Path $env:TEMP ('ff7fs_get_pip_' + $PID + '.py'); " ^
  "  Invoke-WebRequest -Uri 'https://bootstrap.pypa.io/get-pip.py' -OutFile $gp -UseBasicParsing; " ^
  "  & $pyExe $gp --no-warn-script-location; " ^
  "  Remove-Item $gp -Force -ErrorAction SilentlyContinue " ^
  "}"
if errorlevel 1 (
    echo.
    echo [ERROR] Could not prepare the portable Python. Check your internet connection.
    pause
    exit /b 1
)

:install_laya
"%PY_EXE%" -u "%~dp0bootstrap\fetch_laya_model.py" %*
if errorlevel 1 (
    echo.
    echo [ERROR] Laya AI installation failed. See the message above.
    pause
    exit /b 1
)

echo.
echo ====================================================================
echo   Done. If the game is open, close it and start it again with
echo   Play FF7FS.bat, then turn on the "Laya" button in the Lobby.
echo ====================================================================
echo.
pause
exit /b 0
