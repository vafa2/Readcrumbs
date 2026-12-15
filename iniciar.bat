@echo off
rem Doble clic aqui para arrancar Readcrumbs en tu ordenador.
rem Llama a iniciar.ps1 saltandose la politica de ejecucion de PowerShell
rem solo para este archivo (no cambia nada de la configuracion de Windows).
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0iniciar.ps1"
pause
