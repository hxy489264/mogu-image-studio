@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo ============================================
echo   采蘑菇的小女孩生图工坊 - 一键打包 exe
echo ============================================
echo.
echo [1/3] 检查 PyInstaller...
"C:\Users\Administrator\AppData\Local\Programs\Python\Python313\python.exe" -m PyInstaller --version >nul 2>&1
if errorlevel 1 (
    echo   未安装 PyInstaller，正在安装...
    "C:\Users\Administrator\AppData\Local\Programs\Python\Python313\python.exe" -m pip install pyinstaller
)
echo [2/3] 清理旧构建...
if exist build rmdir /s /q build
if exist dist rmdir /s /q dist
if exist 生图工坊.spec del /q 生图工坊.spec
echo [3/3] 开始打包（单文件 exe，约需 2-5 分钟）...
"C:\Users\Administrator\AppData\Local\Programs\Python\Python313\python.exe" -m PyInstaller ^
  --noconfirm --clean --onefile --windowed ^
  --name "生图工坊" ^
  --icon "assets/app_icon.ico" ^
  --add-data "styles.json;." ^
  --add-data "bg_banner.png;." ^
  --add-data "assets;assets" ^
  --collect-all playwright ^
  --collect-all cryptography ^
  --hidden-import playwright.sync_api ^
  --hidden-import cryptography.hazmat.primitives.ciphers.aead ^
  doubao_gui.py
echo.
if exist "dist\生图工坊.exe" (
    echo [清理] 移除打包验证产生的运行时数据...
    if exist "dist\results" rmdir /s /q "dist\results"
    if exist "dist\accounts" rmdir /s /q "dist\accounts"
    if exist "dist\profile" rmdir /s /q "dist\profile"
    if exist "dist\captures" rmdir /s /q "dist\captures"
    if exist "dist\styles.json" del /q "dist\styles.json"
    if exist "dist\config.json" del /q "dist\config.json"
    if exist "dist\activation.json" del /q "dist\activation.json"
    if exist "dist\prompts.json" del /q "dist\prompts.json"
    if exist "dist\accounts.json" del /q "dist\accounts.json"
    echo [完成] exe 已生成：dist\生图工坊.exe
    echo.
    echo 使用方法：把 exe 复制到任意文件夹，双击即可运行。
    echo 配置、激活凭证、生成的图片都保存在 exe 同目录下。
    echo 首次运行会引导设置主密令/登录密令。
) else (
    echo [失败] 打包未成功生成 exe，请查看上方日志。
)
pause
