# C-04E｜手臂黑斑与多深度背景对照

Codex 独立 PC 实验。人像定点修正有效，暂不将多层背景设为默认。没有改动原始 PLY 和照片、生产工程、手机或 APK。

[中心原照对照](figures/arm.png) · [手臂随动放大](videos/arm.mp4) · [人像全画面](videos/seq1.mp4) · [微距](videos/seq2.mp4) · [皮划艇](videos/seq3.mp4)

## 前景修正

原始 JPG 对应位置正常。中心机位 (966,500)、(931,575)、(894,615) 的黑底与品红底差均为零，背景无法透过。模型里存在比可信皮肤表面更靠近相机、颜色更暗的高斯点。降低部分点的不透明度后，同机位的黑斑明显减轻。

- 仅为 test_10_portrait 做人工区域实验。原照 3072×4536，候选框 x=2280–2850、y=2180–3360。clean.py 用 PLY 内参投回照片，按 32 px 网格检查邻近的高不透明度、颜色相符表面，结合深度、色差排除异常点。第一轮 699 点，右移仍见黑斑，见 pass1。第二轮加入距确认点约 52 原图像素以内且相对深度偏离大于 2.3% 的近侧暗点。完全依赖已对齐的原照和人工选区，不能直接批量应用。
- [实验副本](data/portrait.ply) 只把 1150 / 1179648 点的不透明度参数设为 -18。位置、尺度、方向、颜色字段逐项一致。data/changes.npz 记录索引。五份原始 PLY 哈希通过。第一次生成时因导入路径冲突，两个新产物暂存于 C04D/data，已移回本目录并修正脚本，未覆盖旧实验文件。
- 中心机位按原照内参与查看器 FOV 对齐，三个指定点各半径 9 px 共 759 像素。RGB 平均绝对误差 D 51.56，仅修正点 1.06，修正点加分层 1.06。原图参与筛选，数字是已知区域复查，不能作为独立验证。移动视角没有同机位真实照片。手臂外沿仍有细暗痕和少量锯齿。中心及正负 5° 对比中，画面上方 300 行没有通道变化超过 5 级的像素。
- [左移](figures/repro_portrait_1264x805__L5.png) · [右移](figures/repro_portrait_1264x805__R5.png) · [中心](figures/repro_portrait_1264x805__base.png)。手臂视频为前后同框裁剪，单独比较模型，未加背景。全画面视频保留原轨迹与视野，左原始、中 D、右 E。

## 分层实验

在 D 远层之上，按中心深度分布的 34%、49%、67% 分位构建最多两个中间层。深度过近或供体不足时跳过。中间层只在有局部证据处混合，颜色偏离过大时减弱。为隔离变量，层纹理及深度代理沿用未修订模型。五模型、34 静态机位、三段各 48 帧。重抓人像，其他两段复用 C04C_1。人像同步误差 0.00265，回中原始图逐像素一致，三段最终输出停留及回中一致。四段视频均经完整解码。

相同原模型、相同透明缺口与 C04D 深度代理，单层对多层的运动补偿 RGB 残差如下。data/seq*.json 中 p0 对应 D，p3 对应仅分层，未叠加人像点修正。

|样本|单层|多层|
|---|---:|---:|
|人像|8.6125|8.6069|
|微距|7.4838|7.4836|
|皮划艇|1.6354|1.6178|

分层小幅降低残差，收益有限。该指标不含无法匹配的区域。建议保留 D 作为基线，优先验证原照引导的异常遮挡点筛选能否泛化，重点保护头发、深色衣物与真实阴影。

## 复跑

本目录 PowerShell，依赖 C04C_1 和 C04D、已有 Python 环境、CUDA、Chrome、项目 FFmpeg。以下会更新本目录产物。

~~~powershell
$py='E:/NRK-Research-Lab/.venv/b01-depth/Scripts/python.exe'
$env:PYTHONUTF8='1'
& $py -B clean.py
if ($LASTEXITCODE) { throw 'model' }
node scripts/step1_capture_frames.mjs
if ($LASTEXITCODE) { throw 'capture' }
& $py -B scripts/check_sync.py
if ($LASTEXITCODE) { throw 'sync' }
& $py -B verify.py
if ($LASTEXITCODE) { throw 'verify' }
& $py -B layers.py
if ($LASTEXITCODE) { throw 'layers' }
& $py -B closeup.py
~~~
