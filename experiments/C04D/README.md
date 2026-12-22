# C-04D 复跑

从 G:/NRK-Spatial/experiments/C04D 运行。依赖原有 C04C_1 目录、五份 PLY、CUDA、项目 FFmpeg 和微软雅黑。evaluate 会刷新本目录结果，保留 trial1。preview 仅重建第 15 帧单图。

~~~powershell
$py = 'E:/NRK-Research-Lab/.venv/b01-depth/Scripts/python.exe'
$env:PYTHONUTF8='1'
& $py -B tests.py
if ($LASTEXITCODE) { throw 'tests failed' }
& $py -B evaluate.py
if ($LASTEXITCODE) { throw 'evaluation failed' }
& $py -B summary.py
~~~

[报告](C04D_REPORT.md)
