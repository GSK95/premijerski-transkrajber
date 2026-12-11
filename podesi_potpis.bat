@echo off
rem Podesavanje potpisivanja: nadje sertifikat, upise signing.json i probno potpise.
rem   podesi_potpis.bat                  (Certum SimplySign / USB token)
rem   podesi_potpis.bat -Pfx C:\x.pfx    (.pfx fajl)
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0podesi_potpis.ps1" %*
pause
