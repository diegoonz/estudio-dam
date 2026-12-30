@echo off
chcp 65001 >nul
title Reparar icono de Estudio DAM
set "REPARACION=%~dp0reparar_icono.ps1"
if not exist "%REPARACION%" set "REPARACION=C:\EstudioDAM\escritorio\reparar_icono.ps1"
if not exist "%REPARACION%" (
    echo No se encuentra la instalacion de Estudio DAM en C:\EstudioDAM\escritorio.
    pause
    exit /b 1
)
powershell -NoProfile -ExecutionPolicy Bypass -File "%REPARACION%"
echo.
pause
