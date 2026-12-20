# 运行端到端测试：启动独立数据目录的服务(8699) -> 运行 test_e2e.py -> 关闭服务
param([string]$Tag = "")
if (-not $Tag) { $Tag = Get-Date -Format "HHmmss" }
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$dataDir = Join-Path $root "server\data_test_$Tag"
$env:DOCHUB_PORT = "8699"
$env:DOCHUB_DATA = $dataDir
$env:DOCHUB_URL = "http://127.0.0.1:8699"
$env:DOCHUB_DATA_TEST = $dataDir
$env:PYTHONIOENCODING = "utf-8"
$logOut = Join-Path $PSScriptRoot "server_out_$Tag.log"
$proc = Start-Process -FilePath "python" -ArgumentList "-X", "utf8", "app.py" -WorkingDirectory (Join-Path $root "server") -PassThru -WindowStyle Hidden -RedirectStandardOutput $logOut -RedirectStandardError "$logOut.err"
try {
    $ready = $false
    for ($i = 0; $i -lt 30; $i++) {
        Start-Sleep -Milliseconds 500
        try {
            $r = Invoke-WebRequest -Uri "http://127.0.0.1:8699/api/health" -UseBasicParsing -TimeoutSec 2
            if ($r.StatusCode -eq 200) { $ready = $true; break }
        } catch { }
    }
    if (-not $ready) { throw "test server failed to start" }
    $outFile = Join-Path $PSScriptRoot "e2e_console_$Tag.txt"
    $errFile = Join-Path $PSScriptRoot "e2e_err_$Tag.txt"
    $tp = Start-Process -FilePath "python" -ArgumentList "-X", "utf8", (Join-Path $PSScriptRoot "test_e2e.py") -PassThru -Wait -NoNewWindow -RedirectStandardOutput $outFile -RedirectStandardError $errFile
    Write-Output "E2E_EXIT=$($tp.ExitCode) DATA=$dataDir OUT=$outFile"
    exit $tp.ExitCode
} finally {
    if ($proc -and -not $proc.HasExited) { Stop-Process -Id $proc.Id -Force }
}
