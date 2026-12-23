# ============================================================
# AD Data-Loop Copilot 本地一键启动脚本（Windows PowerShell 5+）
# 用法：在项目根目录执行  .\start.ps1
# 若提示脚本执行策略限制，可执行：
#   powershell -ExecutionPolicy Bypass -File .\start.ps1
# ============================================================
$ErrorActionPreference = "Stop"

$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $Root

# ---------- 读取 .env（仅导出非空值） ----------
$envFile = Join-Path $Root ".env"
if (Test-Path $envFile) {
    Write-Host "[env] 加载 .env" -ForegroundColor DarkGray
    Get-Content $envFile -Encoding UTF8 | ForEach-Object {
        $line = $_.Trim()
        if ($line -and -not $line.StartsWith("#")) {
            $idx = $line.IndexOf("=")
            if ($idx -gt 0) {
                $key = $line.Substring(0, $idx).Trim()
                $value = $line.Substring($idx + 1).Trim()
                if ($value) {
                    [Environment]::SetEnvironmentVariable($key, $value, "Process")
                }
            }
        }
    }
}

$BackendPort = if ($env:BACKEND_PORT) { $env:BACKEND_PORT } else { "8000" }
$FrontendPort = if ($env:FRONTEND_PORT) { $env:FRONTEND_PORT } else { "5173" }

# ---------- 依赖检查 ----------
if (-not (Get-Command python -ErrorAction SilentlyContinue)) {
    Write-Host "[error] 未找到 python，请先安装 Python 3.10+ 并加入 PATH" -ForegroundColor Red
    exit 1
}
if (-not (Get-Command npm -ErrorAction SilentlyContinue)) {
    Write-Host "[error] 未找到 npm，请先安装 Node.js 18+ 并加入 PATH" -ForegroundColor Red
    exit 1
}

$VenvDir = Join-Path $Root "backend\.venv"
if (-not (Test-Path $VenvDir)) {
    Write-Host "[setup] 创建 Python 虚拟环境 backend\.venv" -ForegroundColor Cyan
    python -m venv $VenvDir
}
$VenvPy = Join-Path $VenvDir "Scripts\python.exe"

Write-Host "[setup] 安装后端依赖..." -ForegroundColor Cyan
& $VenvPy -m pip install --quiet --upgrade pip
if ($LASTEXITCODE -ne 0) { Write-Host "[error] pip 升级失败" -ForegroundColor Red; exit 1 }
& $VenvPy -m pip install --quiet -r (Join-Path $Root "backend\requirements.txt")
if ($LASTEXITCODE -ne 0) { Write-Host "[error] 后端依赖安装失败" -ForegroundColor Red; exit 1 }

$NodeModules = Join-Path $Root "frontend\node_modules"
if (-not (Test-Path $NodeModules)) {
    Write-Host "[setup] 安装前端依赖..." -ForegroundColor Cyan
    Push-Location (Join-Path $Root "frontend")
    npm install
    $installCode = $LASTEXITCODE
    Pop-Location
    if ($installCode -ne 0) { Write-Host "[error] 前端依赖安装失败" -ForegroundColor Red; exit 1 }
}

# ---------- 启动前后端 ----------
$BackendProc = $null
$FrontendProc = $null

function Stop-Tree([int]$ProcessId) {
    if ($ProcessId -and (Get-Process -Id $ProcessId -ErrorAction SilentlyContinue)) {
        & taskkill /PID $ProcessId /T /F 2>$null | Out-Null
    }
}

function Stop-Port([string]$Port) {
    # 兜底清理：进程树根进程已退出时，按监听端口结束残留的前后端进程
    try {
        $conns = Get-NetTCPConnection -State Listen -LocalPort ([int]$Port) -ErrorAction SilentlyContinue
        foreach ($c in $conns) {
            if ($c.OwningProcess -and $c.OwningProcess -ne $PID) {
                & taskkill /PID $c.OwningProcess /T /F 2>$null | Out-Null
            }
        }
    } catch { }
}

try {
    # 清理上次异常退出残留的前后端进程，避免端口占用导致新进程启动后立即退出
    Stop-Port $BackendPort
    Stop-Port $FrontendPort

    Write-Host "[start] 启动后端 FastAPI -> http://localhost:$BackendPort" -ForegroundColor Cyan
    $env:AD_DATA_DIR = if ($env:AD_DATA_DIR) { $env:AD_DATA_DIR } else { Join-Path $Root "backend\data" }
    $BackendProc = Start-Process -FilePath $VenvPy `
        -ArgumentList @("-m", "uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", $BackendPort) `
        -WorkingDirectory (Join-Path $Root "backend") -PassThru -WindowStyle Hidden

    Write-Host "[start] 启动前端 Vite -> http://localhost:$FrontendPort" -ForegroundColor Cyan
    $env:VITE_API_TARGET = "http://localhost:$BackendPort"
    $FrontendProc = Start-Process -FilePath "npm.cmd" `
        -ArgumentList @("run", "dev", "--", "--port", $FrontendPort) `
        -WorkingDirectory (Join-Path $Root "frontend") -PassThru -WindowStyle Hidden

    Write-Host "[wait] 等待后端就绪..." -ForegroundColor DarkGray
    $Ready = $false
    for ($i = 0; $i -lt 40; $i++) {
        try {
            $req = [System.Net.HttpWebRequest]::Create("http://localhost:$BackendPort/api/health")
            $req.Proxy = $null
            $req.Timeout = 2000
            $req.ReadWriteTimeout = 2000
            $resp = $req.GetResponse()
            $code = [int]$resp.StatusCode
            $resp.Close()
            if ($code -eq 200) { $Ready = $true; break }
        } catch {
            Start-Sleep -Seconds 1
        }
    }
    if (-not $Ready) {
        Write-Host "[error] 后端在 40 秒内未就绪，请检查端口占用或依赖安装" -ForegroundColor Red
        exit 1
    }

    Write-Host ""
    Write-Host "============================================================" -ForegroundColor Green
    Write-Host " AD Data-Loop Copilot 已启动" -ForegroundColor Green
    Write-Host "   前端界面 : http://localhost:$FrontendPort"
    Write-Host "   后端 API : http://localhost:$BackendPort/docs"
    Write-Host "   健康检查 : http://localhost:$BackendPort/api/health"
    Write-Host "   提示     : 未填写 API Key 时自动进入 Demo Mock 模式"
    Write-Host "   停止服务 : 在本窗口按 Ctrl+C"
    Write-Host "============================================================" -ForegroundColor Green
    Write-Host ""

    while ((Get-Process -Id $BackendProc.Id -ErrorAction SilentlyContinue) -or (Get-Process -Id $FrontendProc.Id -ErrorAction SilentlyContinue)) {
        Start-Sleep -Seconds 1
    }
} finally {
    Write-Host ""
    Write-Host "[stop] 正在停止前后端服务..." -ForegroundColor DarkGray
    if ($FrontendProc) { Stop-Tree $FrontendProc.Id }
    if ($BackendProc) { Stop-Tree $BackendProc.Id }
    Stop-Port $FrontendPort
    Stop-Port $BackendPort
}
