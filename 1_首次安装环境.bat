chcp 65001 >nul
@echo off
setlocal EnableExtensions EnableDelayedExpansion
cd /d "%~dp0"

echo ================================================
echo   EEG 一键分析助手 - 首次安装环境
echo ================================================
echo.

set "PYTHON_CMD=python"
py -3.12 -c "import sys" >nul 2>nul
if not errorlevel 1 (
    set "PYTHON_CMD=py -3.12"
) else (
    python -c "import sys" >nul 2>nul
)

%PYTHON_CMD% -c "import sys" >nul 2>nul
if errorlevel 1 (
    echo [错误] 未找到可用的 Python。
    echo 请先安装 Python 3.12.x，安装时勾选 Add Python to PATH。
    echo 本项目不要使用 Python 3.15。
    echo.
    pause
    exit /b 1
)

set "PYVER="
for /f "delims=" %%V in ('%PYTHON_CMD% -c "import sys; print(str(sys.version_info.major)+'.'+str(sys.version_info.minor))"') do set "PYVER=%%V"
if not "%PYVER%"=="3.12" (
    echo [错误] 检测到 Python %PYVER%，本项目需要 Python 3.12.x。
    echo 请勿使用 Python 3.15；请安装 3.12 后重试。
    echo.
    pause
    exit /b 1
)
echo [检查] Python 版本：%PYVER%

if exist ".venv\Scripts\python.exe" (
    set "VENVVER="
    for /f "delims=" %%V in ('.venv\Scripts\python.exe -c "import sys; print(str(sys.version_info.major)+'.'+str(sys.version_info.minor))"') do set "VENVVER=%%V"
    if not "!VENVVER!"=="3.12" (
        echo [错误] 现有 .venv 不是 Python 3.12（检测到 !VENVVER!）。
        echo 请删除 .venv 目录后重新双击本脚本。
        pause
        exit /b 1
    )
    echo [检查] 复用现有 .venv。
) else (
    where uv >nul 2>nul
    if not errorlevel 1 (
        echo [1/3] 使用 uv 创建 .venv（Python 3.12）...
        uv venv .venv --python 3.12
        if errorlevel 1 goto :FAIL_UV_VENV
    ) else (
        echo [1/3] 未检测到 uv，使用 python -m venv 创建 .venv...
        %PYTHON_CMD% -m venv .venv
        if errorlevel 1 goto :FAIL_VENV
    )
)

set "VENV_PY=.venv\Scripts\python.exe"
where uv >nul 2>nul
if not errorlevel 1 (
    echo [2/3] 使用 uv 安装 requirements.lock.txt（清华镜像）...
    uv pip install --python "%VENV_PY%" -r requirements.lock.txt --index-url https://pypi.tuna.tsinghua.edu.cn/simple
    if errorlevel 1 (
        echo [提示] 清华镜像安装失败，回退默认 PyPI...
        uv pip install --python "%VENV_PY%" -r requirements.lock.txt
        if errorlevel 1 goto :FAIL_DEPS
    )
    echo [3/3] 安装本项目（editable）...
    uv pip install --python "%VENV_PY%" -e . --index-url https://pypi.tuna.tsinghua.edu.cn/simple
    if errorlevel 1 (
        echo [提示] 清华镜像安装失败，回退默认 PyPI...
        uv pip install --python "%VENV_PY%" -e .
        if errorlevel 1 goto :FAIL_PROJECT
    )
) else (
    echo [2/3] 使用 pip 安装 requirements.lock.txt（清华镜像）...
    "%VENV_PY%" -m pip install -r requirements.lock.txt -i https://pypi.tuna.tsinghua.edu.cn/simple
    if errorlevel 1 (
        echo [提示] 清华镜像安装失败，回退默认 PyPI...
        "%VENV_PY%" -m pip install -r requirements.lock.txt
        if errorlevel 1 goto :FAIL_DEPS
    )
    echo [3/3] 安装本项目（editable）...
    "%VENV_PY%" -m pip install -e . -i https://pypi.tuna.tsinghua.edu.cn/simple
    if errorlevel 1 (
        echo [提示] 清华镜像安装失败，回退默认 PyPI...
        "%VENV_PY%" -m pip install -e .
        if errorlevel 1 goto :FAIL_PROJECT
    )
)

echo.
echo [完成] 环境安装成功。请双击 2_启动脑电分析工作台.bat 启动。
pause
exit /b 0

:FAIL_UV_VENV
echo [错误] uv 创建 .venv 失败。请确认 uv 可用、网络可访问，或改用 Python 3.12 安装。
goto :FAIL

:FAIL_VENV
echo [错误] python -m venv 创建 .venv 失败。请检查 Python 3.12 安装。
goto :FAIL

:FAIL_DEPS
echo [错误] 依赖安装失败。请检查网络后重试；脚本已尝试清华镜像与默认源。
goto :FAIL

:FAIL_PROJECT
echo [错误] 本项目 editable 安装失败。请检查报错信息后重试。
goto :FAIL

:FAIL
echo.
pause
exit /b 1