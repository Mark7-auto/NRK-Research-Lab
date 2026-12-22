# C-04Q · Android 飞行预览 1.3.0-preview

交付 [本地调试 APK](../../ML-SHARP/outputs/local-builds/sharp-20261221-214923380.apk)，com.sharp.qnn，versionCode 4，147898608 字节。SHA-256 为 C8A839E67CDFA1C493FBECB000ED4216BB6F8554BD3B2CB468C32E9EED3C8278。v2 验签通过，证书摘要与本地 sharp-20261217-140830616.apk 相同。已校验压缩包完整性，五份查看器资源与源码逐字节一致。未检查设备上实际安装包，未安装或操作手机。构建日志有 SDK XML 版本警告，构建成功。

## 快速体验

预览中显示工具栏，待场景采样完成后，点“路线 · 环绕”依次进入推进、低飞、升起、环绕。小河建议低飞配自然强度。单指上下滑动或捏合进退，横向微调，摇杆同样可用。停止操作 1.5 秒后自动恢复，关闭自动运镜可手动定格。回中返回初始视角。开启陀螺仪会退出飞行。飞行与环绕切换时回到初始构图，飞行路线之间切换保留进度。仅预览，无视频导出。

从现有 4096 个采样点估算初始视锥内的近景距离，取 P05 与 1.3 × P01 中较小者。有效点不足 32 时保留环绕。轻微、自然、增强最大前进距离分别取 23%、40%、58%。往返周期约 10 秒，保持焦距。深度仅限幅，未检测地面或做碰撞避让。特殊场景仍可能出现拉伸和空洞。

## 复核

- 改动位于 ML-SHARP/workspace/vendor/ML-Sharp-QNN/app 下的 build.gradle.kts 与 src/main/assets/viewer 下 controls.js、controls.css、virtual-camera.js。保留工作区原有 HEIF 及收起工具栏等修改。before 目录是本轮动手前的文件副本。开发过程用的 apply.py / ui.py 依赖旧快照，勿用于覆盖当前源码。
- 工程根目录运行 node --test tools/spatial-tests/camera-controller.test.mjs experiments/C04Q/flight.test.mjs。原 21 项与新增 6 项通过。node experiments/C04Q/scripts/browser.mjs 使用临时回环服务和桌面 Chrome。四份真实 PLY 均读到 4096 点，近景估计为小河 17.24、台灯 0.375、建筑 19.40、人像 1.72。小河额外测试自动推进、注入触摸、暂停、回中、路线切换及三种窗口边界。见 data、figures。未验证真机 WebView 性能、传感器或设备兼容性。
- 使用 ML-SHARP/workspace/sharp-android-build.ps1 构建，不带安装选项。

## 仅 PC 的补偿实验

同一批模型在 576×768 下比较直线推进的中心、自然、增强三个位置，按 360×800 窗口标定近景尺度。先用增强终点的黑底和品红底渲染识别透底，再反投影到源图，按局部深度变化和亮度筛选，附加小范围后层高斯点。未按照片手画区域。增强终点参与选区，结果是同轨迹拟合，不能外推到新视角。需本地既有 SHARP 网格布局。仅此实验生成四份模型副本，未打入 APK。

|样本|自然档明显透底像素 前→后|增强档 前→后|增强时原已覆盖区变化超过 8 色阶的像素|
|---|---:|---:|---:|
|小河|25→14|423→75|1357|
|台灯|48→13|41→0|0|
|建筑|828→784|1660→1433|725|
|人像|219→219|21→3|47|

透底阈值为全帧蓝通道背景差大于 25%，已覆盖阈值为小于 2%。变化不一定是误补，但范围不可忽略。仅测试静态位置，暂无证据证明全程稳定。C04P 小河专版和本轮轨迹、分辨率及分母不同，不直接比较。复测顺序为 scripts/browser.mjs、scripts/probe.mjs、underlay.py、scripts/probe.mjs B、underlay.py check。结果见 data/compensation.json 和 figures/*_check.png。
