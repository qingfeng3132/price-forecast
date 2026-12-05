@echo off
chcp 65001 >nul
setlocal

REM ============================================================
REM 注册「每日自动更新数据」计划任务（每天 18:00）
REM 以当前用户身份运行，不需要管理员权限
REM ============================================================

set "TASK_NAME=PriceForecastDailyJob"
set "BAT_PATH=D:\Intership-Project\price-forecast\crawler\run_daily_job.bat"

echo.
echo 正在注册计划任务：%TASK_NAME%
echo 执行脚本：%BAT_PATH%
echo 触发时间：每天 18:00
echo.

schtasks /Create /TN "%TASK_NAME%" /TR "%BAT_PATH%" /SC DAILY /ST 18:00 /F
if errorlevel 1 (
    echo.
    echo [失败] 计划任务创建失败。
    echo 请尝试：右键本文件 - 以管理员身份运行
    pause
    exit /b 1
)

echo.
echo [成功] 计划任务已创建。当前状态：
schtasks /Query /TN "%TASK_NAME%"
echo.
echo 提示：
echo   - 立即手动跑一次测试：schtasks /Run /TN "%TASK_NAME%"
echo   - 查看运行日志：%CRAWLER_DIR%\logs\  （实际在 crawler\logs 目录）
echo   - 删除任务：双击 uninstall_task.bat
echo.
pause
