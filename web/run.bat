@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo ============================================
echo   全国空气质量多维分析与污染防控可视化
echo   启动地址： http://127.0.0.1:5000
echo   数据来源： MySQL（优先） / 导出文件（回退）
echo ============================================
echo.
if not defined AQ_PYTHON set "AQ_PYTHON=python"
"%AQ_PYTHON%" -X utf8 -B app.py 5000
pause
