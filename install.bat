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
set /p DEMUCS="Instalirati Demucs za izdvajanje glasa od muzike/efekata? (~2.5GB, d/n): "
if /i "%DEMUCS%"=="d" (
  python -m pip install torch torchaudio --index-url https://download.pytorch.org/whl/cu124
  python -m pip install demucs
)

echo.
echo Preuzimam model large-v3 (oko 3GB, samo prvi put)...
python -c "import server; server.get_model(); print(server._model_status)"

echo.
echo === Gotovo. Pokreni start_server.bat ===
pause
exit /b 0

:err
echo GRESKA pri instalaciji.
pause
exit /b 1
