# C-03 陀螺仪浏览报告

- 日期：2026-12-17
- 状态：实现完成；桌面浏览器模拟传感器输入验证通过；**Android 真机传感器与权限流程未验证**。

## 1. 功能实现

### 1.1 开关与零点

- 默认关闭（`gyroEnabled = false`、`autoEnabled = true`）；用户点击独立按钮“陀螺仪”开启。
- 点击开启时会：
  - 检查 `DeviceOrientationEvent` 是否存在；不支持时标记 `unsupported`，按钮显示“陀螺仪: 不可用”，保留触控/自动运镜；
  - 若存在 `requestPermission`（如 iOS 13+），调用并处理 `granted`/拒绝（`permission-denied`）；
  - 监听 `window.deviceorientation`，在首个有效样本到达时以当前手机姿态建立零点（`gyroRef = 当前姿态`，`filteredSample = 当前姿态`，`gyroZeroPending = false`）；
  - 若 1.8 s 内没有任何传感器事件，则自动降级为 `no-events`，关闭陀螺仪并提示“未检测到陀螺仪数据，已保留触控操作”。
- 开启陀螺仪会关闭自动运镜；开启自动运镜会关闭陀螺仪，二者首版互斥。

### 1.2 姿态映射与处理链

`VirtualCamera`（`virtual-camera.js`）中陀螺仪逻辑：

1. **屏幕方向映射**：`sensorOrientation(beta, gamma, screenAngle)` 将设备倾斜映射为屏幕坐标系：
   - `yawTilt = -beta·sin(angle) + gamma·cos(angle)`
   - `pitchTilt = beta·cos(angle) + gamma·sin(angle)`
   - `screenAngle` 来自 `screen.orientation.angle`（回退 `window.orientation`），归一化到 `{0, 90, 180, 270}`；`orientationchange` 与 `screen.orientation.change` 都会触发更新，变化时重新取零点并平滑过渡。
2. **低通滤波**：一阶指数平滑，时间常数 `GYRO_FILTER_TAU_SEC = 0.08 s`；`alpha = 1 - exp(-dt / 0.08)`，帧率无关（30/60/120 Hz 结果一致）。
3. **死区**：`GYRO_DEADZONE_DEG = 0.25°`；与零点的偏差绝对值 ≤ 0.25° 时输出为 0，超过后扣除死区。
4. **倾斜限幅**：相对零点的倾斜限制在 `±15°`（`GYRO_TILT_LIMIT_DEG`）。
5. **相机偏移限幅**：映射到摄影机 `±3°`（`GYRO_CAMERA_LIMIT_DEG`）：
   - `scale = 3 / (15 - 0.25) ≈ 0.2033898 °/° tilt`；
   - `out = clamp(afterDeadzone * scale, -3°, +3°) * smoothstep(gyroIntensity)`。
6. **输出叠加**：在当前 `basePose` 副本上叠加 `angles.y += gyroOut.yaw`、`angles.x = clamp(angles.x + gyroOut.pitch, ±85°)`，不写回 `basePose`，因此不会逐帧累积漂移。
7. **平滑包络**：暂停 0.12 s 淡出、恢复 0.25 s 淡入、重新校准/方向切换 0.15 s 淡出；`recalibrateGyro()` 会先锁存当前输出再淡出，并在下一个有效样本处重取零点。

### 1.3 重新校准、回中与方向变化

- 界面在陀螺仪开启时显示“重新校准”按钮，点击后以当前姿态为新零点，提示“已以当前手机姿态重新校准零点”；关闭状态按钮隐藏。
- “回中”按钮在陀螺仪模式下将基础位姿 0.6 s 缓动回初始位姿，并同步重取陀螺仪零点。
- 横竖屏切换：检测屏幕角度变化后重新取零点；当前偏移 0.15 s 淡出，新姿态不沿用旧零点。
- 旋转/平移/缩放/摇杆操作期间陀螺仪淡出；操作结束后等待下一次有效样本并以当前姿态重新取零点（`gyroZeroPending`），避免松手跳变。

### 1.4 后台暂停与降级

- `visibilitychange`：页面隐藏时 `setBackground(true)`，`update()` 直接返回上一帧位姿（冻结），同时 detach `deviceorientation` 监听；回到前台后重新 attach，并重新以当前姿态取零点，旧偏移不会重新出现。
- `pagehide` 同样冻结并 detach。
- 传感器缺失/无事件/权限被拒：控制器 `sensorAvailable = false`，陀螺仪不产生任何偏移；界面按钮标为不可用并提示，自动运镜与触控保持可用。
- 触摸/滚轮/摇杆始终由 `controls.js` 直接处理，不依赖传感器状态。

## 2. 验证记录

### 2.1 自动化单元测试（13/13 通过）

文件 `tools/spatial-tests/camera-controller.test.mjs`，输出 `tools/spatial-tests/unit-test-output.txt`。与 C-03 相关用例：

- `gyro: zero at current attitude, deadzone, low-pass, limits and ±3° camera offset`
- `gyro: screen orientation mapping and zero recalibration across portrait/landscape`
- `gyro: background pause, resume re-zero, recalibration and touch fallback`
- `mode arbitration: auto and gyro never move the camera simultaneously`
- `30 / 60 / 120 Hz update rates produce consistent auto motion and gyro response`

### 2.2 桌面浏览器模拟传感器实测（test_10_portrait.ply）

用 `window.dispatchEvent(new DeviceOrientationEvent('deviceorientation', { beta, gamma }))` 模拟输入（**桌面模拟，不是 Android 真机传感器**）：

| 测试 | 实测结果 |
|---|---|
| 开启与模式互斥 | 点击陀螺仪：`mode=gyro`、`autoEnabled=false`、`gyroEnabled=true`；自动按钮“自动运镜: 关”、陀螺仪按钮“陀螺仪: 开”、重新校准按钮显示；自动强度 0、陀螺仪强度 1 |
| 零点 | 首样本到达即取零点；`zeroPending=false`、输出 yaw/pitch = 0；基础位姿不变 |
| 微小运动死区 | gamma 偏离 0.15°（< 0.25°）：滤波值 0.14984°、输出 yaw = 0、pitch = 0 |
| 倾斜 gamma=10°（竖屏 0°） | 原始 yawTilt 10°、滤波 9.99972°、输出 yaw 1.982993°（理论值 1.983051°，差异来自滤波收敛）；pitch 0；`poseYaw = baseYaw + 1.982993°` |
| 限幅 | gamma=30°（超过 15°）：输出 yaw 夹到 3.000°；limits 报告 tilt 15° / camera 3° |
| 重新校准（真实按钮点击，持续倾斜 gamma=10°） | 重校准前输出 1.983546° → 后为 0；提示“已以当前手机姿态重新校准零点”；基础位姿不变；0.95 s 内 136 帧最大姿态步进 0.242°/帧（0.15 s 淡出，约 143 fps），无瞬时跳变 |
| 陀螺仪模式回中 | 先拖动 40 px 使基础 yaw 到 -186.4°，点击回中后等待 0.9 s：基础 yaw 回到 -180°、漂移全 0、`recenter.active=false`、陀螺仪强度恢复 1、输出 0 |
| 横竖屏映射 | 模拟屏幕角度 90°（patch `screen.orientation.angle`）：beta=0、gamma=10° 映射为 yawTilt≈0、pitchTilt=10°，输出 yaw=0、pitch=1.982977°（理论 1.983051°）；基础位姿不变；测试后恢复角度 0 |
| 后台暂停/恢复 | `document.hidden=true`+`visibilitychange`：`background=true`，400 ms 内姿态完全冻结（发送 gamma=20° 也不动）；恢复后 `zeroPending=true`，旧偏移 0.8615° 仅按 0.15 s 淡出；发送新姿态 650 ms 后以新姿态重新取零（输出 0，姿态回到基础值），强度恢复 1 |
| 传感器缺失降级 | 无 `DeviceOrientationEvent`：`reason=unsupported`，按钮“陀螺仪: 不可用”，提示“此设备不支持陀螺仪，已保留触控操作”，自动运镜仍为开；触控拖动 -2.4° 正常。允许开启但 1.8 s 无事件：`reason=no-events`，自动关闭陀螺仪并提示“未检测到陀螺仪数据，已保留触控操作”，触控拖动 -3.2° 正常 |
| 模式切换连续性 | 陀螺仪开启时点击自动运镜：立即 `autoEnabled=true`、`gyroEnabled=false`；按键文案与校准按钮显隐同步；3.2 s 后自动强度 1、陀螺仪输出 0，无两者同时非零的帧 |

### 2.3 30 / 60 / 120 Hz 陀螺仪响应

`tools/spatial-tests/rate-summary.txt`：零位稳定后输入 gamma=10° 持续 1.5 s：

| 刷新率 | yaw 输出 | pitch 输出 | gyroIntensity |
|---|---|---|---|
| 30 Hz | 1.9830508° | 0° | 1 |
| 60 Hz | 1.9830508° | 0° | 1 |
| 120 Hz | 1.9830508° | 0° | 1 |

差异 < 1e-12°；低通采用帧率无关的指数时间常数，30/60/120 Hz 收敛一致。

## 3. 界面与交互

- 新增/更新按钮（均中文）：`自动运镜: 开/关`、`陀螺仪: 关/开/不可用`、`强度: 轻微/自然/增强`、`回中`、`重新校准`（仅陀螺仪开启时显示）、`隐藏摇杆/显示摇杆`、`单指: 旋转/平移`。
- 保留双指捏合缩放、双指平移、单指旋转/平移切换、滚轮、摇杆和其显隐偏好。
- 陀螺仪不可用按钮带 `nrk-unavailable` 虚线样式，开启状态带 `nrk-on` 高亮。
- 截图：`tools/spatial-tests/shots/portrait-v3-ui.png`、`macro-ui.png`、`architecture-ui.png`。

## 4. 限制 / 未验证项（Android 真机）

- 所有传感器验证均为桌面 Chrome + 合成 `DeviceOrientationEvent`，**未在 Android WebView/真机传感器上运行**。
- iOS `requestPermission` 授权分支已实现但未验证（目标为 Android）。
- 真机上的屏幕旋转延迟、设备方向事件频率/噪声、WebView 版本行为、实际陀螺仪浏览手感需后续安装 APK 后验证。
- 按授权未构建/安装 APK、未操作手机；未修改 `index.js`、模型推理与 ResearchLab 数据。
