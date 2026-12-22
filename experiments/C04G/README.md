# C-04G 本地复跑

从 G:/NRK-Spatial/experiments/C04G 执行。会刷新本实验的结果。依赖现有的 C04B_1 查看器、C04C_1 PLY 工具、C04D 固定背景类、ML-SHARP 输入和本地权重、Chrome、CUDA 和 FFmpeg。保留现成 models 时无需重新运行 infer.ps1。只在本机运行，不上传图片。

~~~powershell
$py='E:/NRK-Research-Lab/.venv/b01-depth/Scripts/python.exe'
$env:PYTHONUTF8='1'
# 五份新场景的离线推理命令为 & ./infer.ps1
function Invoke-C04GCheck {
    param([string]$Step)
    if ($LASTEXITCODE -ne 0) {throw $Step}
}
& $py -B setup.py
Invoke-C04GCheck 'depths'
node scripts/step1_capture_frames.mjs raw
Invoke-C04GCheck 'raw'
& $py -B auto.py
Invoke-C04GCheck 'auto'
node scripts/step1_capture_frames.mjs auto
Invoke-C04GCheck 'proposals'
& $py -B gate.py
Invoke-C04GCheck 'gate'
& $py -B wide.py
Invoke-C04GCheck 'wide'
foreach ($mode in 'safe','wide') {
    node scripts/step1_capture_frames.mjs $mode
    Invoke-C04GCheck $mode
}
node scripts/stress.mjs raw
Invoke-C04GCheck 'stress'
& $py -B stress.py
Invoke-C04GCheck 'stress views'
& $py -B combine.py
Invoke-C04GCheck 'combined'
& $py -B verify.py
Invoke-C04GCheck 'verification'
~~~

[报告](C04G_REPORT.md)。数据目录中 safe 和 wide 为中间模型，单独加载均不含最终柔和修正。最终预览使用 combine.py 与 surface.py。
