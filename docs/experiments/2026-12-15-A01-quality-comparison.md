# A-01：Windows FP32 与 Android QNN 质量对照报告

- 日期：2026-12-15
- 执行基线：`E:\NRK-Research-Lab\docs\charter\NRK_Research_Lab_未来规划与执行基线_V1.1.md`（第 19 章 A-01）
- 补充：2026-12-16 依据用户《NRK Research Lab 研究方向及许可边界补充》追加第 9 节（模型来源、转换、许可与未核实项；未重新运行模型）
- 工作区：`F:\ML-SHARP\workspace`
- 输出目录：`F:\ML-SHARP\outputs\quality-compare\`
- 测试图库：`F:\ML-SHARP\test-library\images\`
- 状态标签：`VERIFIED`＝本轮实跑/实读文件证据；`DOC-VERIFIED`＝日志/文档；`HYPOTHESIS`＝待验证；`INSUFFICIENT`＝证据不足

## 0. 结论摘要

| 样本 | FP32 是否成功 | QNN 是否可用 | 对照结论 | 主要归因 |
|---|---|---|---|---|
| 10_portrait_by_car | 成功（34.217 s） | 有同规格全量输出（1,179,648 顶点） | 统一预览器、匹配 FOV 下，FP32 与 QNN 都保留了主体和虚化背景，肉眼非常接近；**没有复现“QNN 把背景弄没”** | 模型自身对虚化背景的简化 + 预览器/视口/FOV 条件造成的观感差异；QNN 有轻微数值差异，不是背景丢失的主因（HYPOTHESIS，待 APP 内同条件复测） |
| 02_macro_pine_droplets | 成功（29.151 s） | 有同规格全量输出（1,179,648 顶点） | 两者都保留针叶、水珠与虚化背景，视觉几乎一致；QNN 细节略软 | 模型自身对极浅景深的简化为主；未发现 QNN 导致背景缺失的证据 |
| 06_architecture_blue_sky | 成功（27.790 s） | **缺失**：本地仅有旧的 589,824 顶点“优化后”输出；1,179,648 全量输出在本地的副本已损坏，手机离线 | FP32 可评估；QNN 全量无法完成同规格对照，**本样本结论受限** | 旧 QNN 输出明显偏糊，但其同时经过 PLY 优化（顶点减半），不能归因于 QNN 量化；需设备在线后重跑/重拉补齐 |

一句话：**A-01 的停止条件之一（06 对应 QNN 全量输出来源不完整）已触发；10 与 02 已完成有效对照，06 只完成 FP32 部分和带说明的旧 QNN 参考。** 未替换样本、未改权重、未改 QNN 流程或后处理。

---

## 1. 环境与工作区核验（VERIFIED）

- Git 仓库：`F:\ML-SHARP\repo\ML-Sharp-QNN`
- 分支：`local/v1.2.2-preview`
- HEAD：`510f0b565fffb63cd0f17d7abd9965fe23a2a601`
- 工作树状态：A-01 开始前已有 12 个修改文件与若干未跟踪文件（超级采样（SuperSplat）预览集成、ORT 兜底等此前工作，见 `git-status.txt`）。**A-01 没有修改仓库内任何源码、模型或历史结果**；所有 A-01 产物写在 `outputs\quality-compare\` 下（仓库外）。
- 证明文件：`F:\ML-SHARP\outputs\quality-compare\git-status.txt`（含 `git status --porcelain` 与 `git diff --stat`，生成于 2026-12-15 23:26:47）。

### Windows FP32 环境

| 项目 | 值 |
|---|---|
| 解释器/CLI | `F:\ML-SHARP\workspace\.venv-cuda\Scripts\sharp.exe`（源码 `vendor\ml-sharp\src\sharp\__init__.py`） |
| 设备 | NVIDIA GeForce RTX 4060 Laptop 8GB，驱动 580.97，`--device cuda` |
| torch | 2.8.0+cu128，CUDA 可用 |
| 上游源码版本 | `aed6527499ef91cba3b54c18d49a870f25947190`（workspace 与 `vendor\ml-sharp` HEAD） |
| 权重 | `workspace\.cache\torch\hub\checkpoints\sharp_2572gikvuh.pt`，2,809,738,232 B，mtime 2026-11-28 21:51:05 |
| 权重 SHA-256 | `94211A75198C47F61FCA7D739BA08A215418D8D398D48FDDF023BACCC24F073D` |
| 实际命令 | `sharp.exe predict -i <image> -o <outdir> --device cuda`（环境 `TORCH_HOME=F:\ML-SHARP\workspace\.cache\torch`） |

### Android QNN 状态

- 设备：OPPO Find X9 Ultra / PMA110（SM8850，Android 17），QNN HTP V81，应用 `com.sharp.qnn` v1.2.2。
- 本轮检查时 `adb devices` 为空（手机未连接）。
- 对照使用的 QNN 输出来自本机当天稍早的设备运行产物（位于 `F:\ML-SHARP\outputs\dimensity\`，见第 4 节）；不是本轮从手机重新拉取的。

---

## 2. 输入、预处理与 FOV 条件

三张输入都真实存在（`F:\ML-SHARP\test-library\images\`）：

| 样本 | 文件 | 原始尺寸 | 大小 |
|---|---|---|---|
| 10_portrait_by_car | `10_portrait_by_car.jpg` | 3072×4536 | 405,037 B |
| 02_macro_pine_droplets | `02_macro_pine_droplets.jpg` | 3072×4096 | 19,262,018 B |
| 06_architecture_blue_sky | `06_architecture_blue_sky.jpg` | 2944×3924 | 698,669 B |

- FP32 日志确认执行了 `Running preprocessing.` → `Running inference.` → `Running postprocessing.`；`predict.log` 记录 `Ignoring image orientation 0.`，即未应用 EXIF 旋转；日志未打印裁切框。
- FOV 由 PLY 的 `intrinsic` 与 `image_size` 计算：`fov_y = 2·atan((H/2)/fy)`。
- **10 与 02**：FP32 与 QNN PLY 的 `image_size`、`intrinsic` 完全一致，说明本对照中两者使用同一原始分辨率与同一相机内参/FOV；`cx=W/2, cy=H/2`，未见额外畸变或裁切参数。

| 样本 | intrinsic（fx, cx, fy, cy） | fov_x / fov_y / 对角 | 说明 |
|---|---|---|---|
| 10_portrait_by_car | 12661.875, 1536, 12661.875, 2268 | 13.83° / 20.31° / 24.41° | 竖幅长焦人像 |
| 02_macro_pine_droplets | 27217.289, 1536, 27217.289, 2048 | 6.46° / 8.61° / 10.75° | 极窄视角微距 |
| 06_architecture_blue_sky | 3174.66, 1472, 3174.66, 1962 | 49.75° / 63.43° / 75.38° | 广角建筑 |

- **06**：本地没有 1,179,648 顶点的 QNN PLY 可做同规格确认；旧 589,824 顶点 PLY 的 intrinsic/image_size 与 FP32 相同，但它经过后处理优化，不能当作全量 QNN 对照。
- Android 预处理代码本轮未改、未重新核验（设备离线）；QNN 输出的元数据与 FP32 一致这一点已逐项核对（10/02 全量，06 仅旧优化版）。

---

## 3. Windows FP32 运行结果（VERIFIED）

命令输出目录：`F:\ML-SHARP\outputs\quality-compare\windows-fp32\<样本名>\`，每份包含 `.ply`、`predict.log`、`run.json`。

| 样本 | exit code | 耗时 | PLY 字节数 | 顶点数 | PLY SHA-256 前缀（前 16 位） | disparity 范围 |
|---|---|---|---|---|---|---|
| 10_portrait_by_car | 0 | 34.217 s | 66,061,086 | 1,179,648 | `7357c827422b3802` | 0.025829, 0.364639 |
| 02_macro_pine_droplets | 0 | 29.151 s | 66,061,086 | 1,179,648 | `316ac83dc5e46ba3` | 0.051979, 0.303653 |
| 06_architecture_blue_sky | 0 | 27.790 s | 66,061,086 | 1,179,648 | `4684f312d5f6c9f6` | 0.001841, 0.037601 |

- 三份均：`format binary_little_endian 1.0`，14 个顶点浮点属性（x,y,z,f_dc_0..2,opacity,scale_0..2,rot_0..3），元数据含 `extrinsic`(16)、`intrinsic`(9)、`image_size`、`frame`、`disparity`、`color_space`、`version`；`frame` 均为 `(1, 1179648)`，`version=(1,5,0)`。
- 日志警告：三者都出现 `Received N reflection matrices from SVD. Flipping them to rotations.`（10:N=3，02:N=5，06:N=2），为官方流程既有提示，不影响输出生成。
- 有限性检查：`fp32_10` 有 **1** 个顶点 opacity=+inf，`fp32_06` 有 **3** 个 opacity=+inf；`fp32_02` 全部有限。QNN 10/02/06(旧) 均全部有限。此处原因未查（HYPOTHESIS：SVD/不透明度反算边界值）。

---

## 4. FP32 / QNN 对照结果

### 4.1 数据与元数据对照表

| 样本 | 来源 | 顶点数 | PLY 大小 | FOV_y | intrinsic | image_size | disparity | bbox 尺寸 (x,y,z) | alpha>0.5 比例 | 备注 |
|---|---|---|---|---|---|---|---|---|---|---|
| 10 | FP32 | 1,179,648 | 66,061,086 | 20.31° | 12661.875,1536,12661.875,2268 | 3072×4536 | 0.025829, 0.364639 | 13.02, 13.21, 66.93 | 0.9160 | — |
| 10 | QNN | 1,179,648 | 66,061,086 | 20.31° | 同上 | 3072×4536 | 0.025673, 0.363619 | 13.78, 13.72, 72.15 | 0.8996 | 1.18M 全量 |
| 02 | FP32 | 1,179,648 | 66,061,086 | 8.61° | 27217.289,1536,27217.289,2048 | 3072×4096 | 0.051979, 0.303653 | 2.92, 3.35, 33.35 | 0.8479 | — |
| 02 | QNN | 1,179,648 | 66,061,086 | 8.61° | 同上 | 3072×4096 | 0.051379, 0.305051 | 3.07, 3.45, 34.94 | 0.8380 | 1.18M 全量 |
| 06 | FP32 | 1,179,648 | 66,061,086 | 63.43° | 3174.66,1472,3174.66,1962 | 2944×3924 | 0.001841, 0.037601 | 551.94, 547.27, 575.22 | 0.9583 | — |
| 06 | QNN（旧优化版） | 589,824 | 33,030,941 | 63.43° | 同上 | 2944×3924 | 0.001823, 0.037687 | 526.09, 466.61, 570.00 | 0.9861 | **PLY 优化开启，顶点减半；非全量同规格** |

### 4.2 同顶点序数值差异（`ply_metrics.json`）

对顶点数相同的 10 与 02，按相同顶点索引做属性差（世界坐标单位）：

| 样本 | 位置 MAE (x,y,z) | 位置 RMSE | 颜色 f_dc MAE (R,G,B) | opacity logit MAE | scale log MAE (s0,s1,s2) | rot MAE (r0..r3) |
|---|---|---|---|---|---|---|
| 10 | 0.01149, 0.02228, 0.16334 | 0.1659 | 0.01633, 0.01866, 0.01974 | 因 FP32 含 1 个 +inf，未计算有限值 MAE | 0.313, 0.242, 0.217 | 0.600, 0.422, 0.590, 0.426 |
| 02 | 0.00613, 0.00734, 0.16973 | 0.17025 | 0.02995, 0.02964, 0.02986 | 1.3243 | 0.424, 0.369, 0.344 | 0.608, 0.423, 0.588, 0.410 |

说明：这些差异是**数值层面**的；颜色/透明度/尺度在各自参数化空间里计算。位置误差的 x/y 较小、z（深度）与场景尺度相关；10 的 bbox z 相差约 5.2（约 8%），02 约 1.6（约 5%），与 QNN 量化误差的 HYPOTHESIS 一致，但不足以单独解释“背景缺失”。不把 QNN 量化当成已证明的主因。

### 4.3 逐样本视觉与归因

**统一预览条件（证据性说明）**：使用仓库 `delivery\2026-11-29-ML-SHARP-delivery\tools\web-viewer` 的副本（放在 `preview\legacy_*\`，副本上加了 FOV 参数与显示方向修正，不改原交付文件），相机位于世界原点、垂直 FOV 设为上表值，窗口 1264×805。每张渲染约 1–2 fps，仅用于截图对照。另记录了 SuperSplat 预览器在 1.18M 顶点下无头渲染不稳定的情况（见第 6 节）。

#### 10_portrait_by_car

- **实验成功**：FP32 生成成功；QNN 全量输出存在且元数据一致。
- **FP32 表现**：主体（人物、服饰、发饰）清晰，姿态与构图与输入一致；背景的虚化光斑与车辆被重建为较平滑的色块/高斯，明显比原图更“糊”、细节更少；画面左右边缘出现无高斯覆盖的黑色边带（因为横向视口比原图宽）。
- **QNN 表现**：与 FP32 几乎相同的构图与背景覆盖，人物、发饰、车辆、背景光斑均存在；对比度/锐度肉眼差异很小；局部（如发丝、面部边缘）数值上略有差异。
- **两者差异**：数值差异见 4.2；视觉上无“FP32 有背景、QNN 丢失背景”的情况。
- **证据支持的归因**：此前在手机 SuperSplat 截图中观察到的“背景大面积丢失/发黑”**在统一 FOV 与相机下未复现**（同一份 QNN PLY 在独立预览器里背景完整）；说明观感差异至少有部分是**预览条件**（设备竖屏视口/焦距呈现、相机、渲染器）造成，而非 QNN 模型输出丢失背景。模型自身对强虚化背景的细节简化在 FP32 同样存在（`VERIFIED` 视觉事实；预览条件归因为 `HYPOTHESIS`）。
- **尚未确认**：QNN 的细微差异对最终视觉评分的贡献；SuperSplat 在竖屏下 FOV/相机是否与原始图像严格一致；FP32 的 +inf opacity 顶点对渲染的影响。
- **是否需要后续修复**：暂不改模型/量化；建议先统一 APP 预览的 FOV/视口逻辑，并用同样本在 APP 内截 FP32 与 QNN 图做像素/感知对照。

#### 02_macro_pine_droplets

- **实验成功**：FP32 成功；QNN 全量输出存在且元数据一致。
- **FP32 表现**：针叶、枝干、水珠的形状与位置准确，前景细节好；背景是明显的平滑虚化色块，针叶尖端少数细节简化；画面两侧因宽视口出现黑边。
- **QNN 表现**：与 FP32 非常接近；水珠、针叶、枝干的结构一致；背景虚化色块一致；细节略软（需在像素层面进一步度量）。
- **两者差异**：位置 RMSE 0.170；颜色 MAE ~0.030；数值差异存在但视觉差异较小；均保留背景。
- **证据支持的归因**：模型本身对浅景深虚化与细丝结构的简化占主导（FP32 也有）；未发现 QNN 导致背景缺失的证据。
- **尚未确认**：针叶尖端极细结构的感知差异；QNN 量化对细节的贡献；FP32/QNN 两组 bbox z 差异（5%）是否来自量化。
- **是否需要后续修复**：暂不需要在模型侧修复；如做精修，优先评估隐藏层/量化位宽与后处理融合带来的差异。

#### 06_architecture_blue_sky

- **实验成功（部分）**：FP32 成功；**QNN 全量 1,179,648 顶点输出本地缺失**（设备离线；`output_06_newpost.ply` 63,486,254 B 是此前一次拉取损坏的副本，解析报 `ValueError: subsection not found`；本地有效的是旧 589,824 顶点、开启 PLY 优化的 `output_06_current_from_app.ply`）。按工单要求没有替换样本或拿旧配置冒充。
- **FP32 表现**：建筑轮廓、塔尖、窗格、雕塑等结构在 63.43° FOV 下完整清晰；天空纯色区域完整；边缘同样有无覆盖黑带（宽视口横向超出原始 FOV）。
- **QNN（旧优化版，仅供参考）表现**：整体结构/构图保留，但画面明显更糊，细线条（窗框、雕花）丢失较多。
- **两者差异**：顶点数 589,824 对 1,179,648（不可直接比较）；差异同时包含 PLY 优化（默认 `plyOptimize` 合并比例 0.5）与 QNN 量化，当前证据**无法拆分**。
- **归因**：**INSUFFICIENT**，不满足原定对照完成条件。视觉变糊与顶点减半的旧优化配置一致（HYPOTHESIS）；需要设备在线后重跑 06 的 QNN 全量（关闭 PLY 优化）并拉取有效 PLY。
- **尚未确认**：06 的 QNN 量化误差、与 FP32 的几何/颜色差异、是否仍有边缘/背景问题。
- **是否需要后续修复**：是——补充 QNN 全量 06 数据后再做结论；在此之前不修改模型。

---

## 5. 归因汇总

| 现象 | 证据 | 归因状态 |
|---|---|---|
| 10/02 虚化背景丢失 | 统一预览器、匹配 FOV 下 FP32 与 QNN 均保留背景；此前手机 SuperSplat 截图的竖屏裁切/FOV 未复现同一观感 | 预览条件（视口/FOV/相机/渲染器）为主（HYPOTHESIS）；QNN 背景丢失未被支持 |
| 强虚化背景细节简化（色块化） | FP32 同样出现；原图明暗/虚化细节远多于 FP32 输出 | 模型本身限制（VERIFIED 视觉） |
| 06 旧 QNN 输出更糊 | 旧输出为 589,824 顶点、带 PLY 优化；FP32 为 1,179,648 | 证据不足（PLY 优化与量化的效应不可拆分） |
| QNN 数值偏差 | 10/02 同序顶点位置 RMSE 约 0.17，颜色 MAE 0.016–0.030；bbox 深度轴差约 5–8% | 量化/执行差异（HYPOTHESIS，幅度已知但影响未单独评估） |
| FP32 含 +inf opacity | 10 有 1 个、06 有 3 个；QNN 则全部有限 | 未确认来源，需在后续实验单独记录 |

---

## 6. 证据文件索引

- FP32 输出 PLY：`windows-fp32\10_portrait_by_car\10_portrait_by_car.ply`、`windows-fp32\02_macro_pine_droplets\02_macro_pine_droplets.ply`、`windows-fp32\06_architecture_blue_sky\06_architecture_blue_sky.ply`（各 66,061,086 B）
- FP32 运行日志：各样本目录下 `predict.log`、`run.json`（exit_code、elapsed_seconds、ply_bytes、device、checkpoint_env）
- 预览截图（统一 FOV/相机；源文件来自 `preview\shots\`）：
  - `preview_screenshots\FP32_10_portrait.png` / `QNN_10_portrait.png`
  - `preview_screenshots\FP32_02_macro.png` / `QNN_02_macro.png`
  - `preview_screenshots\FP32_06_arch.png` / `QNN_06_architecture_blue_sky_OPT589K_ONLY.png`
  - 三联对照图：`preview_screenshots\compare_10_portrait_source_fp32_qnn.png`、`compare_02_macro_source_fp32_qnn.png`、`compare_06_arch_source_fp32_qnn.png`
- 数值分析：`ply_metrics.json`、`analyze_ply.py`、`summarize_metrics.py`、`make_compare_sheets.py`
- Git 状态证明：`git-status.txt`
- QNN 侧文件（`F:\ML-SHARP\outputs\dimensity\`）：
  - `test_10_portrait.ply`（66,061,086 B，1,179,648 顶点，QNN 全量）
  - `test_02_macro.ply`（66,061,086 B，1,179,648 顶点，QNN 全量）
  - `output_06_current_from_app.ply`（33,030,941 B，589,824 顶点，旧 PLY 优化开启）
  - `output_06_newpost.ply`（63,486,254 B，**损坏，勿用**）
- 相关手机预览历史截图（仅供线索）：`F:\ML-SHARP\outputs\dimensity\android_new_ply_preview3.png`（06 全量 1.18M 预览）、`test_10_portrait_preview.png`、`test_02_macro_preview.png`、`test_15_studio_preview.png`
- QNN 运行耗时（来自本轮设备 logcat 观察，未另存为文件）：10_portrait 约 10,162 ms；02_macro 约 9,805 ms；06（1.18M 全量）约 10,855 ms；15_studio 约 10,128 ms。仅作参考，本报告主要数值结论来自 PLY 与截图。

---

## 7. 限制与下一步

1. **必须先补齐**：设备联网后，用与 10/02 相同的配置（关闭 PLY 优化）重跑 06 的 QNN 管线，拉取 66,061,086 B 的 1,179,648 顶点 PLY，保存完整 logcat，再补做 06 的 FP32/QNN 同规格对照。当前 06 结论标记为 `INSUFFICIENT`。
2. **预览条件复测（A-01 衍生的待确认项）**：在手机 APP 的 SuperSplat 预览器里，用相同 FOV/视口逻辑分别加载 10 的 FP32 与 QNN PLY，截图对比；确认此前“背景丢失”观感是否来自竖屏视口、FOV 或渲染器差异。不要在复测前修改模型或量化。
3. **如需感知量化**：可在现有脚本上增加对同视角渲染图的亮度/边缘/结构相似度指标（本轮未要求、未实施），并注意两组相机距离显示值不同不代表 FOV 不同（FOV 由 intrinsic 固定）。
4. **不要在 A-01 内顺手做**：性能优化、模型替换、量化改造、APP 功能开发均不属于本工单；本轮均未进行。
5. 本报告只使用已有的三张规定样本；未替换样本、未上传照片、未删除历史结果。工作区未新增修改；`git-status.txt` 记录了原有未提交修改以证明未覆盖用户工作。

---

## 8. 后续计划（本轮不改代码）

- 等设备重新连接：优先拉取/重跑 06 QNN 全量 PLY；然后进入下一张 NRK Research Lab 工单（由用户确认）。
- 若需要消除“手机预览与桌面预览观感不一致”的困惑，建议下一项先做 **A-04 FOV/预览一致性** 或 **A-02 手势**（不在本工单内），而不是先改模型或量化。

---

## 9. 模型来源、转换链路与许可边界（2026-12-16 补充）

> 依据：用户《NRK Research Lab 研究方向及许可边界补充》（2026-12-16）。本节只做现有记录的读取、哈希核对与登记；**未重新运行任何模型，未修改权重、QNN 流程或源码，未上传任何文件**。第 0–8 节 A-01 结论保持不变。

### 9.1 项目与使用边界（用户确认）

- NRK Research Lab 是独立的私人技术研究与实验项目；现阶段不公开发布、不对外分发、不提供公共在线服务、不开展商业运营。
- 保留现有 ML-SHARP 源码、模型、QNN 转换件、实验环境与测试成果；不因许可问题擅自删除、替换模型或重构现有代码。
- SHARP 官方权重及其转换、量化衍生件仅用于许可允许的非商业科学研究；私人使用不代表自动获得产品开发授权。
- 不将 SHARP 及其受限派生权重集成到 NRK 正式 Android / Web 项目。
- 继续保留的研究方向：ML-SHARP 单帧空间模型质量与性能、NRK Freeze Motion 定格运镜、单帧 2.5D 深度空间表达、Live Analyzer 有效视差分析、Live 多帧空间增强、NRK Local Worker 本地算力架构。Depth Anything V2 Small 仅作为独立的 2.5D 深度估计候选，优先评估其效果、性能及完整依赖授权，不视为 SHARP 替代品；未经批准不下载新模型。
- 当前执行要求：继续 A-01 工单、不另开任务；补充本报告后停止并等待下一阶段指令。

### 9.2 Windows FP32 模型来源与版本（`VERIFIED`）

| 项目 | 值 | 证据 |
|---|---|---|
| 上游代码仓库 | `https://github.com/apple-aiml-research/ml-sharp` | 本地 `vendor\ml-sharp\README.md`、`LICENSE`、`LICENSE_MODEL` |
| 上游源码版本 | commit `aed6527499ef91cba3b54c18d49a870f25947190`（2026-09-11，"Update root files"） | `vendor\ml-sharp` `git rev-parse HEAD`，与 `workspace\upstream-revision.txt` 一致 |
| 官方权重 | `sharp_2572gikvuh.pt`；README 给出的下载地址 `https://ml-site.cdn-apple.com/models/sharp/sharp_2572gikvuh.pt` | `vendor\ml-sharp\README.md:44-48` |
| 本地权重文件 | `F:\ML-SHARP\workspace\.cache\torch\hub\checkpoints\sharp_2572gikvuh.pt`，2,809,738,232 B，mtime 2026-11-28 21:51:05 | 文件系统 `Get-Item`；`vendor\ML-Sharp-QNN\sharp_2572gikvuh.pt` 为同文件硬链接 |
| 原始权重 SHA-256 | `94211a75198c47f61fca7d739ba08a215418d8d398d48fddf023baccc24f073d` | 2026-12-16 `Get-FileHash -Algorithm SHA256`（本轮实测，与 A-01 首次记录一致） |
| 运行环境 | Windows + RTX 4060 Laptop 8GB，驱动 580.97；PyTorch 2.8.0+cu128，CUDA 可用 | 第 1 节；3 份 `predict.log` / `run.json` |
| A-01 输出 | `outputs\quality-compare\windows-fp32\<样本>\<样本>.ply`，三份均 66,061,086 B / 1,179,648 顶点 | 第 3 节；PLY 解析结果 |
| 代码许可证 | `vendor\ml-sharp\LICENSE`：Apple 自定义软件许可（保留版权与声明；不得用 Apple 名称/标识背书等） | 本地许可证原文（© 2025 Apple Inc.） |
| 模型许可证 | `vendor\ml-sharp\LICENSE_MODEL`：Apple Machine Learning Research Model License Agreement（AML-R） | 本地许可证原文（© 2025 Apple Inc.） |

**AML-R 已读取的关键条款（原文要点，`VERIFIED` 文件审阅，非法律意见）：**

- 授权范围为仅限 **Research Purposes** 的个人、非独占、全球、不可转让、免版税、可撤销、有限许可，可用于使用、复制、修改、分发和创建模型衍生品；
- "Research Purposes" = 非商业科学研究与学术开发活动（实验、分析、测试），**明确不包括任何商业利用、产品开发或用于任何商业产品或服务**；模型衍生品同样仅限 Research Purposes；
- 分发模型或衍生品时须向第三方提供本协议副本、附带指定署名声明，并清楚标明衍生品及修改披露；
- "Model Derivatives" 定义为通过修改、改进、适配、变更架构/算法/训练过程，或再训练/微调等方式创建的模型或其他产物；
- 无其他明示或默示许可（含专利/商标）；Apple 可因违约随时终止，终止后须停止使用并永久删除全部副本及衍生品；按 AS IS 提供、无担保；适用 California 法。

### 9.3 Android QNN 模型来源与版本（本地清单一致性 `VERIFIED`；上游转换链 `UNVERIFIED`）

| 项目 | 值 | 证据 |
|---|---|---|
| 移植代码仓库 | `https://github.com/kjckangshifu/ML-Sharp-QNN`（本地 remote origin，GPL-3.0） | `vendor\ML-Sharp-QNN` `git remote -v`、`LICENSE`、README |
| 资产清单版本 / 源提交 | `android-qnn-assets.json`：`version="v1.2.1"`，`source_commit="e4bdde3e56f8da27f8e8bc571f947d5a4ffd0852"` | 清单文件；本地 git 历史中存在 `e4bdde3 v1.2.1: Settings About section + Bilibili badge` |
| 本地源码状态 | 分支 `local/v1.2.2-preview`，HEAD `510f0b565fffb63cd0f17d7abd9965fe23a2a601`；含此前本地修改（SuperSplat 预览集成、ORT 兜底等，见 `git-status.txt`） | `git rev-parse HEAD`；A-01 未新增代码修改 |
| 模型发布位置 | HuggingFace `kjcpc/ML-Sharp-QNN`，路径 `dlc/w8a16/*.dlc`；README_zh 同时给出 HF-Mirror（`hf-mirror.com/kjcpc/ML-Sharp-QNN`）供国内使用 | 清单 URL；README_zh 第 134–146 行 |
| 模型精度 | W8A16（权重 8 bit、激活 16 bit） | README / README_zh 模型下载节；`build_rest_pipeline.py:68` |
| App 版本 | `com.sharp.qnn`：`versionName 1.2.2` / `versionCode 3`（本地自编 debug 构建，基于上述 HEAD + 本地改动；不是清单中的官方 v1.2.1 APK） | `app/build.gradle.kts:21-30` |
| QNN SDK | 上游 README 要求 QNN SDK 2.48.0（专有） | README / README_zh 依赖表 |
| 本地 QNN 输出来源 | 2026-12-15 在 PMA110（SM8850，Android 17，HTP V81）上由上述 v1.2.2 本地构建生成：`test_10_portrait.ply`、`test_02_macro.ply`（各 66,061,086 B / 1,179,648 顶点）与旧优化版 `output_06_current_from_app.ply`（33,030,941 B / 589,824 顶点） | 第 4 节；`outputs\dimensity\` 文件 |

**Android QNN 五个 DLC 的本地校验结果**（`F:\ML-SHARP\outputs\android\models\w8a16\`；2026-12-16 逐个 `Get-FileHash -Algorithm SHA256` 与 `workspace\android-qnn-assets.json` 比对，**5/5 大小与 SHA-256 一致**）：

| 文件 | 大小（B） | SHA-256 | 清单记录来源 URL |
|---|---:|---|---|
| `pe.dlc` | 305,824,768 | `50fb4ef1a32d0f029d85bd454dbe23fe03b7f676f62e3388363a032b0cee78c1` | `https://huggingface.co/kjcpc/ML-Sharp-QNN/resolve/main/dlc/w8a16/pe.dlc` |
| `ie.dlc` | 305,821,072 | `be05aaebfe30d4db18159a78271b101a9933eaec85dd1d4d0f2a1bc3f77c0ba0` | `https://huggingface.co/kjcpc/ML-Sharp-QNN/resolve/main/dlc/w8a16/ie.dlc` |
| `rest_a.dlc` | 33,121,552 | `e72588dd912395b3c6bdb8c75794937d2b3541124e750bceb2f4aa0f6c83adb7` | `https://huggingface.co/kjcpc/ML-Sharp-QNN/resolve/main/dlc/w8a16/rest_a.dlc` |
| `rest_b.dlc` | 6,168,688 | `a8d82cd1ff0ff516bcebd2ee291fcbcb7c70c2e636ae6b4679245a350728e395` | `https://huggingface.co/kjcpc/ML-Sharp-QNN/resolve/main/dlc/w8a16/rest_b.dlc` |
| `rest_c.dlc` | 7,699,320 | `6750d204f4ec6945488f7b570cc37d893d2fb30cd94eaa394c9996599d0676c8` | `https://huggingface.co/kjcpc/ML-Sharp-QNN/resolve/main/dlc/w8a16/rest_c.dlc` |

- 同一清单还记录官方 v1.2.1 APK：`sharp-qnn-v1.2.1.apk`，87,225,088 B，SHA-256 `f749c7f6a89ad7b71a724e19556c8e96752cc686298b8cecc5960f344a224052`，URL `https://github.com/kjckangshifu/ML-Sharp-QNN/releases/download/v1.2.1/app-release.apk`（本轮未重新下载或安装；A-01/QNN 输出使用的是本地自编 v1.2.2 构建）。
- DLC 文件本身没有可读的独立版本号；本节以清单的 `version=v1.2.1` 与 `source_commit=e4bdde3…` 作为版本记录。
- QNN 在设备上编译产生的 context `.bin` 文件没有保存在本地（`F:\ML-SHARP\outputs\android` 下未找到 `.bin`；手机当前离线），**其 SHA-256 尚无法登记**。
- 上述“5/5 匹配”只证明**本地文件与本地清单记录一致**；本轮**没有联网重新下载或核对 HuggingFace 远端文件**，也没有取得上游关于这些 DLC 如何从原始权重生成的可验证记录。

### 9.4 转换与量化方式（`DOC-VERIFIED`，本轮未执行）

- README_zh / README 描述的 `build_rest_pipeline.py` 管线：**PyTorch `.pt` → ONNX（pe、ie、rest 三个模型）→ 将 rest 拆分为 rest_a / rest_b / rest_c（适配 DSP 内存）→ 用样本图生成校准数据 → 使用 QNN SDK 工具 ONNX → FP32 DLC → 量化 DLC**。
- 脚本/文档记录的关键事实：默认权重路径 `WEIGHTS = PROJECT / "sharp_2572gikvuh.pt"`（`build_rest_pipeline.py:63`）；默认量化格式 `w8a16`（`build_rest_pipeline.py:68`：`w8a16: {'w': 8, 'a': 16}`）；可用格式 `int16 / int8 / w8a16`；默认校准样本数 `N_CALIB = 20`，输入目录 `data/`；工具名 `qairt-converter`/`qnn-converter`/`qnn-onnx-converter` 与 `qairt-quantizer`/`qnn-quantizer`（脚本 83–84 行）；QNN SDK 2.48.0。
- **本地上游 README 只说明了该转换管线的存在与用法，未提供被分发 DLC 的转换日志、所用原始权重哈希、脚本版本或实际校准集**。因此：`build_rest_pipeline.py` 的理论方法可归为 `DOC-VERIFIED`；**“HuggingFace 上的 W8A16 DLC 确实由官方 `sharp_2572gikvuh.pt` 经此脚本按 W8A16 量化得到”属于 `UNVERIFIED`**。

**本机自行导出的 ONNX 中间产物（`F:\ML-SHARP\outputs\dimensity\onnx\`，SHA-256 为 2026-12-16 实测）**

- 生成方式：2026-12-15 使用上游脚本 `build_rest_pipeline.py -t onnx -a all -o F:\ML-SHARP\outputs\dimensity`，从上述官方权重导出；**未执行 DLC 转换/量化**。
- 用途：天玑平台 ONNX Runtime 兼容性实验的中间件；**它们不是 HuggingFace 分发 DLC 的来源，也不能用来证明 DLC 的权重来源**。

| 文件 | 大小（B） | SHA-256 |
|---|---:|---|
| `image_encoder.onnx` | 1,215,168,192 | `1bc5ef88071eaed5f69e71f4bb98a94fe85d7ae9e87828ff13ddb497d8dededf` |
| `patch_encoder.onnx` | 1,215,168,347 | `7e64cc47393a96470c08dbabe580e8d4fde334eb14845f240392ffb3249157a1` |
| `rest.onnx` | 186,347,930 | `f9ce0f1a79fc4885dbb921befa5ced26422dbdb99444e563308fe3ca2c9ef760` |
| `rest_seg_a.onnx` | 125,862,817 | `e87baf7db61777e9175006aae58034632919f054b849ee6521a3fda676537430` |
| `rest_seg_b.onnx` | 28,596,054 | `c6b203dc6c47e8e2bd79d3a525817c10ff94aa24c1f20a3013c20919ee4421e6` |
| `rest_seg_c.onnx` | 31,862,721 | `51147df1732507805f4cfe06203aeb7405aac017231d2f0cddabc3f16ae082c9` |

### 9.5 适用许可证（基于本地文件审阅；非法律意见）

| 组件/产物 | 许可证 | 适用要点 | 证据 |
|---|---|---|---|
| Apple SHARP 代码（`vendor\ml-sharp`） | Apple 自定义软件许可（© 2025 Apple Inc.） | 保留版权与声明；修改/再分发有限制；不得用 Apple 商标背书；无担保 | `vendor\ml-sharp\LICENSE` 原文 |
| Apple SHARP 官方权重 `sharp_2572gikvuh.pt` 及模型衍生品（2026-12-16 审阅） | Apple Machine Learning Research Model License Agreement（AML-R，`LICENSE_MODEL`） | **仅限非商业科学研究/学术开发（Research Purposes）**；不含商业利用、产品开发或用于商业产品/服务；衍生品同受限；再分发须附协议+署名+标明衍生品；可撤销 | `vendor\ml-sharp\LICENSE_MODEL` 原文；上游 README 第 92–95 行指向 LICENSE / LICENSE_MODEL |
| ML-Sharp-QNN 移植代码/APK（`vendor\ML-Sharp-QNN`） | GNU GPL v3.0 | 若再分发/移植，需履行 GPL 义务；可与上游权重的 AML-R 形成不同的授权路径（两者关系待法务确认） | 仓库 `LICENSE`；README |
| QNN W8A16 DLC（本机 `outputs\android\models\w8a16`） | 依赖上游权重许可（AML-R）与转换工具许可 | 作为 SHARP 模型衍生/转换产物按研究用途约束管理；**不得据此视为已获产品开发授权** | 上游 README 将 Apple SHARP 列为依赖 AML-R；`LICENSE_MODEL` 定义衍生品 |
| Qualcomm QNN SDK 2.48.0 | 专有（Proprietary） | 仅本地推理使用；SDK 许可全文尚未在本地审阅，需遵守其条款 | README_zh 依赖表；本地未见 SDK EULA 文本 |
| GaussSimplify | GPL 3.0 | 3D 高斯简化模块 | 子模块 `LICENSE` / README |
| GaussForge | Apache 2.0 | 高斯 I/O 数据类型 | 子模块 `LICENSE` / README |
| AnyCalib | Apache 2.0 | 焦距估计（本机未作为本次模型使用） | README |
| AndroidX / Kotlin | Apache 2.0 | UI/框架 | README 依赖表 |
| stb_image v2.30 | Public Domain | 图像解码 | README 依赖表 |
| SuperSplat Viewer / PlayCanvas Engine | MIT | App 预览资产（`app/src/main/assets/viewer/LICENSES.txt`）；meshoptimizer 同为 MIT | 仓库 README 依赖表 + viewer `LICENSES.txt` |

- **用途结论（基于已读许可证文本）**：SHARP 官方权重及其 QNN 量化/编译衍生件的许可只允许非商业科学研究用途；NRK Research Lab 目前为私人研究实验、不发布不分发不商业运营，但仍**不能**将 SHARP 或相关派生权重纳入 NRK 正式 Android/Web 项目或作为产品化路径。KEEP / 用于内部研究评估是当前边界；任何对外分发、APK 发布、权重上传或产品集成都需先解决许可问题。
- 本轮未删除、未替换、未重构任何源码、模型或 QNN 转换件。

### 9.6 尚未核实事项（`UNVERIFIED` / 待补）

1. **QNN DLC 的完整派生链**：HF `kjcpc/ML-Sharp-QNN` 上的 W8A16 DLC 是否确由 Apple 官方 `sharp_2572gikvuh.pt` 经 `build_rest_pipeline.py` 生成、使用哪个脚本版本与哪 20 张（默认值）校准图片；上游未公开转换日志/权重哈希校验记录 —— **未核实**。
2. **DLC 远端一致性**：本轮只验证本地 DLC 与本地 `android-qnn-assets.json` 的 5/5 哈希一致；未联网复核 HuggingFace 当前文件 —— **未核实**（无下载、无上传）。
3. **QNN 编译产物哈希**：设备上编译出的 5 个 context `.bin` 未落在本地、手机离线，无法计算/登记 SHA-256 —— **未核实**。
4. **QNN SDK 2.48.0 许可全文**：本地未审阅 EULA，其对编译产物/再分发的限制未知 —— **未核实**。
5. **AML-R 下量化/编译产物的法律定性**：按文本“Model Derivatives”定义涵盖修改/适配/转换的产物，W8A16 DLC 与 QNN context 很可能属于衍生品并受 Research Purposes 约束；但具体定性需法务/上游确认 —— **HYPOTHESIS，需确认**。
6. **GPL-3.0 与 AML-R 的组合边界**：代码仓 GPL-3.0 与受限权重许可并存时，对衍生作品/分发义务的交互需法务确认 —— **未核实**。
7. **发布者同一性**：HuggingFace `kjcpc` 与 GitHub `kjckangshifu` 是否为同一维护者：README 相互链接，但本轮未独立验证 —— **未核实**。
8. A-01 原有限制仍在：`06_architecture_blue_sky` 的 QNN 全量 1,179,648 顶点 PLY 缺失（`INSUFFICIENT`）；FP32 的 10/06 输出存在 +inf opacity（原因未查）。

### 9.7 本轮执行状态与后续

- 本轮为**只读核对 + 报告补充**：逐项读取 `android-qnn-assets.json`、README/LICENSE/LICENSE_MODEL、`build_rest_pipeline.py`、git 元数据，并对本地 DLC/权重/ONNX 做 SHA-256 计算；**没有重新运行 FP32 或 QNN 模型，没有修改源码、权重或 QNN 流程，没有上传任何文件**。
- A-01 交付物保持原状：10/02 有效对照完成、06 为 `INSUFFICIENT`。
- 按补充说明的保守处理：由于 **QNN DLC 上游转换链尚未核实、QNN SDK 许可未审阅**，在补齐来源记录或获得用户进一步指示前，**不启动新的 QNN 模型运行/量化/编译，也不将相关权重集成到 NRK 正式项目**；现有成果保留不动。
- 建议的补证路径（待用户批准，不在本轮执行）：从上游仓库/HF 模型页索取或记录 DLC 转换所使用的原始权重哈希、脚本提交与校准集说明；审阅 QNN SDK 2.48.0 许可；必要时请上游确认 AML-R 下量化产物的合规边界。
- 当前补充记录完成后即停止本工单工作，等待下一阶段指令（用户/规划方）。
