# C-03.1 陀螺仪空间视差与可靠性报告

- 日期：2026-12-17
- 范围：C-03.1 空间环绕、传感器可靠性、移动端界面检查、测试补充。
- 状态：实现、单元测试（21/21）、桌面模拟验证完成；**Android 真机安装与传感器验证未执行**。
- 环境：Windows；Node.js `node --test`；桌面 Chrome（ego-browser）加载真实 `test_10_portrait.ply` 与真实 viewer/WebGL 渲染，`desktop_server.mjs` 复刻 `PlyPreviewServer.kt` 白名单。以下浏览器结果均为**桌面模拟**。

## 1. 实现内容

### 1.1 陀螺仪空间环绕（默认）

`virtual-camera.js`：

- 新增 `orbitPoseAroundAnchor(basePose, yawDeg, pitchDeg)`：以 `basePose` 的焦点（`focusPoint(basePose)`，即主体锚点）为锚点，保持视距不变，按 `anchor - forward(yaw, pitch) × distance` 直接计算每帧姿态，不累加、不写回 `basePose`。
- `_recalculateGyroCalibration()` 复用现有自动运镜的空间标定求解 `solveParallax()`，分别对水平轴（目标 1%）与垂直轴（目标 0.6%）求解。
- 输出映射：`maxYaw = min(GYRO_CAMERA_LIMIT_DEG, calibration.horizontal.amplitudeDeg)`，`maxPitch = min(3°, calibration.vertical.amplitudeDeg)`；输出 `yaw = normalizedTilt × maxYaw × envelope`、`pitch = normalizedTilt × maxPitch × envelope`。安全角度上限始终优先于视差目标，标定结果中记录 `achievedParallax`、`clamped`、`metric`、`sampleCount`、`peakMeasure`。
- 默认 `gyroMotionMode = 'orbit'`；`setGyroMotionMode('rotate')` 保留原地旋转作为可选对照模式。模式切换时先淡出当前偏移（0.15 s），再切换并恢复，避免姿态跳变。
- 手动旋钮/平移/缩放/摇杆仍直接修改 `basePose`；陀螺仪偏移不写回基础位姿，松手后以新 `basePose` 的焦点作为锚点继续环绕，手动调整后的基础位姿保持不变。
- 方位角映射增量解缠绕（`sensorOrientation` 对 `beta/gamma` 做 ±360° 展开，`wrapAngleDeg` 处理相对零点差值），避免 `beta` 跨越 ±180° 时出现 360° 跳变。

### 1.2 参数

| 参数 | 值 | 位置 |
|---|---|---|
| 传感器死区 | 0.25° | `GYRO_DEADZONE_DEG` |
| 倾斜输入范围 | ±15° | `GYRO_TILT_LIMIT_DEG` |
| 摄影机安全角度上限 | ±3° | `GYRO_CAMERA_LIMIT_DEG` |
| 水平视差目标 | 1% | `GYRO_TARGET_PARALLAX.horizontal` |
| 垂直视差目标 | 0.6% | `GYRO_TARGET_PARALLAX.vertical` |
| 无 PLY 样本回退幅度 | 0.6°（水平）/ 0.36°（垂直） | `GYRO_FALLBACK_AMPLITUDE_DEG` |
| 低通时间常数 | 0.08 s | `GYRO_FILTER_TAU_SEC` |
| 暂停淡出 / 恢复淡入 / 模式/校准确认淡出 | 0.12 s / 0.25 s / 0.15 s | `GYRO_PAUSE_RAMP_SEC` / `GYRO_RESUME_RAMP_SEC` / `GYRO_FADE_SEC` |
| 运行中断阈值 / 轮询间隔 | 1.5 s / 400 ms | `controls.js` `SENSOR_STALE_MS` / `SENSOR_WATCH_INTERVAL_MS` |
| 启动无事件探测 | 1.8 s | `controls.js` `SENSOR_PROBE_MS` |

### 1.3 传感器可靠性

`controls.js` 与 `virtual-camera.js`：

- **运行中中断**：`startSensorWatch()` 每 400 ms 检查 `performance.now() - lastSensorEventAt`；若超过 1.5 s 无有效事件，则 `setSensorAvailability(false, 'interrupted')`。陀螺仪模式保持开启，按钮显示“陀螺仪: 中断”，提示“陀螺仪信号中断，已暂停偏移，仍可触控”，强度平滑淡出；触控/自动运镜不受影响。后续有效事件到达时重新置为可用、重新校准零点并恢复。
- **静止误判**：只要传感器持续有事件（即使数值完全不变），`lastSensorEventAt` 持续刷新，不会触发中断；桌面模拟中静止持续事件 2.0 s 未误判。
- **后台/回前台**：`visibilitychange` 设置 `setBackground(true)` 并 `detachSensor()`；回到前台重新监听、清空 `lastSensorInput`、`gyroZeroPending = true`、`gyroIntensity = 0`，在首个有效样本上重新取当前姿态为零点，旧偏移只按 0.15 s 淡出。
- **横竖屏切换**：`setScreenAngle()` 变化时清空解缠绕状态、置零位待校准并淡出旧偏移；`sensorOrientation()` 按屏幕角度旋转映射后的倾斜轴。
- **不可用降级**：无 `DeviceOrientationEvent` → `unsupported`；启动探测 1.8 s 无事件 → `no-events` 并关闭陀螺仪；权限拒绝 → `permission-denied`。三种情况均保留触控与自动运镜。
- **模式切换/回中**：开启陀螺仪与自动运镜互斥；切换时先淡出。`recenter()` 缓动回初始基础位姿并重取陀螺仪零点。

### 1.4 界面与移动端

`controls.js` / `controls.css`：

- 新增陀螺仪模式切换按钮：“陀螺: 空间环绕 / 陀螺: 原地旋转”，仅在陀螺仪开启时显示；陀螺仪按钮支持“陀螺仪: 开 / 关 / 中断 / 不可用”。
- 工具按钮自动换行、字体继承页面中文字体、最小高度 34 px；保留原摇杆显隐、单指旋转/平移切换、双指捏合缩放/平移、滚轮与摇杆交互。
- 中文提示涵盖正常开启、空间环绕/原地旋转、中断、恢复、回前台、无传感器、权限拒绝等。

## 2. 测试结果

### 2.1 单元测试：21/21 通过

命令：

```powershell
node --check G:\NRK-Spatial\tools\spatial-tests\camera-controller.test.mjs
node --test G:\NRK-Spatial\tools\spatial-tests\camera-controller.test.mjs
```

- `tests 21`、`pass 21`、`fail 0`（约 194–216 ms；每次运行波动）。
- 完整原始输出：`tools/spatial-tests/unit-test-output-c031.txt`。
- 原有 13 项（C-01～C-03）全部通过。
- 新增 8 项：
  1. `gyro C-03.1: default orbit mode moves camera around anchor, keeps projection stable and preserves manual base` — 默认环绕模式确实移动摄影机位置、锚点投影稳定、手动调整后的基础位姿保持不变。
  2. `gyro C-03.1: orbit produces real near/far relative parallax for 1% horizontal and 0.6% vertical targets` — 前景/背景真实相对视差达到目标。
  3. `gyro C-03.1: horizontal/vertical limits, safety clamp precedence and achieved parallax recording` — 水平/垂直限幅、3° 安全上限优先、记录实际达到视差。
  4. `gyro C-03.1: sensor interruption fades out, keeps mode/touch, stationary samples stay active, recovery re-zeroes` — 中断淡出、保持模式与触控、静止样本不误退出、恢复重取零。
  5. `gyro C-03.1: beta ±180 boundary crossing stays continuous (portrait and rotated screen)` — 姿态跨边界连续（竖屏与旋转屏幕）。
  6. `gyro C-03.1: orbit <-> rotate mode switching is continuous and keeps base pose/anchor` — 空间环绕↔原地旋转无跳变，基础位姿与锚点不变。
  7. `gyro C-03.1: 60 s orbit run has no cumulative drift and returns exactly to base at zero tilt` — 60 s 长跑无累计漂移，零倾斜回到基础位姿。
  8. `gyro C-03.1: 30 / 60 / 120 Hz produce consistent orbit position and angle` — 三种更新频率下空间环绕位置与角度一致。

### 2.2 桌面真实 PLY：陀螺仪确实改变摄影机空间位置

`test_10_portrait.ply`，桌面模拟 `DeviceOrientationEvent`，视距 5 m，初始/基础位姿 `(0,0,0)`、yaw -180°、pitch 0°、fov 50°：

| 项目 | 结果 |
|---|---|
| 零姿态 | pos `(0,0,0)`、yaw -180°；锚点 `(0,0,5)`；投影 `(u=0, v=0, depth=5)` |
| 倾斜输入 `beta=15°, gamma=15°`（约 1 s，43 样本） | 摄影机位置偏移最大 **0.029876 m**；输出 yaw **0.319997°**、pitch **0.121695°**（分别接近 3° 安全上限内的水平/垂直标定幅度）；基础位姿保持不变 |
| 锚点投影 | 全程保持 `(u≈0, v≈0)`；最大投影误差 **3.78e-18**（数值舍入级） |
| 陀螺仪空间标定（同一 PLY） | 水平幅度 **0.31999826°**，实测视差 **0.010000034**（目标 0.01，未限幅）；垂直幅度 **0.12169504°**，实测视差 **0.005999981**（目标 0.006，未限幅）；来源 `ply`；`clamped=false` |
| 回到零输入 | 位置回到 `(0,0,0)`，yaw -180°；基础/锚点/位置漂移均为 0 |

位置偏移 0.029876 m 与视距 5 m、合成角度 `sqrt(0.319997² + 0.121695²) ≈ 0.3423°` 的环绕弧长一致。

### 2.3 原地旋转对照模式

桌面点击“陀螺: 原地旋转”（输入 `gamma=15°`）：

- 摄影机位置保持 `(0,0,0)`（基础位置不变），仅 yaw 变化，输出 yaw 达到 3° 上限（3.0°）。
- 与空间环绕模式对比可直接观察到：空间环绕移动摄影机位置并保持锚点投影，原地旋转仅改变朝向。
- 桌面切换序列：orbit（pos≈`(-0.01666, 0, 0.0000277)`）→ 点击切换 → 旧偏移淡出（切换瞬间保位、强度归零、输出按 0.15 s 渐隐）→ rotate（pos `(0,0,0)`，yaw 偏 3°）→ 再切回 orbit（pos≈`(-0.01668, 0, 0.0000278)`）；全过程 `basePose=(0,0,0)/yaw=-180°`、锚点 `(0,0,5)`、漂移 0。记录见 `tools/spatial-tests/c031-mode-and-recenter.json`。
- 桌面点击“回中”：回中后 `pos=(0,0,0)`、yaw=-180°、输出 0、陀螺仪保持开启、基础/锚点/漂移 0。

### 2.4 传感器中断、恢复与静止

桌面模拟（`test_10_portrait.ply`）：

- 停止派发事件约 1.7 s 后：`gyroEnabled=true`、`sensorAvailable=false`、`reason='interrupted'`、`gyroIntensity=0`、`zeroPending=true`；按钮显示“陀螺仪: 中断”，提示“陀螺仪信号中断，已暂停偏移，仍可触控”；重新校准按钮仍显示。
- 中断期间触摸拖动 canvas：基础 yaw -180° → -186.4°（40 px），`mode=gyro`、`gyroEnabled=true`，触控功能保留。
- 持续派发事件、数值完全不变 2.0 s：`interrupted=false`，未误退出陀螺仪模式。
- 恢复事件后：`available=true`、`zeroPending=false`、强度恢复 1，并以当前姿态重新取零（单元测试验证精确时序与控制状态）。
- 后台、横竖屏、权限/不支持/无事件降级由单元测试与 C-03 的桌面降级测试覆盖；本轮未改变其降级行为。
- 横竖屏桌面映射：屏幕角度 90°、`beta=0, gamma=10°` → 摄影机位置 `(0.0183779, 0, 0.0000338)`、yaw -180.210596°、pitch 0°，锚点投影 `(0,0,5)`；恢复竖屏输入 `beta=10°, gamma=10°` → 位置 `(-0.0183778, -0.0069891, 0.0000387)`、yaw -179.7894°、pitch 0.080089°，锚点投影仍 `(0,0,5)`，基础位姿始终 `(0,0,0)/-180°`。
- `beta` 跨 ±180° 边界：单元测试在竖屏与旋转屏幕下均 0.1 s 内最大输出步进 <0.05°（细节见测试源码）；桌面附加脚本仅作辅助观察。

### 2.5 移动端桌面模拟视口

通过 CDP 设备指标 + touch 模拟 + 重新加载真实 viewer 检查，结果保存 `tools/spatial-tests/mobile-viewport-results.json`，截图 `tools/spatial-tests/shots/mobile-*.png`：

| 视口 | 默认状态 | 陀螺仪开启状态 | 按钮最小高度 | 遮挡/越界 | 中文字体 |
|---|---|---|---|---|---|
| 360 × 800 | canvas 360×800，aspect 0.45，纵向 FOV | 8 个按钮自动换行（含重新校准、空间环绕） | 34 px | 无（重叠列表/越界列表为空） | PingFang SC / 微软雅黑 回退，12 px，中文正常 |
| 412 × 915 | canvas 412×915，aspect 0.45027 | 同上 | 34 px | 无 | 同上 |
| 800 × 360 | canvas 800×360，aspect 2.2222，横向 FOV | 控件横向铺排，照片居中，提示文字底部居中 | 34 px | 无（含摇杆、提示、内置信息/设置/全屏按钮） | 同上 |

- 默认模式按钮组：`自动运镜: 开`、`陀螺仪: 关`、`强度: 自然`、`回中`、`隐藏摇杆`、`单指: 旋转`。
- 陀螺仪开启模式按钮组：`自动运镜: 关`、`陀螺仪: 开`、`强度: 自然`、`回中`、`重新校准`、`陀螺: 空间环绕`、`隐藏摇杆`、`单指: 旋转`。
- 提示：竖屏“单指旋转 · 双指缩放/平移 · 摇杆移动”；横屏“单指拖动：旋转 · 双指捏合：缩放 · 双指拖动：平移 · 摇杆：前后左右移动”；开启陀螺仪“陀螺仪已开启：空间环绕模式，以当前姿态为零点”。

### 2.6 空间环绕预览录像

- 文件：`tools/spatial-tests/recordings/portrait-gyro-orbit.webm`
- 大小：4,983,824 bytes；VP9，1264×805；ffmpeg 解码 256 帧，约 9.06 s（约 28 fps，WebM 无 duration 元数据）。
- 录制方式：真实 `test_10_portrait.ply` 桌面 WebGL 渲染，canvas `captureStream(30)` + `MediaRecorder`，无 UI 覆盖层；陀螺仪空间环绕模式（强度显示为自然/增强不影响陀螺仪固定 1%/0.6% 标定），模拟输入以 4 s/8 s 周期摆动。
- 画面证据：`shots/portrait-gyro-orbit.png`、`shots/portrait-gyro-orbit-contact-sheet.png`（4 帧拼图，可见主体与背景相对位移）。

## 3. 未验证 / 限制

- 所有传感器验证为桌面 Chrome + 合成 `DeviceOrientationEvent`，不是 Android WebView/真机传感器结果。
- 真机传感器频率、噪声、磁场/姿态融合、屏幕旋转延迟、WebView 触摸手感、实际帧率与功耗尚未验证。
- 传感器中断/后台切换在桌面使用脚本模拟与单元测试验证精确时序；真机生命周期事件仍需安装 APK 后检查。
- 按授权未安装 APK、未操作手机、未清数据、未修改 `index.js`、未重跑模型推理、未提交/推送 Git。

## 4. 相关文件

- 核心实现：`ML-SHARP/workspace/vendor/ML-Sharp-QNN/app/src/main/assets/viewer/virtual-camera.js`、`controls.js`、`controls.css`
- 路由：`ML-SHARP/workspace/vendor/ML-Sharp-QNN/app/src/main/java/com/sharp/qnn/ui/preview/PlyPreviewServer.kt`（C-03 已完成 `/virtual-camera.js` 白名单）
- 测试：`tools/spatial-tests/camera-controller.test.mjs`、`unit-test-output-c031.txt`、`mobile-viewport-results.json`、`c031-mode-and-recenter.json`
- 构建验证：`C031_BUILD_VALIDATION.md`、`tools/spatial-tests/apk-validation.txt`
- 修改清单：`MODIFIED_FILES.md`
