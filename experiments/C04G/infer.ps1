$env:PYTHONPATH=(Resolve-Path ../../ML-SHARP/workspace/vendor/ml-sharp/src).Path
$env:HF_HUB_OFFLINE='1'
$env:TORCH_HOME=(Resolve-Path data).Path
& F:/ML-SHARP/workspace/.venv-cuda/Scripts/python.exe -X utf8 -B -u infer.py
