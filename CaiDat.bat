@echo off
setlocal
title ShortStudio - Cai dat
cd /d "%~dp0"
echo ==================================================
echo   CAI DAT SHORTSTUDIO
echo ==================================================

set "PY=%LOCALAPPDATA%\Programs\Python\Python312\python.exe"
if exist "%PY%" goto have_python
where py >nul 2>nul && (py -3.12 -c "import sys" >nul 2>nul && set "PY=py -3.12" && goto have_python)
echo [1/4] Dang cai Python 3.12...
winget install --id Python.Python.3.12 -e --scope user --silent --accept-source-agreements --accept-package-agreements
set "PY=%LOCALAPPDATA%\Programs\Python\Python312\python.exe"
if not exist "%PY%" (
  echo Khong cai duoc Python. Hay cai thu cong tu https://www.python.org/downloads/ roi chay lai file nay.
  pause
  exit /b 1
)

:have_python
echo [1/4] Python: %PY%
if not exist ".venv\Scripts\python.exe" (
  echo Dang tao moi truong .venv ...
  %PY% -m venv .venv
)

echo [2/4] Dang cai thu vien (lan dau mat vai phut)...
".venv\Scripts\python.exe" -m pip install --upgrade pip -q
".venv\Scripts\python.exe" -m pip install -r requirements.txt
if errorlevel 1 (
  echo Cai thu vien bi loi. Kiem tra mang Internet roi chay lai.
  pause
  exit /b 1
)

echo [3/4] Kiem tra FFmpeg...
".venv\Scripts\python.exe" -c "from app import ffmpeg; import sys; sys.exit(0 if ffmpeg.find('ffmpeg') else 1)"
if errorlevel 1 (
  echo Dang cai FFmpeg...
  winget install --id Gyan.FFmpeg -e --silent --accept-source-agreements --accept-package-agreements
)

echo [4/4] Kiem tra Ollama (AI dich mien phi)...
set "OLLAMA=%LOCALAPPDATA%\Programs\Ollama\ollama.exe"
if not exist "%OLLAMA%" (
  echo Dang cai Ollama...
  winget install --id Ollama.Ollama -e --silent --accept-source-agreements --accept-package-agreements
)
if exist "%OLLAMA%" (
  echo Dang tai mo hinh AI qwen3:8b - khoang 5 GB, chi tai mot lan...
  "%OLLAMA%" pull qwen3:8b
) else (
  echo Khong cai duoc Ollama. Tai thu cong tai https://ollama.com/download roi chay lai file nay.
)

echo.
echo Cai dat xong! Nhay dup ChayTool.bat de mo tool.
pause
