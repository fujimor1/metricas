@echo off
rem Lanza el flujo completo. Ejemplos:
rem   ejecutar.cmd --desde 2026-12-20 --hasta 2026-12-23
rem   ejecutar.cmd --completar "salida\2026-12-23_1500_20-12_al_23-12\RSS_Final_Sur_20-12_al_23-12_2026.xlsx"
cd /d "%~dp0"
set PYTHONPATH=%~dp0src
python -X utf8 -B -m flujo %*
