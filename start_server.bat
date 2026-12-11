@echo off
chcp 65001 >nul
cd /d "%~dp0backend"
title Premijerski Transkrajber backend
".venv\Scripts\python.exe" server.py
pause
