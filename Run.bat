@echo off
cd /d "%~dp0"
python yt_converter.py %*
if errorlevel 1 pause
