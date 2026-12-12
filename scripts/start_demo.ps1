<#
.SYNOPSIS
    Starts the MuleTrace 2.0 integrated demonstration stack (Core FastAPI backend + Secure Demo Gateway).

.DESCRIPTION
    Resolves the repository root regardless of current directory, validates Python (.venv),
    XGBoost artifacts, frontend bundle (dashboard/dist), and banking databases, loads existing
    credentials without printing secrets (or initializes an isolated fresh database when
    -InitFreshDemo is explicitly passed), launches the loopback core API on port 8000 and the
    demo gateway on port 8001, and handles clean shutdown on Ctrl+C.

.PARAMETER Mode
    LocalOnly  (default): Binds gateway strictly to 127.0.0.1:8001 for laptop testing.
    PrivateLan          : Binds gateway to 0.0.0.0:8001 and configures LAN origin from the
                          laptop's active Wi-Fi/hotspot private IPv4 for physical phone pairing.

.PARAMETER InitFreshDemo
    Explicit opt-in to generate local cryptographic keys and initialize a NEW synthetic SQLite
    database directory when credentials are not already configured. Refuses to overwrite keys
    for an existing initialized database.

.PARAMETER DataDir
    Optional banking SQLite data directory override (defaults to MULETRACE_DATA_DIR or repo data/).

.PARAMETER ReplayDir
    Optional isolated synthetic scenario replay directory (defaults to MULETRACE_REPLAY_DIR or data/replay_demo).

.PARAMETER LanIp
    Optional private LAN IPv4 override used when -Mode PrivateLan is selected.

.PARAMETER CorePort
    Core backend loopback port (default: 8000).

.PARAMETER GatewayPort
    Demo gateway port (default: 8001).

.PARAMETER CheckOnly
    Validate prerequisites, environment readiness, ports, and URLs without starting servers.
#>
[CmdletBinding()]
param(
    [ValidateSet("LocalOnly", "PrivateLan")]
    [string]$Mode = "LocalOnly",
    [switch]$InitFreshDemo,
    [string]$DataDir = "",
    [string]$ReplayDir = "",
    [string]$LanIp = "",
    [int]$CorePort = 8000,
    [int]$GatewayPort = 8001,
    [switch]$CheckOnly
)

$ErrorActionPreference = "Stop"

function Write-Info {
    param([string]$Message)
    Write-Host "[MuleTrace] $Message" -ForegroundColor Cyan
}

function Write-Ok {
    param([string]$Message)
    Write-Host "[MuleTrace] OK: $Message" -ForegroundColor Green
}

function Write-WarnLine {
    param([string]$Message)
    Write-Host "[MuleTrace] WARN: $Message" -ForegroundColor Yellow
}

function New-RandomHexKey {
    param([int]$Bytes = 32)
    $buf = New-Object byte[] $Bytes
    $rng = [System.Security.Cryptography.RandomNumberGenerator]::Create()
    try {
        $rng.GetBytes($buf)
    } finally {
        $rng.Dispose()
    }
    return ([System.BitConverter]::ToString($buf) -replace '-', '').ToLowerInvariant()
}

function New-UrlSafeToken {
    param([int]$Bytes = 24)
    $buf = New-Object byte[] $Bytes
    $rng = [System.Security.Cryptography.RandomNumberGenerator]::Create()
    try {
        $rng.GetBytes($buf)
    } finally {
        $rng.Dispose()
    }
    return ([Convert]::ToBase64String($buf) -replace '\+', '-' -replace '/', '_' -replace '=', '')
}

function Import-DotEnvWithoutPrintingSecrets {
    param([string]$EnvFilePath)
    if (-not (Test-Path -LiteralPath $EnvFilePath -PathType Leaf)) {
        return @()
    }
    $loaded = @()
    foreach ($rawLine in Get-Content -LiteralPath $EnvFilePath -Encoding UTF8) {
        $line = $rawLine.Trim()
        if (-not $line -or $line.StartsWith("#") -or -not $line.Contains("=")) {
            continue
        }
        if ($line.StartsWith("export ")) {
            $line = $line.Substring(7).Trim()
        }
        $parts = $line.Split("=", 2)
        $key = $parts[0].Trim()
        $val = $parts[1].Trim()
        if ($val.Length -ge 2 -and (($val.StartsWith('"') -and $val.EndsWith('"')) -or ($val.StartsWith("'") -and $val.EndsWith("'")))) {
            $val = $val.Substring(1, $val.Length - 2)
        }
        if ($key -and -not [Environment]::GetEnvironmentVariable($key, "Process") -and $val) {
            [Environment]::SetEnvironmentVariable($key, $val, "Process")
            $loaded += $key
        }
    }
    return $loaded
}

function Test-PortInUse {
    param([int]$Port)
    try {
        $conns = Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue
        if ($conns) {
            return $conns | Select-Object -First 1
        }
    } catch {
        # Fallback below if Get-NetTCPConnection is restricted
    }
    $client = New-Object System.Net.Sockets.TcpClient
    try {
        $iar = $client.BeginConnect("127.0.0.1", $Port, $null, $null)
        $connected = $iar.AsyncWaitHandle.WaitOne(200, $false)
        if ($connected -and $client.Connected) {
            $client.EndConnect($iar)
            return @{ OwningProcess = "unknown" }
        }
    } catch {
        # Port not listening
    } finally {
        $client.Dispose()
    }
    return $null
}

function Get-PrivateLanIpv4 {
    param([string]$OverrideIp)
    if ($OverrideIp) {
        return $OverrideIp.Trim()
    }
    $excludedPattern = 'Loopback|vEthernet|WSL|Hyper-V|VirtualBox|VMware|TAP|TUN|WireGuard|Tailscale|ZeroTier|Bluetooth|Pseudo|Npcap'
    $candidates = @()
    try {
        $ifaces = [System.Net.NetworkInformation.NetworkInterface]::GetAllNetworkInterfaces() | Where-Object {
            $_.OperationalStatus -eq 'Up' -and
            $_.NetworkInterfaceType -ne 'Loopback' -and
            $_.Name -notmatch $excludedPattern -and
            $_.Description -notmatch $excludedPattern
        }
        foreach ($iface in $ifaces) {
            $props = $iface.GetIPProperties()
            foreach ($uni in $props.UnicastAddresses) {
                if ($uni.Address.AddressFamily -eq [System.Net.Sockets.AddressFamily]::InterNetwork) {
                    $ip = $uni.Address.IPAddressToString
                    if ($ip -notlike '127.*' -and $ip -notlike '169.254.*' -and ($ip -match '^(10\.|192\.168\.|172\.(1[6-9]|2[0-9]|3[0-1])\.)')) {
                        $priority = if ($iface.NetworkInterfaceType -eq 'Wireless80211' -or $iface.Name -match 'Wi-Fi|WLAN|Wireless') { 0 } else { 1 }
                        $candidates += [PSCustomObject]@{ IPAddress = $ip; Priority = $priority }
                    }
                }
            }
        }
        if ($candidates.Count -gt 0) {
            return ($candidates | Sort-Object Priority | Select-Object -First 1).IPAddress
        }
    } catch {
        # Fallback below
    }
    try {
        $adapters = Get-NetAdapter -ErrorAction SilentlyContinue | Where-Object {
            $_.Status -eq 'Up' -and $_.Name -notmatch $excludedPattern -and $_.InterfaceDescription -notmatch $excludedPattern
        }
        $validIndices = @()
        if ($adapters) {
            $validIndices = @($adapters | Select-Object -ExpandProperty ifIndex)
        }
        $ips = Get-NetIPAddress -AddressFamily IPv4 -ErrorAction SilentlyContinue | Where-Object {
            $_.IPAddress -notlike '127.*' -and
            $_.IPAddress -notlike '169.254.*' -and
            ($_.IPAddress -match '^(10\.|192\.168\.|172\.(1[6-9]|2[0-9]|3[0-1])\.)') -and
            ($validIndices.Count -eq 0 -or $validIndices -contains $_.InterfaceIndex)
        }
        $preferred = $ips | Sort-Object -Property @{
            Expression = {
                $alias = $_.InterfaceAlias
                if ($alias -match 'Wi-Fi|WLAN|Wireless|Local Area Connection\*') { 0 }
                elseif ($alias -match 'Ethernet') { 1 }
                else { 2 }
            }
        }, InterfaceMetric
        $chosen = $preferred | Select-Object -First 1
        if ($chosen) {
            return $chosen.IPAddress
        }
    } catch {
        # Fall back omitted so virtual host-only IPs are not selected blindly
    }
    return $null
}

# 1. Locate repository root regardless of current directory
$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$RepoRoot = (Resolve-Path (Join-Path $ScriptDir "..")).Path
Set-Location $RepoRoot
Write-Info "Repository root: $RepoRoot"

# 2. Locate and configure Python virtual environment
$VenvActivate = Join-Path $RepoRoot ".venv\Scripts\Activate.ps1"
$PythonExe = Join-Path $RepoRoot ".venv\Scripts\python.exe"
if (-not (Test-Path -LiteralPath $PythonExe -PathType Leaf)) {
    throw "Virtual environment Python not found at '$PythonExe'. Create .venv and install dependencies first."
}
if (Test-Path -LiteralPath $VenvActivate -PathType Leaf) {
    . $VenvActivate
}
Write-Ok "Using Python: $PythonExe"

# 3. Configure PYTHONPATH cleanly
$SrcPath = Join-Path $RepoRoot "src"
$ExistingPyPath = $env:PYTHONPATH
$PathParts = @($RepoRoot, $SrcPath)
if ($ExistingPyPath) {
    $PathParts += ($ExistingPyPath -split [IO.Path]::PathSeparator | Where-Object { $_ })
}
$env:PYTHONPATH = ($PathParts | Select-Object -Unique) -join [IO.Path]::PathSeparator

# 4. Verify required Python dependencies & compiled frontend bundle
& $PythonExe -c "import fastapi, uvicorn, httpx, qrcode, xgboost, pydantic" 2>$null
if ($LASTEXITCODE -ne 0) {
    throw "Required Python packages (fastapi, uvicorn, httpx, qrcode, xgboost, pydantic) are missing in .venv."
}
Write-Ok "Python dependencies verified"

$DistIndex = Join-Path $RepoRoot "dashboard\dist\index.html"
if (-not (Test-Path -LiteralPath $DistIndex -PathType Leaf)) {
    throw "Compiled frontend not found at '$DistIndex'. Run 'npm --prefix dashboard run build' before starting."
}
Write-Ok "Frontend production bundle verified: dashboard/dist"

# 5. Check required ML models & historical analytical artifacts
$ModelDir = Join-Path $RepoRoot "artifacts\xgb"
$RequiredModels = @("xgb_HDFC.json", "xgb_ICIC.json", "xgb_PYTM.json", "xgb_SBIN.json")
foreach ($m in $RequiredModels) {
    $modelPath = Join-Path $ModelDir $m
    if (-not (Test-Path -LiteralPath $modelPath -PathType Leaf)) {
        Write-WarnLine "Missing bank XGBoost model artifact: $modelPath"
    }
}
$env:MULETRACE_XGB_MODEL_DIR = $ModelDir
if (Test-Path -LiteralPath (Join-Path $RepoRoot "artifacts\meta.json") -PathType Leaf) {
    Write-Ok "Analytical artifacts and XGBoost directory configured ($ModelDir)"
} else {
    Write-WarnLine "artifacts/meta.json missing; analytics endpoint may report unavailable overview."
}

# 6 & 7. Load .env (without printing secrets) and inspect database/credential paths
$DotEnvPath = Join-Path $RepoRoot ".env"
$LoadedEnvKeys = Import-DotEnvWithoutPrintingSecrets -EnvFilePath $DotEnvPath
if ($LoadedEnvKeys.Count -gt 0) {
    Write-Info ("Loaded environment keys from .env: " + ($LoadedEnvKeys -join ", "))
}

if ($DataDir) {
    $ResolvedDataDir = $DataDir
} elseif ($env:MULETRACE_DATA_DIR) {
    $ResolvedDataDir = $env:MULETRACE_DATA_DIR
} else {
    $DefaultHub = Join-Path $RepoRoot "data\hub.db"
    if (Test-Path -LiteralPath $DefaultHub -PathType Leaf) {
        $ResolvedDataDir = Join-Path $RepoRoot "data"
    } else {
        $ResolvedDataDir = Join-Path $RepoRoot "data\demo_runtime"
    }
}
if (-not [IO.Path]::IsPathRooted($ResolvedDataDir)) {
    $ResolvedDataDir = Join-Path $RepoRoot $ResolvedDataDir
}
$env:MULETRACE_DATA_DIR = $ResolvedDataDir

if ($ReplayDir) {
    $ResolvedReplayDir = $ReplayDir
} elseif ($env:MULETRACE_REPLAY_DIR) {
    $ResolvedReplayDir = $env:MULETRACE_REPLAY_DIR
} else {
    $DataParent = Split-Path -Parent $ResolvedDataDir
    $DataLeaf = Split-Path -Leaf $ResolvedDataDir
    if ($DataLeaf -eq "banking" -and $DataParent) {
        $ResolvedReplayDir = Join-Path $DataParent "replay"
    } elseif ($ResolvedDataDir -ne (Join-Path $RepoRoot "data")) {
        $ResolvedReplayDir = "${ResolvedDataDir}_replay"
    } else {
        $ResolvedReplayDir = Join-Path $RepoRoot "data\replay_demo"
    }
}
if (-not [IO.Path]::IsPathRooted($ResolvedReplayDir)) {
    $ResolvedReplayDir = Join-Path $RepoRoot $ResolvedReplayDir
}
$env:MULETRACE_REPLAY_DIR = $ResolvedReplayDir

$HubDbPath = Join-Path $ResolvedDataDir "hub.db"
$HasExistingDb = Test-Path -LiteralPath $HubDbPath -PathType Leaf
$ReplayScenariosDir = Join-Path $ResolvedReplayDir "scenarios"
$HasExistingReplayScenarios = Test-Path -LiteralPath $ReplayScenariosDir -PathType Container
$HasTokenKeys = [bool]$env:MULETRACE_TOKEN_KEYS
$HasBankKeys = [bool]$env:MULETRACE_BANK_AUTH_KEYS
$HasAnalystKeys = [bool]$env:MULETRACE_ANALYST_KEYS
$AllCoreCredsPresent = $HasTokenKeys -and $HasBankKeys -and $HasAnalystKeys

Write-Info ("Credential status: MULETRACE_TOKEN_KEYS={0}, MULETRACE_BANK_AUTH_KEYS={1}, MULETRACE_ANALYST_KEYS={2}" -f `
    ($(if ($HasTokenKeys) { "SET" } else { "MISSING" })), `
    ($(if ($HasBankKeys) { "SET" } else { "MISSING" })), `
    ($(if ($HasAnalystKeys) { "SET" } else { "MISSING" })))

# 8 & 9. Enforce DB key consistency; only generate keys on fresh DB when -InitFreshDemo is passed
if (-not $AllCoreCredsPresent) {
    if ($HasExistingDb) {
        throw ("Initialized database already exists at '$ResolvedDataDir', but core keys are missing from environment/.env. " +
            "Refusing to regenerate keys for an existing database (which would mismatch tokenized accounts). " +
            "Restore matching keys into .env, or pass -InitFreshDemo with a new -DataDir (e.g. data\demo_live).")
    }
    if ($HasExistingReplayScenarios) {
        throw ("Existing scenario replay directory '$ResolvedReplayDir' already exists with prior keys, while core keys are missing. " +
            "Pass -ReplayDir with a fresh directory alongside -DataDir (or let -InitFreshDemo pair a clean directory).")
    }
    if (-not $InitFreshDemo) {
        throw ("Core banking credentials are missing. Provide them in .env/environment, or re-run with " +
            "-InitFreshDemo to initialize a fresh synthetic demo database at '$ResolvedDataDir'.")
    }
    Write-Info "Initializing fresh synthetic database, scenarios, and keys at '$ResolvedDataDir' (-InitFreshDemo)..."
    $env:MULETRACE_TOKEN_KEYS = (@{ v1 = (New-RandomHexKey) } | ConvertTo-Json -Compress)
    $env:MULETRACE_BANK_AUTH_KEYS = (@{
        HDFC = @{ k1 = (New-RandomHexKey) }
        ICIC = @{ k1 = (New-RandomHexKey) }
        PYTM = @{ k1 = (New-RandomHexKey) }
        SBIN = @{ k1 = (New-RandomHexKey) }
    } | ConvertTo-Json -Compress)
    $env:MULETRACE_ANALYST_KEYS = (@{
        analyst_demo = @{ role = "ANALYST"; secret = (New-RandomHexKey) }
    } | ConvertTo-Json -Compress)

    if (-not $CheckOnly) {
        & $PythonExe (Join-Path $RepoRoot "scripts\init_banks.py") --data-dir $ResolvedDataDir
        if ($LASTEXITCODE -ne 0) {
            throw "Failed to initialize synthetic banking databases at '$ResolvedDataDir'."
        }
        & $PythonExe -c "import os; from pathlib import Path; from api.scenario_replay import ensure_scenario_context, scenario_data_dir; r=Path(os.environ['MULETRACE_REPLAY_DIR']); [ensure_scenario_context(scenario_data_dir(s, r), s) for s in ('SCN-04','SCN-05','SCN-06')]"
        if ($LASTEXITCODE -ne 0) {
            throw "Failed to initialize investigation scenario replay contexts at '$ResolvedReplayDir'."
        }
        if (-not (Test-Path -LiteralPath $DotEnvPath -PathType Leaf)) {
            $EnvLines = @(
                "# Local synthetic MuleTrace 2.0 runtime configuration (ignored by Git)",
                "MULETRACE_DATA_DIR=$ResolvedDataDir",
                "MULETRACE_REPLAY_DIR=$ResolvedReplayDir",
                "MULETRACE_XGB_MODEL_DIR=$ModelDir",
                "MULETRACE_TOKEN_KEYS=$($env:MULETRACE_TOKEN_KEYS)",
                "MULETRACE_BANK_AUTH_KEYS=$($env:MULETRACE_BANK_AUTH_KEYS)",
                "MULETRACE_ANALYST_KEYS=$($env:MULETRACE_ANALYST_KEYS)"
            )
            Set-Content -LiteralPath $DotEnvPath -Value $EnvLines -Encoding UTF8
            Write-Ok "Saved matched demo credentials and DB/replay paths to .env for subsequent restarts (never printed)"
        }
        Write-Ok "Initialized fresh primary DB ($ResolvedDataDir) and scenario replay ($ResolvedReplayDir)"
    } else {
        Write-Ok "Fresh synthetic keys prepared (CheckOnly skipped DB/scenario/.env creation)"
    }
} elseif (-not $HasExistingDb) {
    if ($InitFreshDemo) {
        if (-not $CheckOnly) {
            & $PythonExe (Join-Path $RepoRoot "scripts\init_banks.py") --data-dir $ResolvedDataDir
            if ($LASTEXITCODE -ne 0) {
                throw "Failed to initialize synthetic banking databases at '$ResolvedDataDir'."
            }
            & $PythonExe -c "import os; from pathlib import Path; from api.scenario_replay import ensure_scenario_context, scenario_data_dir; r=Path(os.environ['MULETRACE_REPLAY_DIR']); [ensure_scenario_context(scenario_data_dir(s, r), s) for s in ('SCN-04','SCN-05','SCN-06')]"
            if ($LASTEXITCODE -ne 0) {
                throw "Failed to initialize investigation scenario replay contexts at '$ResolvedReplayDir'."
            }
            Write-Ok "Initialized synthetic banking DB and scenario replay using configured keys"
        }
    } else {
        Write-WarnLine "No hub.db found at '$ResolvedDataDir'. Run scripts\init_banks.py --data-dir `"$ResolvedDataDir`" or pass -InitFreshDemo."
    }
} else {
    Write-Ok "Reusing existing database ($ResolvedDataDir), replay ($ResolvedReplayDir), and configured credentials"
}

# 10 & 11. Operator token generation and clipboard copy
$OpToken = $env:MULETRACE_DEMO_OPERATOR_TOKEN
if (-not $OpToken -or $OpToken.Trim().Length -lt 12) {
    $OpToken = New-UrlSafeToken -Bytes 24
    $env:MULETRACE_DEMO_OPERATOR_TOKEN = $OpToken
    Write-Ok "Generated session operator token ($($OpToken.Length) chars; not printed to console)"
} else {
    Write-Ok "Using configured MULETRACE_DEMO_OPERATOR_TOKEN ($($OpToken.Trim().Length) chars; not printed to console)"
}

if (-not $CheckOnly) {
    try {
        Set-Clipboard -Value $OpToken
        Write-Ok "Operator token copied to clipboard (paste into Bank Command Centre sign-in)"
    } catch {
        Write-WarnLine "Could not copy operator token to clipboard in this terminal session."
    }
}

# 12 & 13 & LAN mode configuration
$env:MULETRACE_CORE_API_URL = "http://127.0.0.1:$CorePort"
$env:MULETRACE_GATEWAY_PORT = "$GatewayPort"
$env:MULETRACE_PAIR_ENTRY_PATH = "/"

if ($Mode -eq "PrivateLan") {
    $DetectedLanIp = Get-PrivateLanIpv4 -OverrideIp $LanIp
    if (-not $DetectedLanIp) {
        throw "PrivateLan mode requested, but no active Wi-Fi/Ethernet private IPv4 was found. Pass -LanIp <your-ip> or set MULETRACE_LAN_ORIGIN."
    }
    $env:MULETRACE_GATEWAY_HOST = "0.0.0.0"
    $env:MULETRACE_PAIRING_MODE = "private_lan"
    $env:MULETRACE_LAN_ORIGIN = "http://${DetectedLanIp}:${GatewayPort}"
    Write-Ok "PrivateLan mode active (Gateway: 0.0.0.0:$GatewayPort, LAN origin: $($env:MULETRACE_LAN_ORIGIN), Core API stays 127.0.0.1:$CorePort)"
} else {
    $env:MULETRACE_GATEWAY_HOST = "127.0.0.1"
    $env:MULETRACE_PAIRING_MODE = "local_only"
    Remove-Item Env:MULETRACE_LAN_ORIGIN -ErrorAction SilentlyContinue
    Remove-Item Env:MULETRACE_DEMO_LAN_URL -ErrorAction SilentlyContinue
    Write-Ok "LocalOnly mode active (Gateway host: 127.0.0.1:$GatewayPort, Core API: 127.0.0.1:$CorePort; physical phone pairing requires -Mode PrivateLan)"
}

# 14. Port conflict checks
$CoreConflict = Test-PortInUse -Port $CorePort
if ($CoreConflict) {
    throw "Port $CorePort is already in use (PID: $($CoreConflict.OwningProcess)). Stop the existing process or pass -CorePort."
}
$GwConflict = Test-PortInUse -Port $GatewayPort
if ($GwConflict) {
    throw "Port $GatewayPort is already in use (PID: $($GwConflict.OwningProcess)). Stop the existing process or pass -GatewayPort."
}
Write-Ok "Ports $CorePort and $GatewayPort are available"

if ($CheckOnly) {
    Write-Ok "Preflight check complete (-CheckOnly). Exiting without starting servers."
    Write-Host "  Operator UI : http://127.0.0.1:$GatewayPort/#/bank"
    Write-Host "  Laptop Sim  : http://127.0.0.1:$GatewayPort/#/pair"
    if ($Mode -eq "PrivateLan" -and $env:MULETRACE_LAN_ORIGIN) {
        Write-Host "  Phone LAN   : $($env:MULETRACE_LAN_ORIGIN)/#/pair"
    } else {
        Write-Host "  Note        : LocalOnly mode binds to 127.0.0.1 only (use -Mode PrivateLan for physical phone QR)."
    }
    exit 0
}

$LogDir = Join-Path $RepoRoot "data\logs"
if (-not (Test-Path -LiteralPath $LogDir -PathType Container)) {
    New-Item -ItemType Directory -Path $LogDir -Force | Out-Null
}
$CoreOutLog = Join-Path $LogDir "core_api.out.log"
$CoreErrLog = Join-Path $LogDir "core_api.err.log"
$GwOutLog = Join-Path $LogDir "gateway.out.log"
$GwErrLog = Join-Path $LogDir "gateway.err.log"

$CoreProc = $null
$GwProc = $null

try {
    # 15. Start Core FastAPI backend on loopback only
    Write-Info "Starting core backend on 127.0.0.1:$CorePort..."
    $CoreProc = Start-Process -FilePath $PythonExe `
        -ArgumentList "-u", "-m", "uvicorn", "api.main:app", "--host", "127.0.0.1", "--port", "$CorePort" `
        -WorkingDirectory $RepoRoot `
        -RedirectStandardOutput $CoreOutLog `
        -RedirectStandardError $CoreErrLog `
        -NoNewWindow -PassThru

    # 16. Wait for /health ready = True
    $Deadline = (Get-Date).AddSeconds(60)
    $CoreReady = $false
    while ((Get-Date) -lt $Deadline) {
        if ($CoreProc.HasExited) {
            $errText = if (Test-Path $CoreErrLog) { (Get-Content $CoreErrLog -Tail 20) -join "`n" } else { "" }
            throw "Core backend exited unexpectedly (code $($CoreProc.ExitCode)).`n$errText"
        }
        try {
            $health = Invoke-RestMethod -Uri "http://127.0.0.1:$CorePort/health" -Method Get -TimeoutSec 2 -ErrorAction Stop
            if ($health.ready -eq $true) {
                $CoreReady = $true
                break
            }
        } catch {
            Start-Sleep -Milliseconds 400
        }
    }
    if (-not $CoreReady) {
        throw "Core backend did not become ready within 30s. Check $CoreErrLog."
    }
    Write-Ok "Core backend ready on http://127.0.0.1:$CorePort"

    # Verify investigation replay backend consistency before starting gateway
    & $PythonExe -c "from demo_gateway.core_client import CoreApiClient; c=CoreApiClient('http://127.0.0.1:$CorePort'); c.get_scenario_status('SCN-06')" 2>$null
    if ($LASTEXITCODE -ne 0) {
        throw ("Core scenario endpoint /replay/scenarios/SCN-06 failed. Check $CoreErrLog — if scenario replay dir '$ResolvedReplayDir' belongs to older token keys, use a paired -ReplayDir or fresh -InitFreshDemo directory.")
    }
    Write-Ok "Investigation scenario backend verified (SCN-06 ready)"

    # 17. Start Secure Demo Gateway
    Write-Info "Starting demo gateway on $($env:MULETRACE_GATEWAY_HOST):$GatewayPort..."
    $GwProc = Start-Process -FilePath $PythonExe `
        -ArgumentList "-u", "-m", "demo_gateway" `
        -WorkingDirectory $RepoRoot `
        -RedirectStandardOutput $GwOutLog `
        -RedirectStandardError $GwErrLog `
        -NoNewWindow -PassThru

    $GwDeadline = (Get-Date).AddSeconds(20)
    $GwUp = $false
    while ((Get-Date) -lt $GwDeadline) {
        if ($GwProc.HasExited) {
            $gwErrText = if (Test-Path $GwErrLog) { (Get-Content $GwErrLog -Tail 20) -join "`n" } else { "" }
            throw "Demo gateway exited unexpectedly (code $($GwProc.ExitCode)).`n$gwErrText"
        }
        try {
            $null = Invoke-WebRequest -Uri "http://127.0.0.1:$GatewayPort/demo/v1/session" -UseBasicParsing -TimeoutSec 2 -ErrorAction Stop
            $GwUp = $true
            break
        } catch [System.Net.WebException] {
            $resp = $_.Exception.Response
            if ($resp -and ([int]$resp.StatusCode -eq 401 -or [int]$resp.StatusCode -eq 200)) {
                $GwUp = $true
                break
            }
            Start-Sleep -Milliseconds 350
        } catch {
            Start-Sleep -Milliseconds 350
        }
    }
    if (-not $GwUp) {
        throw "Demo gateway did not respond within 20s. Check $GwErrLog."
    }

    if ($Mode -eq "PrivateLan" -and $env:MULETRACE_LAN_ORIGIN) {
        try {
            $lanProbe = Invoke-WebRequest -Uri "$($env:MULETRACE_LAN_ORIGIN)/" -UseBasicParsing -TimeoutSec 3 -ErrorAction Stop
            if ($lanProbe.StatusCode -eq 200) {
                Write-Ok "Verified gateway reachability on $($env:MULETRACE_LAN_ORIGIN)/"
            }
        } catch {
            Write-WarnLine "Could not reach $($env:MULETRACE_LAN_ORIGIN)/ locally; check Windows Firewall for port $GatewayPort."
        }
        try {
            $fwAllow = Get-NetFirewallRule -Enabled True -Direction Inbound -Action Allow -ErrorAction SilentlyContinue |
                Where-Object { $_.DisplayName -match 'Python|uvicorn|MuleTrace|8001' }
            if (-not $fwAllow) {
                Write-WarnLine ("No explicit Windows Firewall inbound allow rule found for port $GatewayPort. If your physical phone times out, run once in an elevated Admin PowerShell: " +
                    "New-NetFirewallRule -DisplayName 'MuleTrace Demo Gateway $GatewayPort' -Direction Inbound -Protocol TCP -LocalPort $GatewayPort -Profile Private -Action Allow")
            }
        } catch {
            # Ignore if Windows Firewall cmdlet unavailable in restricted shell
        }
    }

    # 18. Print final application URLs
    Write-Host ""
    Write-Ok "MuleTrace 2.0 integrated stack is running!"
    Write-Host "  Bank Command Centre : http://127.0.0.1:$GatewayPort/#/bank" -ForegroundColor White
    Write-Host "  Investigation       : http://127.0.0.1:$GatewayPort/#/bank/investigate" -ForegroundColor White
    Write-Host "  Audit Integrity     : http://127.0.0.1:$GatewayPort/#/bank/audit" -ForegroundColor White
    Write-Host "  Laptop Mobile Sim   : http://127.0.0.1:$GatewayPort/#/pair" -ForegroundColor White
    if ($Mode -eq "PrivateLan" -and $env:MULETRACE_LAN_ORIGIN) {
        Write-Host "  Phone Pairing LAN   : $($env:MULETRACE_LAN_ORIGIN)/#/pair" -ForegroundColor White
    } else {
        Write-Host "  Phone Pairing       : Disabled in LocalOnly mode (use -Mode PrivateLan for physical phone QR)" -ForegroundColor Yellow
    }
    Write-Host "  Operator Auth       : Token copied to clipboard (or use `$env:MULETRACE_DEMO_OPERATOR_TOKEN in this shell)"
    Write-Host "  Logs                : $LogDir"
    Write-Host ""
    Write-Host "Press Ctrl+C to shut down both servers cleanly." -ForegroundColor Yellow

    while (-not $CoreProc.HasExited -and -not $GwProc.HasExited) {
        Start-Sleep -Seconds 1
    }
    if ($CoreProc.HasExited) {
        Write-WarnLine "Core backend exited (code $($CoreProc.ExitCode)). Stopping gateway."
    }
    if ($GwProc.HasExited) {
        Write-WarnLine "Demo gateway exited (code $($GwProc.ExitCode)). Stopping core backend."
    }
} finally {
    # 19. Clean shutdown
    Write-Info "Shutting down MuleTrace services..."
    if ($GwProc -and -not $GwProc.HasExited) {
        Stop-Process -Id $GwProc.Id -Force -ErrorAction SilentlyContinue
    }
    if ($CoreProc -and -not $CoreProc.HasExited) {
        Stop-Process -Id $CoreProc.Id -Force -ErrorAction SilentlyContinue
    }
    Write-Ok "Shutdown complete."
}
