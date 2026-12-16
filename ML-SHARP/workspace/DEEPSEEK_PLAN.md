# ML-SHARP 安卓本地开发计划书

> **历史版本（2026-11-28）**：最新进展见 `PROGRESS_REPORT_2026-12-15.md`，更新后的计划见 `DEEPSEEK_PLAN_V2_2026-12-15.md`。下文中的旧状态与数据（默认 589,824 顶点、自研 WebGL2 预览等）已过时。

交给 DeepSeek 接续实现。第一目标是在 OPPO Find X9 Ultra 上离线完成一张照片到 3D Gaussian Splatting PLY 的转换，并记录可复现的耗时、内存和稳定性。先复用现有 Android QNN 移植。Windows 上的苹果官方实现用作质量对照。浏览器与局域网服务排到安卓原生验收之后。

## 已有框架和上游版本

| 文件或目录 | 用途 |
| --- | --- |
| `sharp-android.ps1` | 核对 Android 源码版本，获取并校验 APK 和模型，检查 ADB，按指令安装 APK 和复制模型 |
| `android-qnn-assets.json` | 固定 Android 版本 v1.2.1、源提交、APK 和五份 W8A16 DLC 的大小及 SHA-256 |
| `vendor/ML-Sharp-QNN` | 社区 Android 移植及上游锁定的 GaussForge、GaussSimplify 子模块 |
| `sharp-local.ps1` | Windows 官方 PyTorch 参考实现。支持检测、安装、单图预测、日志和运行结果 |
| `upstream-revision.txt` | 固定苹果官方 ML-SHARP 提交 aed6527499ef91cba3b54c18d49a870f25947190 |

Android 移植包括 Kotlin/Compose、JNI、C/C++ 预处理与后处理、QNN HTP 推理和 PLY 导出。W8A16 模型包包括 PE、IE、REST A/B/C 五个 DLC，约 659 MB。首次运行需要在手机上为实际 HTP 编译上下文。移植源码包含 HTP V81 探测和打包路径，上游公开说明给出了 V79 测试记录。Find X9 Ultra 的实际 HTP、运行时兼容性和性能由实机确认。[安卓移植和构建说明](https://github.com/kjckangshifu/ML-Sharp-QNN) · [量化模型说明](https://huggingface.co/kjcpc/ML-Sharp-QNN)

已校验六个 Android 文件和 APK 签名。Find X9 Ultra 真机已通过 USB 验证，型号 PMA110，Android 17，SoC SM8850，ARM64。SHARP QNN v1.2.1 的设备探测报告 HTP V81，运行时初始化成功，五个 W8A16 模型都生成了编译缓存。

同一张苹果示例图在手机已编译缓存下生成成功，应用日志用时 12.133 秒，其中图块编码 2.892 秒、点云生成 1.065 秒、PLY 优化 2.791 秒。运行期间每约 4 秒抽样一次，观测到最高 PSS 为 1,122,617 kB，约 1.07 GiB。该数值是应用进程采样值。此次使用本机 QNN，飞行模式未开启。PLY 与日志放在 `F:\ML-SHARP\outputs\android\benchmarks\2026-11-28-PMA110`。手机导出的 `find-x9-ultra-teaser.ply` 有 589,824 个高斯顶点，文件 33,030,941 字节。验证了文件通过 USB 传输前后的 SHA-256 一致，位置、颜色、透明度、缩放和旋转字段齐全且全部为有限值。

Windows 同一图的示例在 `F:\ML-SHARP\outputs\20261128-220018-0a91157716cc\teaser.ply`，有 1,179,648 个高斯顶点，进程端到端 32.543 秒。两个应用的模型精度、预处理和计时范围不同。正式对照时按相同裁切、焦距和导出设置再测。

Find X9 Ultra 搭载第五代骁龙 8 至尊版。中国版提供 12 GB 和 16 GB 运行内存。Windows 参考环境检测到 RTX 4060 Laptop GPU，显存 8188 MiB，驱动 580.97。安卓移植代码为 GPL-3.0。苹果模型及其衍生权重的许可限定于非商业科学研究及学术开发。应用代码再分发与模型使用分别按各自条款处理。[OPPO 官方参数](https://www.oppo.com/cn/smartphones/series-find-x/find-x9-ultra/specs/) · [Android 代码许可](https://github.com/kjckangshifu/ML-Sharp-QNN/blob/main/LICENSE) · [Apple 模型许可](https://github.com/apple-aiml-research/ml-sharp/blob/main/LICENSE_MODEL)

## 文件和产物

电脑上的交付文件、导出数据和报告放在 F 盘。手机使用系统文件选择器导入照片和 DLC，通过应用导出 PLY，并按需通过 USB 将结果传到电脑。

```text
F:\ML-SHARP\outputs\
  android\
    sharp-qnn-v1.2.1.apk
    models\w8a16\{pe,ie,rest_a,rest_b,rest_c}.dlc
    benchmarks\<日期>\
      <测试编号>.ply
      <测试编号>.log
      benchmark.csv
  <Windows 运行编号>\
    <照片名>.ply
    predict.log
    run.json
```

手机端的模型下载和 HTP 编译缓存应独立计量。重新编译前保存旧日志。后续如要管理模型缓存，用模型版本、DLC 哈希、实际 HTP 和 QNN 版本判断是否可复用。界面展示剩余存储与编译状态，导出时遵循 Android 系统存储权限。

## P0 Find X9 Ultra 原生离线验证

1. 在项目目录运行 `.\sharp-android.ps1 Doctor` 和 `.\sharp-android.ps1 Verify`。用已授权的 USB 调试设备执行 `.\sharp-android.ps1 DeviceInfo`，记录机型、RAM、Android/ColorOS、SoC、ABI、可用存储、空闲内存和热状态。确认包名 `com.sharp.qnn`。
2. 执行 `.\sharp-android.ps1 Install` 安装已核验的 v1.2.1 APK。执行 `.\sharp-android.ps1 StageModels` 将五个 W8A16 DLC 复制到手机下载目录，再在应用「模型」页按槽位导入。关闭可选的 AnyCalib 下载。第一张使用有有效焦距 EXIF 的普通 JPEG。
3. 在飞行模式下运行首次 HTP 编译并保存日志。单独记录编译时间、编译后文件体积、失败槽位和实际 HTP 版本。在同一离线条件下完成选图、推理和导出。把 PLY 与日志复制到 F 盘。
4. 检查 PLY 顶点数、高斯缩放、旋转、透明度和颜色字段，以及位置值是否有限。用 3DGS 查看器打开原件，保存原视角、轻微左移和轻微右移截图。记录实际使用的 QNN HTP 后端和上下文缓存状态。
5. 测一次冷启动、一次已经编译的应用冷启动和至少 5 次连续热推理。覆盖普通手机 JPEG、竖图、缺少 EXIF 的图片和一张带明显前景遮挡的照片。随后用一张高像素或 HEIC 照片检验解码与方向。对不支持、损坏或超大的输入给出可定位的错误。

P0 完成标准是 Find X9 Ultra 在断网条件下生成并导出有效 PLY，同时三张不同照片可重复完成。首轮本机运行和导出文件验证已通过。接下来在飞行模式且 Wi-Fi 关闭时测试，并补齐多图重复记录。报告编译、图像解码、推理、后处理、PLY 写盘和总时长。稳定后期望热推理端到端中位耗时不超过 30 秒。这个时间是暂定体验目标，实际用时以设备数据为准。

**P0 实测结果（2026-11-28，飞行模式 ON、Wi-Fi 关闭、ping 不通）**：4 张不同照片 + 1 次同图重复共 5 轮全部生成并导出 PLY，端到端 12.898 / 13.570 / 14.042 / 15.961 / 17.264 秒，中位 14.042 秒，最慢 17.264 秒，均低于 30 秒目标。阶段耗时显示 Decode 是唯一随原图体积放大的环节（0.95 MB→320 ms、15.9 MB→632 ms、46.2 MB→4502 ms），图块编码稳定 2.7–3.0 秒，QNN 各阶段抖动均小于 150 毫秒。每次输出 589,824 顶点 / 33,030,941 字节 PLY。证据目录为 `F:\ML-SHARP\outputs\android\benchmarks\2026-11-28-PMA110-offline\`（`benchmark.json`、`REPORT.md`、4 个 PLY、`pipeline.log.txt`）。P0 判定通过，转入 P1；P1 首选改进是解码前对大图降采样。

## P1 安卓稳定性和质量对比

| 观察点 | 测试和判断 |
| --- | --- |
| 运行时兼容性 | 捕获 `probeHtpArch`、dsp stub/skel 加载、QNN 版本和 DLC 编译错误，先定位失败环节，再调整 SDK 或模型 |
| 首次编译 | 从无编译缓存到可推理，记录每个 DLC 的时间、增长的文件大小和可用空间 |
| 内存与热状态 | 开始前和运行中用 ADB 采样 `dumpsys meminfo com.sharp.qnn`，用 `dumpsys thermalservice` 记录热状态。优先对比连续运行首尾，并检查系统是否杀进程 |
| 照片预处理 | 逐项核对 EXIF 旋转、焦距和中心裁切。量化对比使用同一内容、相同裁切和相机参数 |
| 质量与坐标 | 用 Windows FP32 的 `.ply` 作对照，核对前后关系、主体边缘、颜色和朝向。任何旋转和视差都要基于统一相机坐标 |
| 故障处理 | 模型缺失、模型不完整、导入中断、低存储、损坏照片、重复点击生成、后台切换和再次启动 |
| 日常使用 | 保持单任务执行。把真实阶段和耗时呈现给用户。提供导出、重试和清理模型或单次结果的入口 |

记录每次实际设备、系统、内存配置、APK 版本、DLC 哈希或版本、输入像素、EXIF、HTP、负载、峰值内存、冷暖状态、各阶段耗时、输出大小和错误信息。PSS 是采样口径，在表格中注明采样频率和未观测指标。应用自定义修改放在独立分支，保留干净的发布源码用于对照。

真机发现 v1.2.1 的一键编译结果把字符串传给整数格式占位符，触发 `IllegalFormatConversionException`。逐项编译可以绕过。已有 [中英文提示补丁](patches/sharp-qnn-compile-result-format.patch)，已核对可应用到固定提交，构建和验证安排在 P1。后续用 Android 系统文件选择器实现用户指定 PLY 目标，减少当前导出流程对「管理所有文件」的依赖。

依赖需按实际构建记录固定。Android 上游声明了 SDK 35、NDK 29.0.14206865、CMake 3.22.1、QNN SDK 2.48.0 和 Java 17 编译目标。本机检测到 SDK 36/37、NDK 28.2 和 Java 25。优先用已有的已校验发布 APK 完成 P0，自行构建前补全上游要求的版本并验证 Gradle、AGP 与实际 JDK 的组合。自编 APK 用于记录细分计时、修复设备问题和改善输出流程。[Android 项目构建说明](https://github.com/kjckangshifu/ML-Sharp-QNN#build)

如果 HTP 确定无法工作，保留精确报错，检查 V81 对应库是否存在以及 Qualcomm 运行时是否允许加载。仅在确认现有 QNN 路径受阻后试其他原生后端或分辨率。每次只改变一个变量，确保可定位质量和性能变化。

**P1 进展（2026-11-28 深夜，v1.2.2 自编 APK）**：已在源码级重建并实机跑通，不再依赖 QNN SDK 与 NDK——从官方 APK 抽出 22 个 `.so` 与 6 个 skel 放进 `app/src/main/jniLibs`、`app/src/main/assets`，`app/build.gradle.kts` 去掉 `qnn.sdk.dir` 校验、`ndkVersion`、`externalNativeBuild` 与两个拷贝任务，改为 `compileSdk = 36` + `versionCode 3` / `versionName "1.2.2"`。工具链是本机 Gradle 8.14.3 + Temurin JDK 21；因为项目路径含中文会让 AGP 直接拒绝构建，用 junction `F:\ML-SHARP\repo\ML-Sharp-QNN` 指向源码目录再构建。产物 `F:\ML-SHARP\outputs\android\sharp-qnn-v1.2.2-debug.apk`（132,210,345 字节）。三处修复：`AndroidManifest.xml` 的 `uses-native-library` 改为 `required="false"`（非高通设备可安装，vivo V2309A 已实测可装可开）；`models_compile_all_done` 的中英文案改为 `%1$s/%2$s`（修一键编译崩溃）；新增 App 内 3D 预览。安装时因签名与原官方包不同，需先全量卸载再装，模型可从 `/sdcard/Download/SHARP-ModelBackup` 恢复（`adb cp` 的文件要 `chmod 644`，App 才读得到）。实机复跑一次：`Pipeline done, total 13041ms`，PLY 33,030,941 字节。证据在 `benchmarks\2026-11-28-PMA110-offline\evidence-v1.2.2\`。仍待做：大图解码前降采样、非高通设备的友好提示、一键编译字符串修复的端到端实机验证。

**App 内预览器（v1.2.2 已落地）**：不做原生 OpenGL，而是把自研 WebGL2 3DGS 渲染器（`app/src/main/assets/viewer/{index.html,splat.js}`）放进 WebView，由 `PlyPreviewServer` 用 `ServerSocket` 在 127.0.0.1 随机端口提供 `/index.html`、`/splat.js`、`/scene.ply`（64KB 分块流式、`Cache-Control: no-store`），`PlyPreviewDialog` 全屏显示。入口在主页「导出结果」卡片的「预览 3D」按钮（有 `cache/sharp_work/output.ply` 即可用，App 重启后仍可预览）。交互：单指拖动旋转、双指缩放/平移、重置视角、画质三档；HUD 显示顶点数、距离、排序毫秒与 fps。589,824 splat 在 Find X9 Ultra 上 60–90 fps，排序约 13–50 ms。相机按 SHARP PLY 的 OpenCV 约定（x 右、y 下、z 前、相机在原点，`intrinsic` 为 `[5840,0,3504, 0,5840,2336, 0,0,1]`），初始视角放回拍摄点，渲染结果与原照片一致。已确认可对齐的参考实现是 Hugging Face Space `notaneimu/ml-sharp-3d-viewer`（同一份 PLY 交给 PlayCanvas SuperSplat，按 35mm 焦距算 63.4° FOV），我们没换引擎、只对齐相机约定。

## P2 手机预览和浏览器交付

安卓本地生成验收后，先评估在应用里加载 PLY 或压缩格式的原生查看器，支持触摸拖动和重置。视角保持在原拍摄位置附近。记录首帧时间、连续帧率、内存和包体增长。后续有跨设备分享需求时再加局域网浏览器查看，覆盖安卓 Chrome 和 iPhone Safari。网页版需要核对 Android 产物坐标，原始 PLY 保留为下载项，预览可使用从原件转换出的压缩副本。手机浏览器端的模型推理另立验证项。

**P2 进展（2026-11-28）**：App 内查看器已实现并验收（见 P1 段），589,824 splat 稳定 60–90 fps。同一份渲染器也已作为网页版跑通：`F:\ML-SHARP\outputs\android\benchmarks\2026-11-28-PMA110-offline\viewer\`（`index.html`、`splat.js`、`serve.py`），经 `adb reverse tcp:8787 tcp:8787` 在手机 Edge 打开 `http://127.0.0.1:8787/viewer/?file=p0-a.ply` 正常显示。局域网浏览器交付还需要把 `serve.py` 的绑定地址改到局域网并考虑访问边界；vivo 那台没有高通 HTP，要出结果只能走「电脑算力 + 浏览器」这条路。

## DeepSeek 的交付顺序

> 先做 P0 真机验证。阅读 README、sharp-android.ps1 和 android-qnn-assets.json，检查现成包后就在 Find X9 Ultra 上验证离线编译、生成、导出。提交设备信息、F 盘文件路径、最小复现命令、截图和计时。ADB 若无授权设备，就报告该阻塞并完成可离线检查的包和日志工具。随后做 P1，优先修复影响本机稳定工作的错误。浏览器和跨设备分享安排在 P2。根据实际证据给出下一步，不预报手机跑分。
