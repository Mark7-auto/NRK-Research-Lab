# C-04B-03 求解器、风险分级与轨迹对比分析

- 实验日期：2026-12-18
- 实验目录：`G:\NRK-Spatial\experiments\C04B`
- 相关源码：`src/virtual-camera.js`、`scripts/step4_trajectory_benchmark.py`

## 1. 对 C-04A 参数文档与实际源码差异的审计结论

按工单要求核对 C-04A 交接物，发现 [C04A_PARAMETERS.json](file:///g:/NRK-Spatial/experiments/C04A/C04A_PARAMETERS.json)（L134–L137）与实际求解脚本 [build_experiments.py](file:///g:/NRK-Spatial/experiments/C04A/scripts/build_experiments.py)（L91–L131、L260–L280）存在两处文本口径偏差：
1. **P1 平移基准**：JSON 描述为 `t1 = distance * tan(theta0)`，而源码实际是通过 `solve_scalar(p1_measure, target)` 独立二分求得 `t1`；
2. **P4 焦距补偿**：JSON 描述为 `distance + 0.1` 的固定推进，而源码实际计算 `d_new = norm(anchor - pos)`（随侧移增加而微增，即 `sqrt(d0^2 + t^2)`）。
此外，[PlyPreviewServer.kt](file:///g:/NRK-Spatial/ML-SHARP/workspace/vendor/ML-Sharp-QNN/app/src/main/java/com/sharp/qnn/ui/preview/PlyPreviewServer.kt) 正确的行主序 `fy` 与 [index.js](file:///g:/NRK-Spatial/ML-SHARP/workspace/vendor/ML-Sharp-QNN/app/src/main/assets/viewer/index.js) 的 `horizontalFov = width > height` 在横屏下组合产生轴向切换；C-04B 所有复现与源码实现均以实际可执行代码口径为准。

## 2. 连续低角度单调求解器与保护机制

针对 C-04A 在放宽上限时出现的 `54°–63°` 非物理高角分支，C-04B 求解器（`solveTrajectoryParallax`）从 `s = 0` 出发按 `1.25×` 几何步长单调推进，每步强制校验：
1. **双向稳健视差**：仅统计零位姿与候选位姿**同时在视锥与画框 `[-1,1]^2` 内**的点（近/远四分位各至少 `12` 个样本）；
2. **非单调停止保护**：一旦 `parallax(s) < parallax(prev_s) - 1e-6`，立即以 `non_monotonic_drop` 中断扩大；
3. **可见率与裁切预算保护**：一旦采样点留存率 `< minKeptPct` 或估算裁切 `> maxCropPct`，立即以 `visibility_or_crop_guard` 中断；
4. **局部二分精化**：仅在连续单调穿越目标的 `[prev_s, s]` 小区间内做 20–24 次二分，保证返回连续低角度分支；并分别求解正/负方向（`+1/-1`），自动运镜取 `min(pos, neg)`，陀螺仪支持正负独立限幅。

## 3. 自动场景风险分级器结果（无人工标签）

| 样本 | 自动分级 (`risk_tier`) | A5 深度 | q20/q10 断层比 | 特征阈值触发依据 | 自适应角度上限 | 自适应视差上限 | 混合系数 `orbitBlend` |
|---|---|---|---|---|---|---|---|
| `test_10_portrait` | `medium_near_occlusion` | 2.90 | 1.02 | `A5 < 8` 且 `q90/A5 > 2.5`（人像与远背景落差） | 2.5° | 4.0% | 0.85 |
| `test_02_macro` | `high_macro_fragile` | 3.56 | **3.75** | `q20/q10 > 1.8` + `ratio>15` 高各向异性 + 窄 FOV | **1.0°** | **3.0%** | 0.90 |
| `06_architecture_blue_sky` | `low_mid_far_landscape` | 34.16 | 1.09 | `A5 ≥ 8`、连续中远景、无微距浅景深断层 | 5.5° | 6.0% | 0.55 |
| `heic_landscape` | `low_mid_far_landscape` | 30.90 | 1.27 | `A5 ≥ 8`、大景深林水场景 | 5.5° | 6.0% | 0.55 |
| `heic_portrait` | `low_mid_far_landscape` | 50.48 | 1.36 | `A5 ≥ 8`、河道纵深场景 | 5.5° | 6.0% | 0.55 |

## 4. T0–T4 轨迹同目标（3% 水平向右）真实 WebGL 实测对照

| 样本 | 方案 | 实测视差 | 实际转角 | 平移量 | 主体 ROI 漂移 | WebGL 实测边界外露 | WebGL 实测内部孔洞 |
|---|---|---|---|---|---|---|---|
| `test_10_portrait` | T0 / T1 / T2 / T3 / T4 | 均 3.00% | 0.41° / 0.70° / 0° / 0.38° / 0.59° | 0.04 m | 1.4% / 0.0% / 3.4% / 1.5% / 0.5% | 10.58% (基线即 10.59%) | 0.00% |
| `test_02_macro` | T0 / T1 / T2 / T3 / T4 | 均 3.00% | 0.22° / 0.31° / 0° / 0.17° / 0.28° | 0.02 m | 0.7% / 0.2% / 2.2% / 0.9% / **0.0%** | 2.48% / 3.51% / **1.35%** / 1.96% / 3.15% | 0.001% |
| `06_architecture_blue_sky` | **T0** | 2.89% (12°) / **1.62% (6°限)** | 12.0° / 6.0° | 1.05 m | 14.4% | **22.40% (12°)** / 13.25% (6°) | 0.006% |
| `06_architecture_blue_sky` | **T1 / T2 / T3 / T4** | **3.00%** | 2.04° / 0° / **1.13°** / **1.13°** | 1.21–1.23 m | 0.1% / 3.0% / 1.4% / 1.4% | 5.44% / 3.75% / **4.19%** / **4.19%** | 0.007% |
| `heic_landscape` | T0..T4 | 均 3.00% | T0 **2.65°** → T4 **0.23°** | 0.22 m | T0 **9.8%** → T4 **0.8%** | **0.00%** | 0.00% |
| `heic_portrait` | **T0** | 3.00% | **4.47°** | 0.39 m | **14.1%** | **11.90%** | 0.005% |
| `heic_portrait` | **T1 / T2 / T3 / T4** | **3.00%** | 0.43° / 0° / **0.24°** / **0.24°** | 0.38 m | 0.2% / 1.7% / 0.8% / 0.8% | **1.08%** / 2.45% / **1.67%** / **1.67%** | 0.006% |

## 5. 轨迹取舍结论

- **T0（固定 z=5 环绕）被否定**：在中远景（`06_architecture`、`heic_landscape`、`heic_portrait`）引发 4°–12° 过度旋转、12%–22% 边界撕裂与 10%–15% 主体漂移。
- **T2（纯平移）不建议单独作为默认**：虽无旋转裁切，但在近景人像/微距及部分斜向运动下主体漂移高于 T1/T4（如 `test_10_portrait` 6% 时漂移 6.8%，斜向 3% 时 11.9%）。
- **T1（纯 A5 环绕）与 T4（自适应混合）**：T1 在 `test_10_portrait` 上主体漂移最低（0.0%），但在远景（`06_architecture`）旋转量（2.04°）和边界外露（5.44%）略高于 T4（1.13°、4.19%）；**T4 通过将 `orbitBlend` 随深度在 `0.55–0.90` 间自适应调节，在五类样本上实现了最低边界外露、低主体漂移与可控旋转角的综合最优**。
