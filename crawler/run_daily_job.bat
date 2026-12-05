@echo off
chcp 65001 >nul
setlocal

REM ============================================================
REM Daily forecast pipeline for Windows Task Scheduler
REM Steps: check MySQL, start if needed, run daily_job.py, write log
REM NOTE: avoid special chars (greater-than, pipe, ampersand) in REM lines
REM ============================================================

set "CRAWLER_DIR=D:\Intership-Project\price-forecast\crawler"
set "PY=%CRAWLER_DIR%\venv\Scripts\python.exe"
set "MYSQL_BIN=C:\Program Files\MySQL\MySQL Server 8.4\bin\mysqld.exe"
set "MYSQL_INI=D:\dev\mysql\my.ini"
set "MYSQL_PID=D:\dev\mysql\data\Demon.pid"

set "LOG_DIR=%CRAWLER_DIR%\logs"
if not exist "%LOG_DIR%" mkdir "%LOG_DIR%"

REM Get date via PowerShell (locale independent), fallback to unknown
set "TODAY="
for /f "usebackq delims=" %%I in (`powershell -NoProfile -Command "Get-Date -Format yyyy-MM-dd"`) do set "TODAY=%%I"
if not defined TODAY set "TODAY=unknown"

set "LOG=%LOG_DIR%\daily_%TODAY%.log"

echo ================================================== >> "%LOG%"
echo [%date% %time%] 开始每日预测流水线 >> "%LOG%"

REM ---------- 1. check MySQL listening on 3306 ----------
netstat -ano | findstr ":3306" | findstr "LISTENING" >nul 2>&1
if not errorlevel 1 goto mysql_ok

echo [%date% %time%] MySQL 未运行，尝试启动 >> "%LOG%"
if exist "%MYSQL_PID%" del /f /q "%MYSQL_PID%" >nul 2>&1
start "" /B "%MYSQL_BIN%" --defaults-file="%MYSQL_INI%"

REM wait up to 60 seconds (30 tries x 2s)
for /L %%i in (1,1,30) do (
    timeout /t 2 /nobreak >nul
    netstat -ano | findstr ":3306" | findstr "LISTENING" >nul 2>&1 && goto mysql_ok
)
echo [%date% %time%] [ERROR] MySQL 启动超时，本次跳过 >> "%LOG%"
exit /b 1

:mysql_ok
echo [%date% %time%] MySQL 就绪 >> "%LOG%"

REM ---------- 2. run pipeline ----------
cd /d "%CRAWLER_DIR%"
"%PY%" daily_job.py --once >> "%LOG%" 2>&1
set "RC=%errorlevel%"

echo [%date% %time%] 流水线结束，退出码 %RC% >> "%LOG%"
echo ================================================== >> "%LOG%"

REM keep only recent 30 days of logs
forfiles /p "%LOG_DIR%" /m "daily_*.log" /d -30 /c "cmd /c del @path" >nul 2>&1

endlocal
exit /b %RC%
