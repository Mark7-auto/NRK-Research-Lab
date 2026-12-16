# B-02 深度细化实验报告

- 日期：2026-12-16
- 任务：NRK Research Lab / B-02 Depth Refinement & Reprojection Validation（深度细化部分）
- 工作区：`E:\NRK-Research-Lab\prototypes\depth-refinement`
- 输入（只读）：`E:\NRK-Research-Lab\outputs\b01-depth\b01_main_fp32_20261216\`（六张样本：10、02、06、19、20、09）及 `F:\ML-SHARP\test-library\images\` 原图
- 主运行：`E:\NRK-Research-Lab\outputs\b02-depth-refinement\b02_refine_20261216b\`
- 证据补充：`B01_EVIDENCE_SUPPLEMENT.md`（同一目录）
- 说明：本轮不运行 SHARP/QNN、不下载模型、不修改 B-01 原始数据、不修改 NRK 正式工程、不修改 ML-SHARP；所有含私人照片的图像只保存在本地。

## 1. 结论摘要

1. **原始 B-01 深度图的主要缺陷**：空间分辨率低（518 目标尺度下约 518–770 短/长边）、边界模糊、细结构（发丝、树枝、水滴边缘、建筑柱线）发虚/易被抹平；强虚化背景的深度层次非常平缓且低置信；人脸内部几乎没有几何结构（这是单目相对深度模型的固有局限，不是细化算法能补出来的）。这些都是相对逆深度，**没有真实米制尺度与真值**。
2. **传统细化有小幅但真实的边缘/平滑收益**：R3（self-guided filter）把全图 top-5% 深度边缘与 RGB 边缘的 Jaccard 从基准 R0 的 0.1420 提到 0.1643（约 +15.7%），RGB 平滑区深度噪声从 1.019e-3 降到 0.925e-3（约 -9.2%）；R4（joint bilateral）也有较小改善（Jaccard 0.1603，噪声 0.967e-3）。但收益只发生在 RGB 能提供清晰边缘的像素附近，**不创造新的深度信息，也不能修复背景深度层次错误或人脸结构缺失**。
3. **最值得保留**：R3 作为实验增强算法（定量收益最大，平均耗时约 0.22 s/样本，但需要接受更大的深度改动与更重显存：峰值工作集最高约 1.67 GB）。R4 更保守、边缘改动更小（平均 0.63 s，峰值最高约 2.50 GB），可作为低风险备选。R5 改动极小且收益有限；R1 边缘更软；R2 与 B-01 对齐结果数值等价（验证了 B-01 的对齐方式）。
4. **可能损害真实空间层次的算法**：R3 最需要警惕——它的自引导滤波会把 RGB 的亮点/纹理边缘搬进深度，深度改动幅度最大（每样本约 0.00047–0.00267 归一化幅度，p99 可达 0.0114–0.0661）；在建筑墙面上已经能看到局部边缘变锐同时变“硬”的迹象。R4 次之。所有算法都没有产生 NaN/Inf 或明显溢出。
5. **518 与 770 的实际差异**：在相同的 B-01 运行中，770 的输入 tensor 分别为 [1,3,1134,770]（10）与 [1,3,1022,770]（06），比 518 的 [1,3,770,518] / [1,3,686,518] 像素数多约 2.17 倍；推理中位耗时约 138/121 ms，对应 518 为 42/39 ms（约 3.2 倍）；峰值 VRAM allocated 约 453/427 MB 对 264/252 MB（reserved 约 706/710 MB 对 372/426 MB）。770 对建筑直线、天空边缘等细小结构更细，但边缘仍受模型原生精度限制；**518 作为默认，770 作为高质量实验**是合理折中。
6. **人物 Matte**：10/19/20 的人物轮廓处，传统细化只会让轮廓更锐或更平滑，不会生成正确的人物—背景分层；如果后续目标是强虚化人像的稳定视差，**建议单独评估人物 matte**（另立工单/模型审计），但这不是本轮所有场景阻塞项。
7. **是否进入完整 B-04 渲染开发**：**不建议现在直接进入**。传统细化对边缘指标只有边际提升；最小重投影仍出现明显撕裂/条纹与 4%–16%（±1°）无覆盖（详见 `B02_REPROJECTION_REPORT.md`）。应先设计正式的 splatting/稠密重投影与 matte 策略，再进行 B-04。

## 2. 输入与运行环境

- 六张样本（尺寸、SHA-256 与 B-01 一致）：见 `B01_EVIDENCE_SUPPLEMENT.md` 第 1 节。
- B-01 原始 `depth_raw.npy` / `depth_aligned.npy` 本轮只读；输入哈希在运行前后一致（见 5 节）。
- 运行环境：复用 `E:\NRK-Research-Lab\.venv\b01-depth\Scripts\python.exe`（Python 3.12.10，torch 2.8.0+cu128，numpy，Pillow）。本轮**未安装任何新的第三方依赖**；R3–R5 用 PyTorch/NumPy 手写实现。CPU/GPU：i9-14900HX / RTX 4060 Laptop 8 GB / driver 580.97。
- 磁盘：主细化 run 开始时 E 盘空闲 85.98 GB，结束 85.35 GB（约 0.63 GB 用于本轮细化输出）；B-02 预算 3 GiB。

## 3. 算法与参数（全部样本固定，无逐样本/逐 ROI 调参）

| ID | 实现 | 关键参数 | 归一化/说明 |
|---|---|---|---|
| R0 | B-01 aligned depth 参考 | — | 原样复制 `depth_aligned.npy` |
| R1 | Torch `interpolate` bilinear | `align_corners=False` | 从 `depth_raw.npy` 到 aligned 尺寸 |
| R2 | Torch `interpolate` bicubic | `align_corners=False` | 从 `depth_raw.npy` 到 aligned 尺寸；应与 B-01 aligned 等价 |
| R3 | Self-guided filter（RGB luma guide） | radius=4，eps=1e-4，7×7 box（radius=3） | 深度按该样本 aligned 精确 min/max 归一化到 [0,1]，再用精确线性反变换还原 |
| R4 | Joint bilateral（RGB guide） | sigma_rgb=0.08（0..1 的 3 通道 L2），sigma_space=1.5 px，radius=2（5×5） | 同上归一化 |
| R5 | 3×3 median | reflect padding | 同上归一化 |

设计说明：R3–R5 对同一张样本使用相同的线性归一化（`filter_lo = aligned.min()`，`filter_hi = aligned.max()`），保证不同算法在相同数值尺度上比较；滤波器参数对所有样本固定，没有挑选“最好看”的单样本参数。ROI 共 12 个（每样本 2 个 640×640 框，固定中心比例与框尺寸，见 `B02_PARAMETERS.json` 与 `B02_EDGE_COMPARISON.png` 的标签），所有算法比较同一 ROI 坐标。

## 4. 指标定义与限制

完整定义在 `B02_PARAMETERS.json` 的 `metrics_definitions` 与 `b02_refine/metrics.py`：

- `mean_abs_delta_norm` / `p99_abs_delta_norm`：相对 R0 的归一化绝对深度差（除以 `hi-lo`）均值 / p99；`mean_signed_delta_norm` 及阈值 0.001、0.01 的面积占比也记录在 CSV。
- `out_grad_mean`、`local_var_out_mean`：归一化输出深度的平均梯度/7×7 局部方差（只衡量平滑程度，**不等于更接近真实几何**）。
- `smooth_local_depth_std_out`：在 RGB luma 7×7 局部方差 < 0.02² 的平滑区域内的深度标准差均值（衡量看到纹理平滑区域时深度是否变稳）。
- `edge_overlap_jaccard`：深度 top-5% 梯度像素与 RGB luma top-5% 梯度像素的 Jaccard；`edge_rgb_support` / `edge_depth_support` 是双向支持率。**RGB 边缘与深度边缘一致只说明边缘对齐，不能证明深度值正确**。
- ROI 指标对每个 640×640 框重复上述计算。
- 时间：`algo_ms` 只包含算法调用本身；`peak_ws_after_algo_mb` 是进程在算法执行后、指标/PNG/保存分配之前的 Windows 峰值工作集（含进程基线，同一样本内可比，跨样本不能当作纯算法开销）。数据加载时间见 CSV。
- 没有真实深度真值，因此**不计算也不声称几何准确率**。

## 5. 结果

运行：`b02_refine_20261216b`，36 个 worker（6 样本 × 6 算法）全部成功；耗时 89.9 s；输入哈希前后一致（24 个 B-01 输入哈希相同），六张原图 SHA-256 均与 B-01 manifest 一致；所有输出维度正确、无 NaN/Inf。

> 历史说明：首次运行 `b02_refine_20261216` 的 36 个 worker 也已完成，但在写 ROI CSV 时因 `run_b02.py` 的变量名错误（`roi` 未定义）中止；该目录作为历史保留不动，修复后以新 run id `b02_refine_20261216b` 重跑并作为本报告数据来源。未覆盖/删除历史目录。

### 5.1 六样本均值汇总（全分辨率，相对各自 R0）

| 算法 | mean_abs_delta_norm 均值 | p99_abs_delta_norm 均值 | out_grad_mean 均值 | local_var_out_mean 均值 | smooth_local_depth_std_out 均值 | edge_overlap_jaccard 均值 | edge_rgb_support 均值 | edge_depth_support 均值 | 平均 algo_ms | 最大 peak WS (MB) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| R0 | 0 | 0 | 0.0014526 | 1.875e-4 | 1.0192e-3 | 0.14200 | 0.24466 | 0.24468 | 5.96 | 659.5 |
| R1 | 5.608e-4 | 0.01400 | 0.0012596 | 1.505e-4 | 9.4075e-4 | 0.14650 | 0.25129 | 0.25132 | 10.16 | 659.6 |
| R2 | 1.134e-7 | 6.159e-7 | 0.0014526 | 1.875e-4 | 1.0192e-3 | 0.14200 | 0.24465 | 0.24468 | 18.28 | 659.6 |
| R3 | 1.353e-3 | 0.02981 | 0.0014056 | 1.467e-4 | 9.2539e-4 | **0.16429** | **0.27811** | **0.27814** | 216.5 | 1674.8 |
| R4 | 3.778e-4 | 0.00871 | 0.0013602 | 1.719e-4 | 9.6714e-4 | 0.16032 | 0.27233 | 0.27236 | 628.7 | 2499.1 |
| R5 | 6.888e-5 | 0.00154 | 0.0013777 | 1.814e-4 | 1.0004e-3 | 0.14259 | 0.24558 | 0.24561 | 113.7 | 1894.4 |

结论性观察：

- **R3 变化最大**：平均归一化改动 0.00135（最大 0.00267，样本 20/02），p99 最大 0.0661（样本 02），即 1%–6.6% 范围的局部深度改动；边缘对齐与平滑区噪声改善最显著。耗时/内存：56.7–327.7 ms，峰值 531–1675 MB。
- **R4 居中**：平均改动 0.000378（p99 最大 0.0175），边缘 Jaccard 0.1603，平滑噪声略好于 R0；耗时 112–983 ms，峰值 559–2499 MB（最重）。
- **R5 保守**：平均改动 6.9e-5，p99 最大 0.00395；只轻微降噪，边缘指标与 R0 几乎相同；耗时 27–170 ms，峰值 558–1894 MB。
- **R1 bilinear**：改动远大于 R2/R5，但边缘反而更软（out_grad 均值从 0.00145 降到 0.00126），说明简单双线性插值不是提升方向。
- **R2 与 R0 数值等价**（平均差 1.1e-7，p99 6.2e-7）：B-01 aligned 确实是 raw 的 bicubic 上采样；R2 可作为管线一致性对照，而非新算法。

### 5.2 逐样本关键值

| 样本 | R3 delta/p99 | R4 delta/p99 | R5 delta/p99 | R1 delta/p99 | R3/R4/R0 edge Jaccard |
|---|---|---|---|---|---:|
| 10 (portrait_bokeh) | 0.00051 / 0.01139 | 0.00013 / 0.00278 | 0.00001 / 0.00010 | 0.00029 / 0.00740 | 0.134 / 0.129 / 0.114 |
| 02 (macro) | 0.00260 / 0.06611 | 0.00064 / 0.01623 | 0.00009 / 0.00310 | 0.00162 / 0.04058 | 0.277 / 0.258 / 0.244 |
| 06 (architecture) | 0.00070 / 0.01891 | 0.00017 / 0.00430 | 0.00002 / 0.00026 | 0.00035 / 0.00961 | 0.105 / 0.098 / 0.081 |
| 19 (flash portrait) | 0.00117 / 0.02670 | 0.00038 / 0.00898 | 0.00010 / 0.00168 | 0.00025 / 0.00659 | 0.172 / 0.189 / 0.170 |
| 20 (flash portrait) | 0.00267 / 0.04478 | 0.00083 / 0.01751 | 0.00019 / 0.00395 | 0.00057 / 0.01256 | 0.183 / 0.184 / 0.152 |
| 09 (room) | 0.00047 / 0.01098 | 0.00011 / 0.00244 | 0.00001 / 0.00016 | 0.00029 / 0.00729 | 0.113 / 0.104 / 0.090 |

\* 上表最后一列为该样本的 R3/R4/R0 边缘 Jaccard（依次）；R0 数值来自 CSV。其余指标完整见 `B02_ALGORITHM_COMPARISON.csv`、`B02_ROI_METRICS.csv`。

### 5.3 视觉观察（ROI 与拼图文件）

- 06 建筑柱/拱门：R0 柱线与墙面过渡软；R3 边缘更锐，但墙面局部也出现更硬的明暗边界（可能把 RGB 纹理当成深度边）；R4 轻微锐化，整体更接近原始层次。建筑 ROI 的指标变化最温和（Jaccard 0.084→0.105），但重投影时该样本最先出现大范围撕裂（见重投影报告）。
- 10 强虚化人像：R3/R4 都只轻微微调头发外轮廓；背景大虚化区域在 B-01 中本来就是平缓近常量深度，细化不能恢复真实景深层；人物轮廓没有产生新的层次。
- 02 微距：R3 使枝干/针叶边缘更锐、与 RGB 边缘更吻合，局部深度改动也是全样本最大；水滴边界没有被“重建”出来，细节仍受 686×518 原始深度限制。须警惕 R3 把 RGB 细纹理带入深度。
- 19/20 闪光灯人像：R3 轻微锐化头发/脸部外轮廓与衣物边缘；脸部内部仍平坦，R4 更保守；未出现肉眼可见的 NaN/溢出或大片伪影。
- 09 室内：各算法差异较小；R3 对圣诞树/沙发边缘略锐，R4 接近 R0。

图像证据：
- `B02_EDGE_COMPARISON.png`（研究目录）：12 个 ROI × RGB + R0–R5 深度对比
- `outputs\b02-depth-refinement\b02_refine_20261216b\roi_png\`（每样本 2 个 640×640 ROI × 算法）
- 全分辨率 refined 浮点（R3/R4/R5）：`...\b02_refine_20261216b\refined\`

## 6. 自动化测试（14/14 PASS）

测试命令：`& E:\NRK-Research-Lab\.venv\b01-depth\Scripts\python.exe tests\run_checks.py`

| # | 测试 | 结果 | 关键证据 |
|---:|---|---|---|
| 1 | inputs_unchanged | PASS | 6 张输入图 SHA-256 与 B-01 manifest 一致；24 个 B-01 哈希前后一致（b02_refine_20261216b） |
| 2 | output_depth_dimensions | PASS | R0–R5 输出 shape (96,128) float32（合成用例） |
| 3 | no_nan_or_inf | PASS | 合成阶跃上所有算法有限 |
| 4 | depth_direction_preserved | PASS | 0..1 阶跃相关 >0.95；右侧（近）仍 > 左侧（远） |
| 5 | constant_depth_handling | PASS | R0–R5 保持常量 1.5 在 1e-3 内 |
| 6 | planar_and_step_synthetic | PASS | 平面平均 |delta|<0.015；阶跃对比 >0.8×参考（1.50） |
| 7 | no_severe_overflow | PASS | 大离群值保持有限，R3–R5 在输入范围容差内 |
| 8 | center_view_reprojection_consistent | PASS | 中心视角 PSNR=168.1 dB，uncovered=0，max pixel diff=0 |
| 9 | near_parallax_gt_far | PASS | 2° 位移：近点 1.795 px > 远点 0.674 px |
| 10 | occlusion_relationship_correct | PASS | z-buffer 取近点；occluded fraction=0.5 |
| 11 | hole_mask_correct | PASS | 掩码自洽；holes=158 = border(140)+small(18)+large(0) |
| 12 | reproducible_results | PASS | R3/R4/R5 两次运行逐 bit 相同 |
| 13 | no_overwrite_existing_runs | PASS | prepare_run_dir 拒绝已存在非空目录并保留内容 |
| 14 | roi_boxes_valid | PASS | 12 个 ROI 合法且在图像边界内 |

完整机器可读结果：`E:\NRK-Research-Lab\outputs\b02-depth-refinement\test_results.json` 与 `test_results.txt`；另复制到本目录 `B02_TEST_RESULTS.txt`。

说明：测试 8/9/10/11 使用合成数据验证重投影实现的核心正确性；真实样本的 PSNR/视差/遮挡关系不能与合成用例等同。无真实深度真值，因此没有“深度准确率”测试或结论。

## 7. 验收问题回答（本轮相关）

1. **原始深度图主要缺陷**：低分辨率导致的边缘发虚与细结构丢失；强虚化背景深度层次平坦、低信息；人脸内部平坦；相对逆深度缺乏米制尺度与真值；局部存在与纹理/边界不一致的过渡。证据：B-01 对齐深度全图/ROI（`B02_EDGE_COMPARISON.png` 的 R0 列）、B-01 报告与分辨率实验。
2. **传统细化是否产生实际质量提升**：边缘对齐与平滑区稳定性有小幅可测提升（R3 最明显），但没有新增几何信息；对主要缺陷（背景层次、人脸内部、细结构真实性）没有实质修复。因此“质量提升”应限定为边缘/平滑代理指标的边际改善，不能宣传为几何精度提升。
3. **最值得保留的算法**：R3（self-guided filter）。它的边缘 Jaccard 最高（0.1643 vs 0.1420）、边缘双向支持最高、平滑噪声最低；代价是改动/风险最大。若需要更保守默认，选 R4。
4. **可能损害真实空间层次的算法**：R3 最需警惕（大幅改动，可能把 RGB 纹理搬进深度，产生虚假边缘/过锐过渡）；R4 次之；R1 会软化边缘；R5 影响极小。需要在真实产品化前做更多人工视觉审查。
5. **518 与 770 的实际应用差异**：770 提供更细的输入网格与边缘细节（对建筑直线、细结构更友好），但推理约 3.2 倍耗时、VRAM allocated 约 1.7 倍；518 在质量/资源间平衡最好。建议 518 默认、770 高质量实验、392 轻量实验。
6. **深度能否支持有限小幅视差**：见 `B02_REPROJECTION_REPORT.md`；当前原生深度 + 简化重投影诊断显示 ±1° 已有约 4%–16% 无覆盖和明显条纹撕裂，不能直接当作稳定可用的空间视差；需要改进重投影/层次处理。
7. **哪些场景首先出现明显撕裂**：06 建筑最先且最重（±1° 无覆盖约 15%；±4° 约 35%），其次 02 微距（±1° 约 12%；±4° 约 24%）；人像 10/19/20 与室内 09 较轻（±1° 4%–6%）。
8. **空洞来源**：见重投影报告；综合为边界暴露 + 深度不连续/错误导致的内部大空洞 + 少量采样小孔；当前证据无法仅凭像素分类严格分离“真实遮挡解除”与“深度错误撕裂”。
9. **是否需要引入独立人物 Matte**：对强虚化人像（10）和闪光灯人像（19/20），轮廓/背景分层是主要难点；建议把人物 matte 作为单独的、带许可审计的后续工单评估；本轮不引入。
10. **是否值得进入完整 B-04 渲染开发**：当前不建议直接进入。先解决重投影锯齿/空洞/撕裂与 matte 层问题，并重新验证；本报告只提供诊断性证据，不构成对 B-04 的放行。

## 8. 局限

- 没有真实深度/新视角真值，指标只是代理；边缘与 RGB 一致不代表深度正确。
- 传统滤波算法在现有环境中没有 OpenCV/scipy 等库，R3–R4 是手写实现，参数未针对深度模型特性做系统调优；不同实现可能存在差异。
- 只针对六张静态样本，没有视频/时序、没有多帧融合、没有真实相机运动。
- 算法收益在屏幕上较细微；R3 的“更锐”与“更正确”不能混同，存在纹理复制风险。
- 本轮未引入人物 Matte、未更换深度模型、未做产品级性能优化。

## 9. 复现与文件

```powershell
$py = 'E:\NRK-Research-Lab\.venv\b01-depth\Scripts\python.exe'
cd E:\NRK-Research-Lab\prototypes\depth-refinement
& $py run_b02.py run --run-id b02_refine_20261216b --save-float R3 R4 R5
& $py run_b02.py reproject --refine-run b02_refine_20261216b --methods R0 R3 R4 --repro-id b02_reprojection_20261216
& $py tests\run_checks.py
```

主要交付物：
- `B02_PARAMETERS.json`（参数与方法定义）
- `B02_ALGORITHM_COMPARISON.csv`（36 行算法结果）
- `B02_EDGE_COMPARISON.png`
- `B02_REPROJECTION_REPORT.md`、`B02_REPROJECTION_CONTACT_SHEET.png`、`B02_HOLE_ANALYSIS.png`
- `B01_EVIDENCE_SUPPLEMENT.md`、`B02_TEST_RESULTS.txt`
- 源码与 README：`E:\NRK-Research-Lab\prototypes\depth-refinement\`
- 原始输出：`E:\NRK-Research-Lab\outputs\b02-depth-refinement\b02_refine_20261216b\` 与 `b02_reprojection_20261216\`
- Git 状态与修改清单：`B02_GIT_STATUS.md`

## 10. 建议的下一步（不自动执行）

1. 若继续 Freeze Motion：先做“更好重投影”的小实验（splatting/前向足迹扩张、深度不连续处理、边界填充策略），再评估 B-04；当前点状 z-buffer 方案的撕裂已占主导。
2. 人物强虚化场景单独立项评估 matte（需要新的许可审计与用户批准）。
3. 保留 R3 作为实验增强、R4 作为保守对照；对 R3 增加纹理转移/虚假边缘的专项 ROI 检查。
4. 维持 518 默认、770 高质量实验、392 轻量实验；不把 770 设为默认，避免移动端预算超支。
5. 如做后续阶段，应先把 B-02 的结果交审阅，再更新 V1.2 路线基线；本轮不自动进入 B-03/B-04，不自动提交或推送 Git。
