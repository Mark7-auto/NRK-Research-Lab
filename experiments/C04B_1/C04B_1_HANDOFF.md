# C-04B.1 开发交接报告（供 Codex 验收与后续接手）

- **任务编号**：C-04B.1
- **负责人**：构建基米
- **完成时间**：2026-12-19 12:35 +08:00
- **状态**：待审阅
- **实验目录**：`experiments/C04B_1/`（完整路径 `G:\NRK-Spatial\experiments\C04B_1\`）
- **实测与模拟边界说明**：所有渲染、双背景遮罩、像素视差和四种操控通路均为 **Windows 桌面 headless Chrome WebGL2 + 5 份原始授权本地 PLY** 实测（含 `360×792`、`412×915`、`800×360` CDP 模拟视口及注入式 `DeviceOrientation` 倾角）；**Android 真机 WebView GPU 性能、真实 IMU 噪声及真机触控延迟均未上机实测**（按边界未编译/安装 APK、未操作手机）。五张样本均为已有调参样本，**不宣称跨未知场景泛化**。

## 1. 核心结论与工单四问回答

1. **哪些方向改善**：
   - 定位并修复旧版 `measure_robust` 斜向视差垂直分量的符号相消 bug（将图像平面视差投影方向修正为 `(yawDir, -pitchDir)`）：`1264×805` 下 3% 目标斜向由 **4/20（UR 2/5, UL 2/5, DR 0/5, DL 0/5）提升至 20/20**；完全镜像对称双平面四象限差值为 `0.00e+00°`（视差差 `≤5.55e-17`）。
   - 主验收 **`360×792` 竖屏八方向（3% 目标）**：修正版 T4 在 5 样本 × 8 方向（40 个方向-样本组合）**全部达标（40/40）**，最大新增边界露底 `0.00%`、最大内部破洞 `0.000%`、最大主体 ROI 漂移 `2.99%`；相对 T0（`06_architecture` 多方向仅 `1.01%–3.00%`，`heic_portrait` 最大 ROI 漂移 `14.93%`）及 `800×360` 横屏抽查（T0 最大新增露底 `10.42%`/漂移 `16.21%` 降至 T4 `2.64%`/`0.87%`）显著改善。
   - **陀螺仪斜向空间环绕**：在 `VirtualCamera` 中补全 8 向（4 正交 + 4 象限对角）求解 + 单位圆盘极坐标限幅后，±22° 四象限斜向倾斜全部严格收敛在风险包络内。
2. **哪些因安全降级 / 封顶**：
   - **修复窄视口微距误降级**：原 `q20/q10 > 1.8` 在 `360×792`、`412×915`、`800×360` 窄视口下会漏检 `test_02_macro` 的前/背景深度断层，已新增 `anchorDepth < 8.0 && vis_q50/vis_q10 > 2.5` 与全可见深度 `vis_q90`，使 `test_02_macro` 在全部 4 种视口锁定为 `high_macro_fragile`（`≤3% / ≤1.0°`）、`test_10_portrait` 锁定为 `medium_near_occlusion`（`≤4% / ≤2.5°`）。
   - **超上限请求验证**：请求 `6%` 时，微距严格封顶 `3.00%`、人像严格封顶 `4.00%`，越限探索仅在 `T4explore_overcap6_*`（`overCapExplore=True`）单独列出，不计入安全成绩。
   - **严格像素对角定义下保留真实停止点**：在 `pixel_diag_pct = hypot(Δpx)/hypot(W,H)` 最大分母检验（`V3`）中，`test_02_macro` 的 `diag_ur/diag_ul` 在 `crop=3.2%` 触发保护停于 `2.38%`，未强行放宽限制。
3. **哪些模式可移植**：
   - **建议后续专题评估/移植**：`auto`（自动摆动）、`gyro(orbit)`（修正后 8 向极坐标斜向限幅）及 `panByPixels` 的 `tanV` 横竖屏尺度修正。
   - **不得外推安全收益，暂不作为“已限幅模式”直接合并**：手动自由拖拽/平移/缩放、固定透明摇杆（含 `html.nrk-collapsed` 态）以及 `gyro(rotate)` 原地旋转（仅 3° 固定角上限、无露底防护）。独立实现的 `manualSoftGuard` 原型已验证可约束 300px 拖动的视角/平移范围，但会限制自由 360°/近距查看，需另立交互方案决定是否启用。
4. **默认强度是否应变**：
   - **否，维持默认 `natural = 2%`**。微距在 2%–3% 边缘运行，且目前仅有 5 个内部调参样本，尚缺留出样本盲测与真机 GPU/IMU 实测，暂不建议上调默认强度。

## 2. 改动清单（严格隔离于 `experiments/C04B_1/`）

未修改 `experiments/C04B/`、`experiments/C04A/`、生产 Android/Web、ResearchLab 或任何原始 PLY。核心代码位置：
- `experiments/C04B_1/src/virtual-camera.js`（[virtual-camera.js](file:///G:/NRK-Spatial/experiments/C04B_1/src/virtual-camera.js)）：
  - `resolveDirectionSpec`、`measurePoseRobust`：统一支持 H / V / 任意斜向 `(yawDir, pitchDir)`，将图像平面对角方向修正为 `(yawDir, -pitchDir)`。
  - `estimateAdaptiveAnchor`：新增 `vis_q50/vis_q10 > 2.5`（近景微距断层）及全可见深度 `vis_q90` 判据，消除窄/宽极端长宽比下的风险错级。
  - `solveTrajectoryParallax`：增加 `[0.25, 0.5, 0.75, 1.0]` 插值中间帧安全/单调校验与显式 `overCapRequested` 标记。
  - `_recalculateGyroCalibration`、` _polarGyroRadius`、`_computeGyroOffset`：扩展至 8 方向（4 轴向 + 4 象限斜向）极坐标与单位圆盘协同限幅。
  - `setManualSoftGuard` / `_applyManualSoftGuard`：独立可控开关（默认关），提供有限边界对比基准。
- `experiments/C04B_1/src/controls.js`（[controls.js](file:///G:/NRK-Spatial/experiments/C04B_1/src/controls.js)）与 `controls.css`（[controls.css](file:///G:/NRK-Spatial/experiments/C04B_1/src/controls.css)）：完整继承生产 UI、工具栏收起态 `nrk-collapsed`、`localStorage` 偏好、陀螺仪看门狗与 `opacity/scale_0..2` 流式采样。

## 3. 证据相对路径（相对 `G:\NRK-Spatial\`）

- **主报告与汇总表**：
  - `experiments/C04B_1/C04B_1_REPORT.md`
  - `experiments/C04B_1/C04B_1_RESULTS.csv`（291 行真实 Chrome WebGL2 JS 位姿实测明细）
  - `experiments/C04B_1/README.md`
- **关键数据表**：
  - `experiments/C04B_1/data/c04b1_step1_decomposition.csv` / `.json`（六因素消融 + 镜像对称基准）
  - `experiments/C04B_1/data/c04b1_js_python_alignment.csv` / `c04b1_alignment_summary.json`（1141 条 JS 求解 vs 独立 SE(3) 解析投影复算）
  - `experiments/C04B_1/data/c04b1_same_req_and_matched_parallax.csv`（360×792 同请求 vs 同实测视差匹配对比）
  - `experiments/C04B_1/data/c04b1_modes_validation.json`（4 种交互通路与 `nrk-collapsed` 校验）
- **可视化拼图与录像**：
  - `experiments/C04B_1/figures/<sample>__360x792_8dir_T0_vs_T4.png`（5 张竖屏八方向全对比）
  - `experiments/C04B_1/figures/c04b1_mobile_viewports_spotcheck.png`（412×915 与 800×360 抽查）
  - `experiments/C04B_1/figures/c04b1_worst_cases_and_old_repro.png`（最差案例 + 旧版 T4 失效点复现）
  - `experiments/C04B_1/videos/oppo_360x792__T0_vs_T4_8dir_heic_portrait.mp4`
  - `experiments/C04B_1/videos/oppo_360x792__T0_vs_T4_8dir_test_02_macro.mp4`
  - `experiments/C04B_1/videos/oppo_360x792__modes_gyro_drag_joystick_recenter.mp4`
- **日志与完整性清单**：
  - `experiments/C04B_1/logs/run_01_regression.txt`、`experiments/C04B_1/logs/run_02_regression.txt`
  - `experiments/C04B_1/SHA256SUMS.txt`（共 347 项，排除自身及最后写入的本交接报告）

## 4. 复跑命令

```powershell
# 1. Node 单元测试（12 项）
node --test G:\NRK-Spatial\experiments\C04B_1\tests\c04b1-camera.test.mjs

# 2. 完整回归检查（写出 logs/run_XX_regression.txt）
& 'E:\NRK-Research-Lab\.venv\b01-depth\Scripts\python.exe' G:\NRK-Spatial\experiments\C04B_1\tests\run_all_checks.py

# 3. 校验 SHA256SUMS.txt
& 'E:\NRK-Research-Lab\.venv\b01-depth\Scripts\python.exe' G:\NRK-Spatial\experiments\C04B_1\scripts\step6_generate_sha256sums.py --verify
```

## 5. 测试结果（终验 `logs/run_02_regression.txt`）

- `T01_input_ply_sha256_5_samples`: **PASS** (5/5 原始 PLY 哈希不变)
- `T02_diag_decomposition_and_mirror`: **PASS** (复现 4/20 → 修复 20/20，四象限镜像差 `< 1e-6`)
- `T03_js_indep_proj_and_caps`: **PASS** (1141 条 JS 记录，最大 Float32 解析投影视差偏差 `1.67e-16`，Python 对照求解角偏差 `7.57e-08°`)
- `T04_cross_viewport_risk_consistency`: **PASS** (`test_02_macro` 全 4 视口锁定 `3%` / `high_macro_fragile`)
- `T05_webgl_360x792_and_spot_renders`: **PASS** (291 行真实 WebGL 指标，含 186 行 `360×792` + 7 张拼图)
- `T06_4_modes_collapsed_and_videos`: **PASS** (5/5 样本 4 通路 + `nrk-collapsed` + 3 条 MP4)
- `T07_node_unit_tests`: **PASS** (12/12 单元测试通过)
- `T08_disk_budget_lt_5GiB`: **PASS** (`278,790,250 B / 0.260 GiB`)
- `SHA256SUMS.txt`：`347/347 PASS`

## 6. 遗留问题与下一步边界

1. 仍缺少除现有 5 份之外的**独立留出集样本盲测**；
2. 需要后续专立真机工单才能验证 OPPO 真机 WebView GPU、物理陀螺仪噪声及与已有 HEIC/工具栏融合手感；
3. 按 `C-04B.1` 工单约束，本轮交接后即停止，不自行修改生产代码或进入移植阶段。
