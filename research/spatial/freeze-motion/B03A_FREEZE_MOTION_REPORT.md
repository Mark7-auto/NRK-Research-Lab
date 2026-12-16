# B-03A 首版 Freeze Motion 可观看原型报告

- 日期：2026-12-16
- 阶段：B-03A（Freeze Motion First Viewable Prototype）
- 工作区：`E:\NRK-Research-Lab`
- 状态标签：实现与生成结果为 `VERIFIED`（有实际运行证据）；画面质量/下一步产品化判据为 `UNCONFIRMED`（等待用户观看四条优先视频后确认）
- 固定基线：B-01 Depth Anything V2 Small + B-02.6 的 **S2 = (A1 锚点, D3_LOG 深度映射) + P1 前向 splat**，720p 深度平面、1.05× 固定居中裁切
- 输出类型：MP4 视频（不是实时查看器、不是手机端原型、不是完整产品）

## 0. 结论摘要

- 已在 `E:\NRK-Research-Lab\outputs\b03a-freeze-motion\videos\` 生成 **15 条** 3 秒、30 fps、H.264/yuv420p/BT.709/tv/无音轨的定格运镜视频：10、19、06 各 M1(0.5%)、M2(1.0%)、M3(1.5%)、M4(2.0%) 四档；02、09、20 各 1 条 M2(1.0%) 补充样本。
- 运动由固定 S2 几何驱动：每条视频围绕锚点 W_anchor 做一次很小的相机摆动（`θ(t)=−θmax·cos(πt)`，t∈[0,1]，θ 从 −θmax 单调摆到 +θmax，即从左到右），产生目标 **可见画面视差** 0.5% / 1.0% / 1.5% / 2.0%；通过深度反投影到相机空间后逐帧重新渲染 P1，再按 1.05× 居中裁切、缩放到偶数宽度并送入 ffmpeg 编码。
- 实测可见视差：M1 0.5247–0.5261%，M2 1.0493–1.0523%，M3 1.5768–1.5870%，M4 2.0988–2.1081%；求解 θ_max 约 0.035°–0.276°（数值见 §4 表与 `B03A_VIDEO_BENCHMARK.csv`）。
- 几何/编码正确性：**各视频中心帧 45 与精确 0° 参考图 MAE ≤ 0.00058、PSNR ≥ 38.48 dB、中心覆盖率 100%**；锚点投影漂移 **0 px**；裁切后最大无覆盖（空洞）为 06_M4 的 **0.415%**（internal 0.387%，border 0.081%），其余均更低。
- 性能：单条视频端到端约 **29.0–48.4 s**（CPU Python/NumPy 渲染；每帧渲染均值 214.7–349.2 ms，未用 CUDA）；15 条视频总大小 **5.35 MB**，无 GPU 依赖。
- **已知实现现象（未在 B-03A 修改）**：P1 前向 splat 在 θ 过零（帧 44→45）附近存在离散尖峰，`center` 连续帧差最高约为邻帧中位数的 10.2×（逐视频不同）；这是 B-02.5 算法离散像素/覆盖分配导致，已在原始渲染和编码前复现，不是编码错误（见 §5.3）。
- 自动化验证：17/17 passed; failed=0（17 项检查，详见 `B03A_TEST_RESULTS.json` 与报告 §6）。
- **最终画质与产品化判断尚需用户观看**：自动化通过不代表“漂亮/自然”。四条优先视频见 §1；完整视觉验收清单见 `B03A_VISUAL_REVIEW_CHECKLIST.md`。

## 1. 用户优先观看的视频（先看这四条）

1. `E:\NRK-Research-Lab\outputs\b03a-freeze-motion\videos\10_M2_010.mp4` — 10 人像，1.0% 目标视差（主对照）
2. `E:\NRK-Research-Lab\outputs\b03a-freeze-motion\videos\10_M4_020.mp4` — 10 人像，2.0% 目标视差（看 2% 的首个失效模式）
3. `E:\NRK-Research-Lab\outputs\b03a-freeze-motion\videos\19_M2_010.mp4` — 19 闪光人像，1.0%
4. `E:\NRK-Research-Lab\outputs\b03a-freeze-motion\videos\06_M2_010.mp4` — 06 建筑，1.0%

离线对照查看器（本地不上传、不依赖 CDN）：
`E:\NRK-Research-Lab\outputs\b03a-freeze-motion\viewer.html`
它从同目录读取 `viewer_manifest.json`、`videos/*.mp4`、`reference_images/*.jpg`、`diagnostics/*.png`。若浏览器阻止 `file://` fetch，可用本机任意静态 HTTP 服务器只绑定 `127.0.0.1` 打开；查看器不联网。

## 2. 本次范围与边界（已遵守）

- 仅做 B-03A；未开始 B-03B（实时 Freeze Motion 原型）、B-04（live analyser）、B-05（Web/移动/本地 worker 集成）。
- 未引入新依赖、未下载新模型、未安装新包、未运行训练/微调：渲染使用 NumPy；编码使用 B-01 已存在的 `imageio_ffmpeg` 内置 ffmpeg 7.1。
- 未修改 B-00、B-01、B-02/B-02.5/B-02.6 既有输出与代码；未修改 `B026_PARAMETERS.json`、`B01_EVIDENCE_SUPPLEMENT.md`；未改变源图/深度图/哈希。
- 未进行 AI 补全人物 matte，未修 P1 算法，未引入逐图手工调参；S2 参数被写成 `b03a/config.py` 常量（D3_LOG、A1、P1）。
- 未上传任何照片、深度图、视频或权重到公网；未 git commit/push；私有测试输出留在 `outputs\` 下（被 `.gitignore` 忽略）。
- 完成后停止并等待用户审阅；未进入下一步。

## 3. 固定参数与运动定义

### 3.1 继承 B-02.6 S2

- 深度来源：B-01 的 FP32 Depth Anything V2 Small 原始深度（`outputs\b01-depth\b01_main_fp32_20261216\...`）。
- 深度映射 `D3_LOG`：对 B-01 原始深度取 P2/P98 归一化得到 t，`z = 10 × 0.1^t`（z 越小=越近；近端 1、远端 10）；深度只重缩放不平移（相对深度，不是度量深度）。
- 锚点 `A1`：深度图中中央 50% 盒（x/y 各 25%–75%）的 z 中位数。
- 渲染 `P1`：B-02.5 的前向 splat 重投影（控制点网格 + 每像素 1 个控制点，固定 `radius=3`/`sigma=0.5` 的 B-02.5 P1 参数；空洞不做补全）。
- 分辨率：720p 深度平面（B-03A 的 `DEPTH_SHORT=720`），1.05× 固定居中裁切（`PRE_SHORT=round(720×1.05)=756` 预处理后裁回 720 短边；输出宽取偶数）。
- 显示 FOV：`VFOV=50°`，`HFOV=2·atan(tan(25°)·16/9)=29.41°`（B-03A 的统一显示视锥）。

### 3.2 相机轨迹与视差求解

- 世界点：`W = K^-1 · [u,v,1] · z`（`u,v` 为像素中心坐标，x 右、y 下、z 前）。
- 绕锚点 `W_anchor` 围绕世界 Y 轴旋转：`R_y(θ)`，`W' = R_y(θ)·(W−W_anchor)+W_anchor`；因此锚点本身不动（理论漂移 0）。
- 相机位姿 `W_c = W_anchor − R_y(θ)·W_anchor`；相机旋转 `R_c = R_y(θ)`；`z'=(R_c·W + C)_z`，`u'=(x'/z')·fx + cx`；可见画面相对视差 `p = mean_{z>0}( |u'−u| / width )`（在中心参考视锥的全画面内平均，不只在裁切后）。
- `θ_max` 用二分求使 `p(θ_max)=target`，上限 `THETA_MAX_DEG=15°`；所有 15 条均 `solver_reached=true`，迭代 19–22 次。
- 为什么 θ 只有 ~0.03°–0.28°：在 50° 垂直视锥下，画面视差的对角分量主要取决于 `z` 相对锚点的归一化近远差，而不是大角度旋转。即便目标视差 2%，因为锚点/主层在 1–10 的深度映射上，θ 仍很小；这符合“先做几何可验证的小步摆动”的任务要求（不是相机绕大圈）。
- 轨迹：t∈[0,1]，`θ(t)=−θ_max·cos(πt)`（等价于 s=−cos(πt)∈[−1,1]，θ=s·θ_max）：t=0 时 −θ_max，t=0.5 时 0，t=1 时 +θ_max；全程单调从左摆到右，两端角速度趋于 0。锚点始终位于画面中心附近，1.05× 居中裁切不会裁掉锚点。正 θ 使锚点向屏幕右侧移动（见 `center_reference` 与 frame 45 的偏移）。

### 3.3 视频格式

- 3.0 s、30 fps、90 帧、H.264 High、yuv420p、range=tv、BT.709（primaries/transfer/matrix）、CRF 17、preset medium、`-movflags +faststart`、无音轨、GOP 30。
- 帧渲染：P1 在 720p 预处理平面 → 居中裁切（factor 1.05）→ 缩放到输出偶尺寸（短边 720，宽偶数；09 为 840×720）→ float RGB 转 uint8 → 通过 stdin 管道送入 ffmpeg。
- 诊断图：`diagnostics\*.png` 中洋红（255,0,255）标出 uncovered（无覆盖）区域；**只用于诊断**，不参与成片；裁切后的空洞也只在诊断图中显示。

## 4. 15 条视频与逐条指标

| 视频 | 档位/目标 | 实测可见视差% | θmax° | 渲染均值ms | 端到端s | 峰值RAM MB | unc max% | int max% | bord max% | 大小KB |
|---|---|---|---|---|---|---|---|---|---|---|
| 10_M1_005 | M1 / 0.5% | 0.52472 | 0.0546 | 245.7 | 33.5 | 860.1 | 0.000 | 0.000 | 0.000 | 196 |
| 19_M1_005 | M1 / 0.5% | 0.52611 | 0.0689 | 229.4 | 31.6 | 889.5 | 0.000 | 0.000 | 0.000 | 184 |
| 06_M1_005 | M1 / 0.5% | 0.52524 | 0.0349 | 232.5 | 31.8 | 889.5 | 0.006 | 0.006 | 0.001 | 590 |
| 10_M2_010 | M2 / 1.0% | 1.04932 | 0.1092 | 215.2 | 29.0 | 889.5 | 0.003 | 0.003 | 0.000 | 245 |
| 19_M2_010 | M2 / 1.0% | 1.05228 | 0.1378 | 232.9 | 31.9 | 890.3 | 0.028 | 0.028 | 0.000 | 232 |
| 06_M2_010 | M2 / 1.0% | 1.05054 | 0.0699 | 231.9 | 31.4 | 890.3 | 0.047 | 0.046 | 0.006 | 560 |
| 02_M2_010 | M2 / 1.0% | 1.0517 | 0.0631 | 232.1 | 31.9 | 890.3 | 0.228 | 0.225 | 0.003 | 479 |
| 09_M2_010 | M2 / 1.0% | 1.05103 | 0.1093 | 349.2 | 48.4 | 1048.1 | 0.000 | 0.000 | 0.000 | 551 |
| 20_M2_010 | M2 / 1.0% | 1.05171 | 0.0848 | 236.5 | 32.7 | 1048.1 | 0.162 | 0.123 | 0.053 | 344 |
| 10_M3_015 | M3 / 1.5% | 1.57862 | 0.1643 | 228.4 | 31.4 | 1048.1 | 0.064 | 0.064 | 0.000 | 239 |
| 19_M3_015 | M3 / 1.5% | 1.587 | 0.2078 | 231.6 | 31.8 | 1048.1 | 0.077 | 0.077 | 0.001 | 239 |
| 06_M3_015 | M3 / 1.5% | 1.57677 | 0.1049 | 227.8 | 31.4 | 1048.1 | 0.185 | 0.169 | 0.015 | 558 |
| 10_M4_020 | M4 / 2.0% | 2.09879 | 0.2185 | 214.7 | 29.3 | 1048.1 | 0.093 | 0.093 | 0.000 | 243 |
| 19_M4_020 | M4 / 2.0% | 2.10805 | 0.2760 | 225.0 | 30.8 | 1048.1 | 0.152 | 0.151 | 0.001 | 253 |
| 06_M4_020 | M4 / 2.0% | 2.10132 | 0.1397 | 235.8 | 32.0 | 1048.1 | 0.415 | 0.387 | 0.081 | 569 |

说明：`visible%` 是最终 1.05× 裁切画面的实测视差；`unc/int/bord` 是 90 帧中裁切后无覆盖/内部/边界的最大值（%）；`render mean` 为每帧 CPU 渲染均值（不含编码）；`end-to-end` 含深度预处理、渲染、ffmpeg 与诊断/接触表；`peak RAM` 是该视频进程峰值工作集（第二轮重测，约等于峰值内存）。

- 汇总：15 条视频总大小 5.35 MB；端到端合计 488.7 s（单条 29.0–48.4 s）；渲染均值 214.7–349.2 ms/帧；进程峰值内存 860.1–1048.1 MB；θmax 0.0349–0.2760°。第二轮总耗时见运行日志 `b03a-freeze-motion_run2.log`。

## 5. 质量与验证细节

### 5.1 中心精确 0° 参考与解码误差

- 每条视频都在帧 45（轨迹接近 θ=0，约 0.001° 以内）与精确 0° 参考图逐像素比较（全帧 RGB）：MAE 范围 4.1e-5–5.8e-4，PSNR 38.48–51.94 dB，中心帧覆盖 100%。
- 编码/解码颜色差（frame 45）：`decoded_vs_rendered_mae` 0.00625–0.00869，最大绝对差 46–107（主要出现在高对比边缘/空洞边界与 YUV 4:2:0 子采样，不是整帧偏色）。完整数值见 `B03A_VIDEO_BENCHMARK.csv`。

### 5.2 空洞/覆盖率（裁切后，最大逐帧）

- 06_M4 最大 uncovered_crop = 0.415%（internal 0.387%，border 0.081%）——15 条中最大。
- 其次：02_M2 0.228%、20_M2 0.162%、06_M3 0.185%、19_M4 0.152%。
- 10_M2 与 19_M2 的 maximum uncovered_crop 仅 0.003% 与 0.028%；09_M2 为 0.0%。10/19/06 的 M1 均在 0.006% 以下。
- 锚点漂移全程 0 px；所有视频 `anchor_in_frame=true`。

### 5.3 已知运动不连续（P1 前向 splat 过零尖峰）

- 任务要求不修改 B-02.5 算法；B-03A 保留 P1 的原始输出。P1 的前向 splat 是离散逐帧分配（每个输出像素由一个深度点拍扁写入），在 θ≈0 附近极小的姿态变化可能使某些像素在“保留原像素”与“被另一深度点覆盖”之间跳变，形成 `center` 帧间差尖峰。
- 自动化连续性检查记录了这个尖峰：帧 44→45（θ 过零）的 center 帧间差最高约为相邻帧中位数的 **10.2×**（逐视频比例与允许阈值见 `B03A_TEST_RESULTS.json` 的 `09_no_abnormal_duplicates_or_skips` 项）。中心帧 45 与精确 0° 参考的 MAE 仍很小（约 0.001° 的 θ 偏差下 ≤0.00058），因此尖峰不是中心参考误差，而是运动过程中帧间像素归属的跳变。
- 诊断：若将 θ 轨迹跳过 0 零点或把过零点偏移，需在 B-03B/后续处理；本轮**没有**改动算法，没有用编码模糊掩盖；视觉上尖峰呈现为中心到两侧切换时的局部“闪一下/细边跳变”，请用户在观看时确认是否可接受。

### 5.4 诊断图与键帧

- 每条视频 5 个关键帧（0/22/45/67/89）保存于 `keyframes\`；未裁切的 720p 键帧保存于 `uncropped_keyframes\`；P1 裁切前后覆盖诊断保存于 `diagnostics\`；每条视频三列接触表（原图 / 0°? 中心参考 / 关键帧）保存在 `contact_sheets\`。
- 精确 0° 参考图在 `center_reference\`，原图小图在 `reference_images\`（仅本地，不入库）。

## 6. 自动化验证（17 项）

- 运行命令：`E:\NRK-Research-Lab\.venv\b01-depth\Scripts\python.exe E:\NRK-Research-Lab\prototypes\freeze-motion-preview\tests\run_checks.py`
- 结果：**17/17 passed; failed=0**
- 覆盖项：15 个视频存在、ffmpeg 可解码、元数据（H.264/yuv420p/BT.709/tv/30fps/3.0s/无音轨）、帧数 90、尺寸/比例、无全黑/损坏帧、无异常重复帧/跳帧、轨迹平滑/端点/单调性、位姿公式与 R/C、锚点漂移 0、中心参考精度、固定裁切因子与范围、输入/深度哈希不变、历史输出不被覆盖、编码前后颜色差（允许已知 frame44→45 尖峰，仍对其它相邻帧设界限）。
- 结果文件：`E:\NRK-Research-Lab\outputs\b03a-freeze-motion\tests\B03A_TEST_RESULTS.json` / `.txt`；研究副本 `B03A_TEST_RESULTS.json`。
- 说明：`process_peak_ram_mb` 第一轮因测量函数在 `b03a/core.py` 缺少 `ctypes` import 被记录为 0.0；该问题仅涉及 B-03A 自有测量代码，已修复（`PROCESS_MEMORY_COUNTERS` + `kernel32.K32GetProcessMemoryInfo`），并重跑了全部 15 条视频到最终目录；首轮目录保留为 `outputs\b03a-freeze-motion_run1`，未删除。
- **没有自动化测试能替代观感判断**；本报告把自动检查通过和人工画质验收分开陈述。

## 7. 实际观察、限制与未确认事项

- **我实际目视检查的**：`10_M1_005` 的三列接触表（原图/关键帧 0/22/45/67/89）——画面主体居中且连续、背景虚化与车身保留、无明显整帧损坏；查看了 `10_M1_005` 与编码后的若干关键帧缩略图；其余 14 条只做了自动化与抽样文件校验，未逐帧人工观看，不能代替用户验收。
- **脚本/测试确认的**（实际运行，非目测）：文件完整性、视频编码参数、90 帧/30fps/3.0s、RGB 与解码颜色差、θ 轨迹与 R/C 矩阵、锚点 0 漂移、中心 0° 参考误差、裁切/空洞最大比例、输入与历史哈希、无外部依赖/联网、GPU 未使用。
- **限制**：
  1. P1 前向 splat 的 θ 过零离散跳变（§5.3）；未修复、未平滑，属于已知实现限制。
  2. 没有人物 matte / AI 背景补全 / 空洞修复；在 2% 时 06 建筑出现内部空洞 0.387%、02 微距 1.0% 时 0.228%、20 室内 0.162%；10/19 人像在 2% 下内部空洞仍小于 0.15%。
  3. 运动幅度是“画面视差”而非大角度运镜：θ 极小，3D 观感来自深度层的近远位移；如果用户期待大幅摇镜、镜头推进或环绕，需要重新定义镜头协议（不在 B-03A 范围内）。
  4. 1.05× 裁切只能减少边缘空洞，不修复内部空洞；固定不逐图优化。
  5. 720p、CPU NumPy 渲染（~0.2–0.4s/帧），未做 CUDA、未做实时/移动/Web 集成，未测手机端。
  6. 相机/深度为相对逆深度映射（D3_LOG），不是度量深度；无遮挡补全，锚点层外的结构移动会暴露原图隐藏区域。
- **尚待用户确认**：四条优先视频的画质与自然度；0.5/1.0/1.5/2.0% 哪一档最合适；人物脸部/发丝/眼镜、背景拉伸、2% 首个失效模式；下一步是人物 matte、背景补全还是完整渲染原型。这些答案将驱动 B-03B 及后续路线，而不是由自动化指标代替。

## 8. 复现与文件清单

```powershell
$root = 'E:\NRK-Research-Lab'; $py = "$root\.venv\b01-depth\Scripts\python.exe"
& $py "$root\prototypes\freeze-motion-preview\b03a\run_b03a.py" --out-root "$root\outputs\b03a-freeze-motion"
& $py "$root\prototypes\freeze-motion-preview\tests\run_checks.py"
```

- 原型代码：`E:\NRK-Research-Lab\prototypes\freeze-motion-preview\b03a\{config.py,core.py,viewer.py,run_b03a.py}` 与 `tests\run_checks.py`；`README.md` 说明参数、目录与复现。
- 私有输出（`.gitignore` 忽略，不入库）：`E:\NRK-Research-Lab\outputs\b03a-freeze-motion\`
  - `videos\{10,19,06,02,09,20}_*.mp4`（15 条）
  - `viewer.html`、`viewer_manifest.json`（离线查看器）
  - `center_reference\`、`reference_images\`、`keyframes\`、`uncropped_keyframes\`、`diagnostics\`、`contact_sheets\`
  - `B03A_VIDEO_BENCHMARK.csv`、`B03A_FRAME_METRICS.csv`、`B03A_CAMERA_PARAMETERS.json`
  - `tests\B03A_TEST_RESULTS.json/.txt`
  - `_smoke/`（早期快速验证记录）与 `run1` 历史目录 `outputs\b03a-freeze-motion_run1\`（保留未删）
- 研究交付（可入库，仅本机私有，无外部上传）：
  - `research\spatial\freeze-motion\B03A_FREEZE_MOTION_REPORT.md`（本文）
  - `research\spatial\freeze-motion\B03A_VISUAL_REVIEW_CHECKLIST.md`
  - `research\spatial\freeze-motion\B03A_GIT_STATUS.md`
  - `research\spatial\freeze-motion\B03A_TEST_RESULTS.json`
  - `research\spatial\freeze-motion\B03A_VIDEO_BENCHMARK.csv`、`B03A_FRAME_METRICS.csv`、`B03A_CAMERA_PARAMETERS.json`
  - `research\spatial\freeze-motion\B03A_PRIORITY_VIDEO_SHA256.txt`（四条优先视频的本地 SHA-256 与字节数）

## 9. 下一步（未执行，等用户审阅后决定）

- 观看四条优先视频并按 `B03A_VISUAL_REVIEW_CHECKLIST.md` 给出 Q2–Q10 判断；
- 若画质路径继续：在 B-03B 候选内决定是否做人物 Matte、背景补全或完整渲染原型（不得由 B-03A 直接启动）；若希望修 P1 尖峰/改进采样，需要另立工作单；
- B-03A 本身已停止：不再下载、不再编码、不再扩展到手机/Web/实时。

## 10. 相关既有实验引用

- B-01 深度估计：`research\spatial\freeze-motion\B01_DEPTH_ESTIMATION_REPORT.md`（6 样本，518 默认；392/770 仅 06/10 对照；14/14 测试；无原始模型/独立数据金标，关系质量为内部排序）。
- B-02.5 重投影基准：`research\spatial\freeze-motion\B025_REPROJECTION_BENCHMARK.md`（P1 默认、安全裁切范围；内部空洞与人物边缘为已知限制）。
- B-02.6 自适应相机：`research\spatial\freeze-motion\B026_REPORT.md`（S2=A1+D3_LOG 选定；安全裁切 1.05×；θ 求解与锚点零漂移约定；B025/B026 evidence supplement）。
- B-00/B-01/B-02 的既有输出未被 B-03A 修改（见 `B03A_GIT_STATUS.md` 与历史哈希检查）。
