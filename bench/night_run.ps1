<#
Night run of the CadQuery bench: each model in turn on its own llama-server, then one comparison table.
See bench/NIGHT-RUN.md. Starts and stops only the llama-server processes it starts itself.

  powershell -ExecutionPolicy Bypass -File bench\night_run.ps1            all models
  powershell -ExecutionPolicy Bypass -File bench\night_run.ps1 -Only qwen4
  powershell -ExecutionPolicy Bypass -File bench\night_run.ps1 -DryRun    print the plan, start nothing
#>
param(
    [string[]]$Only = @(),
    [int]$Port = 8091,
    [string]$Server = 'C:\llama\llama-server.exe',
    [string]$ModelDir = 'E:\models\cad',
    [int]$WaitOtherMinutes = 40,
    [string[]]$BenchExtra = @(),   # e.g. '--only','S01','N01' for a quick smoke test
    [switch]$DryRun
)
$ErrorActionPreference = 'Stop'
$Root = Split-Path -Parent $PSScriptRoot
$Py = Join-Path $Root '.venv\Scripts\python.exe'
$Bench = Join-Path $Root 'bench\run_bench.py'
$Url = "http://127.0.0.1:$Port"
if (@(9931, 8765, 8799, 8081) -contains $Port) { throw "Port $Port is used by other programs; pick another." }

# The model Jarvis runs in local mode (same file and settings as Jarvis's config, but -c 32768 and own port).
$qwen4 = Get-ChildItem -Path (Join-Path $env:USERPROFILE '.cache\huggingface\hub\models--unsloth--Qwen4-35B-A3B-GGUF\snapshots\*\UD-Q3_K_XL\*-00001-of-00002.gguf') -ErrorAction SilentlyContinue | Select-Object -First 1
$yuvit = Join-Path $ModelDir 'yuvit-7b-cadquery\qwen2.5-coder-7b-cadquery-Q4_K_M.gguf'
$cadcoder = Join-Path $ModelDir 'cad-coder-Q8_0.gguf'

$models = @(
    @{ name = 'qwen4'; label = 'qwen4-35b-a3b'; file = $qwen4.FullName; needMiB = 12000;
       args = '--load-mode none --lazy-mode on --temp 1.0 --top-p 0.95 --top-k 20 --min-p 0.0 --parallel 1 -c 32768';
       runs = @(@('--style', 'full'), @('--style', 'full', '--no-think')) },
    @{ name = 'yuvit'; label = 'yuvit-7b'; file = $yuvit; needMiB = 7000;
       args = '--temp 0.2 --top-p 0.9 --parallel 1 -c 16384';
       runs = @(@('--style', 'yuvit', '--max-tokens', '4096'), @('--style', 'full', '--max-tokens', '4096')) },
    @{ name = 'cadcoder'; label = 'cad-coder-7b'; file = $cadcoder; needMiB = 10000;
       args = '--temp 0.2 --top-p 0.9 --parallel 1 -c 16384';
       runs = @(@('--style', 'cadcoder', '--max-tokens', '4096'), @('--style', 'full', '--max-tokens', '4096')) }
)
if ($Only.Count) { $models = @($models | Where-Object { $Only -contains $_.name }) }

$stamp = Get-Date -Format 'yyyyMMdd-HHmm'
$NightDir = Join-Path $Root "bench\out\night-$stamp"

function Write-Log([string]$text) {
    $line = "$(Get-Date -Format 'HH:mm:ss') $text"
    Write-Host $line
    if (-not $DryRun) { Add-Content -Path (Join-Path $NightDir 'night.log') -Value $line -Encoding utf8 }
}

function Wait-NoOtherLlama {
    # Jarvis starts its own llama-server in local mode and stops it after 10 idle minutes. Never stop it: wait.
    $until = (Get-Date).AddMinutes($WaitOtherMinutes)
    while (Get-Process -Name 'llama-server' -ErrorAction SilentlyContinue) {
        if ((Get-Date) -gt $until) { return $false }
        Write-Log 'another llama-server is running (Jarvis?); waiting for it to stop by itself...'
        Start-Sleep -Seconds 60
    }
    return $true
}

function Get-FreeVramMiB {
    $smi = Get-Command nvidia-smi -ErrorAction SilentlyContinue
    if (-not $smi) { return -1 }
    return [int](& $smi.Source --query-gpu=memory.free --format=csv,noheader,nounits | Select-Object -First 1)
}

function Wait-Healthy([int]$seconds) {
    $until = (Get-Date).AddSeconds($seconds)
    while ((Get-Date) -lt $until) {
        try {
            $r = Invoke-WebRequest -Uri "$Url/health" -UseBasicParsing -TimeoutSec 5
            if ($r.StatusCode -eq 200) { return $true }
        } catch { }
        Start-Sleep -Seconds 3
    }
    return $false
}

if (-not $DryRun) { New-Item -ItemType Directory -Force -Path $NightDir | Out-Null }
Write-Log "night run -> $NightDir (models: $(($models | ForEach-Object { $_.name }) -join ', '))"

foreach ($m in $models) {
    if (-not $m.file -or -not (Test-Path $m.file)) { Write-Log "SKIP $($m.name): model file not found ($($m.file))"; continue }
    $cmd = "-m `"$($m.file)`" $($m.args) --host 127.0.0.1 --port $Port"
    if ($DryRun) {
        Write-Host "`n[$($m.name)] $Server $cmd"
        foreach ($r in $m.runs) { Write-Host "    $Py $Bench --url $Url --label $($m.label) --out $NightDir $($r -join ' ') $($BenchExtra -join ' ')" }
        continue
    }
    if (-not (Wait-NoOtherLlama)) { Write-Log "STOP: another llama-server is still running after $WaitOtherMinutes min"; break }
    $free = Get-FreeVramMiB
    if ($free -ge 0 -and $free -lt $m.needMiB) { Write-Log "SKIP $($m.name): only $free MiB GPU memory free, needs about $($m.needMiB)"; continue }
    $log = Join-Path $NightDir "server-$($m.name).log"
    Write-Log "start $($m.name): llama-server $cmd"
    $proc = Start-Process -FilePath $Server -ArgumentList $cmd -PassThru -WindowStyle Hidden `
        -RedirectStandardOutput $log -RedirectStandardError "$log.err"
    try {
        if (-not (Wait-Healthy 600)) { Write-Log "SKIP $($m.name): server not ready in 10 min (see $log.err)"; continue }
        Write-Log "$($m.name) ready"
        $i = 0
        foreach ($r in $m.runs) {
            $i++
            Write-Log "bench $($m.label) $($r -join ' ')"
            $benchArgs = @("`"$Bench`"", '--url', $Url, '--label', $m.label, '--out', "`"$NightDir`"") + $r + $BenchExtra
            $out = Join-Path $NightDir "bench-$($m.name)-$i.log"
            $b = Start-Process -FilePath $Py -ArgumentList $benchArgs -Wait -PassThru -WindowStyle Hidden `
                -RedirectStandardOutput $out -RedirectStandardError "$out.err"
            Write-Log "bench done (exit $($b.ExitCode)): $((Get-Content $out -Tail 1) -join '')"
        }
    } finally {
        if (-not $proc.HasExited) { Stop-Process -Id $proc.Id -Force; Write-Log "stopped $($m.name) (pid $($proc.Id))" }
        Start-Sleep -Seconds 5
    }
}

if (-not $DryRun) {
    $runDirs = @(Get-ChildItem -Path $NightDir -Directory | Where-Object { Test-Path (Join-Path $_.FullName 'results.json') } | ForEach-Object { $_.FullName })
    if ($runDirs.Count) { & $Py (Join-Path $Root 'bench\compare.py') @runDirs | Out-Null; Write-Log "summary: $NightDir\COMPARE.md" }
    Write-Log 'night run finished'
}
