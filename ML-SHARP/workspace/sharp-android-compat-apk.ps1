#requires -Version 5.1
<#
.SYNOPSIS
  Build an installable "compat" APK from the official v1.2.1 release.

.DESCRIPTION
  The official APK declares <uses-native-library android:name="libcdsprpc.so"
  android:required="true">, so MediaTek / non-Snapdragon phones fail the install
  with INSTALL_FAILED_MISSING_SHARED_LIBRARY. This script only:

    1. unpacks the APK and flips that one boolean to false with
       patches/tools/patch_manifest_bool.py (4-byte typed-value rewrite, chunk
       sizes and string pool untouched);
    2. repacks it keeping resources.arsc STORED, then zipalign -p 4;
    3. re-signs with the local debug keystore and verifies the result.

  NOTE: re-signing changes the certificate, so this APK cannot be installed over
  the official build (uninstall first). Local QNN inference still requires a
  Qualcomm HTP device; everything else (UI, PLY browsing/export) works anywhere.
#>
[CmdletBinding()]
param(
    [string]$SourceApk = (Join-Path $PSScriptRoot '..\outputs\android\sharp-qnn-v1.2.1.apk'),
    [string]$OutputApk = (Join-Path $PSScriptRoot '..\outputs\android\sharp-qnn-v1.2.1-compat.apk'),
    [string]$Keystore,
    [string]$BuildTools = 'E:\NRKDev\Sdk\build-tools\36.0.0'
)

$ErrorActionPreference = 'Stop'
$root = $PSScriptRoot

if (-not $Keystore) {
    if ($env:ANDROID_USER_HOME) { $Keystore = Join-Path $env:ANDROID_USER_HOME 'debug.keystore' }
    else { $Keystore = Join-Path $env:USERPROFILE '.android\debug.keystore' }
}

if (-not (Test-Path -LiteralPath $SourceApk)) { throw "source APK not found: $SourceApk" }
if (-not (Test-Path -LiteralPath (Join-Path $BuildTools 'zipalign.exe'))) { throw "zipalign not found in $BuildTools" }

$python = Join-Path $root '.venv-cuda\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $python)) { throw "python not found: $python" }
$patcher = Join-Path $root 'patches\tools\patch_manifest_bool.py'
if (-not (Test-Path -LiteralPath $patcher)) { throw "patcher not found: $patcher" }

Add-Type -AssemblyName System.IO.Compression
Add-Type -AssemblyName System.IO.Compression.FileSystem

$work = Join-Path $env:TEMP ('sharp-compat-' + [guid]::NewGuid().ToString('N').Substring(0, 8))
$raw = Join-Path $work 'raw'
New-Item -ItemType Directory -Force -Path $raw | Out-Null

try {
    Write-Output "[1/5] unpack $SourceApk"
    [System.IO.Compression.ZipFile]::ExtractToDirectory($SourceApk, $raw)

    $manifest = Join-Path $raw 'AndroidManifest.xml'
    Write-Output '[2/5] patch manifest: uses-native-library/required -> false'
    & $python $patcher $manifest --element 'uses-native-library' --attr 'required' --value 'false'
    if ($LASTEXITCODE -ne 0) { throw "manifest patch failed (exit $LASTEXITCODE)" }

    # Drop the old signature files, otherwise apksigner refuses to re-sign
    $metaInf = Join-Path $raw 'META-INF'
    if (Test-Path -LiteralPath $metaInf) {
        Get-ChildItem $metaInf -File -ErrorAction SilentlyContinue |
            Where-Object { $_.Extension -in '.SF', '.RSA', '.DSA', '.EC' -or $_.Name -eq 'MANIFEST.MF' } |
            Remove-Item -Force
    }

    Write-Output '[3/5] repack (resources.arsc STORED, everything else deflated)'
    $unsigned = Join-Path $work 'unsigned.apk'
    & $python (Join-Path $root 'patches\tools\repack_apk.py') $raw $unsigned --order-from $SourceApk
    if ($LASTEXITCODE -ne 0) { throw "repack failed (exit $LASTEXITCODE)" }

    Write-Output '[4/5] zipalign -p 4'
    $aligned = Join-Path $work 'aligned.apk'
    & (Join-Path $BuildTools 'zipalign.exe') -f -p 4 $unsigned $aligned
    if ($LASTEXITCODE -ne 0) { throw "zipalign failed (exit $LASTEXITCODE)" }

    Write-Output '[5/5] sign'
    if (-not (Test-Path -LiteralPath $Keystore)) { throw "keystore not found: $Keystore" }
    $outDir = Split-Path -Parent $OutputApk
    if ($outDir -and -not (Test-Path -LiteralPath $outDir)) { New-Item -ItemType Directory -Force -Path $outDir | Out-Null }
    if (Test-Path -LiteralPath $OutputApk) { Remove-Item -LiteralPath $OutputApk -Force }
    & (Join-Path $BuildTools 'apksigner.bat') sign `
        --ks $Keystore --ks-pass 'pass:android' --key-pass 'pass:android' `
        --ks-key-alias 'androiddebugkey' --out $OutputApk $aligned
    if ($LASTEXITCODE -ne 0) { throw "apksigner sign failed (exit $LASTEXITCODE)" }

    $prev = $ErrorActionPreference; $ErrorActionPreference = 'Continue'
    & (Join-Path $BuildTools 'apksigner.bat') verify --print-certs $OutputApk 2>&1 | Select-Object -First 4
    $ErrorActionPreference = $prev
    $info = Get-Item -LiteralPath $OutputApk
    $hash = (Get-FileHash -LiteralPath $OutputApk -Algorithm SHA256).Hash
    Write-Output ("[done] {0} ({1:N0} bytes) sha256={2}" -f $info.FullName, $info.Length, $hash)
} finally {
    Remove-Item -Recurse -Force $work -ErrorAction SilentlyContinue
}



