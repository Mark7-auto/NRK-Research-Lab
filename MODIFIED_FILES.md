# NRK Spatial C-01～C-03.1 修改文件清单

- 更新日期：2026-12-17
- Git 状态：修改与新增均未提交、未推送；未安装 APK、未卸载应用、未操作手机、未清数据。
- `git status` 中预先存在的未跟踪文件 `DEEPSEEK_HANDOFF_AUDIT_2026-12-17.md` 未被本次工作修改。

## 修改的跟踪文件（3 个，C-01～C-03 起累计）

| 文件 | 变更概要 |
|---|---|
| `ML-SHARP/workspace/vendor/ML-Sharp-QNN/app/src/main/assets/viewer/controls.js` | 接入 `VirtualCamera`；在摇杆未激活时仍更新自动运镜；统一接管触摸/滚轮/摇杆/双指手势；自动运镜/陀螺仪/强度/回中/重新校准/陀螺仪模式按钮与状态；PLY 采样流式加载与视差校准；**C-03.1：** 传感器运行中断 watchdog（1.5 s/400 ms）、恢复重取零提示、中断状态文案与降级、陀螺仪模式切换、移动端提示与按钮布局适配、中文提示完善。 |
| `ML-SHARP/workspace/vendor/ML-Sharp-QNN/app/src/main/assets/viewer/controls.css` | 按钮横向流式排列、响应式换行与最小 34 px 触控高度、字体继承中文字体、`.nrk-on` / `.nrk-unavailable` / `.nrk-gyro-off` / 陀螺模式按钮显隐与紧凑布局（360/412/800 视口无遮挡）。 |
| `ML-SHARP/workspace/vendor/ML-Sharp-QNN/app/src/main/java/com/sharp/qnn/ui/preview/PlyPreviewServer.kt` | 静态资源白名单增加 `/virtual-camera.js`（5 行），供 `controls.js` 模块导入；C-03.1 未再修改，已随 APK 编译。 |

## 新增的应用资产（1 个）

| 文件 | 说明 |
|---|---|
| `ML-SHARP/workspace/vendor/ML-Sharp-QNN/app/src/main/assets/viewer/virtual-camera.js` | 新模块（未跟踪，42,600 bytes）：统一虚拟摄影机、自动运镜、视差校准、陀螺仪滤波/映射/限幅/回中/仲裁、**C-03.1：** 锚点空间环绕 `orbitPoseAroundAnchor`、水平 1% / 垂直 0.6% 视差标定与 ±3° 安全上限优先、原地旋转对照模式、姿态跨 ±180° 解缠绕、传感器中断/恢复/后台/方向重取零、状态查询；可在 Node 与 WebView 中运行。 |

## 新增测试、证据与校验工具（不属于应用打包资产）

`tools/spatial-tests/`：

- `camera-controller.test.mjs` — 21 个 `node:test` 单元测试（原 13 + C-03.1 新增 8）
- `desktop_server.mjs` — 桌面复刻 `PlyPreviewServer.kt` 的本地服务器（验证用）
- `unit-test-output.txt` — C-01～C-03 单测原始输出（13/13 pass，历史留样）
- `unit-test-output-c031.txt` — C-03.1 单测原始输出（21/21 pass，UTF-8）
- `rate-summary.txt` — 30/60/120 Hz 自动运镜/陀螺仪一致性数据
- `c031-mode-and-recenter.json` — C-03.1 桌面陀螺仪空间环绕/原地旋转/回中实测数据
- `mobile-viewport-results.json` — 360×800、412×915、800×360 视口布局与触控检查结果
- `apk-validation.txt` — APK badging、apksigner、原生库、assets 列表与哈希对照日志
- `apk-extract/` — 从 APK 解出的校验文件（验证用）
- `TEST_RESULTS.md` — 自动化/桌面测试汇总（含第 6 节 C-03.1 完整结果）
- `shots/portrait-before.png`、`shots/portrait-v3-ui.png`、`shots/macro-ui.png`、`shots/architecture-ui.png`、`shots/portrait-auto-contact-sheet.png` — C-01～C-03 真实 PLY 桌面渲染截图/拼图
- `shots/mobile-360x800.png`、`shots/mobile-360x800-gyro.png`、`shots/mobile-412x915.png`、`shots/mobile-412x915-gyro.png`、`shots/mobile-800x360.png`、`shots/mobile-800x360-gyro.png` — C-03.1 移动视口截图
- `shots/portrait-gyro-orbit.png`、`shots/portrait-gyro-orbit-contact-sheet.png` — C-03.1 空间环绕画面与四帧拼图
- `recordings/portrait-auto-strong.webm` — C-02 增强档自动运镜画布录制（12.1 s，WebM/VP9）
- `recordings/portrait-gyro-orbit.webm` — C-03.1 陀螺仪空间环绕画布录制（4,983,824 bytes，VP9 1264×805，约 9.06 s）

## APK 构建产物（输出目录，不属于源码修改）

| 文件 | 说明 |
|---|---|
| `ML-SHARP/outputs/local-builds/sharp-20261217-125428072.apk` | C-03.1 Debug APK；147,881,684 bytes；SHA-256 `20A016EB71A51CBA4F59CD8E6110E96136CA9BF9455D3A362B30614697D36A08`；包名 `com.sharp.qnn`，versionCode 3 / versionName 1.2.2；未安装。输出目录此前不存在，未覆盖历史留样。 |

## 报告文件（仓库根目录，新增）

- `C01_CAMERA_CONTROLLER_REPORT.md`
- `C02_AUTO_MOTION_REPORT.md`
- `C03_GYROSCOPE_REPORT.md`
- `C031_GYRO_PARALLAX_REPORT.md`
- `C031_BUILD_VALIDATION.md`
- `MODIFIED_FILES.md`（本文件）

## 明确未修改

- `ML-SHARP/workspace/vendor/ML-Sharp-QNN/app/src/main/assets/viewer/index.js`
- `PlyPreviewDialog.kt`
- `AndroidManifest.xml`、`app/build.gradle.kts`（包名、版本、SDK 与权限保持原样）
- ML-SHARP 模型推理流程与原生库
- `ResearchLab/` 历史实验数据与结果
- 未安装/卸载 APK、未操作手机、未清除应用数据、未重跑模型推理、未提交或推送 Git。
