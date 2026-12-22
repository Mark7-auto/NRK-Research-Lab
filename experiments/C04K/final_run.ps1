$ErrorActionPreference='Stop'
$env:PYTHONPATH=(Join-Path $PSScriptRoot deps)
$env:PYTHONUTF8='1'
$py='E:/NRK-Research-Lab/.venv/b01-depth/Scripts/python.exe'
Set-Location $PSScriptRoot
& $py -B -c "import json,numpy as np; a=json.load(open('high/alignment.json'));assert a['ids']==json.load(open('split.json'))['train']; d=np.load('high/estimated.npz');np.savez('estimated.npz',C=d['C'],R=d['R'],K=np.load('official.npz')['K'])"
if($LASTEXITCODE){throw 'Check high resolution registration'}
Copy-Item high/alignment.json alignment.json
foreach($task in 'stereo','render','score','patch','motion'){
    Write-Output "$task $(Get-Date)"
    & $py -B -u "$task.py" *> "$task.log"
    if($LASTEXITCODE){Get-Content "$task.log" -Tail 12;throw "$task failed"}
    Get-Content "$task.log" -Tail 2
}
