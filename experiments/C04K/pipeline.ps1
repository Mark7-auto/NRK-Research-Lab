$ErrorActionPreference='Stop'
$env:PYTHONPATH=(Join-Path $PSScriptRoot deps)
$env:PYTHONUTF8='1'
$py='E:/NRK-Research-Lab/.venv/b01-depth/Scripts/python.exe'
Set-Location $PSScriptRoot
if((Get-Item joined.7z).Length -ne 288765137){throw 'Incomplete file'}
Get-FileHash joined.7z |Format-List|Out-File checksum.txt
$entries=tar -tf joined.7z
if($LASTEXITCODE -or ($entries|Where-Object {$_ -notmatch '^office/[a-zA-Z0-9_/.]*$' -or $_.Contains('..')})){throw 'archive path'}
tar -xf joined.7z -C dataset
if($LASTEXITCODE){throw 'Extract failed'}
foreach($task in 'poses','stereo','render','score','patch'){
    Write-Output "$task $(Get-Date)"
    & $py -B -u "$task.py" *> "$task.log"
    if($LASTEXITCODE){Get-Content "$task.log" -Tail 12;throw "$task failed"}
    Get-Content "$task.log" -Tail 3
}

