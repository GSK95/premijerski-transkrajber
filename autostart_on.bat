@echo off
rem Pokrece backend skriveno pri svakom logovanju u Windows (bez prozora).
set TARGET=%~dp0backend\.venv\Scripts\pythonw.exe
set SCRIPT=%~dp0backend\server.py
reg add "HKCU\Software\Microsoft\Windows\CurrentVersion\Run" /v PremijerskiTranskrajber /t REG_SZ /d "\"%TARGET%\" \"%SCRIPT%\"" /f
echo Autostart ukljucen. (Iskljuci sa autostart_off.bat)
start "" "%TARGET%" "%SCRIPT%"
pause
