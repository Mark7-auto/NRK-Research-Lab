# C-01 统一虚拟摄影机报告

- 日期：2026-12-17
- 工作目录：`G:\NRK-Spatial`
- 状态：实现完成；桌面浏览器（含真实 PLY 渲染）验证通过；**Android 真机未验证**（按授权未安装 APK、未操作手机、未清数据）。
- 范围：C-01 统一虚拟摄影机（本次同时交付 C-02、C-03，见 `C02_AUTO_MOTION_REPORT.md`、`C03_GYROSCOPE_REPORT.md`）。

## 1. 实现结构

### 1.1 新模块 `viewer/virtual-camera.js`

新增纯逻辑模块（不依赖 DOM/WebView，可在 Node 中直接单测），核心类 `VirtualCamera`：

- **位姿分层**
  - `initialPose`：进入预览时的初始相机位姿，创建后不被自动运镜或陀螺仪改写。
  - `basePose`：用户手动调整后的基础位姿（旋转、平移、缩放、摇杆移动、回中目标都是它）。
  - `currentPose`：每帧输出位姿，由 `basePose + 自动运镜偏移 + 陀螺仪偏移` 重新计算得到，不做逐帧累加。
  - `anchor` / `initialAnchor`：主体环绕锚点，取 `basePose` 的焦点（`focusPoint`），自动运镜围绕当前基础锚点做水平轨道旋转；`initialAnchor` 用于报告与漂移检查。
  - `recenter`：0.6 s `smoothstep` 从当前 `basePose` 缓动回 `initialPose`，完成时精确复制 `initialPose`。
  - `limits`：`maxPitch = 85°`、`minDistance = 0.05`、`maxDistance = 5000`、`autoMaxSwingDeg = 6°`、`gyroTiltDeg = 15°`、`gyroCameraDeg = 3°`。
- **防漂移设计**
  - 自动运镜相位/偏移独立保存：`autoClock`、`autoIntensity`、`autoThetaDeg`、`autoAmpApplied`；每帧 `theta = amp * smoothstep(autoIntensity) * sin(2π * autoClock / 6)`，由 `orbitPoseAroundAnchor(basePose, theta)` 生成 `currentPose`，不会写回 `basePose`。
  - 陀螺仪偏移独立保存：`gyroOut.yaw / pitch`；每帧叠加到 `basePose` 副本上，不写回 `basePose`。
  - 只有显式手动输入（`rotateByPixels`、`panByPixels`、`zoomByScale`、`_moveBase`）会改变 `basePose`；`getState().drift` 提供基础位置、基础角度、锚点三类漂移距离。
  - 帧时间步长 `dt` 上限 `MAX_STEP_SEC = 0.1 s`，避免后台恢复或长帧造成跳变。
- **与查看器的衔接**
  - `poseFromCamera(camera)` 读取 viewer 相机初始位姿；`writeToCamera(camera)` 每帧写回。
  - `setView(aspect, horizontalFov)` 与 `setFov()` 同步画布比例和 FOV，变化时重新校准自动运镜幅度。
- **统一仲裁（自动运镜 / 陀螺仪 / 手动）**
  - 用户触摸、滚轮缩放、摇杆操作通过 `setTouchActive / setWheelActive / setJoystick` 汇总为 `interacting`，立即压制自动运镜和陀螺仪；`update()` 内先处理手动、再按状态机恢复。
  - 自动运镜与陀螺仪互斥：开启自动运镜会关闭陀螺仪，开启陀螺仪会关闭自动运镜；两者不会同时产生非零偏移（单元测试 `mode arbitration` 验证 overlap = 0）。

### 1.2 `viewer/controls.js`

- 用 `VirtualCamera` 接管 `cameraManager.update(dt)`：
  - 旧实现中 `cameraManager.update` 在摇杆未激活时会提前 `return`（依赖原 viewer 的输入流程）。新实现**先无条件更新控制器**，再写回相机，不再有“摇杆未激活就跳过”的分支，因此自动运镜在无摇杆、无触控时也能独立运行。
  - 原 `viewer.inputController.update` 被停用，手势统一由 `controls.js` 的指针捕获层处理。
  - 每帧读取 viewer 外部 FOV 变化并同步到 `controller.setFov`。
- 保留并复用原有交互：单指旋转/平移切换、双指捏合缩放、双指拖动平移、滚轮缩放、左下角摇杆、摇杆显隐（localStorage）。
- 新增 PLY 采样加载：流式读取 `/scene.ply` header 与顶点，按均匀步长取最多 4096 个点，转换到 viewer 世界坐标后交给控制器做自动运镜视差校准。
- 页面生命周期：`visibilitychange` / `pagehide` 调用 `setBackground`，后台冻结更新；陀螺仪事件在后台 detach、恢复时 attach 并重新取零点。
- 测试接口：`window.__nrkControls` 暴露 `controller`、`telemetry`、`startTelemetry/stopTelemetry/clearTelemetry`、`getState`、`sampleInfo`、`enableGyro/disableGyro/simulateOrientation`、`refreshUI` 等，仅用于本地验证，不影响界面功能。
- 操作提示面板同步更新为中文说明。

### 1.3 资源服务

- `PlyPreviewServer.kt` 增加静态资源白名单路由 `/virtual-camera.js`（读取 `assets/viewer/virtual-camera.js`，`application/javascript; charset=utf-8`）。
- `index.js`、`index.html`、`PlyPreviewDialog.kt` 未改动；原 Android 1.2.2 的查看器加载、设置注入、基础交互路径保持不变。

### 1.4 界面样式 `viewer/controls.css`

- 按钮改为横向流式排列（`flex-wrap`，`max-width: min(340px, calc(100vw - 32px))`），缩小内边距/字号，继续停靠左下角，不明显遮挡照片。
- 新增状态样式：`.nrk-on`（开启高亮）、`.nrk-unavailable`（陀螺仪不可用虚线）、`#nrk-controls.nrk-gyro-off #nrk-gyro-calibrate { display: none; }`（陀螺仪关闭时隐藏重新校准）。
- 原摇杆尺寸/位置与 `nrk-joy-hidden` 逻辑保留。

## 2. 验证结果

### 2.1 单元测试（Node `node:test`）

文件：`tools/spatial-tests/camera-controller.test.mjs`  
命令：`node --test tools/spatial-tests/camera-controller.test.mjs`  
结果：**13 pass / 0 fail**，原始输出见 `tools/spatial-tests/unit-test-output.txt`。用例覆盖：自动运镜连续性/闭合/10 分钟漂移、触控接管、摇杆接管、手动旋转/平移/缩放、回中、陀螺仪零点/死区/滤波/限幅、横竖屏映射、后台暂停/恢复重零、模式仲裁、视差校准、30/60/120 Hz 一致性、FOV 传播。

### 2.2 桌面浏览器真 PLY 验证（非 Android 真机）

环境：桌面 Chrome（ego-browser），视口 1264×805，FOV 50°，运行本地 `desktop_server.mjs`（与 Kotlin 服务器同资源白名单、同 PLY）。样本：

- `ML-SHARP/outputs/dimensity/test_10_portrait.ply`（1,179,648 顶点，人像）
- `ML-SHARP/outputs/dimensity/test_02_macro.ply`（1,179,648 顶点，微距）
- `ML-SHARP/outputs/quality-compare/windows-fp32/06_architecture_blue_sky/06_architecture_blue_sky.ply`（1,179,648 顶点，建筑）

关键结果：

| 项目 | 桌面实测 |
|---|---|
| 自动运镜 6.4 s telemetry | `maxThetaStep = 0.0198226°`，`maxPoseYawStep = 0.0198226°`，平均步长 `0.0031968°` |
| 6 s 往返闭合 | 5 组相差 6 s 采样，最大闭合误差 `0.0071901°`（相位/边界误差量级，远小于单步幅值） |
| 初始锚点与基础位姿 | `baseDriftPos = 0`、`baseDriftAng = 0`、`anchorDrift = 0`；`anchor == initialAnchor` |
| 触控接管 | 拖动中 `autoIntensity = 0`、`theta = 0`；释放后 1.506 s 恢复 >0.01，2.413 s 恢复 >0.999；释放后基础位姿无跳变 |
| 摇杆接管/回归 | 前推 0.5 s 基础位置前进约 1.125；释放后摇杆归零，1.509 s 后自动运镜恢复 |
| 缩放回归 | 滚轮 `deltaY=-200`：距离 5 → 3.704091（`5·e^-0.3`）；双指 200→300 px：距离 5 → 3.333333（`5/1.5`）；缩放过程中锚点不漂移 |
| 30 / 60 / 120 Hz | 单元测试通过；6 s 自动运动在 30/60/120 Hz 下结束时均回到 yaw 180°、位置 0、clock≈6 s；陀螺仪 1.5 s 输出均为 `1.9830508°`（差值 <1e-12°） |
| 真实 PLY 视差校准 | 三份 PLY 均 `source = ply`，目标 1% 档实测视差与目标偏差 <1e-7~1e-5（见 C02 报告表格） |

> 上表全部为**桌面浏览器模拟/桌面实际 PLY 渲染结果**。Android 真机上的 WebView、触屏、传感器事件频率、GPU 性能与后台生命周期**尚未验证**。

### 2.3 桌面性能记录（仅作参考，不代表 Android）

- `test_10_portrait.ply`：6.007 s 内 546 帧，平均约 **90.9 fps**；`dt` 均值 10.999 ms、P50 6.1 ms、P95 30.3 ms、P99 42.4 ms、最大 48.5 ms；>25 ms 35 帧、>33 ms 16 帧、>50 ms 0 帧。
- `test_02_macro.ply`：3.003 s 内 367 帧，平均约 **122.2 fps**；P95 18.1 ms、P99 18.3 ms、最大 24 ms，>25 ms 0 帧。

## 3. 本步修改文件

- 修改：`ML-SHARP/workspace/vendor/ML-Sharp-QNN/app/src/main/assets/viewer/controls.js`
- 修改：`ML-SHARP/workspace/vendor/ML-Sharp-QNN/app/src/main/assets/viewer/controls.css`
- 修改：`ML-SHARP/workspace/vendor/ML-Sharp-QNN/app/src/main/java/com/sharp/qnn/ui/preview/PlyPreviewServer.kt`
- 新增：`ML-SHARP/workspace/vendor/ML-Sharp-QNN/app/src/main/assets/viewer/virtual-camera.js`
- 新增（测试/证据，不属于应用打包资产）：`tools/spatial-tests/` 下的测试脚本、截图、录像、结果文件
- 未修改：`index.js`、`PlyPreviewDialog.kt`、ML-SHARP 模型推理流程、ResearchLab 历史实验数据；未执行 Gradle 构建/安装，未提交或推送 Git。

完整清单与证据索引见 `MODIFIED_FILES.md` 与 `tools/spatial-tests/TEST_RESULTS.md`。
