# NRK Spatial C-01～C-03.1 自动化与桌面测试结果

- 日期：2026-12-17
- 环境：Windows，Node.js，桌面 Chrome（ego-browser，视口 1264×805，dpr=1；移动端模拟见第 6 节）
- 说明：浏览器阶段使用 `desktop_server.mjs` 复刻 `PlyPreviewServer.kt` 的资源白名单与 `buildSettings`，加载真实 PLY 与真实 viewer/WebGL 渲染。**以下均为桌面模拟/桌面渲染结果，不代表 Android 真机。**
- 版本说明：第 1～5 节保留 C-01～C-03 结果；第 6 节为 C-03.1 空间环绕、传感器可靠性、移动端视口、录像与 APK 构建验证的完整补充结果。

## 1. 单元测试

命令：

```powershell
node --test G:\NRK-Spatial\tools\spatial-tests\camera-controller.test.mjs
```

结果：**tests 13, pass 13, fail 0**（约 108–116 ms）。完整原始输出：`unit-test-output.txt`。

用例：

1. auto motion: default on, ramp-in, continuous, 6 s closed round trip
2. auto motion: initial anchor and base pose do not drift over 10 minutes
3. touch takeover is immediate (brief fade), suppresses auto, resumes around new base after 1.5 s without jumps
4. joystick takeover works while auto is on and auto resumes after release
5. manual gestures: rotation, pitch clamp, panning and zoom preserve focus point
6. recenter returns exactly to initial pose and restarts auto after the delay
7. gyro: zero at current attitude, deadzone, low-pass, limits and ±3° camera offset
8. gyro: screen orientation mapping and zero recalibration across portrait/landscape
9. gyro: background pause, resume re-zero, recalibration and touch fallback
10. mode arbitration: auto and gyro never move the camera simultaneously
11. auto amplitude calibration solves actual projected parallax for 0.5% / 1% / 1.5% targets
12. 30 / 60 / 120 Hz update rates produce consistent auto motion and gyro response
13. FOV updates propagate into the controller base pose

## 2. 刷新率一致性（`rate-summary.txt`）

自动运镜 6 s（单元场景，full period → 回到初始点）：

| Hz | yaw | pitch | position | clock | intensity |
|---|---|---|---|---|---|
| 30 | 180° | 0° | (0,0,0) | 5.99999999999999 s | 1 |
| 60 | 180° | 0° | (0,0,0) | 5.99999999999998 s | 1 |
| 120 | 180° | 0° | (0,0,0) | 6.00000000000009 s | 1 |

陀螺仪 1.5 s（gamma=10° 输入）：

| Hz | yaw | pitch |
|---|---|---|
| 30 | 1.983050832825492° | 0° |
| 60 | 1.983050832825492° | 0° |
| 120 | 1.9830508328254925° | 0° |

## 3. 桌面浏览器真 PLY 验证

### 3.1 样本与视差校准

| PLY | 自然档幅度 | 目标 | 实测视差 | 可见采样 | 来源 |
|---|---|---|---|---|---|
| test_10_portrait.ply | 0.3199968° | 1.0% | 0.9999989% | 4096/4096 | ply |
| test_02_macro.ply | 0.4290705° | 1.0% | 1.0000018% | 4096/4096 | ply |
| 06_architecture_blue_sky.ply | 3.5550814° | 1.0% | 1.0000005% | 1962/4096 | ply |

人像 PLY 三档（浏览器点击切换，等待 1.5 s 稳定）：

| 预设 | 目标 | 幅度 | 实测视差 | clamped |
|---|---|---|---|---|
| 轻微 | 0.5% | 0.1600142° | 0.004999933 | false |
| 自然 | 1.0% | 0.3199968° | 0.009999989 | false |
| 增强 | 1.5% | 0.4799051° | 0.015000051 | false |

### 3.2 自动运镜与人像 PLY（test_10_portrait.ply）

- 连续性（6.47 s，450 帧）：最大 theta 步长 0.0198226°，平均步长 0.0031968°；theta 范围 [-0.3199961°, +0.3199963°]；最大 pose yaw 步长 0.0198226°。
- 闭合（5 组 6 s 间隔）：最大闭合误差 0.0071901°；轨道一致性 86 帧最大偏差 0°。
- 基础位姿/锚点漂移：0 / 0 / 0。
- 触控接管：基础 yaw -180° → -186.4°（40 px）；交互期间 autoIntensity=0、theta=0；释放后 1.506 s 恢复 >0.01，2.413 s 恢复 >0.999；基础位姿无跳变。
- 摇杆：按住前推 0.5 s，基础 z +1.125332；交互期间自动强度 0；释放后 1.509 s 恢复。
- 滚轮：距离 5 → 3.704091；双指：5 → 3.333333；结束后 1.509 s 自动恢复。
- UI：自动运镜开关、陀螺仪开关、强度循环、单指旋转/平移切换、摇杆显隐均正常；校准按钮仅在陀螺仪开启时显示。

### 3.3 陀螺仪模拟（test_10_portrait.ply）

- 零位输出 yaw/pitch = 0；gamma=0.15° 被死区抑制（滤波 0.14984°，输出 0）。
- gamma=10°：输出 yaw 1.982993°（理论 1.983051°），pitch 0；gamma=30°：yaw 夹到 3.000°。
- 重新校准：输出 1.983546° → 0；0.15 s 淡出，最大每帧步进 0.242°（~143 fps）。
- 回中：基础 yaw -186.4° → -180°，漂移全 0。
- 屏幕角度 90°：gamma=10° 映射为 pitch 输出 1.982977°；基础位姿不变。
- 后台：冻结当前姿态；恢复后重新取零，旧偏移按 0.15 s 淡出，新姿态输出 0。
- 降级：`unsupported`（无 DeviceOrientationEvent）与 `no-events`（1.8 s 无事件）均关闭陀螺仪、保留触控与自动运镜；触控拖动正常（-2.4° / -3.2°）。
- 模式切换：自动 ↔ 陀螺仪互斥，无同时非零偏移帧。

### 3.4 桌面渲染性能

| PLY | 时长 | 帧数 | 平均 fps | dt 均值 | P95 | P99 | max | >25 ms | >33 ms | >50 ms |
|---|---|---|---|---|---|---|---|---|---|---|
| test_10_portrait.ply | 6.007 s | 546 | 90.9 | 10.999 ms | 30.3 ms | 42.4 ms | 48.5 ms | 35 | 16 | 0 |
| test_02_macro.ply | 3.003 s | 367 | 122.2 | 8.239 ms | 18.1 ms | 18.3 ms | 24 ms | 0 | 0 | 0 |

## 4. 证据文件

- 界面截图：`shots/portrait-v3-ui.png`、`shots/macro-ui.png`、`shots/architecture-ui.png`、`shots/portrait-before.png`
- 录制：`recordings/portrait-auto-strong.webm`（增强档自动运镜，画布录制 12.1 s，无 UI 覆盖层）
- 帧拼图：`shots/portrait-auto-contact-sheet.png`
- 原始/汇总数据：`unit-test-output.txt`、`rate-summary.txt`
- 桌面复刻服务器：`desktop_server.mjs`；单元测试：`camera-controller.test.mjs`

## 5. 未验证项（C-01～C-03 阶段记录）

- Android APK 安装与真机验证（按授权未执行）。
- 真机陀螺仪传感器噪声/频率、WebView 触摸手感、真机帧率与功耗。
- 该阶段的 `PlyPreviewServer.kt` `/virtual-camera.js` 路由只经过桌面等价服务器 + 代码审阅；该路由已在 C-03.1 阶段随 APK 编译成功（见第 6.7 节），但真机运行仍未验证。

---

## 6. C-03.1 空间视差与可靠性验证（2026-12-17 补充）

### 6.1 单元测试：21/21 通过

```powershell
node --check G:\NRK-Spatial\ML-SHARP\workspace\vendor\ML-Sharp-QNN\app\src\main\assets\viewer\virtual-camera.js
node --check G:\NRK-Spatial\ML-SHARP\workspace\vendor\ML-Sharp-QNN\app\src\main\assets\viewer\controls.js
node --test G:\NRK-Spatial\tools\spatial-tests\camera-controller.test.mjs
```

结果：**tests 21, pass 21, fail 0**（约 194–216 ms）。完整原始输出：`unit-test-output-c031.txt`。原有 13 项全部继续通过，新增 8 项：

14. `gyro C-03.1: default orbit mode moves camera around anchor, keeps projection stable and preserves manual base` — 默认空间环绕移动摄影机位置、锚点投影稳定、保留手动调整后的基础位姿。
15. `gyro C-03.1: orbit produces real near/far relative parallax for 1% horizontal and 0.6% vertical targets` — 前景/背景真实相对视差达到 1%（水平）与 0.6%（垂直）目标。
16. `gyro C-03.1: horizontal/vertical limits, safety clamp precedence and achieved parallax recording` — 水平/垂直限幅、±3° 安全上限优先于视差目标、记录实际达到视差。
17. `gyro C-03.1: sensor interruption fades out, keeps mode/touch, stationary samples stay active, recovery re-zeroes` — 中断淡出、保持模式与触控、静止事件不误退出、恢复后重取零点。
18. `gyro C-03.1: beta ±180 boundary crossing stays continuous (portrait and rotated screen)` — 竖屏与旋转屏幕下 beta 跨越 ±180° 连续无跳变（0.1 s 内最大步进 <0.05°）。
19. `gyro C-03.1: orbit <-> rotate mode switching is continuous and keeps base pose/anchor` — 空间环绕↔原地旋转连续切换，基础位姿与锚点不变。
20. `gyro C-03.1: 60 s orbit run has no cumulative drift and returns exactly to base at zero tilt` — 60 s 空间环绕无累计漂移，零倾斜精确回到基础位姿。
21. `gyro C-03.1: 30 / 60 / 120 Hz produce consistent orbit position and angle` — 30/60/120 Hz 下空间环绕位置与角度一致。

### 6.2 桌面真实 PLY：空间环绕效果（test_10_portrait.ply）

桌面模拟 `DeviceOrientationEvent`，视距 5 m，基础/初始位姿 `(0,0,0)`、yaw -180°、pitch 0°：

| 项目 | 结果 |
|---|---|
| 零姿态 | pos `(0,0,0)`、yaw -180°；锚点 `(0,0,5)`；投影 `(u=0,v=0,depth=5)` |
| 倾斜 `beta=15°, gamma=15°`（约 1 s，43 样本） | 摄影机位置最大偏移 **0.029876 m**；输出 yaw **0.319997°**、pitch **0.121695°**；基础位姿保持 `(0,0,0)/-180°` |
| 锚点投影稳定性 | 全程保持中心 `(u≈0,v≈0)`，最大投影误差 **3.78e-18** |
| 陀螺仪空间标定（复用 PLY 样本） | 水平幅度 **0.31999826°**，实测视差 **0.010000034**（目标 1%，未限幅）；垂直幅度 **0.12169504°**，实测视差 **0.005999981**（目标 0.6%，未限幅）；来源 `ply`；`clamped=false` |
| 回到零输入 | 位置回到 `(0,0,0)`、yaw -180°，基础/锚点/位置漂移均 0 |

位置偏移 `0.029876 m` 与视距 5 m、合成角度 `sqrt(0.319997²+0.121695²)≈0.3423°` 的环绕弧长一致。

原地旋转对照模式（桌面点击“陀螺: 原地旋转”，`gamma=15°`）：位置保持 `(0,0,0)`，仅 yaw 输出达到 3° 上限；模式切换先 0.15 s 淡出再切入，无瞬时跳变；切回空间环绕后位置再次偏移 `(-0.01668, 0, 0.0000278)` 量级；全过程基础位姿、锚点、漂移 0。桌面数据 `c031-mode-and-recenter.json`。

回中（陀螺仪开启状态点击“回中”）：`pos=(0,0,0)`、yaw=-180°、输出 0、陀螺仪保持开启、漂移全 0。

### 6.3 传感器可靠性（桌面模拟）

- **运行中断**：停止派发事件约 1.7 s 后 `reason=interrupted`、`gyroAvailable=false`、`gyroEnabled=true`、强度 0、`zeroPending=true`；按钮“陀螺仪: 中断”，提示“陀螺仪信号中断，已暂停偏移，仍可触控”，重新校准按钮仍显示。
- **中断期间触控**：触摸拖动 canvas 使基础 yaw -180° → -186.4°（40 px），触控/平移正常，模式仍为 gyro。
- **静止不误退出**：持续同值事件 2.0 s，`interrupted=false`。
- **恢复**：有效事件到达后 `available=true`、`zeroPending=false`、强度恢复到 1，并以当前姿态重新取零（精确时序由单元测试第 17 项验证）。
- **横竖屏映射**：屏幕角度 90°、`beta=0,gamma=10°` → 位置 `(0.0183779,0,0.0000338)`、yaw -180.210596°、pitch 0°，锚点投影 `(0,0,5)`；恢复竖屏 `beta=10°,gamma=10°` → 位置 `(-0.0183778,-0.0069891,0.0000387)`、yaw -179.7894°、pitch 0.080089°、锚点投影 `(0,0,5)`；基础始终 `(0,0,0)/-180°`。
- **后台/方向/边界/降级**：由单元测试第 17、18 项及 C-03 已有后台/不可用降级测试覆盖；本轮未改变降级路径。桌面补充脚本仅作辅助观察。

### 6.4 移动端桌面模拟视口

结果文件：`mobile-viewport-results.json`；截图：`shots/mobile-360x800.png`、`mobile-360x800-gyro.png`、`mobile-412x915.png`、`mobile-412x915-gyro.png`、`mobile-800x360.png`、`mobile-800x360-gyro.png`。

| 视口 | 默认/陀螺仪按钮 | 最小高度 | 重叠 | 越界 | 中文字体与提示 |
|---|---|---:|---|---|---|
| 360×800 | 6 / 8 个按钮自动换行 | 34 px | 无 | 无 | PingFang SC / 微软雅黑 回退，12 px；提示居中未遮挡 |
| 412×915 | 6 / 8 个按钮自动换行 | 34 px | 无 | 无 | 同上 |
| 800×360 | 6 / 8 个按钮横向铺排 | 34 px | 无 | 无 | 同上；横向 FOV aspect 2.2222 |

重叠检查覆盖按钮、摇杆/摇杆球、提示文字与内置信息/设置/全屏按钮；越界检查视口边界。触控模拟使用 CDP touch 事件（按钮可点击），真机触控手感仍未验证。

### 6.5 自动运镜与刷新率（C-03.1 回归）

- 原 13 项中的自动运镜 6 s 闭合、10 分钟无漂移、触控/摇杆接管恢复、视差三档、30/60/120 Hz 一致性、FOV 更新全部通过。
- 新版单元测试第 21 项确认空间环绕在 30/60/120 Hz 下位置与角度一致（`unit-test-output-c031.txt`）。

### 6.6 空间环绕预览录像

- `recordings/portrait-gyro-orbit.webm`：4,983,824 bytes，VP9 1264×805，ffmpeg 解码 256 帧约 9.06 s（约 28 fps，WebM 无 duration 元数据），真实人像 PLY 桌面 WebGL 渲染，canvas 无 UI 录制。
- 画面截图：`shots/portrait-gyro-orbit.png`；四帧拼图：`shots/portrait-gyro-orbit-contact-sheet.png`。

### 6.7 APK 构建验证（摘要，完整见 `C031_BUILD_VALIDATION.md`）

- 构建成功：`powershell.exe -NoProfile -ExecutionPolicy Bypass -File 'G:\NRK-Spatial\ML-SHARP\workspace\sharp-android-build.ps1'`（未带 `-Install`）。
- APK：`ML-SHARP\outputs\local-builds\sharp-20261217-125428072.apk`；**147,881,684 bytes**；SHA-256 `20A016EB71A51CBA4F59CD8E6110E96136CA9BF9455D3A362B30614697D36A08`。
- 包名 `com.sharp.qnn`，versionCode 3 / versionName 1.2.2，minSdk 31 / targetSdk 35 / compileSdk 36，ABI arm64-v8a。
- 签名：Debug 证书 `C=US, O=Android, CN=Android Debug`，APK Signature Scheme v2 验签通过；证书 SHA-256 `c8f64545e563a60fa19d1e210eb42613107dcea14eb651f138a3dd54af68987d`。
- 原生库：`lib/arm64-v8a` 24 个（QNN HTP/System/DLC/Stub、onnxruntime、ort_bridge、omp、sharp_qnn 等）。
- 查看器资源：APK `assets/viewer/` 含 `virtual-camera.js`（42,600 bytes，SHA-256 `7F6468…504888`），与源码一致；`controls.js`、`controls.css`、`index.js`、`index.html` 哈希全部与源目录一致。
- 原始校验日志：`apk-validation.txt`；解压对照目录：`apk-extract/`。

### 6.8 C-03.1 证据文件

- `unit-test-output-c031.txt`、`camera-controller.test.mjs`、`rate-summary.txt`
- `mobile-viewport-results.json`、`c031-mode-and-recenter.json`
- `recordings/portrait-gyro-orbit.webm`、`shots/portrait-gyro-orbit.png`、`shots/portrait-gyro-orbit-contact-sheet.png`、`shots/mobile-*.png`
- `apk-validation.txt`、`apk-extract/`、`C031_GYRO_PARALLAX_REPORT.md`、`C031_BUILD_VALIDATION.md`

### 6.9 C-03.1 未验证项

- Android 真机：APK 未安装、未运行；真实陀螺仪传感器/WebView 事件频率与噪声、横竖屏切换延迟、后台前台生命周期、触控手感、帧率/功耗、QNN 推理均未在真机验证。
- 桌面传感器为合成 `DeviceOrientationEvent`；桌面视口为 Chrome 设备模拟而非真实移动浏览器。
- Debug 签名仅用于本地验证；不用于发布。
