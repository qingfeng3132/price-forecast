@echo off
chcp 65001 >nul
setlocal

set "TASK_NAME=PriceForecastDailyJob"

echo.
echo 正在删除计划任务：%TASK_NAME%
schtasks /Delete /TN "%TASK_NAME%" /F
if errorlevel 1 (
    echo [提示] 删除失败或任务不存在（可能本来就没注册过）
) else (
    echo [成功] 计划任务已删除，不再自动更新数据
)
echo.
pause
