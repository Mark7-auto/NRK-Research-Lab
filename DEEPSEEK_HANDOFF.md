# NRK Spatial · DeepSeek 开发交接

2026-12-17。请把 **G:\NRK-Spatial** 作为本轮整合后的开发根目录，所有代码在同一个本地 Git 仓库内。先运行 git status -sb。旧文献里的 E、F 盘路径和 G:\NRK-B03A1 指向此前的独立工作区，仅作历史对照。原目录不会自动同步。不要在两边重复修改或把本仓库推到上游。

## 第一件值得做的事

建议在已有 Android 1.2.2 的 PLY 查看器上验证自动小幅运镜和陀螺仪浏览。优先使用已有 PLY，避免重新等待模型推理。用户希望在这两项可交互体验时收到新版 APK 建议，由开发对话直接提醒，不设置定时任务。本报告是交接资料，未启动该功能开发。

先确认摇杆、单指旋转或平移、双指缩放和回中行为，保存初始相机位姿。建议让自动、传感器和触控共用一个相机控制入口，触控优先，暂停后恢复时避免突跳。传感器不可用或拒绝权限时保留触控。记录帧时间、漂移和恢复行为。待验证后再评估视频导出。无需从零开发空间查看器。

## 文件定位

以下路径均相对于本目录。Android 根目录为 ML-SHARP/workspace/vendor/ML-Sharp-QNN，简称 AndroidRoot。

| 任务 | 先读这些文件 |
|---|---|
| 查看器交互 | AndroidRoot/app/src/main/assets/viewer/controls.js、controls.css、index.html。index.js 是大型打包文件，先检查现有触控层 |
| Android 与查看器通信 | AndroidRoot/app/src/main/java/com/sharp/qnn/ui/preview/PlyPreviewDialog.kt 和 PlyPreviewServer.kt |
| 图片到 PLY | AndroidRoot/app/src/main/java/com/sharp/qnn/pipeline/PipelineManager.kt、OrtBridge.kt 及 app/src/main/cpp/ort_bridge |
| Android 构建 | ML-SHARP/workspace/sharp-android-build.ps1，默认只构建，产物写入 ML-SHARP/outputs/local-builds 下的时间戳文件。不要附加 -Install |
| 原版留样 | ML-SHARP/delivery/2026-12-17-OPPO-preview-1.2.2/ML-Sharp-QNN-1.2.2-3-preview-40a696ae.apk |
| 手机和 Windows 的历史实测 | ML-SHARP/workspace/PROGRESS_REPORT_2026-12-15.md、ML-SHARP/outputs/quality-compare |
| Windows 参考实现 | ML-SHARP/workspace/vendor/ml-sharp。GaussForge、GaussSimplify 已平铺到 AndroidRoot，保留上游归属，不需要再初始化子模块 |
| 研究计划、参数、原型 | ResearchLab/STATUS.md、ResearchLab/research/spatial/freeze-motion、ResearchLab/prototypes |
| 定格运镜新版 | ResearchLab/prototypes/freeze-motion-b03a1/renderer.py、tests.py、README.md、v2/index.html、before-after.mp4 |
| 原片与输出 | ML-SHARP/test-library、ML-SHARP/outputs、ResearchLab/outputs。私人数据只留本地 |

## 已验证的能力与限制

1. OPPO PMA110 上的 com.sharp.qnn 1.2.2（3）为 debug 包。上述留样的 SHA-256 是 40a696ae736120a0e00608f7585b0ed7aa8c1800845be27a2baaa3673d6a06c0，与上次真机读取值一致。旧 outputs/android/sharp-qnn-v1.2.2-debug.apk 哈希以 e563d39f 开头。不要把它当作手机当前版本。不要用旧 sharp-android.ps1 Install 代替新构建。
2. 现有手机路线是 ML-SHARP 单图生成 3D Gaussian Splatting，再以 SuperSplat 显示。高通 QNN 为主要平台，天玑 9300 已有 ORT CPU 兼容记录，旧测试约 214 秒，性能仍是问题。A-01 的 output_06_newpost.ply 已损坏，旧减量版也不能替代全量对照。可选已有 ML-SHARP/outputs/dimensity/test_10_portrait.ply 和 test_02_macro.ply。
3. PC 的 B-03A.1 是另一条路线，用相对深度、A1 锚点、D3_LOG 映射和连续加权重投影。相同编码下 15 条片的中心帧差降幅中位数为 81.1%。v1 用作同编码比较，v2 用于观看。建议借鉴相机轨迹和视差限制，不直接把深度图渲染器套到 3DGS 上。尚未完成 Live 多帧重建或深度重投影的手机移植。
4. 保持本项目独立于正式 NRK Android 修图与 Web 工程。研究模型、第三方源码和二进制须分别核对许可，遵守既有 QNN 转换和发布边界。没有确认前不安装、清数据、卸载或覆盖手机上的任何应用。

## 从整合目录自检

~~~powershell
Set-Location G:\NRK-Spatial
git status -sb
& 'E:\NRK-Research-Lab\.venv\b01-depth\Scripts\python.exe' -B .\tools\smoke.py
~~~

本次通过了合成遮挡与填补测试、六个样本 CUDA 零位姿检查、15 条原版 MP4 哈希检查和留样 APK 哈希检查。四个 PowerShell 脚本语法通过。未重建 APK、未安装、未操作手机。后续构建先核对 JDK、SDK 和调试签名。

源码和数据已经合并。运行环境仍复用 E 盘 Python 与 Android 工具链、F 盘 CUDA Python。旧实验 JSON、报告、阶段脚本可能仍有原始绝对路径，重跑时先核对写入位置，使用新目录。G 盘整合工程没有配置任何远端。历史基线为 Research Lab 8a58915、Android a0b73bf、Apple ML-SHARP aed6527。原有 Git 历史和依赖保存在 G、O 盘 NRK-Backups 下的 2026-12-17-Spatial-Android-1.2.2，前期 PC 完整存档见 2026-12-16-Research-Lab-v0.8。
