param(
    [ValidateRange(1, 65535)][int]$Port = 8765,
    [switch]$CheckOnly,
    [switch]$NoBrowser
)

$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot
$pythonProbe = 'import sys, struct; sys.exit(sys.version_info[:2] != (3, 10) or struct.calcsize(''P'') != 8)'
$venvPython = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
$repoUrl = 'https://github.com/GaolengYan/DB2Daily'
$panelUrl = "http://127.0.0.1:$Port"

function Find-Python310 {
    $ErrorActionPreference = 'Continue'
    $launcher = Get-Command py.exe -ErrorAction SilentlyContinue
    if ($launcher) {
        $path = & $launcher.Source -3.10 -c 'import sys; print(sys.executable)' 2>$null
        if ($LASTEXITCODE -eq 0 -and $path -and (Test-Path -LiteralPath $path)) {
            & $path -c $pythonProbe 2>$null
            if ($LASTEXITCODE -eq 0) { return $path }
        }
    }
    $python = Get-Command python.exe -ErrorAction SilentlyContinue
    $candidates = @(
        (Join-Path $env:LocalAppData 'Programs\Python\Python310\python.exe'),
        (Join-Path $env:ProgramFiles 'Python310\python.exe')
    )
    if ($python -and $python.Source -notlike '*\WindowsApps\*') { $candidates += $python.Source }
    foreach ($candidate in $candidates) {
        if (Test-Path -LiteralPath $candidate -PathType Leaf) {
            & $candidate -c $pythonProbe 2>$null
            if ($LASTEXITCODE -eq 0) { return $candidate }
        }
    }
}

function Initialize-Python {
    $usable = $false
    if (Test-Path -LiteralPath $venvPython -PathType Leaf) {
        & { $ErrorActionPreference = 'Continue'; & $venvPython -c $pythonProbe 2>$null }
        $usable = $LASTEXITCODE -eq 0
    }
    if (-not $usable) {
        $python = Find-Python310
        if (-not $python) {
            Write-Host '正在从 Python 官网安装 Python 3.10（仅当前 Windows 用户）……'
            $installer = Join-Path $env:TEMP ("db2-python-" + [guid]::NewGuid() + ".exe")
            try {
                Invoke-WebRequest -UseBasicParsing -TimeoutSec 90 -Uri 'https://www.python.org/ftp/python/3.10.11/python-3.10.11-amd64.exe' -OutFile $installer
                $signature = Get-AuthenticodeSignature -LiteralPath $installer
                if ($signature.Status -ne 'Valid' -or $signature.SignerCertificate.Subject -notmatch 'CN=Python Software Foundation(?:,|$)') {
                    throw 'Python 安装程序签名校验失败。请从 python.org 安装 64 位 Python 3.10，再双击启动。'
                }
                $install = Start-Process -FilePath $installer -ArgumentList '/quiet InstallAllUsers=0 Include_launcher=0 Include_test=0 Include_pip=1 PrependPath=0' -Wait -PassThru
                if ($install.ExitCode -notin @(0, 3010)) { throw "Python 安装失败（退出码 $($install.ExitCode)）。" }
            } finally {
                if (Test-Path -LiteralPath $installer) { Remove-Item -LiteralPath $installer }
            }
            $python = Find-Python310
            if (-not $python) { throw '安装后未检测到 64 位 Python 3.10。请重新启动脚本。' }
        }
        Write-Host '正在创建项目的 Python 环境……'
        & $python -m venv --clear .venv
        if ($LASTEXITCODE -ne 0) { throw '创建 Python 环境失败。请检查项目所在目录是否可写。' }
    }

    $stamp = Join-Path $PSScriptRoot '.venv\requirements.sha256'
    $hash = (Get-FileHash -LiteralPath requirements.txt).Hash
    $currentHash = if (Test-Path -LiteralPath $stamp) { (Get-Content -LiteralPath $stamp -Raw).Trim() }
    & { $ErrorActionPreference = 'Continue'; & $venvPython -c 'import cv2, numpy, airtest, bd2_web' 2>$null }
    if ($LASTEXITCODE -ne 0 -or $hash -ne $currentHash) {
        Write-Host '正在检查并安装 Python 依赖，首次安装可能需要几分钟……'
        & $venvPython -m pip install --disable-pip-version-check -r requirements.txt
        if ($LASTEXITCODE -ne 0) { throw '依赖安装失败。请检查网络后重试。' }
        & $venvPython -c 'import cv2, numpy, airtest, bd2_web'
        if ($LASTEXITCODE -ne 0) { throw '依赖安装后仍无法启动面板，请查看上方报错。' }
        Set-Content -LiteralPath $stamp -Value $hash -Encoding Ascii
    }
}

function Initialize-Adb {
    $toolsRoot = Join-Path $PSScriptRoot '.startup-tools'
    $platformTools = Join-Path $toolsRoot 'platform-tools'
    $localAdb = Join-Path $platformTools 'adb.exe'
    if (Test-Path -LiteralPath $localAdb -PathType Leaf) { $env:Path = "$platformTools;$env:Path" }
    if (Get-Command adb.exe -ErrorAction SilentlyContinue) { return }

    Write-Host '正在从 Google 下载 Android Platform Tools……'
    $staging = Join-Path $toolsRoot ([guid]::NewGuid().ToString('N'))
    New-Item -ItemType Directory -Path $staging -Force | Out-Null
    $archive = Join-Path $staging 'platform-tools.zip'
    try {
        Invoke-WebRequest -UseBasicParsing -TimeoutSec 90 -Uri 'https://dl.google.com/android/repository/platform-tools-latest-windows.zip' -OutFile $archive
        Expand-Archive -LiteralPath $archive -DestinationPath $staging
        $extracted = Join-Path $staging 'platform-tools'
        if (-not (Test-Path -LiteralPath (Join-Path $extracted 'adb.exe') -PathType Leaf)) {
            throw '下载包未包含 adb.exe，请重试。'
        }
        if (Test-Path -LiteralPath $platformTools) {
            throw "Platform Tools 安装目录不完整，请移走该目录再重试：$platformTools"
        }
        Move-Item -LiteralPath $extracted -Destination $platformTools
    } finally {
        # Staging is a newly generated directory underneath the project's tool cache.
        $resolved = (Resolve-Path -LiteralPath $staging).Path
        $cache = (Resolve-Path -LiteralPath $toolsRoot).Path
        if ((Split-Path -Parent $resolved) -eq $cache) { Remove-Item -LiteralPath $resolved -Recurse -Force }
    }
    $env:Path = "$platformTools;$env:Path"
}

function Show-UpdateStatus {
    $ErrorActionPreference = 'Continue'
    $git = Get-Command git.exe -ErrorAction SilentlyContinue
    if (-not $git -or -not (Test-Path -LiteralPath '.git')) {
        Write-Host "ZIP 下载版请登录 GitHub 查看更新。通过 Git 克隆此私有仓库后可自动比较版本。$repoUrl"
        return
    }

    $env:GIT_TERMINAL_PROMPT = '0'
    $env:GCM_INTERACTIVE = 'Never'
    try {
        $remote = & $git.Source -c http.lowSpeedLimit=1 -c http.lowSpeedTime=8 ls-remote --exit-code "$repoUrl.git" refs/heads/main 2>$null
        if ($LASTEXITCODE -ne 0 -or -not $remote) {
            Write-Warning '暂时无法检查 GitHub。请检查网络或 GitHub 登录权限，本地仍可启动。'
            return
        }
        $head = & $git.Source rev-parse HEAD
        $remoteHead = ($remote -split '\s+')[0]
        if ($head -eq $remoteHead) {
            Write-Host 'GitHub main 与本地版本一致。'
        } elseif ((& $git.Source branch --show-current) -eq 'main') {
            Write-Host ('本地与 GitHub main 的版本不同（本地 {0}，远端 {1}）。如需更新，请先关闭面板并运行 git pull --ff-only。' -f $head.Substring(0, 7), $remoteHead.Substring(0, 7))
        } else {
            Write-Host '当前使用其他 Git 分支。请在 GitHub 查看 main 上的最新版本。'
        }
    } finally {
        Remove-Item Env:GIT_TERMINAL_PROMPT,Env:GCM_INTERACTIVE -ErrorAction SilentlyContinue
    }
}

function Get-PanelHealth {
    try {
        $health = Invoke-RestMethod -Uri "$panelUrl/api/health" -TimeoutSec 1
        return $health.service -eq 'bd2-daily-runner'
    } catch {
        return $false
    }
}

try {
    Write-Host 'BD2 Daily Runner · 启动检查'
    Show-UpdateStatus
    Initialize-Python
    Initialize-Adb
    & adb.exe version | Select-Object -First 1
    if ($LASTEXITCODE -ne 0) { throw 'ADB 无法运行。请检查 Android Platform Tools。' }
    Write-Host '环境检查已通过。'
    if ($CheckOnly) { exit 0 }

    if (Get-PanelHealth) {
        if (-not $NoBrowser) { Start-Process $panelUrl }
        Write-Host "控制面板已在运行，地址 $panelUrl"
        exit 0
    }

    $probe = [Net.Sockets.TcpClient]::new()
    try {
        $probe.Connect([Net.IPAddress]::Loopback, $Port)
    } catch [Net.Sockets.SocketException] {
        # The local port refused the probe and is available for the panel.
    } finally {
        $occupied = $probe.Connected
        $probe.Dispose()
    }
    if ($occupied) { throw "端口 $Port 已被占用。请关闭旧面板，或运行 start-web.cmd -Port 8766。" }

    $panel = Start-Process -FilePath $venvPython -ArgumentList @('-u', 'bd2_web.py', '--port', $Port) -NoNewWindow -PassThru
    try {
        $deadline = [DateTime]::UtcNow.AddSeconds(20)
        do {
            if ($panel.HasExited) { throw '控制面板启动失败。端口被占用时，可用 start-web.cmd -Port 8766。' }
            $ready = Get-PanelHealth
            if (-not $ready) { Start-Sleep -Milliseconds 200 }
        } until ($ready -or [DateTime]::UtcNow -ge $deadline)
        if (-not $ready) { throw '等不到控制面板响应，请重试。' }
        if (-not $NoBrowser) { Start-Process $panelUrl }
        Write-Host '请保持这个窗口开启，在网页中查看手机连接和 USB 调试状态。'
        $panel.WaitForExit()
        exit $panel.ExitCode
    } finally {
        if (-not $panel.HasExited) { Stop-Process -Id $panel.Id }
    }
} catch {
    Write-Host $_.Exception.Message -ForegroundColor Red
    exit 1
}
