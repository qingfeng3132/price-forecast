@echo off
chcp 65001 >nul
echo ============================================
echo  商品价格预测分析系统 - 一键启动
echo ============================================
echo.

echo [1/4] 启动 MySQL（如已启动可跳过）
echo   提示：如 MySQL 已在运行，请忽略此步。
echo   手动启动：双击 D:\dev\mysql\start-mysql.bat
echo.

echo [2/4] 启动后端 Spring Boot（端口 8080）
start "后端服务" cmd /k "cd /d D:\Intership-Project\price-forecast\backend && set SERVER__PORT=&& set SERVER_PORT=&& mvn spring-boot:run -Dspring-boot.run.arguments=--server.port=8080"
echo   后端启动中...（等待约 20 秒）

echo [3/4] 启动实时预测服务（端口 8001）
start "实时预测服务" cmd /k "cd /d D:\Intership-Project\price-forecast\crawler && venv\Scripts\python.exe realtime_service.py"
echo   实时预测服务启动中...

echo [4/4] 启动 Agent 对话服务（端口 8002）
start "Agent对话服务" cmd /k "cd /d D:\Intership-Project\price-forecast\agent && venv\Scripts\python.exe server.py"
echo   Agent 对话服务启动中...

echo.
echo ============================================
echo  服务启动中，请稍候...
echo   后端:      http://localhost:8080
echo   实时预测:  http://localhost:8001
echo   Agent对话: http://localhost:8002
echo ============================================
echo.
echo 启动前端：另开一个终端执行
echo   cd /d D:\Intership-Project\price-forecast\frontend
echo   npm run dev
echo   （访问 http://localhost:5173）
echo.
pause
