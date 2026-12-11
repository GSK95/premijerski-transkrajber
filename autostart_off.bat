@echo off
reg delete "HKCU\Software\Microsoft\Windows\CurrentVersion\Run" /v PremijerskiTranskrajber /f
echo Autostart iskljucen.
pause
