@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"

echo ============================================
echo  DocHub 桌面客户端打包（PyInstaller 单文件）
echo ============================================
python -c "import PyInstaller" >nul 2>nul
if errorlevel 1 (
  echo [1/3] 未检测到 PyInstaller，正在安装...
  python -m pip install pyinstaller
) else (
  echo [1/3] 已检测到 PyInstaller
)

echo [2/3] 开始打包 DocHubClient.exe ...
python -m PyInstaller -F -w -n DocHubClient --clean --noconfirm dochub_client.py
if errorlevel 1 (
  echo [x] 打包失败
  exit /b 1
)

if not exist "dist\DocHubClient.exe" (
  echo [x] 未找到 dist\DocHubClient.exe
  exit /b 1
)
echo [3/3] 打包完成：%cd%\dist\DocHubClient.exe
for %%F in ("dist\DocHubClient.exe") do echo      文件大小：%%~zF 字节
echo 服务端启动后，Web 平台会通过 /api/client/download 提供该安装包下载。
endlocal
