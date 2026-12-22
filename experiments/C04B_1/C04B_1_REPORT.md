# C-04B.1 斜向运镜、限幅与竖屏验证报告

> **边界与实测声明**：本报告中的所有 WebGL2 渲染、双背景遮罩、像素视差和四种交互通路数据均来自 **Windows 桌面 headless Chrome + 5 份原始授权 PLY** 的本机实时运行结果（模拟 `360×792`、`412×915`、`800×360` 及 `1264×805` 视口）。DeviceOrientation 倾角为注入式确定性模拟，**未安装 APK 或在 Android 真机 WebView/IMU 上实测**。所有测试均仅基于该 5 份已有样本，不宣称跨未知场景泛化。

## 1. 任务目标与四项核心结论摘要

1. **哪些方向改善**：
   - 修复旧版 C-04B 斜向视差投影符号错误后，`1264×805` 横屏斜向（3% 目标）由 **UR 2/5、UL 2/5、DR 0/5、DL 0/5（总 4/20）提升至 四象限 20/20**；主验收 **`360×792` 竖屏八方向（3% 目标）修正版 T4 在 5 样本 × 8 方向 = 40 个测试点全部达标（40/40）**，最大新增边界露底 **`0.00%`**、最大主体 ROI 漂移 **`2.99%`**；相对 T0（`06_architecture` 仅实达 `1.01%–3.00%`，`heic_portrait` 最大 ROI 漂移 **`14.93%`**）以及 `800×360` 横屏抽查（T0 最大新增露底 `10.42%`/漂移 `16.21%` 降至 T4 `2.64%`/`0.87%`）显著改善了大视差稳定性。
2. **哪些因安全降级 / 封顶**：
   - 修复了窄竖屏视口下（`360×792`、`412×915`、`800×360`）微距 `test_02_macro` 因裁掉两侧虚化背景导致 `q20/q10` 跌破 `1.8` 而误降级为 `medium_near_occlusion (4%)` 的隐患（新增 `anchorDepth < 8.0 && q50/q10 > 2.5` 判据），确保微距在**全部 4 种视口下严格锁死为 `high_macro_fragile`（`≤3% / ≤1.0°`）**。
   - 当主动超上限请求 **6%** 时：`test_02_macro` 严格封顶至 **3%**，`test_10_portrait` 严格封顶至 **4%**；中远景三样本允许在安全约束内最高达到 **6%**（`T4explore_overcap6_*` 越限探索单独隔离列出，不计入安全通过率）。
   - 在“像素对角占全画面对角线（`V3: pixel_diag`）”更严格定义下，`test_02_macro` 的 `diag_ur/diag_ul` 真实触及 `crop=3.2%` 安全保护并在 **`2.38%` 主动停止**；在“自动+陀螺极坐标”组合输入下，所有斜向倾斜被单位圆盘 + 8 向包络严格约束在各自风险等级内。
3. **哪些模式可移植（含限幅边界审计）**：
   - **建议进入后续 Android 移植验证的模式**：`auto`（自动摆动，T4 + A5 + 风险分级器）、`gyro(orbit)`（空间环绕陀螺仪，经过 C-04B.1 8 向极坐标 + 单位圆盘组合限幅）、以及横屏 `panByPixels` 的 `tanV` 像素尺度修正。
   - **不建议直接当“已限幅安全模式”移植或外推的模式**：手动自由拖拽（`rotateByPixels` / `panByPixels` / `zoomByScale`）、固定透明摇杆（`_moveBase`，包括收起工具栏 `nrk-collapsed` 态）及陀螺仪 `rotate`（仅固定 3° 角限制、无场景视差与边界防护）。本轮已实现可选 `manualSoftGuard` 独立原型并验证其边界，但在允许用户自由 360°/近距离查看时会限制自由度，仅建议作为独立保护选项后续单列评估。
4. **默认强度是否应变**：
   - **暂不上调默认强度**（继续维持 **`natural = 2%`**）。原因：（1）`test_02_macro` 等微距场景仅在 2%–3% 安全边界运行，且对上视/上斜方向（`v_up`、`diag_ur`）更敏感；（2）目前 5 个样本尚属已有内部调参集，未做留出集跨场景盲测，且未在 OPPO 真机 WebView GPU 与真实 IMU 噪声下验收手感与功耗。

## 2. 必做实验 1：旧版斜向失败复现、六因素独立拆解与对称性检验

### 2.1 原版 C-04B `adaptive_safe @ 3%` 复现与对角视差符号根因
- 在 C-04B 只读 CSV（`experiments/C04B/data/C04B_TRAJECTORY_GRID.csv`）及本次独立 `V0_orig_bug` 复现中，`1264×805` 下 `adaptive_safe @ 3%` 的通过数为：
  - `h_right`: 5/5, `h_left`: 5/5 (**左右 10/10**); `v_up`: 4/5, `v_down`: 5/5 (**上下 9/10**); `diag_ur`: 2/5 (**右上 2/5**), `diag_dl`: 0/5 (**左下 0/5**); 另补测 `diag_ul`: 2/5, `diag_dr`: 0/5。
- **核心数学根因**：在 `buildHybridTrajectoryPose` 中，`+yaw` 使相机向 `+r0` 右移，远景相对近景向 `+u` 偏移（`du > 0`）；而 `+pitch` 使镜头向上仰并让相机向 **`-u0`** 下移，远景相对近景向 **`-v`** 偏移（`dv < 0`）。旧版投影 `du * yawDir + dv * pitchDir` 在 `diag_ur (+,+)` 和 `diag_dl (-,-)` 象限直接将水平视差与垂直视差**相减抵消**；又因桌面横屏 `tanH = 1.57 * tanV`，垂直分量略大于水平分量，导致净投影仅剩约 `(1/tanV - 1/tanH) / √2 ≈ 0.36 / tanV`，求解角 `s` 被迫放大 **3–5 倍**（如 `heic_portrait` 从 0.33° 暴增到 1.47°、`06_architecture` 撞到 5.5°），进而使下移视口裁剪主体（`DR/DL` 触发 `visibility_or_crop_guard` 到 `0/5`）。

### 2.2 六因素独立消融矩阵（3% 目标，5 样本）

| 消融配置 | H (10) | V (10) | UR (5) | UL (5) | DR (5) | DL (5) | DIAG4 (20) | 说明 |
|---|---|---|---|---|---|---|---|---|
| `V0_orig_bug` | 10/10 | 9/10 | 2/5 | 2/5 | 0/5 | 0/5 | 4/20 | 独立变量测试 |
| `V1_fix_sign_only` | 10/10 | 9/10 | 5/5 | 5/5 | 5/5 | 5/5 | 20/20 | 独立变量测试 |
| `V2_fix_sign_ndc_norm` | 10/10 | 9/10 | 5/5 | 5/5 | 5/5 | 5/5 | 20/20 | 独立变量测试 |
| `V3_fix_sign_pixel_diag` | 10/10 | 8/10 | 4/5 | 4/5 | 5/5 | 5/5 | 18/20 | 独立变量测试 |
| `V4_unnorm_axis_1_1` | 10/10 | 9/10 | 5/5 | 5/5 | 5/5 | 5/5 | 20/20 | 独立变量测试 |
| `V5_aspect_matched_ndc45` | 10/10 | 9/10 | 5/5 | 5/5 | 5/5 | 5/5 | 20/20 | 独立变量测试 |
| `V6_square_1to1_viewport` | 10/10 | 10/10 | 5/5 | 5/5 | 5/5 | 5/5 | 20/20 | 独立变量测试 |
| `V7_portrait_360x792` | 10/10 | 10/10 | 5/5 | 5/5 | 5/5 | 5/5 | 20/20 | 独立变量测试 |
| `V8_noguard_s12` | 10/10 | 10/10 | 5/5 | 5/5 | 5/5 | 5/5 | 20/20 | 独立变量测试 |

- **因素结论**：
  1. **符号（V0 → V1）**：仅修正垂直投影符号为 `(yawDir, -pitchDir)`（不改轴归一化、不改长宽比、不放宽任何限制、不换分母），斜向 4 象限立刻从 **4/20 → 20/20**，证明符号错消是主导原因。
  2. **对角视差定义与禁止换分母作弊（V1 vs V2 vs V3）**：
     - 本文主指标 `ndc_proj` 为归一化屏幕位移 `(Δpx_x/W, Δpx_y/H)` 在真实图像运动方向 `normalize(yawDir, -pitchDir)` 上的正交投影，与水平（`/W`）、垂直（`/H`）在量纲上严格连续无突跳，绝不通过缩小分母制造虚假提升。
     - 同时在 `c04b1_step1_decomposition.csv` 并列报告 `ndc_norm = hypot(Δpx_x/W, Δpx_y/H)` 与最严苛的像素对角分母 `pixel_diag_pct = hypot(Δpx_x, Δpx_y)/hypot(W, H)`。后者分母最大，因此 `test_02_macro` 的 `diag_ur/diag_ul` 在 `crop=3.2%` 时提前保护停在 **`2.38%`**（`V3: DIAG4=18/20`）。
  3. **长宽比（V1 vs V6 vs V7）**：桌面横屏 `1.57:1` 下 45° 世界平移会产生 1.57× 更大的垂直 NDC 占比，先撞上下边界；竖屏 `360×792 (0.455:1)` 则因水平视场缩窄（微距/风景水平视差敏感度上升）而对左右裁剪更敏感，且若不补强风险判据会导致 `test_02_macro` 误降级。
  4. **视锥保留与提前停止（V1 vs V8）**：`test_02_macro` 的 `v_up` 触发了 `visibility_or_crop_guard`（停在 `2.84%`，未到达 `3.0%`）；解除保护（`V8`）虽到 `10/10`，但伴随前景被裁切；修正版按规则**保留真实不达标或受保护场景，不强行放宽限制**。
  5. **真实方向不对称**：在构造的**完全四象限镜像对称双平面基准**中，`desktop_1264x805` 与 `oppo_360x792` 四象限求解角最大差均为 **`0.00e+00°`**、视差最大差 `≤ 5.55e-17`、裁剪最大差 `0.00%`；而真实 PLY 上，`test_02_macro` 上斜比下斜裁剪高（`2.5% vs 0.9%`），风景/人像样本因主体与水面位于画面下半部，下斜（`diag_dl/dr`）裁剪普遍高于上斜（`2.0%–2.8% vs 0.0%–0.9%`），属于真实构图几何不对称。

## 3. 必做实验 2：JS 实际位姿驱动、Python 对照核验与风险限幅检查

### 3.1 JS 与独立解析几何核验结果
- 总核验 JS 求解记录：**1141 条**（覆盖 5 样本 × 4 视口 × 8 方向 × 多目标及超上限请求）。
- 零位姿投影误差：`max_zero_pose_u_err = 0.00e+00`，`max_zero_pose_v_err = 0.00e+00`。
- **JS 实际输出位姿 vs 独立 Python SE(3) 投影矩阵复算**（同精度 Float32 采样点下）：`max_parallax_diff = 1.665e-16`；Float32/Float64 边界点敏感度极差（仅发生于不受限 T0 大幅出画边缘）：`0.006573`。
- **JS vs Python 对照求解器**振幅角最大偏差：`7.573e-08°`。
- 插值中间帧（`t = 0.25, 0.5, 0.75, 1.0`）单调性与保留率/裁剪约束全量断言：**PASS**。

### 3.2 跨视口风险分级与超上限限幅核对（含 `test_02_macro` 窄竖屏修补）

| 样本 | `360×792` 竖屏分级与上限 | `412×915` 分级与上限 | `800×360` 分级与上限 | `1264×805` 分级与上限 |
|---|---|---|---|---|
| `test_10_portrait` | medium_near_occlusion (cap=4%, maxAng=2.5°) | medium_near_occlusion (cap=4%, maxAng=2.5°) | medium_near_occlusion (cap=4%, maxAng=2.5°) | medium_near_occlusion (cap=4%, maxAng=2.5°) |
| `test_02_macro` | high_macro_fragile (cap=3%, maxAng=1.0°) | high_macro_fragile (cap=3%, maxAng=1.0°) | high_macro_fragile (cap=3%, maxAng=1.0°) | high_macro_fragile (cap=3%, maxAng=1.0°) |
| `06_architecture_blue_sky` | low_mid_far_landscape (cap=6%, maxAng=5.5°) | low_mid_far_landscape (cap=6%, maxAng=5.5°) | low_mid_far_landscape (cap=6%, maxAng=5.5°) | low_mid_far_landscape (cap=6%, maxAng=5.5°) |
| `heic_landscape` | low_mid_far_landscape (cap=6%, maxAng=5.5°) | low_mid_far_landscape (cap=6%, maxAng=5.5°) | low_mid_far_landscape (cap=6%, maxAng=5.5°) | low_mid_far_landscape (cap=6%, maxAng=5.5°) |
| `heic_portrait` | low_mid_far_landscape (cap=6%, maxAng=5.5°) | low_mid_far_landscape (cap=6%, maxAng=5.5°) | low_mid_far_landscape (cap=6%, maxAng=5.5°) | low_mid_far_landscape (cap=6%, maxAng=5.5°) |

#### `360×792` 超上限请求（`requested = 6%`）限幅对比与单列越限探索

| 样本 | 方向 | 模式分类 | 请求 | 限幅 | 实测视差 | 旋转/平移 (`yaw° / pitch° / tr m`) | 停止原因 |
|---|---|---|---|---|---|---|---|
| `test_10_portrait` | `h_right` | `overcap_clamped_safe` (overCapExplore=False) | 6.0% | 4.0% | **4.00%** | `0.385° / 0.000° / 0.020m` | `target_reached` |
| `test_10_portrait` | `h_right` | `overcap_explore` (overCapExplore=True) | 6.0% | 6.0% | **6.00%** | `0.578° / 0.000° / 0.029m` | `target_reached` |
| `test_10_portrait` | `diag_ur` | `overcap_clamped_safe` (overCapExplore=False) | 6.0% | 4.0% | **4.00%** | `0.373° / 0.373° / 0.027m` | `target_reached` |
| `test_10_portrait` | `diag_ur` | `overcap_explore` (overCapExplore=True) | 6.0% | 6.0% | **6.00%** | `0.560° / 0.560° / 0.040m` | `target_reached` |
| `test_10_portrait` | `diag_dl` | `overcap_clamped_safe` (overCapExplore=False) | 6.0% | 4.0% | **4.00%** | `-0.373° / -0.373° / 0.027m` | `target_reached` |
| `test_10_portrait` | `diag_dl` | `overcap_explore` (overCapExplore=True) | 6.0% | 6.0% | **6.00%** | `-0.559° / -0.559° / 0.040m` | `target_reached` |
| `06_architecture_blue_sky` | `h_right` | `overcap_clamped_safe` (overCapExplore=False) | 6.0% | 6.0% | **6.00%** | `1.938° / 0.000° / 0.992m` | `target_reached` |
| `06_architecture_blue_sky` | `diag_ur` | `overcap_clamped_safe` (overCapExplore=False) | 6.0% | 6.0% | **6.00%** | `1.895° / 1.895° / 1.372m` | `target_reached` |
| `06_architecture_blue_sky` | `diag_dl` | `overcap_clamped_safe` (overCapExplore=False) | 6.0% | 6.0% | **6.00%** | `-1.929° / -1.929° / 1.396m` | `target_reached` |
| `heic_landscape` | `h_right` | `overcap_clamped_safe` (overCapExplore=False) | 6.0% | 6.0% | **6.00%** | `0.245° / 0.000° / 0.139m` | `target_reached` |
| `heic_landscape` | `diag_ur` | `overcap_clamped_safe` (overCapExplore=False) | 6.0% | 6.0% | **6.00%** | `0.239° / 0.239° / 0.191m` | `target_reached` |
| `heic_landscape` | `diag_dl` | `overcap_clamped_safe` (overCapExplore=False) | 6.0% | 6.0% | **6.00%** | `-0.248° / -0.248° / 0.198m` | `target_reached` |
| `heic_portrait` | `h_right` | `overcap_clamped_safe` (overCapExplore=False) | 6.0% | 6.0% | **6.00%** | `0.358° / 0.000° / 0.345m` | `target_reached` |
| `heic_portrait` | `diag_ur` | `overcap_clamped_safe` (overCapExplore=False) | 6.0% | 6.0% | **6.00%** | `0.348° / 0.348° / 0.474m` | `target_reached` |
| `heic_portrait` | `diag_dl` | `overcap_clamped_safe` (overCapExplore=False) | 6.0% | 6.0% | **6.00%** | `-0.359° / -0.359° / 0.489m` | `target_reached` |
| `test_02_macro` | `h_right` | `overcap_clamped_safe` (overCapExplore=False) | 6.0% | 3.0% | **3.00%** | `0.132° / 0.000° / 0.008m` | `target_reached` |
| `test_02_macro` | `h_right` | `overcap_explore` (overCapExplore=True) | 6.0% | 6.0% | **6.00%** | `0.264° / 0.000° / 0.016m` | `target_reached` |
| `test_02_macro` | `diag_ur` | `overcap_clamped_safe` (overCapExplore=False) | 6.0% | 3.0% | **3.00%** | `0.128° / 0.128° / 0.011m` | `target_reached` |
| `test_02_macro` | `diag_ur` | `overcap_explore` (overCapExplore=True) | 6.0% | 6.0% | **6.00%** | `0.257° / 0.257° / 0.022m` | `target_reached` |
| `test_02_macro` | `diag_dl` | `overcap_clamped_safe` (overCapExplore=False) | 6.0% | 3.0% | **3.00%** | `-0.128° / -0.128° / 0.011m` | `target_reached` |
| `test_02_macro` | `diag_dl` | `overcap_explore` (overCapExplore=True) | 6.0% | 6.0% | **6.00%** | `-0.257° / -0.257° / 0.022m` | `target_reached` |

## 4. 必做实验 3：`360×792` 竖屏主验收与多视口 WebGL 真实渲染

- **360×792 竖屏八方向（3% 目标）汇总**：5 样本 × 8 方向 = **40 项**：
  - 修正版 T4：实测全部命中 3%（`target_met`: 40/40），最大新增边界露底 **`0.00%`**，最大内部破洞 **`0.000%`**，最大主体 ROI 漂移 **`2.99%`**。
  - 原版 T0（6° 上限）：最大新增边界露底 **`0.67%`**，最大主体 ROI 漂移 **`14.93%`**；其中 `06_architecture_blue_sky` 多方向无法到达 3%（范围 `1.01%–3.00%`），`800×360` 横屏抽查中 T0 在 `heic_portrait` `h_right` 3% 新增露底达 **`10.42%`**（修正版 T4 同请求/超限至多 `2.64%`）。

### 4.1 `360×792` 同请求（3%）与同实测视差匹配代表对比

| 样本 | 方向 | 同请求3% T0实达 vs T4实达 | T0新增露底 vs T4新增露底 | T0 ROI漂移 vs T4 ROI漂移 | 匹配说明 / 最近T4匹配 |
|---|---|---|---|---|---|
| `test_10_portrait` | `h_right` | 3.00% vs 3.00% | 0.00% vs 0.00% | 0.54% vs 0.17% | `matched` (T4safe_h_right_3pct) |
| `test_10_portrait` | `v_up` | 3.00% vs 3.00% | 0.00% vs 0.00% | 1.18% vs 0.35% | `matched` (T4safe_v_up_3pct) |
| `test_10_portrait` | `diag_ur` | 3.00% vs 3.00% | 0.00% vs 0.00% | 0.74% vs 0.23% | `matched` (T4safe_diag_ur_3pct) |
| `test_10_portrait` | `diag_dl` | 3.00% vs 3.00% | 0.00% vs 0.00% | 0.74% vs 0.23% | `matched` (T4safe_diag_dl_3pct) |
| `test_02_macro` | `h_right` | 3.00% vs 3.00% | 0.00% vs 0.00% | 0.41% vs 0.11% | `matched` (T4safe_h_right_3pct) |
| `test_02_macro` | `v_up` | 3.00% vs 3.00% | 0.00% vs 0.00% | 0.91% vs 0.25% | `matched` (T4safe_v_up_3pct) |
| `test_02_macro` | `diag_ur` | 3.00% vs 3.00% | 0.00% vs 0.00% | 0.57% vs 0.15% | `matched` (T4safe_diag_ur_3pct) |
| `test_02_macro` | `diag_dl` | 3.00% vs 3.00% | 0.00% vs 0.00% | 0.57% vs 0.15% | `matched` (T4safe_diag_dl_3pct) |
| `06_architecture_blue_sky` | `h_right` | 3.00% vs 3.00% | 0.00% vs 0.00% | 6.51% vs 0.49% | `matched` (T4safe_h_right_3pct) |
| `06_architecture_blue_sky` | `v_up` | 1.01% vs 3.00% | 0.00% vs 0.00% | 7.46% vs 1.07% | `unmatched(T0=1.01% vs T4=3.00%)` (T4safe_v_up_2pct) |
| `06_architecture_blue_sky` | `diag_ur` | 2.03% vs 3.00% | 0.00% vs 0.00% | 7.28% vs 0.69% | `unmatched(T0=2.03% vs T4=3.00%)` (T4safe_diag_ur_2pct) |
| `06_architecture_blue_sky` | `diag_dl` | 2.72% vs 3.00% | 0.00% vs 0.00% | 7.13% vs 0.69% | `matched` (T4safe_diag_dl_3pct) |
| `heic_landscape` | `h_right` | 3.00% vs 3.00% | 0.00% vs 0.00% | 2.69% vs 0.73% | `matched` (T4safe_h_right_3pct) |
| `heic_landscape` | `v_up` | 3.00% vs 3.00% | 0.00% vs 0.00% | 6.48% vs 1.62% | `matched` (T4safe_v_up_3pct) |
| `heic_landscape` | `diag_ur` | 3.00% vs 3.00% | 0.00% vs 0.00% | 3.80% vs 1.01% | `matched` (T4safe_diag_ur_3pct) |
| `heic_landscape` | `diag_dl` | 3.00% vs 3.00% | 0.00% vs 0.00% | 3.76% vs 1.01% | `matched` (T4safe_diag_dl_3pct) |
| `heic_portrait` | `h_right` | 3.00% vs 3.00% | 0.00% vs 0.00% | 5.39% vs 1.32% | `matched` (T4safe_h_right_3pct) |
| `heic_portrait` | `v_up` | 3.00% vs 3.00% | 0.67% vs 0.00% | 14.93% vs 2.89% | `matched` (T4safe_v_up_3pct) |
| `heic_portrait` | `diag_ur` | 3.00% vs 3.00% | 0.00% vs 0.00% | 8.99% vs 1.81% | `matched` (T4safe_diag_ur_3pct) |
| `heic_portrait` | `diag_dl` | 3.00% vs 3.00% | 0.00% vs 0.00% | 7.51% vs 1.83% | `matched` (T4safe_diag_dl_3pct) |

### 4.2 视觉拼图与对照录像清单
- 竖屏 8 方向全图拼图：`experiments/C04B_1/figures/<sample>__360x792_8dir_T0_vs_T4.png`（共 5 张）
- `412×915` 与 `800×360` 按风险抽查拼图：[c04b1_mobile_viewports_spotcheck.png](file:///G:/NRK-Spatial/experiments/C04B_1/figures/c04b1_mobile_viewports_spotcheck.png)
- 最差案例与旧版 T4 问题复现拼图：[c04b1_worst_cases_and_old_repro.png](file:///G:/NRK-Spatial/experiments/C04B_1/figures/c04b1_worst_cases_and_old_repro.png)
- 3 条 `360×792` 短录像（24 fps, H.264）：`experiments/C04B_1/videos/`

## 5. 必做实验 4：四种操控路径、限幅覆盖边界与交互连续性验证

| 操控路径 | 是否经过 C-04B.1 求解限幅 | 实测表现（`360×792` 5 样本） | 局限与独立方案建议 |
|---|---|---|---|
| **自动摆动 (`auto`)** | **是**（`solver_clamped`） | 5 样本均严格收敛至安全摆幅；接管归零、松手平滑恢复 | 仅在空闲周期内运动；需真机验证 60fps 功耗 |
| **陀螺仪斜向 (`gyro orbit`)** | **是**（`solver_clamped_polar_8dir`） | 四象限斜向倾斜 (`±22°`) 总偏转角被单位圆盘+8向极坐标包络严格压在单轴/斜向解以内；`heic_portrait` ≤0.191°，`test_02_macro` ≤0.141°；连续变向单步无跳变 | `gyro rotate` 原地旋转仍仅 3° 固定限幅、不防露底；桌面注入角无真机传感噪声与手抖 |
| **手动自由拖拽 (`drag/pan/zoom`)** | **否**（`unclamped`，默认保留自由） | `panByPixels` 横竖屏尺度一致；`300px` 拖动触发 **48.0°** 旋转，未受求解器拦截 | 不可把自动模式稳定性外推到自由拖拽；可选 `manualSoftGuard` 原型可将 300px 拖动限制到 `≤16.5°` 内，但代价是失去自由环视大角度权限 |
| **固定透明摇杆 (`joystick`)** | **否**（`unclamped`，默认自由位移） | 在**工具栏展开与 `html.nrk-collapsed` 收起态（`opacity: 0`，工具栏 `display: none`）**均正常响应位移并支持连续反向与松手回中（回中漂移 `< 1e-7`）；交互偏好 `localStorage` 保留正常 | 连续前推可穿过背景造成穿模/黑边；可按场景选配 `manualSoftGuard` 限制最大前移深度为 `0.125×anchorDepth` |

## 6. 必做实验 5：旧日志哈希差异追溯与本次归档完整性

- **C04B `logs/c04b_regression_output.txt` 哈希变动原因已确认（不可盲改旧文件，按实追溯）**：在 `experiments/C04B/logs/c04b_regression_output.txt` 末尾记录了 `node --test` 标准输出中的执行耗时（`duration_ms 415.7101`）。当时生成 `C04B_FILE_MANIFEST.txt`（记录旧版 `839e0fe7…`）后，末尾再次复跑 `tests/run_all_checks.py` 覆写了同一日志路径，仅耗时浮点数变化造成 SHA-256 变为 `49ab6a31…`（文件大小同为 1538 字节）。由于新旧文件均无时间戳备份，`839e0fe7` 的具体毫秒数值无法事后还原，但变动机理完全可解释且确定未影响算法与数据哈希。
- **C-04B.1 规范改进**：所有回归运行日志均按编号写为 `logs/run_01_regression.txt` 等独立文件；`SHA256SUMS.txt` 在全部实验与最终回归完成后统一生成，且排除 `SHA256SUMS.txt` 自身与最后写入的 `C04B_1_HANDOFF.md`。
