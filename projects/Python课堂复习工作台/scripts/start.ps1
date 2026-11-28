$ErrorActionPreference = 'Stop'
$env:NEXT_TELEMETRY_DISABLED = '1'
$project = Split-Path -Parent $PSScriptRoot
$backend = Join-Path $project 'backend'
$frontend = Join-Path $project 'frontend'
$python = Join-Path $backend '.venv\Scripts\python.exe'
$nextCli = Join-Path $frontend 'node_modules\next\dist\bin\next'
$webUrl = 'http://127.0.0.1:3000'
$apiUrl = 'http://127.0.0.1:8000/api/v1/health'
$node = Get-Command node.exe -ErrorAction SilentlyContinue
$build = Join-Path $frontend '.next/BUILD_ID'
if (-not $node -or -not (Test-Path -LiteralPath $python) -or -not (Test-Path -LiteralPath $build)) {
    throw '工作台缺少运行环境或构建文件。请查看同一文件夹的 README.md。'
}

$logs = Join-Path $project 'data'
New-Item -Path $logs -ItemType Directory -Force | Out-Null
$backendProcess = $null
$frontendProcess = $null

function Get-WorkbenchListener([int]$port) {
    $listeners = @(Get-NetTCPConnection -State Listen -LocalPort $port -ErrorAction SilentlyContinue)
    if ($listeners.Count -eq 0) { return $null }
    if ($listeners.Count -eq 1 -and $listeners[0].LocalAddress -eq '127.0.0.1') {
        $owner = Get-CimInstance -ClassName Win32_Process -Filter "ProcessId = $($listeners[0].OwningProcess)"
        if ($port -eq 3000 -and $owner.Name -eq 'node.exe' -and $owner.CommandLine -like "*$nextCli* start *") {
            return Get-Process -Id $owner.ProcessId
        }
        if ($port -eq 8000 -and $owner.Name -eq 'python.exe' -and $owner.CommandLine -like '*-m uvicorn app.main:app*') {
            $parent = Get-CimInstance -ClassName Win32_Process -Filter "ProcessId = $($owner.ParentProcessId)"
            if ($owner.ExecutablePath -eq $python -or $parent.ExecutablePath -eq $python) {
                return Get-Process -Id $owner.ProcessId
            }
        }
    }
    throw "端口 $port 已被其他程序使用。关闭占用它的程序后，再双击启动工作台。"
}

function Wait-LocalService([string]$url, $process) {
    for ($attempt = 0; $attempt -lt 30; $attempt++) {
        $process.Refresh()
        if ($process.HasExited) { throw "工作台服务提前退出。可在 data 文件夹查看启动日志。" }
        try {
            $response = Invoke-WebRequest -UseBasicParsing -Uri $url -TimeoutSec 2
            if ($response.StatusCode -eq 200) { return }
        } catch {
            Start-Sleep -Milliseconds 350
        }
    }
    throw '工作台暂未响应。可在 data 文件夹查看启动日志。'
}

$startupLock = [System.Threading.Mutex]::new($false, 'Local\PythonReviewWorkbench-3000-8000')
$lockTaken = $false
try {
    try {
        try { $lockTaken = $startupLock.WaitOne(20000) }
        catch [System.Threading.AbandonedMutexException] { $lockTaken = $true }
        if (-not $lockTaken) { throw '另一个窗口正在启动工作台，请稍后再双击。' }

        $runningBackend = Get-WorkbenchListener 8000
        $runningFrontend = Get-WorkbenchListener 3000
        if (-not $runningBackend) {
            $backendProcess = Start-Process -FilePath $python -ArgumentList '-m uvicorn app.main:app --host 127.0.0.1 --port 8000 --no-access-log' -WorkingDirectory $backend -WindowStyle Hidden -PassThru -RedirectStandardError (Join-Path $logs 'backend.stderr.log') -RedirectStandardOutput (Join-Path $logs 'backend.stdout.log')
            $runningBackend = $backendProcess
        }
        Wait-LocalService $apiUrl $runningBackend
        if (-not $runningFrontend) {
            $frontendProcess = Start-Process -FilePath $node.Source -ArgumentList "`"$nextCli`" start -H 127.0.0.1 -p 3000" -WorkingDirectory $frontend -WindowStyle Hidden -PassThru -RedirectStandardError (Join-Path $logs 'frontend.stderr.log') -RedirectStandardOutput (Join-Path $logs 'frontend.stdout.log')
            $runningFrontend = $frontendProcess
        }
        Wait-LocalService $webUrl $runningFrontend
    } finally {
        if ($lockTaken) { $startupLock.ReleaseMutex() }
        $startupLock.Dispose()
    }
    Start-Process $webUrl
    Write-Host "工作台已打开 $webUrl"
    if ($backendProcess -or $frontendProcess) {
        Read-Host '使用完毕后，在此窗口按 Enter 停止本次启动的服务' | Out-Null
    }
} finally {
    if ($frontendProcess -and -not $frontendProcess.HasExited) { Stop-Process -InputObject $frontendProcess }
    if ($backendProcess -and -not $backendProcess.HasExited) {
        $ownedChildren = Get-CimInstance -ClassName Win32_Process -Filter "ParentProcessId = $($backendProcess.Id)" |
            Where-Object { $_.Name -eq 'python.exe' -and $_.CommandLine -like '*uvicorn app.main:app*' }
        foreach ($child in $ownedChildren) { Stop-Process -Id $child.ProcessId -ErrorAction SilentlyContinue }
        Stop-Process -InputObject $backendProcess -ErrorAction SilentlyContinue
    }
}
