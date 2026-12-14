$ErrorActionPreference = "Stop"
$ProjectDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$VenvPython = Join-Path (Split-Path -Parent (Split-Path -Parent $ProjectDir)) "Scripts\python.exe"
if (-not (Test-Path $VenvPython)) {
    $VenvPython = "python"
}

Set-Location $ProjectDir

Write-Host "1/2 Bundling native_app.py + backend + frontend with PyInstaller..."
& $VenvPython -m PyInstaller `
    --noconfirm `
    --clean `
    --windowed `
    --onedir `
    --name "SupportCopilot" `
    --paths "." `
    --add-data "frontend;frontend" `
    --add-data "data\kb_docs;data\kb_docs" `
    --add-data "data\local_vectorstore;data\local_vectorstore" `
    --collect-all "webview" `
    --collect-all "clr_loader" `
    --collect-all "pythonnet" `
    --collect-all "uvicorn" `
    --collect-all "fastapi" `
    --collect-all "starlette" `
    --collect-all "uuid_utils" `
    --collect-all "langchain_core" `
    --collect-all "langchain_groq" `
    --collect-all "langchain_huggingface" `
    --collect-all "langchain_community" `
    --collect-all "langchain_text_splitters" `
    --collect-all "langgraph" `
    --collect-all "groq" `
    --collect-all "sentence_transformers" `
    --collect-all "faiss" `
    --hidden-import "langchain_groq" `
    --hidden-import "langchain_huggingface" `
    --hidden-import "langchain_community" `
    --hidden-import "langgraph.checkpoint.sqlite" `
    "native_app.py"

if ($LASTEXITCODE -ne 0) {
    throw "PyInstaller failed with exit code $LASTEXITCODE"
}

Write-Host "2/2 Compiling single-file Windows installer (SupportCopilot-Setup.exe) with Inno Setup..."
$Iscc = @(
    "$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe",
    "C:\Program Files (x86)\Inno Setup 6\ISCC.exe",
    "C:\Program Files\Inno Setup 6\ISCC.exe"
) | Where-Object { Test-Path $_ } | Select-Object -First 1

if (-not $Iscc) {
    throw "Inno Setup ISCC.exe not found."
}

$ShortSrc = Join-Path $env:TEMP "SupportCopilotPkg"
if (Test-Path $ShortSrc) { Remove-Item $ShortSrc -Recurse -Force }
New-Item -ItemType Directory -Path $ShortSrc -Force | Out-Null
robocopy "$ProjectDir\dist\SupportCopilot" $ShortSrc /E /NFL /NDL /NJH /NJS /NC /NS | Out-Null

try {
    & $Iscc "/DSourceDir=$ShortSrc" "installer.iss"
    if ($LASTEXITCODE -ne 0) {
        throw "Inno Setup compilation failed with exit code $LASTEXITCODE"
    }
} finally {
    if (Test-Path $ShortSrc) { Remove-Item $ShortSrc -Recurse -Force -ErrorAction SilentlyContinue }
}

Write-Host "DONE! Single-file Windows 11 installer ready at: $ProjectDir\dist\SupportCopilot-Setup.exe"
