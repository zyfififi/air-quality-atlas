@echo off
setlocal
if not defined AQ_PYTHON set "AQ_PYTHON=python"
"%AQ_PYTHON%" --version >nul 2>&1
if errorlevel 1 (
    echo Python not found: %AQ_PYTHON%
    pause
    exit /b 1
)
set "PYTHONIOENCODING=utf-8"
chcp 65001 >nul
"%AQ_PYTHON%" -B "%~dp0reproduce.py" %*
set "AQ_EXIT=%ERRORLEVEL%"
if not "%AQ_NO_PAUSE%"=="1" pause
exit /b %AQ_EXIT%
