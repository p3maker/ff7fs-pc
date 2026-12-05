@echo off
rem 1-click entry point for FF7: The First Soldier (Clean-Room PC Preservation Emulator)
rem Runs launcher\iniciar.ps1 hidden (splash screen shows progress, zero lingering terminal).
if exist "%~dp0build\Play FF7FS.exe" (
    start "" "%~dp0build\Play FF7FS.exe"
    exit /b 0
)
start "" /b powershell.exe -NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File "%~dp0launcher\iniciar.ps1"
exit /b 0
