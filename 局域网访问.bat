@echo off
chcp 65001 >nul
setlocal
title SeekDB 课程系统 - 局域网访问
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\lan_launcher.ps1" -Port 5000
if errorlevel 1 pause
