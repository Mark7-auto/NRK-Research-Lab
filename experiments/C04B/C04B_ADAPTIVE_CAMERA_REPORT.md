# C-04B 自适应空间摄影机与有效运动范围提升总报告

- 实验日期：2026-12-18
- 实验目录：`G:\NRK-Spatial\experiments\C04B`
- 测量平台：Windows 桌面 Chrome（ANGLE Intel UHD D3D11，1264×805 / 360×792 / 412×915 / 800×360，DPR=1）+ 5 份真实本地 PLY + 原生查看器资源；未构建或安装 APK，未修改生产 Android 工程、原始 PLY、C04A 或 AG-01 目录。

## 1. 核心结论摘要

在不修改现有 SHARP 模型权重与原始 PLY 数据的前提下，通过对摄影机锚点、视差求解器、风险分级与轨迹进行算法升级（**A5 前景分簇锚点 + 单调双向稳健求解 + T4 自适应混合轨迹 + F2 像素尺度修正**），五份真实样本的桌面及 OPPO 竖屏有效表现取得显著改善，但**仍受单视图物理信息边界制约，不同场景可安全提升的上限差异明显**：

1. **中远景与风景/建筑样本可安全视差从 ~1%–1.6% 提升至 3%–6%**：
   - `06_architecture_blue_sky`：原版 `T0`（固定 `z=5`、6° 上限）仅达 **`1.62%`** 视差且边界外露达 **`13.25%`**；`T4` 自适应（`A5=34.16`, `orbitBlend=0.55`）仅用 `1.13°–2.29°` 转角即可稳定达到 **`3%–6%`** 视差，实测 WebGL 边界外露压低至 **`4.12%–4.29%`**（甚至低于 `base_F0` 基线 `4.92%`），主体保持完整无破损。
   - `heic_portrait`（OPPO HEIC 纵向林水皮划艇）：原版 `T0` 在 3%–4% 产生 `11.90%–15.51%` 边界外露与明显边缘模糊（`hf` 跌至 `0.71`）；`T4`（`A5=50.48`）将 `3%–6%` 视差的边界外露压低至 **`1.67%–2.97%`**，锐度保持 `hf=0.93–0.99`。
   - `heic_landscape`（OPPO HEIC 横向林水天鹅）：在全范围 `2%–6%` 下均保持 **`0.00%` 边界外露**，`T4`（`A5=30.90`）将所需转角减少 **11.5×**（3% 从 `2.65°` 降至 `0.23°`），大幅减少画面边缘抖动与高频损失。
2. **近景遮挡与微距样本不能靠轨迹突破物理撕裂上限，重点在于“自动识别并锁定安全视差”**：
   - `test_02_macro`：自动风险分级器识别出前景针叶与虚化背景间的 `3.75×` 深度断层及高各向异性（`high_macro_fragile`），主动将角度封顶 **`1.0°`**、视差封顶 **`3.0%`**。在此范围内可稳定达到 `2%–3%` 视差（`0.18°–0.28°`）而不进入 2°–5° 针叶破碎区；**不建议对微距强行追求 4%–6% 视差**。
   - `test_10_portrait`：自动分级为 `medium_near_occlusion`（`A5=2.90`, `max_angle=2.5°`, `max_parallax=4.0%`），在 `2%–3%` 推荐范围仅需 `0.39°–0.59°`（内部孔洞 `0.00%`、锐度 `0.986–0.989`），人像五官与发缘干净稳定；但因原始画幅限制，4% 以上开始迫近背景边界/遮挡解除区，建议默认设在 `2%`（增强档 `3%`）。
3. **几何口径审计发现**：SuperSplat 在横屏画布将下发的垂直 FOV 当作水平 FOV 使用，导致 `virtual-camera.js` 原 `panByPixels` 在 `1264×805` 过快 `1.57×`、在 `800×360` 过快 `2.22×`；C-04B 已通过 `viewTans().tanV` 修正至 `1.000×`。另外，跨横竖屏硬保垂直 FOV（`F1_cover_fy`）在桌面横屏会产生 `36%–60%` 严重黑边，**不应启用**；保持原构图并修交互尺度（`F2`）或按原片内参铺满（`F1_cover_exact`）更为合理。

## 2. 分模块成果索引

- 摄影机几何审计（F0/F1/F2 × 4 视口）：[C04B_GEOMETRY_AUDIT.md](file:///g:/NRK-Spatial/experiments/C04B/C04B_GEOMETRY_AUDIT.md)
- 自适应锚点评测（A0–A5）：[C04B_ANCHOR_ANALYSIS.md](file:///g:/NRK-Spatial/experiments/C04B/C04B_ANCHOR_ANALYSIS.md)
- 求解器、风险分级与轨迹对照（T0–T4）：[C04B_SOLVER_ANALYSIS.md](file:///g:/NRK-Spatial/experiments/C04B/C04B_SOLVER_ANALYSIS.md)
- 视觉、局部放大、连续交互与对比视频审阅：[C04B_VISUAL_REVIEW.md](file:///g:/NRK-Spatial/experiments/C04B/C04B_VISUAL_REVIEW.md)
- 自动化测试与回归结果：[C04B_TEST_RESULTS.md](file:///g:/NRK-Spatial/experiments/C04B/C04B_TEST_RESULTS.md)
- 总参数表与合并基准数据：[C04B_PARAMETERS.json](file:///g:/NRK-Spatial/experiments/C04B/C04B_PARAMETERS.json)、[C04B_CAMERA_BENCHMARK.csv](file:///g:/NRK-Spatial/experiments/C04B/C04B_CAMERA_BENCHMARK.csv)
- 交接指南（供 Codex 与 DeepSeek）：[C04B_HANDOFF.md](file:///g:/NRK-Spatial/experiments/C04B/C04B_HANDOFF.md)

## 3. 研究目标达成与未达成项（客观判定）

| 研究目标 | 判定 | 说明 |
|---|---|---|
| 默认实际视差从 ~1% 向 2%–3% 提升 | **已达成（桌面与 360×792 模拟）** | 五份样本在 2%–3% 均可由自适应 `T4` 稳定到达且画质可控 |
| 条件优秀场景探索 4%–6% | **部分达成（限大景深/低遮挡场景）** | `06_architecture`、`heic_landscape`、`heic_portrait` 在 4%–6% 下边界外露 `0%–4.3%`、内部孔洞 `≤0.007%`；`test_10_portrait`、`test_02_macro` 受限于近景遮挡/各向异性，主动封顶在 3%–4% |
| 自动识别微距/复杂前景/遮挡场景 | **已达成（5/5 样本准确分级）** | 在 `src/virtual-camera.js` 与 Python 中实时识别 `test_02_macro` 为 `high_macro_fragile`，其余 4 份准确分为中/低风险，首次标定耗时 `26.7–50.1 ms` |
| 保持初始构图、主体稳定性及连续交互 | **已达成（桌面真实渲染验证）** | 零位姿完全一致，锚点与交互距离解耦，手动拖拽暂停/松手平滑恢复最大单帧跳变 `≤0.0124°`，回中零漂移 |
| Android 真机实测验证 | **未执行（受工单边界约束）** | 本轮禁止编译/安装 APK 及操作手机，所有端到端渲染与交互为桌面 Chrome 实测 |
