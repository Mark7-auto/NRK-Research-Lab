# C-04C.1 复跑

在此目录用 PowerShell 执行。复跑会刷新本目录同名产物。全量重抓需本机 Chrome 和原五份 PLY，复用已有 CUDA 环境。若只做校验可跳过 node、step2、step3。

~~~powershell
$py = 'E:/NRK-Research-Lab/.venv/b01-depth/Scripts/python.exe'
$env:PYTHONUTF8='1'
& $py -B tests/test_c04c.py
& $py -B tests/test_revision.py
node scripts/step1_capture_frames.mjs
if ($LASTEXITCODE) { throw 'capture failed' }
& $py -B scripts/check_sync.py
if ($LASTEXITCODE) { throw 'sync failed' }
& $py -B scripts/step2_gt_occlusion_bench.py
& $py -B scripts/step3_eval_real_and_videos.py
& $py -B scripts/verify_outputs.py
~~~

[实验报告](C04C_1_REPORT.md)
