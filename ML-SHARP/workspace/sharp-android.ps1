#Requires -Version 7.2
[CmdletBinding()]
param(
    [Parameter(Position = 0, Mandatory)]
    [ValidateSet('Doctor', 'Prepare', 'Verify', 'DeviceInfo', 'Install', 'StageModels')]
    [string]$Action,
    [string]$PackageRoot = (Join-Path $PSScriptRoot '..\outputs\android'),
    [string]$Serial
)

$ErrorActionPreference = 'Stop'
$PSNativeCommandUseErrorActionPreference = $false
$manifest = Get-Content -Raw -LiteralPath (Join-Path $PSScriptRoot 'android-qnn-assets.json') | ConvertFrom-Json
$checkout = Join-Path $PSScriptRoot 'vendor/ML-Sharp-QNN'

function Test-Asset {
    param([string]$File, [pscustomobject]$Asset)
    $item = Get-Item -LiteralPath $File -ErrorAction SilentlyContinue
    return ($null -ne $item -and -not $item.PSIsContainer -and $item.Length -eq $Asset.size -and
        (Get-FileHash -LiteralPath $File -Algorithm SHA256).Hash -eq $Asset.sha256)
}

if ($Action -eq 'Doctor') {
    Write-Output "Android release: $($manifest.version)"
    Write-Output "Release source commit: $($manifest.source_commit)"
    Write-Output "Package output: $PackageRoot"
    if (Test-Path -LiteralPath (Join-Path $checkout '.git')) {
        $head = & git -C $checkout rev-parse HEAD
        if ($LASTEXITCODE -ne 0) { throw 'Unable to inspect the Android source checkout.' }
        if ($head -ne $manifest.source_commit) { throw "Unexpected Android source revision: $head" }
        Write-Output "Android source verified: $head"
    } else {
        Write-Output 'Android source is missing. The release can still be verified.'
    }
    Get-Command adb.exe,curl.exe -ErrorAction SilentlyContinue | Select-Object Name,Source
    return
}

if ($Action -in @('Prepare', 'Verify')) {
    foreach ($asset in $manifest.assets) {
        $file = Join-Path $PackageRoot $asset.path
        if (Test-Asset $file $asset) {
            Write-Output "Verified $($asset.path)"
            continue
        }
        if ($Action -eq 'Verify' -or (Test-Path -LiteralPath $file)) {
            throw "Missing or invalid release asset: $file"
        }
        [IO.Directory]::CreateDirectory([IO.Path]::GetDirectoryName($file)) | Out-Null
        $partial = "$file.partial"
        Write-Output "Downloading $($asset.path) ($($asset.size) bytes)"
        & curl.exe --fail --show-error --silent --location --retry 2 --connect-timeout 20 --max-time 480 --output $partial $asset.url
        if ($LASTEXITCODE -ne 0) { throw "Download failed: $($asset.path)" }
        if (-not (Test-Asset $partial $asset)) { throw "SHA-256 or size mismatch: $($asset.path)" }
        Move-Item -LiteralPath $partial -Destination $file
        Write-Output "Verified $($asset.path)"
    }
    return
}

$adb = (Get-Command adb.exe).Source
$deviceArgs = @()
if ($Serial) { $deviceArgs = @('-s', $Serial) }
if ($Action -eq 'DeviceInfo') {
    & $adb devices -l
    if ($LASTEXITCODE -ne 0) { throw 'ADB could not list devices.' }
    $state = & $adb @deviceArgs get-state 2>$null
    if ($LASTEXITCODE -ne 0 -or $state -ne 'device') {
        throw 'ADB requires one authorized Android device. Specify -Serial if multiple are connected.'
    }
    foreach ($property in 'ro.product.model', 'ro.build.version.release', 'ro.soc.model', 'ro.product.cpu.abi') {
        $value = & $adb @deviceArgs shell getprop $property
        if ($LASTEXITCODE -ne 0) { throw "Could not read Android property $property." }
        Write-Output "$property = $value"
    }
    return
}

if ($Action -eq 'StageModels') {
    $models = $manifest.assets | Where-Object path -like 'models/w8a16/*'
    foreach ($model in $models) {
        $localModel = Join-Path $PackageRoot $model.path
        if (-not (Test-Asset $localModel $model)) { throw "Run Prepare to obtain the verified model: $localModel" }
    }
    $phoneFolder = "/sdcard/Download/SHARP-QNN-$($manifest.version)/w8a16"
    & $adb @deviceArgs shell mkdir -p $phoneFolder
    if ($LASTEXITCODE -ne 0) { throw 'Could not create the staging folder on the Android device.' }
    foreach ($model in $models) {
        & $adb @deviceArgs push (Join-Path $PackageRoot $model.path) $phoneFolder
        if ($LASTEXITCODE -ne 0) { throw "ADB failed to copy $($model.path)." }
    }
    Write-Output "Select the models from $phoneFolder in the app."
    return
}

$apkAsset = $manifest.assets[0]
$apk = Join-Path $PackageRoot $apkAsset.path
if (-not (Test-Asset $apk $apkAsset)) { throw "Run Prepare to obtain the verified APK: $apk" }
& $adb @deviceArgs install $apk
if ($LASTEXITCODE -ne 0) { throw 'ADB failed to install the verified release.' }
