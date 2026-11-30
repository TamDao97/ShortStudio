@echo off
title ShortStudio
cd /d "%~dp0"
chcp 65001 >nul
set PYTHONIOENCODING=utf-8
if not exist ".venv\Scripts\python.exe" (
  echo Chua cai dat - dang chay CaiDat.bat ...
  call CaiDat.bat
)
".venv\Scripts\python.exe" -m app
echo.
echo Tool da tat. Nhan phim bat ky de dong cua so.
pause >nul
