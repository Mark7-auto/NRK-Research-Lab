# C-02 自动运镜报告

- 日期：2026-12-17
- 状态：实现完成；桌面浏览器真 PLY 验证通过；**Android 真机未验证**。

## 1. 功能实现

### 1.1 默认开启与轨迹

- 进入预览默认 `autoEnabled = true`；`cameraManager.update` 被整体替换为 `controls.js` 中的统一更新函数，摇杆未激活时不会提前返回，自动运镜独立运行。
- 轨迹：水平环绕（绕主体锚点 `focusPoint(basePose)` 的 yaw 轨道旋转），
  `theta(t) = A * smoothstep(autoIntensity) * sin(2π * t / 6)`。
  - 周期固定 6 s，完成一次完整往返（例如 `0 → +A → 0 → -A → 0`）。
  - 余弦等价：`sin(2πt/6)` 与 `cos(πt - π/2)` 同相；连续、一阶/二阶光滑，无端点折角。
  - 幅度上限 `AUTO_MAX_SWING_DEG = 6°`；如果某档目标视差在 6° 内达不到，则夹到 6° 并在校准结果中标记 `clamped = true`。

### 1.2 实际投影视差校准（不假定角度=视差）

`controls.js` 流式读取当前 `/scene.ply`（最多 4096 个均匀采样顶点，使用 viewer `gsplat` 世界矩阵转换到世界坐标），交给 `solveAutoAmplitude(basePose, view, samples, targetParallax)`：

1. 对 `basePose` 计算每个采样点的深度和投影坐标，过滤掉视锥外及相机后方点；
2. 按深度排序，取最近 25% 与最远 25% 两层；
3. 对候选幅度 `theta` 做轨道旋转，逐点计算屏幕横向位移（宽度比例）；
4. 定义视差 = `|far 层中位位移 - near 层中位位移|`（`near-far-quarter-median/width`）；
5. 在 `[0°, 6°]` 上二分 20 次，求达到目标视差的角度。

预设与初始目标视差（见 `AUTO_TARGET_PARALLAX`）：

| 预设 | 界面标签 | 目标视差 | 固定角度回退（仅 PLY 采样不可用时） |
|---|---|---|---|
| `light` | 轻微 | 0.5% | 0.3° |
| `natural` | 自然 | 1.0% | 0.6° |
| `strong` | 增强 | 1.5% | 0.9° |

强度按钮循环顺序：轻微 → 自然 → 增强 → 轻微（当前默认自然）。切换预设时重新校准；运镜运行中幅度在 0.35 s 内平滑过渡，避免角度跳变。手动交互结束后、或基础位姿变化（旋转/平移/摇杆/缩放）后，在空闲时基于新的 `basePose` 重新校准并按新锚点继续。

真实 PLY 实测（默认视图、横屏画布 1264×805、FOV 50°）：

| 样本 | 预设 | 校准幅度 | 目标视差 | 实测视差 | 可见采样/总采样 | 近层深度中位 | 远层深度中位 |
|---|---|---|---|---|---|---|---|
| test_10_portrait.ply（人像） | 自然 | 0.3199968° | 1.0% | 0.9999989% | 4096 / 4096 | — | — |
| test_10_portrait.ply（人像） | 轻微 | 0.1600142° | 0.5% | 0.4999933% | 4096 / 4096 | — | — |
| test_10_portrait.ply（人像） | 增强 | 0.4799051° | 1.5% | 1.5000051% | 4096 / 4096 | — | — |
| test_02_macro.ply（微距） | 自然 | 0.4290705° | 1.0% | 1.0000018% | 4096 / 4096 | 3.317 | 19.061 |
| 06_architecture_blue_sky.ply（建筑） | 自然 | 3.5550814° | 1.0% | 1.0000005% | 1962 / 4096 | 32.042 | 541.507 |

建筑样本视差曲线更平缓，为达到 1% 视差需要明显更大的转角（3.56°，仍在 6° 上限内），说明按“实际投影视差”求解是必要的，不能固定角度。

### 1.3 接管、暂停与平滑恢复

- 触摸画布、按下/推动摇杆、滚轮缩放任一发生：立即进入 `interacting`，自动运镜强度按 0.12 s 线性淡出，且相位不再推进（`theta` 保持 0）；基础位姿只由手动操作改写。
- 操作停止后空闲计时 `AUTO_RESUME_DELAY_SEC = 1.5 s`，随后按 0.9 s 平滑淡入（`smoothstep` 包络）恢复到 1；因为 `theta = A·env·sin(phase)` 中 `env` 从 0 开始，恢复瞬间不会跳变。
- 手动操作后自动运镜继续围绕新的 `basePose` 和新的锚点运行；不修改初始位姿。
- 回中：点击“回中”后自动运镜暂停，`basePose` 在 0.6 s 内从当前值缓动回 `initialPose`；完成后重置 `autoClock = 0`，等待 1.5 s 从初始位姿重新启动自动运镜。

## 2. 验证记录

### 2.1 自动化单元测试（13/13 通过）

文件 `tools/spatial-tests/camera-controller.test.mjs`，输出 `tools/spatial-tests/unit-test-output.txt`。与 C-02 直接相关：

- `auto motion: default on, ramp-in, continuous, 6 s closed round trip`
- `auto motion: initial anchor and base pose do not drift over 10 minutes`（模拟 600 s）
- `touch takeover is immediate (brief fade), suppresses auto, resumes around new base after 1.5 s without jumps`
- `joystick takeover works while auto is on and auto resumes after release`
- `manual gestures: rotation, pitch clamp, panning and zoom preserve focus point`
- `recenter returns exactly to initial pose and restarts auto after the delay`
- `auto amplitude calibration solves actual projected parallax for 0.5% / 1% / 1.5% targets`
- `30 / 60 / 120 Hz update rates produce consistent auto motion and gyro response`
- `FOV updates propagate into the controller base pose`

### 2.2 桌面浏览器真实 PLY 实测（test_10_portrait.ply）

| 测试 | 结果 |
|---|---|
| 自动运镜连续性（6.47 s，450 帧 telemetry） | 每帧最大 theta 步长 `0.0198226°`，平均 `0.0031968°`；最大 pose yaw 步长同为 `0.0198226°` |
| 完整往返/闭合 | 5 组 6 s 间隔样本，最大闭合误差 `0.0071901°`；轨道上 `poseYaw = baseYaw + theta`，86 帧检查最大偏差 0 |
| 初始锚点与长时间漂移 | 基础位置/角度/锚点漂移全为 0；初始 `position(0,0,0) angles(0,-180,0) distance 5`，6.5 s 后仍相同 |
| 自然档幅度 | 0.3199968°，实测视差 0.9999989% |
| 三档切换（点击 UI，1.5 s 稳定） | 自然 0.3199968°/1.0% → 增强 0.4799051°/1.5% → 轻微 0.1600142°/0.5% → 自然恢复原值；三档 `clamped=false` |
| 触控优先 | 画布单指拖动 40 px：基础 yaw 改变 -6.4°；拖动中/按住 1.4 s 期间 `autoIntensity=0`、`theta=0`；释放后 1.506 s 强度 >0.01，2.413 s >0.999；释放后基础位姿无跳变 |
| 摇杆接管 | 前推按住 0.5 s：基础位置 z +1.125332；期间自动运镜强度 0；释放后摇杆复位，1.509 s 后自动恢复 |
| 缩放回归 | 滚轮：距离 5→3.704091（exp(-0.3)）；双指：5→3.333333（/1.5）；结束后自动恢复约 1.509 s；滚轮操作中基础位姿锚点无漂移 |
| 模式切换 | 自动运镜 ↔ 陀螺仪切换时自动运镜强度立即归零；互斥验证 overlap = 0 |

### 2.3 30 / 60 / 120 Hz 一致性

同一虚拟场景下 6 s 自动运动结果（`tools/spatial-tests/rate-summary.txt`）：

| 刷新率 | 6 s 时 yaw / pitch | 位置 | autoClock | autoIntensity |
|---|---|---|---|---|
| 30 Hz | 180° / 0° | (0,0,0) | 5.99999999999999 s | 1 |
| 60 Hz | 180° / 0° | (0,0,0) | 5.99999999999998 s | 1 |
| 120 Hz | 180° / 0° | (0,0,0) | 6.00000000000009 s | 1 |

三个频率下轨迹步长随 dt 缩放，位置/姿态一致，最大差异在 1e-13 量级内。陀螺仪 1.5 s 输出亦一致（见 C03 报告）。

## 3. 实际预览效果与证据

- 自动运镜（增强档，12.1 s 画布录制）：`tools/spatial-tests/recordings/portrait-auto-strong.webm`（WebM/VP9，1264×805 画布；仅 3D 画面，不含 UI 覆盖层）
- 帧拼图（0/3/6/9 s）：`tools/spatial-tests/shots/portrait-auto-contact-sheet.png`
- 界面静态截图（含按钮与摇杆）：
  - `tools/spatial-tests/shots/portrait-v3-ui.png`（人像 PLY）
  - `tools/spatial-tests/shots/macro-ui.png`（微距 PLY）
  - `tools/spatial-tests/shots/architecture-ui.png`（建筑 PLY）
- 浏览器自动化测试记录与汇总：`tools/spatial-tests/TEST_RESULTS.md`、`tools/spatial-tests/unit-test-output.txt`、`tools/spatial-tests/rate-summary.txt`

## 4. 桌面性能记录（非 Android 真机）

| 样本 | 测量时长 | 帧数 | 平均帧率 | dt 均值 | P95 | P99 | 最大 dt | >25 ms | >33 ms | >50 ms |
|---|---|---|---|---|---|---|---|---|---|---|
| test_10_portrait.ply | 6.007 s | 546 | 90.9 fps | 10.999 ms | 30.3 ms | 42.4 ms | 48.5 ms | 35 | 16 | 0 |
| test_02_macro.ply | 3.003 s | 367 | 122.2 fps | 8.239 ms | 18.1 ms | 18.3 ms | 24 ms | 0 | 0 | 0 |

环境为桌面 Chrome/ego-browser（1264×805，dpr=1，共享桌面环境），只能说明脚本逻辑和本地浏览性能，**不能代表 Android WebView/手机 GPU 的帧率或功耗表现**；Android 真机性能需在后续获准安装后单独测量。

## 5. 结论与限制

- 已实现默认开启、6 s 完整往返、三档实际投影视差校准、触控/摇杆优先、1.5 s 平滑恢复、回中与模式互斥；桌面真 PLY 渲染与自动化验证全部通过。
- 未完成项：Android 真机（传感器、WebView 触摸、实际帧率）验证；APK 构建/安装未进行（按授权要求停止在 C-01～C-03 开发与桌面验证）。
