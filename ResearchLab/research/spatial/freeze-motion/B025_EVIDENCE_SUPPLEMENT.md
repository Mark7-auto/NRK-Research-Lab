# B-02.5 工程证据补充：B-01 证据正式引用与量化口径

- 任务来源：B-02.6 第一阶段要求（验收证据补齐）
- 编写日期：2026-12-16
- 数据来源：只读复核已有 B-01/B-02/B-02.5 输出与记录；本文件没有重跑深度模型、没有修改 B-01/B-02/B-02.5 的原始输出，也没有修改 ML-SHARP。
- 本文件是 B-02.5 报告的正式引用附件：`B025_REPROJECTION_BENCHMARK.md` 的结论与 `B026_*` 报告均引用本文件。

## 1. 保存位置与正式引用关系

| 证据 | 路径 | 状态 |
|---|---|---|
| B-01 工程证据补充（第一版，11 项） | `E:\NRK-Research-Lab\research\spatial\freeze-motion\B01_EVIDENCE_SUPPLEMENT.md` | 已存在，内容完整；B-02.5 与本文件正式引用 |
| B-01 主报告 | `E:\NRK-Research-Lab\research\spatial\freeze-motion\B01_DEPTH_ESTIMATION_REPORT.md` | 已存在 |
| B-01 原始运行记录 | `E:\NRK-Research-Lab\outputs\b01-depth\b01_main_fp32_20261216\`（以及 `b01_res392/518/770_20261216\`、`test_results.txt`） | 未修改 |
| B-02 参数与 ROI | `E:\NRK-Research-Lab\outputs\b02-depth-refinement\b02_refine_20261216b\params.json` | 未修改 |
| B-02.5 原始输出 | `E:\NRK-Research-Lab\outputs\b025-reprojection\`（`synthetic/`、`real360/`、`final720/`、`motion/`、`tests/`） | 未修改 |
| B-02.5 合并表 | `E:\NRK-Research-Lab\research\spatial\freeze-motion\B025_ALGORITHM_COMPARISON.csv` | 106 行（1 表头 + 105 数据行） |
| B-02.5 测试结果 | `E:\NRK-Research-Lab\research\spatial\freeze-motion\B025_TEST_RESULTS.json` | 12/12 PASS |
| 本补充文件 | `E:\NRK-Research-Lab\research\spatial\freeze-motion\B025_EVIDENCE_SUPPLEMENT.md` | 新增（仅本地，未提交 Git） |

### 1.1 B-01 证据的正式引用结论

B-01 的 11 项证据补齐**已完成**，不是待办提醒。关键字段：

- 模型：`depth-anything/Depth-Anything-V2-Small-hf`，revision `5426e4f0f36572d16453bbda7a8389317b1bef99`
- `model.safetensors` 实际 SHA-256：`3152477ce0d8d6978d76b995120de97cb5b928701fd0f817769f59e249a16b70`（99,173,660 bytes；与任务参考值、manifest 完全一致）
- 模型许可：Hugging Face 模型卡 `apache-2.0`；官方代码仓库 README 标明 Small 为 Apache-2.0（Base/Large/Giant 为 CC-BY-NC-4.0）；本地留存 `LICENSE-Depth-Anything-V2.txt`；研究评估可用，产品/再分发前仍需法务确认
- 环境：RTX 4060 Laptop 8 GB，驱动 580.97，CUDA 13.0；i9-14900HX 24C/32T；Python 3.12.10；torch 2.8.0+cu128；transformers 4.57.6；fp32
- 六张样本与分辨率、392/518/770 实际输入 shape、各尺寸耗时/显存、六张样本各阶段耗时、14 项测试名称、离线 CPU 推理验证：全部见 `B01_EVIDENCE_SUPPLEMENT.md` 第 1–11 节
- 自动化测试：14/14 PASS（名称：`samples_present_and_ok`、`raw_depth_npy`、`depth_16bit_png`、`aligned_depth_and_comparison`、`exif_orientation`、`input_unchanged`、`repeat_inference`、`depth_direction_sky_vs_building`、`model_sha256`、`existing_run_not_overwritten`、`prepare_run_dir_guard`、`invalid_input_error`、`offline_after_model_ready_and_cpu_path`、`resolution_experiments_392_518_770`）
- 离线验证：`offline_after_model_ready_and_cpu_path` PASS，离线 CPU 运行 `b01_test_offline_cpu_1797401678`，输入 `[1,3,392,588]`，inference 194.5 ms；离线 GPU 未单独测试

> 以上是 B-01 的既有记录，本文件不重复运行、不重写其数值。B-01 证据的一级来源是 `outputs\b01-depth\` 的 `run.json`/`run_meta.json`/`performance_summary.csv`/`test_results.txt`，二级来源是 `B01_EVIDENCE_SUPPLEMENT.md`。

## 2. 连续平面上的 common-visible miss rate

- 定义：背景真值可见且参考重投影应可见的像素中，实际重投影未覆盖的比例；只统计非零位姿（零位姿不计）。
- 数据来源：`outputs\b025-reprojection\synthetic\synth_results.csv`

| 场景 | 方法 | 行数 | common_visible_miss_rate |
|---|---|---:|---:|
| S0 连续平面 | P0 | 8 | 0.012652 |
| S0 连续平面 | P1 | 8 | 0.000000 |
| S0 连续平面 | P2 | 8 | 0.000093 |
| S0 连续平面 | P3 | 8 | 0.001467 |
| S0 连续平面 | P4 | 8 | 0.000000 |
| S1 连续平面 | P0 | 8 | 0.015367 |
| S1 连续平面 | P1 | 8 | 0.000000 |
| S1 连续平面 | P2 | 8 | 0.000058 |
| S1 连续平面 | P3 | 8 | 0.002676 |
| S1 连续平面 | P4 | 8 | 0.000000 |
| S0+S1 合并（非零位姿） | P0 | 16 | 0.014010 |
| S0+S1 合并（非零位姿） | P1 | 16 | 0.000000 |
| S0+S1 合并（非零位姿） | P2 | 16 | 0.000075 |
| S0+S1 合并（非零位姿） | P3 | 16 | 0.002071 |
| S0+S1 合并（非零位姿） | P4 | 16 | 0.000000 |

## 3. 内部采样孔洞 / 遮挡大孔洞减少比例

- 数据口径：`real360` 的非零视角（每方法 36 个样本-视角聚合行）。
- `small_hole_fraction`：内部连通域面积 ≤ 4 px，用作“前向离散采样小孔”代理；`large_hole_fraction`：内部连通域面积 > 4 px，用作“遮挡/大孔”代理；`internal_hole_fraction = small + large`。

| 方法 | small_hole_fraction | 相对 P0 减少 | internal (small+large) | 相对 P0 减少 |
|---|---:|---:|---:|---:|
| P0 | 0.01840 | 基线 | 0.06350 | 基线 |
| P1 | 0.00167 | 90.9% | 0.02490 | 60.8% |
| P2 | 0.00195 | 89.4% | 0.02152 | 66.1% |
| P3 | 0.00058 | 96.8% | 0.04048 | 36.3% |
| P4 | 0.00167 | 90.9% | 0.02490 | 60.8% |

- 按“小孔（≤4 px sampling hole）”口径：P1/P2/P3/P4 全部达到 ≥50% 减少。
- 按“全部内部孔洞（small+large）”口径：P1/P2/P4 达到 ≥50%，**P3 仅 36.3% 未达标**。报告必须同时保留这两个口径，不能只报一个。
- 合成场景中也有对应数据：S0/S1 非零位姿 small hole P0 0.002952/0.006811，P1/P3/P4 为 0；S0 large hole P0 0.000312，S1 large hole P0 0.007375，P1/P2/P3/P4 均为 0（P2 S0 small 0.000077、S1 small 0.000054 约等于 0）。

## 4. 错误覆盖（wrong coverage）

- 数据来源：`synth_results.csv` 非零位姿，每方法 64 行（4 平面场景 × 16 位姿/或按表中 n 统计）。
- 结果（平均）：

| 方法 | wrong_coverage_fraction | 相对 P0 |
|---|---:|---|
| P0 | 0.00099 | 基线 |
| P1 | 0.00702 | +609% |
| P2 | 0.01176 | +1088% |
| P3 | 0.000328 | −66.9%（降至约 0.33 倍） |
| P4 | 0.00702 | +609% |

- 结论必须写清楚：以 P0 为基线，只有 **P3** 把合成错误覆盖率降到基线 50% 以下（0.000328 < 0.5×0.00099 = 0.000495）；**P1/P2/P4 反而上升**，没有达到“错误覆盖减少 50%”的目标。B-02.5 选 P1 是出于综合孔洞、速度与视觉连续性，不应把 P1 宣传成所有指标都最优。真实样本没有深度/视角真值，`wrong_coverage_fraction` 在 real360/final720 为空白（不是 0）。

## 5. 单帧渲染时间与内存

- `final720` 的每方法 42 行（6 样本 × 7 视角，CPU，P1 定义的 alpha splatting 等实现），平均 `render_ms`：

| 方法 | 平均 render_ms |
|---|---:|
| P0 | 107.37 |
| P1 | 215.53 |
| P2 | 274.49 |
| P3 | 839.11 |
| P4 | 240.89 |

- 内存：B-02.5 的 CSV 未记录进程内存字段（B-02.5 stage 脚本没有采集），因此“单帧内存/峰值内存”在 B-02.5 口径下为 **UNKNOWN / 未采集**，不得补猜。B-02.6 的新实验在 `stage*_csv` 中记录了 `process_peak_working_set_mb`，那是 B-02.6 自身口径，不能倒灌为 B-02.5 数据。

## 6. 06 建筑的 anchor 饱和与边界暴露计算

数据来源：`outputs\b02-depth-refinement\b02_refine_20261216b\params.json`（B-02 的 06 参数）与 `b025` 映射定义：

- B-01 06 深度图：`p1 = 0.0`，`p99 = 4.5413488864898675`；B-02 虚拟深度 `z_near = 1`，`z_far = 10`
- D0 映射：`rel = clip((d − p1)/(p99 − p1), 0, 1)`，`inv = 1/z_far + rel·(1/z_near − 1/z_far)`，`z = 1/inv`
- 06 的中央 30% / 50% 锚点以及高斯加权、直方图主层中位都落在 `rel = 0` 一侧，因此 `z = 10`（远端）饱和；A0/A1/A2/A3 的 `anchor_depth` 均为 10.0，`anchor_far_saturated = True`
- 直方图主层：bin 127，范围 `[9.930, 10.000]`，像素占比 `0.5259`（52.59% 的有效 z 在最后一档），这是锚点饱和的定量证据
- A4 手工 ROI（`roi1_arch_columns`，中心归一化约 `(0.45,0.56)`，640 px ROI）给出 `z = 2.404`、不饱和；但 A4 使用人工 ROI，不能作为通用自动默认
- 固定 ±4° 的边界暴露（理论上锚点平面）：orbit 半径 `a = anchor_depth = 10`，平移向量大小 `|C| = 2·a·sin(|θ|/2)`（θ=4° 时 `Cx = 2·10·sin(2°) ≈ 0.698`，Cz = 10(1−cos4°) ≈ 0.024）。`anchor_depth=10` 的远端饱和放大了固定角度下的屏幕位移与边界暴露（B-02.5 报告在 06 ±4° 记录到约 35% 的总边界暴露；B-02.6 在当前 720p、S2/P1 口径下实测固定 ±4° 的 06 无覆盖率为 22.71%（+4°）/22.54%（−4°），见 `stage2_general.csv`）。这里的平移量是数学定义，实际像素暴露以 CSV 实测为准，不引用早期草稿中混用 fov/参考面的粗算。

## 7. D3_LOG 深度映射定义

- 输入：B-01 `depth_aligned.npy` 缩放到 720p 工作网格后的相对逆深度 `d`（数值越大=越近，保留原方向）
- 参数：`P2/P98` 百分位 `lo, hi`；`t = clip((d − lo)/(hi − lo), 0, 1)`
- 映射：`z = 10 · 0.1^t`，即 `t=0 → z=10`（远），`t=1 → z=1`（近），单调反向；`z ∈ [1,10]`
- 说明：**z 是虚拟相对深度，不是真实米制深度，也不等于物理相机内参下的深度**；`D3_LOG` 对相对逆深度做对数压缩，使远景/近景的动态范围压缩，解算小角度即可获得目标横向视差
- B-02.6 中 S2 = A1 锚点 + D3_LOG；06 的 A1 锚点在 D3_LOG 下是否饱和取决于 D3_LOG 的 P2/P98 归一化（06 的中央区仍靠 z_far 端，`anchor_depth` 记录在 `B026_ANCHOR_COMPARISON.csv`）

## 8. 目标相对视差的运动的数学定义

来自 `prototypes/reprojection-benchmark/b025/camera.py`（B-02.5 定义；B-02.6 原样复用）：

- 参考层：用有效正深度（虚拟 z）像素的 `P10` 作为 near 参考，`P90` 作为 far 参考；near 层取 `z ≤ P10`，far 层取 `z ≥ P90`（每层排除极端 px 用于位移统计）
- 投影：`u = fx·xc/zc + cx`，`du = u − u0`；仅统计 `zc > 0.05` 的有效点
- 相对视差：`p_frac = |median(du_far) − median(du_near)| / W`，W 为工作宽度（720p 时 540 或 602 等由宽高比决定）
- 基线公式（用于 B-02.5 目标视差设计）：`baseline_x = p_frac · W / (fx · |1/z_near − 1/z_far|)`，其中 `z_near/z_far` 是有效虚拟 z 的 P10/P90
- 注意：`p_frac` 不是标准视差/深度真值，`z` 不是米制；不同深度映射/尺寸之间不能直接比较绝对 z，只能比较 `p_frac` 与各自归一化后的行为。B-02.6 的自适应相机使用 `solve_theta_for_parallax` 在 [0, 15°] 内二分求解 θ，使 `p_frac` 匹配目标带，从而不同锚点/映射/分辨率可比。

## 9. R3 的实际引导输入（B-02 细化算法，不是 B-02.5 的 P3 渲染器）

- 代码位置：`E:\NRK-Research-Lab\prototypes\depth-refinement\b02_refine\algorithms.py:44` `guided_filter(aligned, rgb_u8, radius=4, eps=1e-4, lo=None, hi=None)`
- 实际引导输入：**RGB 转成的亮度 luma 单通道图**（`rgb_u8` 在函数内部转为 luma），不是原始 RGB 三通道，也不是 depth 自身
- 深度处理：B-02 先把 `aligned` 用该样本 `aligned.min()/max()` 线性归一化到 `[0,1]`（`filter_lo/filter_hi`），做 self-guided filter（引导图=luma），再用 exact inverse 映射回原深度范围；R3/R4/R5 使用相同的每样本归一化和参数，R4 是 RGB 三通道联合双边，R5 是异常值抑制/中值，R0–R2 是插值基线
- R3 参数：radius=4，eps=1e-4（以及 7×7 box 均值窗口，radius 3，详见 `B02_PARAMETERS.json`）
- 注意命名冲突：**B-02.6 报告中的 P3 指 B-02.5 的反投影/3×3 深度剔除渲染器**，**R3 指 B-02 的 luma 引导深度细化**；两者是不同层、不同版本，不能混为一谈。B-02.6 的自适应相机实验统一用 B-02.5 的 P1 渲染器与 B-01 原始深度，不引入 B-02 R3 作为默认。

## 10. B025_ALGORITHM_COMPARISON.csv 106 行的口径说明

- 文件路径：`E:\NRK-Research-Lab\research\spatial\freeze-motion\B025_ALGORITHM_COMPARISON.csv`
- 行数：1 表头 + **106 数据行**（`csv.DictReader` 读取到 106 行数据）
- 21 列：`benchmark, n, method, uncovered_fraction, border_fraction, small_hole_fraction, large_hole_fraction, common_visible_miss_rate, wrong_coverage_fraction, mask_iou_common, psnr_common, ssim_common, depth_mae_common, sharpness_ratio, conflict_fraction, render_ms, low_confidence_fraction, mean_coverage_confidence, sharpness_luma_grad_mean, variant`（缺值留空）
- benchmark 分组计数（数据行，合计 106）：
  - `motion_sweep`: 25
  - `final720_refine`: 9
  - `synthetic_nonzero_poses`: 6
  - `synthetic_lat+2pct`: 6（其余 synthetic 分组按实际 CSV；CSV 中有 8 个 synthetic 分组 × 6 行 = 48）
  - `real360`: 6，`real360_nonzero_views`: 6
  - `final720`: 6，`final720_nonzero_views`: 6
  - 合计：25 + 9 + 48 + 24 = 106
- 方法分组行数（数据结构说明）：`P0` 20 行、`P1` 20 行、`P3` 20 行、`P2` 17 行、`P4` 17 行、`P3_nocull` 12 行（合计 106）；这不是每个“样本×视角”的原始行数，而是合并表里按数据集/汇总口径的**预聚合行**；原始逐行数据在 `outputs\b02*` 与 `outputs\b025-reprojection\*\*.csv`，需要计算任意切片时请用原始 CSV，不要从合并表反推未提供的组合
- 引用本表时必须保留：`wrong_coverage_fraction` 在真实样本为空（无 GT）、`render_ms` 单位 ms、`n` 是聚合行覆盖的样本/视角数；不同 benchmark 的 `n` 含义不同（如 synthetic_nonzero_poses n=64，而 motion_sweep 行内 n 不同）。

## 11. B-02.6 对 B-02.5 报告的补充引用

- `B025_REPROJECTION_BENCHMARK.md` 末尾已追加“B-01 工程证据正式引用”段落，指向本文件与 `B01_EVIDENCE_SUPPLEMENT.md`；
- 上述数值与口径均是 B-02.6 报告（`B026_DEPTH_MAPPING_REPORT.md`、`B026_ADAPTIVE_CAMERA_REPORT.md`）引用 B-02.5 结论时的正式依据；不得在报告里把 `UNKNOWN`（B-02.5 内存）改成估计值，也不得把 B-02.5 的 P3 与 B-02 的 R3 混写。

（本文件为本地研究记录，不提交 Git、不上传私人照片或模型。）
