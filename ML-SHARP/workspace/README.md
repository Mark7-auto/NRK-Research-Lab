# ML-SHARP 安卓本地框架

> **2026-12-15 更新**：最新进展见 `PROGRESS_REPORT_2026-12-15.md`，下一阶段计划见 `DEEPSEEK_PLAN_V2_2026-12-15.md`。当前默认输出为 1,179,648 顶点 / 66,061,086 B（PLY 优化默认关闭）；预览已升级为 SuperSplat Viewer + 自定义触控；天玑 9300 可用 ONNX Runtime CPU 兼容模式。下文中旧版自研预览与 589,824 顶点等描述尚未同步更新。

项目优先在 OPPO Find X9 Ultra 上用现有 SHARP QNN 移植离线生成 3D Gaussian Splatting `.ply`。Windows 端调用苹果官方 ML-SHARP 作对照，浏览器预览放在安卓实测之后。

## 安卓离线包

从项目目录用 PowerShell 7.2 或更高版本执行。

```powershell
.\sharp-android.ps1 Doctor
.\sharp-android.ps1 Prepare
.\sharp-android.ps1 Verify
.\sharp-android.ps1 DeviceInfo
```

`Prepare` 从原发布者获取固定版本的 APK 与五个 W8A16 模型，校验每个文件的大小和 SHA-256，放入 `F:\ML-SHARP\outputs\android`。`DeviceInfo` 需要一台通过 USB 调试授权的安卓手机。确认设备后执行 `.\sharp-android.ps1 Install` 安装已校验的 APK，再执行 `.\sharp-android.ps1 StageModels` 将模型复制到手机的 `Download/SHARP-QNN-v1.2.1/w8a16`。

通过应用「模型」页按槽位导入五个 DLC。首次由手机编译 HTP 缓存，再选一张带焦距 EXIF 的 JPEG 生成和导出。可用飞行模式确认整套生成流程离线工作。导出的 PLY 和日志可复制回 `F:\ML-SHARP\outputs\android\benchmarks`。安卓 APK 是社区移植版本，发布者使用 Android 调试证书签名。实机性能以 Find X9 Ultra 测试为准。[Android 移植和 APK 发布](https://github.com/kjckangshifu/ML-Sharp-QNN/releases/tag/v1.2.1) · [模型包](https://huggingface.co/kjcpc/ML-Sharp-QNN)

v1.2.1 的「一键编译」在显示结果时可能因数值格式错误退出。已发布 APK 上用每个模型卡片里的「编译」分别完成。后续自行构建可应用 [编译提示修复补丁](patches/sharp-qnn-compile-result-format.patch)。如果通过 ADB 直接放入应用目录，先让应用启动并创建目录，再保证该应用可以读取 DLC。手机能列出文件名仍可能在打开文件时遇到权限错误。

在另一台电脑恢复相同的源码和子模块时，可运行以下命令，再用 `Doctor` 确认提交。

```powershell
git clone --branch v1.2.1 --recurse-submodules https://github.com/kjckangshifu/ML-Sharp-QNN.git vendor/ML-Sharp-QNN
.\sharp-android.ps1 Doctor
```

## 自编 APK（v1.2.2，含 3D 预览）

`vendor\ML-Sharp-QNN` 已改成可离线构建：QNN 的 `.so` 与 skel 从原 APK 抽出放在 `app\src\main\jniLibs` 和 `app\src\main\assets`，构建时不需要 QNN SDK 和 NDK。AGP 不接受含中文的项目路径，脚本会自动通过 `F:\ML-SHARP\repo\ML-Sharp-QNN` 这个 ASCII junction 构建。

```powershell
.\sharp-android-build.ps1                          # 只构建，产物 F:\ML-SHARP\outputs\android\sharp-qnn-v1.2.2-debug.apk
.\sharp-android-build.ps1 -Install                 # 构建后 adb install -r
.\sharp-android-build.ps1 -Install -Serial 3B167H00A7100000
```

自编包用本机 `E:\NRKDev\android-user\debug.keystore` 签名，和社区包的签名不同，覆盖安装前需要先卸载；卸载会清掉 `Android\data\com.sharp.qnn` 下的模型，卸载前把 `files\sharp_models` 备份到 `/sdcard/Download`，装回后用 `adb shell cp` 放回并 `chmod 644` 文件。

相比 v1.2.1，这个分支修了三处并加了一个功能：`uses-native-library` 改为非必需（高通以外设备可以安装）、一键编译的结果文案改成 `%1$s/%2$s`（修 `IllegalFormatConversionException`）、主页「导出结果」里加了「预览 3D」。预览是 App 内置的 WebGL2 3DGS 渲染器（`app\src\main\assets\viewer\`），由 `PlyPreviewServer` 在 127.0.0.1 起本地 HTTP 服务喂给 WebView，支持单指旋转、双指缩放/平移、重置视角与三档画质，589,824 个 splat 在 Find X9 Ultra 上稳定 60 fps 以上。

## Windows 参考实现

本机使用 Windows 和 RTX 4060 Laptop GPU。每次生成默认写入 `F:\ML-SHARP\outputs\<运行编号>\`，目录包含场景文件、日志和记录耗时的 `run.json`。

本机已用 PyTorch 2.8.0+cu128 和已缓存的官方权重对苹果仓库示例图完成 CUDA 生成。结果在 `F:\ML-SHARP\outputs\20261128-220018-0a91157716cc\teaser.ply`，校验得到 1,179,648 个高斯顶点，文件 66,061,086 字节，整次子进程耗时 32.543 秒。

在项目目录用 PowerShell 7.2 或更高版本执行。安装需要 Git、64 位 Python 3.13 和网络。脚本会优先使用本项目的便携 Python，再尝试 Windows 的 `py -3.13`。也可通过 `-PythonExecutable` 指定 Python 绝对路径。

```powershell
.\sharp-local.ps1 Doctor
.\sharp-local.ps1 Setup -Device cuda
.\sharp-local.ps1 Predict -InputPhoto '.\vendor\ml-sharp\data\teaser.jpg' -Device cuda
```

将上面的示例路径替换为自己的照片即可。首次生成会从苹果下载模型权重，缓存在项目的 `.cache\torch`。有官方权重文件时可传入 `-Checkpoint 'F:\路径\sharp_2572gikvuh.pt'`。输入支持单张 JPG、JPEG、PNG 或 HEIC，扩展名使用全大写或全小写。指定 `-DryRun` 可以检查传给官方 CLI 的参数和 F 盘输出路径。已有官方 CLI 可以用 `-SharpExecutable` 指向它。

若 CUDA 初始化失败或推理显存不足，分别以 `-Device cpu` 运行 Setup 和 Predict，用单独的 CPU 环境复核。日志中的 elapsed seconds 覆盖整次进程调用，包括模型加载和写盘。真实运行要求当前环境可以写入 F 盘。

## 项目文件

| 文件 | 用途 |
| --- | --- |
| [sharp-android.ps1](sharp-android.ps1) | 获取安卓离线包、校验、检查设备和安装 |
| [sharp-android-build.ps1](sharp-android-build.ps1) | 从源码重建 v1.2.2（含 3D 预览），可选直接装机 |
| [android-qnn-assets.json](android-qnn-assets.json) | 固定安卓源码提交、APK 和模型校验值 |
| [sharp-local.ps1](sharp-local.ps1) | 检查环境，安装固定版本，调用官方 CLI，记录结果 |
| [upstream-revision.txt](upstream-revision.txt) | 固定 Apple 官方提交 |
| [DeepSeek 开发计划书](DEEPSEEK_PLAN.md) | 分阶段实现、性能实测与验收 |

模型权重受苹果的研究用途许可约束。代码和权重的条款分别见官方仓库。[ML-SHARP 仓库](https://github.com/apple-aiml-research/ml-sharp) · [模型许可](https://github.com/apple-aiml-research/ml-sharp/blob/main/LICENSE_MODEL)
