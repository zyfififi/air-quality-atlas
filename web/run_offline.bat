@echo off
setlocal
chcp 65001 >nul
cd /d "%~dp0"
set "AQ_OFFLINE=1"
set "DEEPSEEK_API_KEY="
echo 清气图谱 ^| 本地快照预览
echo 在浏览器打开 http://127.0.0.1:5001/
echo 预览时保持本窗口开启，Ctrl+C 停止服务。
if not defined AQ_PYTHON set "AQ_PYTHON=python"
"%AQ_PYTHON%" -X utf8 -B app.py 5001
if errorlevel 1 pause
