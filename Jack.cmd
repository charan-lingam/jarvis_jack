@echo off
rem Starts Jack and opens its window. Closing this console stops Jack.
title Jack
cd /d "%~dp0"
set "UV=uv"
where uv >nul 2>nul || set "UV=%USERPROFILE%\.local\bin\uv.exe"
"%UV%" run python -m jack --ui --open %* 2> "%TEMP%\jack-error.log"
if errorlevel 1 notepad "%TEMP%\jack-error.log"
