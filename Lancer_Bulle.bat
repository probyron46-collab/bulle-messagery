@echo off
chcp 65001 >nul
cd /d "%~dp0"
title Bulle - Messagerie Mobile

if exist "%LOCALAPPDATA%\Programs\Python\Python313\python.exe" (
    "%LOCALAPPDATA%\Programs\Python\Python313\python.exe" run.py
) else (
    python run.py
)

echo.
pause
