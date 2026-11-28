chcp 65001 >nul
@echo off
setlocal EnableExtensions
cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
    echo [错误] 未找到 .venv\Scripts\python.exe。
    echo 请先双击 1_首次安装环境.bat 完成安装。
    echo.
    pause
    exit /b 1
)

set "OPENBLAS_NUM_THREADS=1"
echo 正在启动脑电分析工作台，浏览器将自动打开 http://localhost:8501
echo 关闭窗口或按 Ctrl+C 可停止服务。
echo.
.venv\Scripts\python.exe -m streamlit run src/ui/app.py
if errorlevel 1 (
    echo.
    echo [错误] 启动失败。请查看上方中文报错；若端口被占用，可尝试：
    echo .venv\Scripts\python.exe -m streamlit run src/ui/app.py --server.port 8502
    pause
)