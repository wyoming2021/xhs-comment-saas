@echo off
title 小红书评论采集
echo.
echo   📕 小红书评论采集 SaaS
echo   =======================
echo.

python start.py 2>&1
if %errorlevel% neq 0 (
    echo.
    echo   ╔══════════════════════════════════════╗
    echo   ║  ❌ 启动失败                          ║
    echo   ╠══════════════════════════════════════╣
    echo   ║  可能原因:                            ║
    echo   ║  1. Python 没有安装                    ║
    echo   ║     下载: python.org                   ║
    echo   ║  2. pip 找不到                         ║
    echo   ║     重新安装 Python 并勾选 Add to PATH  ║
    echo   ║  3. 端口 5050 被占用                   ║
    echo   ║     修改 start.py 中的 PORT = 5050       ║
    echo   ╚══════════════════════════════════════╝
    echo.
)
pause
