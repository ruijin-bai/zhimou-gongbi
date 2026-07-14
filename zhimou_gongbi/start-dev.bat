@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"

echo ====================================================
echo   智眸-工笔  本地开发环境 一键启动
echo   后端 API : http://localhost:8000   (Swagger: /docs)
echo   前端页面 : http://localhost:3000
echo ====================================================
echo.
echo [1/2] 正在启动后端 (uvicorn :8000, 自动重载)...
start "智眸工笔-后端" cmd /k "cd /d "%~dp0backend" && venv\Scripts\python.exe -m uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload"
echo [2/2] 正在启动前端 (vite :3000)...
start "智眸工笔-前端" cmd /k "cd /d "%~dp0frontend" && npm run dev"
echo.
echo 已打开两个新窗口。约 10 秒后请访问  http://localhost:3000
echo 关闭时直接关闭对应的 cmd 窗口即可。
echo.
pause
