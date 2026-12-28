@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0backend"

echo === Premijerski Transkrajber - instalacija backenda ===
where py >nul 2>nul && (set PY=py -3.12) || (set PY=python)

if not exist ".venv\Scripts\python.exe" (
  echo Pravim virtualno okruzenje...
  %PY% -m venv .venv || goto :err
)
call ".venv\Scripts\activate.bat"
python -m pip install --upgrade pip
python -m pip install -r requirements-build.txt -r requirements-gpu-dev.txt || goto :err

echo.
echo === Gotovo. Pokreni start.bat (modeli se biraju u prozoru) ===
pause
exit /b 0

:err
echo GRESKA pri instalaciji.
pause
exit /b 1
