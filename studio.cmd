@echo off
setlocal
cd /d "%~dp0"
set "STUDIO_PY="
if exist "%USERPROFILE%\anaconda3\envs\quant\pythonw.exe" set "STUDIO_PY=%USERPROFILE%\anaconda3\envs\quant\pythonw.exe"
if exist "%USERPROFILE%\miniconda3\envs\quant\pythonw.exe" set "STUDIO_PY=%USERPROFILE%\miniconda3\envs\quant\pythonw.exe"
if exist "%~dp0.venv\Scripts\pythonw.exe" set "STUDIO_PY=%~dp0.venv\Scripts\pythonw.exe"
if defined STUDIO_PY (
  start "" "%STUDIO_PY%" "%~dp0scripts\studio.pyw"
) else (
  start "" pythonw "%~dp0scripts\studio.pyw"
)
endlocal
