#Requires -Version 7.2
[CmdletBinding()]
param(
    [Parameter(Position = 0, Mandatory)]
    [ValidateSet('Doctor', 'Setup', 'Predict')]
    [string]$Action,

    [ValidateSet('cuda', 'cpu')]
    [string]$Device = 'cuda',

    [string]$PythonExecutable,
    [string]$SharpExecutable,
    [string]$InputPhoto,
    [string]$Checkpoint,
    [string]$OutputRoot = (Join-Path $PSScriptRoot '..\outputs'),
    [switch]$DryRun
)

$ErrorActionPreference = 'Stop'
$PSNativeCommandUseErrorActionPreference = $false
$upstreamUrl = 'https://github.com/apple-aiml-research/ml-sharp.git'
$upstreamPath = Join-Path $PSScriptRoot 'vendor/ml-sharp'
$revisionPath = Join-Path $PSScriptRoot 'upstream-revision.txt'
$venvPath = Join-Path $PSScriptRoot ".venv-$Device"
$venvPython = Join-Path $venvPath 'Scripts/python.exe'
if ($Action -ne 'Setup' -and !(Test-Path $venvPython) -and $Device -eq 'cuda') {
    $venvPath = 'F:\ML-SHARP\workspace\.venv-cuda'
    $venvPython = Join-Path $venvPath 'Scripts/python.exe'
    $env:PYTHONPATH = Join-Path $upstreamPath 'src'
}
$torchCache = Join-Path $PSScriptRoot '.cache/torch'
if (-not $SharpExecutable) {
    $SharpExecutable = Join-Path $venvPath 'Scripts/sharp.exe'
}

function Invoke-Checked {
    param([string]$Command, [string[]]$Arguments)
    & $Command @Arguments
    if ($LASTEXITCODE -ne 0) {
        throw "$Command exited with code $LASTEXITCODE. See the command output above."
    }
}

if ($Action -eq 'Doctor') {
    $gpu = Get-Command nvidia-smi -ErrorAction SilentlyContinue
    if ($gpu) {
        & $gpu.Source --query-gpu=name,memory.total,driver_version --format=csv,noheader
    }
    Write-Output "Output directory: $OutputRoot"
    Write-Output "Output directory exists: $(Test-Path -LiteralPath $OutputRoot -PathType Container)"
    Write-Output "Upstream checkout exists: $(Test-Path -LiteralPath (Join-Path $upstreamPath 'requirements.txt') -PathType Leaf)"
    Write-Output "SHARP executable exists: $(Test-Path -LiteralPath $SharpExecutable -PathType Leaf)"
    if (Test-Path -LiteralPath $venvPython -PathType Leaf) {
        Invoke-Checked $venvPython @('-c', 'import torch; print("PyTorch", torch.__version__, "CUDA available", torch.cuda.is_available())')
    }
    return
}

if ($Action -eq 'Setup') {
    if (-not $PythonExecutable) {
        $portablePython = Join-Path $PSScriptRoot '.tools/python313/tools/python.exe'
        if (Test-Path -LiteralPath $portablePython -PathType Leaf) {
            $PythonExecutable = $portablePython
        } else {
            $pythonLauncher = Get-Command py.exe -ErrorAction SilentlyContinue
            if ($pythonLauncher) {
                $PythonExecutable = & $pythonLauncher.Source -3.13 -c 'import sys; print(sys.executable)'
                if ($LASTEXITCODE -ne 0) { $PythonExecutable = $null }
            }
        }
    }
    if (-not $PythonExecutable) {
        throw 'Python 3.13 is required. Pass the full path to python.exe with -PythonExecutable.'
    }
    Invoke-Checked $PythonExecutable @('-c', 'import sys, struct; sys.exit(0 if sys.version_info[:2] == (3, 13) and struct.calcsize("P") == 8 else "Expected 64-bit Python 3.13")')

    # This is a vendored source tree. Never check out a revision on the parent repository.
    if (-not (Test-Path (Join-Path $upstreamPath 'requirements.txt'))) {throw 'Vendored SHARP source missing'}

    if (-not (Test-Path -LiteralPath $venvPython -PathType Leaf)) {
        Invoke-Checked $PythonExecutable @('-m', 'venv', $venvPath)
    }
    $torchBuild = if ($Device -eq 'cuda') { 'cu128' } else { 'cpu' }
    Invoke-Checked $venvPython @('-m', 'pip', '--disable-pip-version-check', 'install', "torch==2.8.0+$torchBuild", "torchvision==0.23.0+$torchBuild", '--index-url', "https://download.pytorch.org/whl/$torchBuild")
    Push-Location -LiteralPath $upstreamPath
    try {
        Invoke-Checked $venvPython @('-m', 'pip', '--disable-pip-version-check', 'install', '-r', 'requirements.txt')
    } finally {
        Pop-Location
    }
    Invoke-Checked $venvPython @('-m', 'pip', 'check')
    if ($Device -eq 'cuda') {
        Invoke-Checked $venvPython @('-c', 'import torch; torch.zeros(1, device="cuda"); print(torch.cuda.get_device_name(0))')
    }
    Invoke-Checked $SharpExecutable @('predict', '--help')
    return
}

if (-not $InputPhoto) { throw 'Predict requires -InputPhoto.' }
$photo = Get-Item -LiteralPath $InputPhoto
if ($photo.PSIsContainer -or $photo.Extension -cnotmatch '^\.(jpg|JPG|jpeg|JPEG|png|PNG|heic|HEIC)$') {
    throw 'Select one JPG, JPEG, PNG, or HEIC image. Use an all-uppercase or all-lowercase file extension.'
}
$checkpointArgs = @()
if ($Checkpoint) {
    $checkpointFile = Get-Item -LiteralPath $Checkpoint
    if ($checkpointFile.PSIsContainer -or $checkpointFile.Extension -ne '.pt') {
        throw 'Select an official SHARP .pt checkpoint file.'
    }
    $checkpointArgs = @('-c', $checkpointFile.FullName)
}

$outputPath = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($OutputRoot)
$runId = '{0}-{1}' -f (Get-Date -Format 'yyyyMMdd-HHmmss'), [guid]::NewGuid().ToString('N').Substring(0, 12)
$runDir = Join-Path $outputPath $runId
$predictArgs = @('predict', '-i', $photo.FullName, '-o', $runDir, '--device', $Device) + $checkpointArgs
if ($DryRun) {
    [ordered]@{ executable = $SharpExecutable; arguments = $predictArgs; torch_home = $torchCache } | ConvertTo-Json
    return
}
if (-not (Test-Path -LiteralPath $SharpExecutable -PathType Leaf)) {
    throw "SHARP executable is missing. Run Setup -Device $Device before predicting."
}

[System.IO.Directory]::CreateDirectory($runDir) | Out-Null
$logPath = Join-Path $runDir 'predict.log'
$manifestPath = Join-Path $runDir 'run.json'
$scenePath = Join-Path $runDir ($photo.BaseName + '.ply')
$runInfo = [ordered]@{
    id = $runId
    status = 'running'
    started_at = [DateTimeOffset]::Now.ToString('o')
    device = $Device
    input_name = $photo.Name
    scene = $null
    scene_bytes = $null
    elapsed_seconds = $null
    error = $null
}
$runInfo | ConvertTo-Json | Set-Content -LiteralPath $manifestPath -Encoding utf8
$clock = [System.Diagnostics.Stopwatch]::StartNew()
$previousTorchHome = $env:TORCH_HOME
$previousPythonIoEncoding = $env:PYTHONIOENCODING
try {
    $env:TORCH_HOME = $torchCache
    $env:PYTHONIOENCODING = 'utf-8'
    & $SharpExecutable @predictArgs 2>&1 | Tee-Object -LiteralPath $logPath
    if ($LASTEXITCODE -ne 0) { throw "SHARP exited with code $LASTEXITCODE. See $logPath." }
    if (-not (Test-Path -LiteralPath $scenePath -PathType Leaf)) {
        throw "SHARP did not write the expected PLY file. See $logPath."
    }
    $sceneFile = [System.IO.File]::OpenRead($scenePath)
    try {
        if ($sceneFile.Length -le 4 -or $sceneFile.ReadByte() -ne 112 -or $sceneFile.ReadByte() -ne 108 -or
            $sceneFile.ReadByte() -ne 121 -or $sceneFile.ReadByte() -notin @(10, 13)) {
            throw 'The generated file does not start with a PLY header.'
        }
        $runInfo.scene_bytes = $sceneFile.Length
    } finally {
        $sceneFile.Dispose()
    }
    $runInfo.scene = [System.IO.Path]::GetFileName($scenePath)
    $runInfo.status = 'succeeded'
    Write-Output "Scene: $scenePath"
} catch {
    $runInfo.status = 'failed'
    $runInfo.error = $_.Exception.Message
    throw
} finally {
    $env:TORCH_HOME = $previousTorchHome
    $env:PYTHONIOENCODING = $previousPythonIoEncoding
    $clock.Stop()
    $runInfo.elapsed_seconds = [Math]::Round($clock.Elapsed.TotalSeconds, 3)
    $runInfo | ConvertTo-Json | Set-Content -LiteralPath $manifestPath -Encoding utf8
}
