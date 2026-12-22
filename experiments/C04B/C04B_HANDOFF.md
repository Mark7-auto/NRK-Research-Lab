# C-04B 开发交接报告（供 Codex 与 DeepSeek）

- **任务编号**：C-04B
- **负责人**：构建基米
- **完成时间**：2026-12-18 20:10 +08:00
- **状态**：待审阅
- **实验目录**：`experiments/C04B/`（完整路径 `G:\NRK-Spatial\experiments\C04B\`）
- **实测与模拟边界说明**：所有端内渲染、双背景遮挡掩码、连续交互与视频均为 **Windows 桌面 Chrome WebGL2 + 5 份真实本地 PLY 实测**（含 `360×792`、`412×915`、`800×360` CDP 模拟视口）；**Android 真机 WebView GPU 性能与真实陀螺仪传感均未上机实测**（按工单边界未编译/安装 APK、未操作手机）。

## 1. 已完成内容与核心结论

1. **C04B-01 几何审计**：完成 5 样本 × 4 视口（`1264×805`、`360×792`、`412×915`、`800×360`）× F0/F1/F2 审计与真 WebGL 边界核验；定位 `panByPixels` 在横屏的 `1.57× / 2.22×` 过速 bug 并用 `viewTans().tanV` 修正至 `1.000×`；验证 `F1_cover_fy` 会引发 36%–60% 严重黑边，给出 `F2`（推荐兼容默认）与 `F1_cover_exact`（零黑边铺满备选）。
2. **C04B-02 自适应锚点**：实现并对比 A0–A5；证实 A1/A2/A3 在微距与建筑上系统性失效（被虚化背景或远景拉偏造成 74.7%–166.3% 主体漂移）；**A5**（水平线偏置 + 谷值分簇）在 5 样本均紧贴参考 A4（`2.90 / 3.56 / 34.16 / 30.90 / 50.48`），并与交互距离解耦。
3. **C04B-03/04 求解器与运动范围**：实现从 0° 出发的单调低角度安全求解、双向稳健视差、自动场景风险分级（`high_macro_fragile` / `medium_near_occlusion` / `low_mid_far_landscape`）与 **T4 自适应混合轨迹**；中远景与 OPPO HEIC 风景可用视差由 ~1%–1.6% 提升至 **3%–6%**（边界外露压低至 `0%–4.29%`），微距自动识别并锁死在 `≤1.0° / 3%` 安全范围。
4. **视觉与自动化验证**：完成 240 张 WebGL 双背景掩码渲染、90 张局部裁剪、17 张对照图、5 段 T0 vs T4 并排 MP4（首次标定 `26.68–50.14 ms`，触摸中断/恢复单步 `≤0.0124°`，回中零漂移），以及 11/11 Node 单元测试和 T01–T08 全套 Python 回归。

## 2. 改动清单与推荐算法准确位置

- **严格边界**：仅在 `experiments/C04B/` 内新增文件，未修改任何原始 PLY、C04A、Android 生产工程、ResearchLab 或 AG-01 目录。完整清单见 `experiments/C04B/C04B_MODIFIED_FILES.md` 与 `experiments/C04B/C04B_FILE_MANIFEST.txt`。
- **JS 核心控制器（可直接对照移植至 Android `assets/viewer/`）**：
  - `experiments/C04B/src/virtual-camera.js`（[virtual-camera.js](file:///g:/NRK-Spatial/experiments/C04B/src/virtual-camera.js)）：
    - `estimateAdaptiveAnchor`（L243–L363）：A5 前景谷值分簇锚点 + 自动风险分级（输出 `depth`、`riskTier`、`maxAngleDeg`、`maxParallaxCap`、`orbitBlend`）。
    - `solveTrajectoryParallax`（L414–L493）：连续低角度单调求解 + 双向稳健视差 + 非单调/留存率保护 + 正负方向分别求解。
    - `buildHybridTrajectoryPose`（L155–L171）：T4 混合轨迹（随 `anchorDepth` 自适应调整平移与旋转配比）。
    - `VirtualCamera.panByPixels`（L741–L756）：使用 `viewTans().tanV` 修正横屏 `horizontalFov` 下的像素世界尺度。
    - `computeF1ExactFov`（L182–L190）：可选 `F1_cover_exact` 计算函数。
  - `experiments/C04B/src/controls.js`（[controls.js](file:///g:/NRK-Spatial/experiments/C04B/src/controls.js)）：
    - `loadPlySamples`（L307–L400）：流式读取 `/scene.ply` 时同步提取 `opacity`（sigmoid）与三轴 `scale_0..2` 轴比 `ratio`，及修复读取 `window.sse.config.contentUrl`。

## 3. 证据相对路径与测试结果

- **报告与数据（相对仓库根 `G:\NRK-Spatial\`）**：
  - 主报告：`experiments/C04B/C04B_ADAPTIVE_CAMERA_REPORT.md`
  - 专项报告：`experiments/C04B/C04B_GEOMETRY_AUDIT.md`、`experiments/C04B/C04B_ANCHOR_ANALYSIS.md`、`experiments/C04B/C04B_SOLVER_ANALYSIS.md`、`experiments/C04B/C04B_VISUAL_REVIEW.md`、`experiments/C04B/C04B_TEST_RESULTS.md`
  - 数据表：`experiments/C04B/C04B_CAMERA_BENCHMARK.csv`（1860 行）、`experiments/C04B/C04B_PARAMETERS.json`、`experiments/C04B/data/C04B_RENDER_BENCHMARK.csv`（240 行）、`experiments/C04B/data/c04b_live_interaction_and_videos.json`
  - 可视化拼图：`experiments/C04B/figures/*__t0_vs_t4_overview.png`、`experiments/C04B/figures/*__crops_*.png`、`experiments/C04B/figures/c04b_oppo_360x792_overview.png`
  - 并排 MP4：`experiments/C04B/videos/*__T0_vs_T4_compare.mp4`（5 条，每条 4.0 s / 24 fps / 96 帧）
- **测试结果**：
  - Node 单元测试（`experiments/C04B/tests/c04b-camera.test.mjs`）：**11/11 PASS**（350.76 ms）。
  - Python 回归套件（`experiments/C04B/tests/run_all_checks.py`）：**T01–T08 全部 PASS**（5 样本 PLY 哈希不变、80 行几何审计、15 组锚点评测、1860 行轨迹网格、240 张双背景 WebGL 掩码、5 样本实时交互与 MP4、11/11 单测、总磁盘 `0.535 GiB < 5 GiB`）。详细日志：`experiments/C04B/logs/c04b_regression_output.txt`。

## 3. 如何复跑

```powershell
# 1. Node 单元测试（11/11，无需额外路径）
node --test G:\NRK-Spatial\experiments\C04B\tests\c04b-camera.test.mjs

# 2. Python + Node 完整回归校验（需 b01-depth Python）
& 'E:\NRK-Research-Lab\.venv\b01-depth\Scripts\python.exe' G:\NRK-Spatial\experiments\C04B\tests\run_all_checks.py

# 3. 从头重跑全部数据、渲染、图表与视频
$py = 'E:\NRK-Research-Lab\.venv\b01-depth\Scripts\python.exe'
& $py G:\NRK-Spatial\experiments\C04B\scripts\step1_inspect_inputs.py
& $py G:\NRK-Spatial\experiments\C04B\scripts\step2_geometry_audit.py
& $py G:\NRK-Spatial\experiments\C04B\scripts\step3_anchor_benchmark.py
& $py G:\NRK-Spatial\experiments\C04B\scripts\step4_trajectory_benchmark.py
& $py G:\NRK-Spatial\experiments\C04B\scripts\step4b_select_and_summarize.py
node G:\NRK-Spatial\experiments\C04B\scripts\step5_render_and_measure.mjs
& $py G:\NRK-Spatial\experiments\C04B\scripts\step5b_compute_visual_metrics_and_crops.py
node G:\NRK-Spatial\experiments\C04B\scripts\step5c_continuous_interaction_and_videos.mjs
node G:\NRK-Spatial\experiments\C04B\scripts\step5d_fix_videos.mjs
& $py G:\NRK-Spatial\experiments\C04B\scripts\step5d_video_temporal_metrics.py
& $py G:\NRK-Spatial\experiments\C04B\scripts\step6_build_deliverables.py
```

## 4. 已知缺陷

1. **极端底边主体在超长竖屏下的锚点偏置**：在 `heic_portrait` 的 OPPO `360×792` 竖屏中，主体皮划艇贴近画幅底缘（`v < -0.5`），中景树林占据画幅中腰，A5 锚点仍会偏向中景树林（`55.1` vs 底边近景 `20.9`）。当前通过 T4 `orbitBlend=0.55` 与安全帽控制使最终视觉正常，但并非完美锁艇。
2. **微距 `test_02_macro` 物理极限**：微距样本前景/背景落差大且自带细长各向异性高斯，即使优化相机轨迹也**无法突破 3% / 1.0° 安全上限**。
3. **非保真机传感与 WebView 性能**：Android 真机 WebView GPU 性能、陀螺仪噪声对 `T4` 混合平移的体感反馈尚未上机验收。
4. **`experiments/C04B/src/controls.js` 为实验精简版**：该文件精简掉了部分真机陀螺仪看门狗与 `touchInfoPanel` 文案（以便专注自动化测试）；**移植到生产工程时，必须把 C-04B 的改动合入生产 `ML-SHARP/.../controls.js` 与 `virtual-camera.js`，绝不能直接覆盖生产文件！**

## 5. 已被实验否定的方案

1. **`T0`（固定 `distance=5` 环绕）**：在中远景彻底不适用，导致 4°–12° 过度旋转与 12%–22% 边界黑边。
2. **`A1 / A2 / A3`（普通中位数/加权中位数/单一主峰聚类）**：在微距浅景深下被虚化背景吞没，引发 74%–166% 主体飞出画面。
3. **`F1_cover_fy`（跨视口强行固定垂直 FOV）**：在横屏查看竖拍照片时造成 36%–60% 初始黑边。
4. **放宽 `T0` 统一角度上限到 12° 来追求 3% 视差**：仅制造更大边界外露与高角求解分支，不能带来可用画质。

## 6. 是否建议移植到 Android

**建议有条件分批移植至 Android（进入 C-04C / 下一工单）**，但遵循两条原则：
1. **核心移植内容**：将 `experiments/C04B/src/virtual-camera.js` 中的 `A5`（`estimateAdaptiveAnchor`）、`solveTrajectoryParallax`、`buildHybridTrajectoryPose`、`panByPixels` 的 `tanV` 修正，以及生产 `controls.js` 流式读取 `opacity`/`scale_0..2` 的增强合入生产 `viewer/`；自动运镜预设推荐保留“轻微 1% / 自然 2% / 增强 3%”，高风险微距由风险分级器自动封顶保护。
2. **暂缓全量默认开启的功能**：`F1_cover_exact` 建议先作为测试开关评估横竖屏观感；`wide 5%` 仅建议对 `low_mid_far_landscape` 样本在后续验证后开放。

## 7. 下一阶段建议

1. 由 Codex 审阅 5 段并排 MP4 与 `C04B_VISUAL_REVIEW.md`；
2. 若确认合入 Android 生产代码，开立专项移植工单（合并到生产 `controls.js` 时完整保留 C-03.1 陀螺仪看门狗、横竖屏重取零及 `nrk-collapsed` 可折叠工具栏逻辑），构建 Debug APK 并在 OPPO 真机上验收 `heic_landscape`、`heic_portrait` 与微距/人像的自动运镜及陀螺仪环绕手感。
