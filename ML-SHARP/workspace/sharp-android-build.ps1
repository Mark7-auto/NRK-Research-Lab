<#
.SYNOPSIS
  Rebuild the SHARP QNN Android app from source and optionally install it.

.DESCRIPTION
  Builds the Kotlin/Compose app only. Native QNN libraries are taken from the
  checked-in jniLibs/assets folders, so neither the QNN SDK nor the NDK is
  required. AGP refuses non-ASCII project paths, so the build always runs
  directly in the integrated Android source directory.

.PARAMETER Install
  Install the built APK to the connected device with 'adb install -r'.

.PARAMETER Serial
  Target device serial for -Install. Optional when only one device is online.

.EXAMPLE
  .\sharp-android-build.ps1
.EXAMPLE
  .\sharp-android-build.ps1 -Install -Serial 3B167H00A7100000
#>
[CmdletBinding()]
param(
    [switch]$Install,
    [string]$Serial
)

$ErrorActionPreference = 'Stop'

$ProjectRoot = $PSScriptRoot
$SourceRepo  = Join-Path $ProjectRoot 'vendor\ML-Sharp-QNN'
$GradleBat   = 'E:\NRKDev\toolchain\gradle-8.14.3\bin\gradle.bat'
$JdkHome     = 'E:\NRKDev\toolchain\jdk21'
$GradleHome  = 'E:\NRKDev\cache\gradle'
$AndroidUser = 'E:\NRKDev\android-user'
$AndroidSdk  = 'E:\NRKDev\Sdk'
$OutputApk   = Join-Path $PSScriptRoot ("..\outputs\local-builds\sharp-{0}.apk" -f (Get-Date -Format yyyyMMdd-HHmmssfff))
$Adb         = Join-Path $AndroidSdk 'platform-tools\adb.exe'

foreach ($required in @($GradleBat, $JdkHome, $AndroidSdk, $SourceRepo)) {
    if (-not (Test-Path -LiteralPath $required)) {
        throw "Missing required path: $required"
    }
}

$env:JAVA_HOME         = $JdkHome
$env:GRADLE_USER_HOME  = $GradleHome
$env:ANDROID_USER_HOME = $AndroidUser
$env:ANDROID_SDK_ROOT  = $AndroidSdk

Write-Host 'Building :app:assembleDebug ...'
# Windows PowerShell 5.1 turns any native stderr line into a terminating
# NativeCommandError while $ErrorActionPreference is 'Stop'. Relax it for the
# external calls only and judge success from $LASTEXITCODE.
$savedEap = $ErrorActionPreference
$ErrorActionPreference = 'Continue'
& $GradleBat -p $SourceRepo --no-daemon -q ':app:assembleDebug' 2>&1 | Out-Host
$buildExit = $LASTEXITCODE
$ErrorActionPreference = $savedEap
if ($buildExit -ne 0) {
    throw "Gradle failed with exit code $buildExit"
}

$builtApk = Join-Path $SourceRepo 'app\build\outputs\apk\debug\app-debug.apk'
if (-not (Test-Path -LiteralPath $builtApk)) {
    throw "APK not found: $builtApk"
}

New-Item -ItemType Directory -Force -Path (Split-Path -Parent $OutputApk) | Out-Null
Copy-Item -LiteralPath $builtApk -Destination $OutputApk -Force

$info = Get-Item -LiteralPath $OutputApk
$hash = (Get-FileHash -LiteralPath $OutputApk -Algorithm SHA256).Hash
Write-Host ("APK  : {0}" -f $info.FullName)
Write-Host ("Size : {0:N0} bytes" -f $info.Length)
Write-Host ("SHA256: {0}" -f $hash)

if ($Install) {
    if (-not (Test-Path -LiteralPath $Adb)) {
        throw "adb not found: $Adb"
    }
    $adbArgs = @()
    if ($Serial) { $adbArgs += @('-s', $Serial) }
    $adbArgs += @('install', '-r', $OutputApk)
    Write-Host ('Installing: adb ' + ($adbArgs -join ' '))
    & $Adb @adbArgs 2>&1 | Out-Host
    if ($LASTEXITCODE -ne 0) {
        throw "adb install failed with exit code $LASTEXITCODE"
    }}
