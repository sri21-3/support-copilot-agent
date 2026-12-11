$ErrorActionPreference = "Stop"
$ProjectDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$VenvPython = Join-Path (Split-Path -Parent $ProjectDir) "Scripts\python.exe"
if (-not (Test-Path $VenvPython)) {
    $VenvPython = "python"
}

Set-Location $ProjectDir

& $VenvPython -m PyInstaller `
    --noconfirm `
    --clean `
    --windowed `
    --onedir `
    --name "SupportCopilot" `
    --paths "." `
    --add-data "data\kb_docs;data\kb_docs" `
    --add-data "data\local_vectorstore;data\local_vectorstore" `
    --collect-all "customtkinter" `
    --collect-all "sentence_transformers" `
    --collect-all "faiss" `
    --hidden-import "langchain_groq" `
    --hidden-import "langchain_huggingface" `
    --hidden-import "langchain_community" `
    --hidden-import "langgraph.checkpoint.sqlite" `
    "desktop_app.py"

if ($LASTEXITCODE -ne 0) {
    throw "PyInstaller build failed with exit code $LASTEXITCODE"
}

$InstallerScript = @'
@echo off
setlocal
set "APP_NAME=SupportCopilot"
set "SRC_DIR=%~dp0SupportCopilot"
set "DEST_DIR=%LOCALAPPDATA%\Programs\SupportCopilot"

echo Installing %APP_NAME% for Windows 11...
if not exist "%SRC_DIR%\SupportCopilot.exe" (
    echo ERROR: SupportCopilot folder not found next to this installer.
    pause
    exit /b 1
)

if exist "%DEST_DIR%" rmdir /s /q "%DEST_DIR%"
xcopy /E /I /Y "%SRC_DIR%" "%DEST_DIR%" >nul

powershell -NoProfile -Command "$ws = New-Object -ComObject WScript.Shell; $s1 = $ws.CreateShortcut([Environment]::GetFolderPath('Desktop') + '\Support Copilot.lnk'); $s1.TargetPath = '%DEST_DIR%\SupportCopilot.exe'; $s1.WorkingDirectory = '%DEST_DIR%'; $s1.Save(); $sm = [Environment]::GetFolderPath('Programs') + '\Support Copilot.lnk'; $s2 = $ws.CreateShortcut($sm); $s2.TargetPath = '%DEST_DIR%\SupportCopilot.exe'; $s2.WorkingDirectory = '%DEST_DIR%'; $s2.Save()"

echo.
echo Support Copilot installed successfully!
echo Shortcuts created on Desktop and Start Menu.
pause
'@

Set-Content -Path (Join-Path $ProjectDir "dist\Install-SupportCopilot.bat") -Value $InstallerScript -Encoding ASCII
Write-Host "Build complete! Executable: $ProjectDir\dist\SupportCopilot\SupportCopilot.exe"
Write-Host "Windows 11 Installer script: $ProjectDir\dist\Install-SupportCopilot.bat"
