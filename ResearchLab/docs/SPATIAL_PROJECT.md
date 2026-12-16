# 空间摄影项目开发入口

2026-12-17 整理。研究项目与 NRK Android 修图应用独立。下表区分运行中的源码、只读归档和可重建的输出。保留现有盘符以兼容脚本。

| 工作内容 | 从哪里开始 | 当前依据 |
|---|---|---|
| 研究计划、记录、跨项目交接 | E:\NRK-Research-Lab | 本文、STATUS.md、ROADMAP.md。research-v0.8 是 12 月 16 日恢复点 |
| Android 空间照片 | F:\ML-SHARP\workspace\vendor\ML-Sharp-QNN | local/v1.2.2-preview 分支，spatial-android-v1.2.2-preview 标签，a0b73bf |
| Windows 单图 3DGS 参考 | F:\ML-SHARP\workspace\vendor\ml-sharp | aed6527，使用 workspace 下的 sharp-local.ps1 |
| 相机与单图深度实验 | E:\NRK-Research-Lab\prototypes | depth-estimation → depth-refinement → reprojection-benchmark → adaptive-camera → freeze-motion-preview |
| B-03A.1 运行与对照 | G:\NRK-B03A1 | renderer.py、tests.py、check.py、v2/index.html。E 盘 prototypes/freeze-motion-b03a1 是归档副本，不自动同步 |
| 实验数据 | E:\NRK-Research-Lab\outputs 和 F:\ML-SHARP\outputs | 私人输入在 F:\ML-SHARP\test-library，避免在 Git 中跟踪 |
| 当前手机 APK 留样 | F:\ML-SHARP\delivery\2026-12-17-OPPO-preview-1.2.2 | 文件名含 40a696ae，与 PMA110 已安装包哈希一致。不要依赖可被构建覆盖的 app/build |

## Android 接续

- 使用上表的真实开发路径。F:\ML-SHARP\repo\ML-Sharp-QNN 是同一目录的联接。其 src 指向另一个仓库 ml-sharp\src。根目录 .pt 是模型缓存的硬链接。不要递归复制这些链接。
- 触控和渲染入口为 app/src/main/assets/viewer/controls.js 与 index.html。原生对话框和本地预览服务在 app/src/main/java/com/sharp/qnn/ui/preview。推理路径见 pipeline/PipelineManager.kt、OrtBridge.kt 与 app/src/main/cpp/ort_bridge。
- 已有单张照片转 PLY、SuperSplat 浏览、单指旋转或平移、捏合、摇杆。高通走 QNN，天玑 9300 已有慢速 ORT CPU 兼容记录。历史测试条件不同，不用两个耗时直接算性能倍数。
- 当前参考为 com.sharp.qnn 1.2.2 (3) debug，SHA-256 为 40a696ae736120a0e00608f7585b0ed7aa8c1800845be27a2baaa3673d6a06c0。outputs/android 下同版本旧包以 e563d39f 开头。留样与源码是两份证据，未做重建一致性测试。
- 下个 APK 的候选验收点为在现有 PLY 查看器上完成自动运镜和陀螺仪浏览，保留原触控与回中行为，优先使用已有本地 PLY。两项可交互验证后在开发对话内提醒用户，无需定时任务。尚未启动开发或安装。
- A-01 的 06 号 QNN 全量产物仍缺失。不得把损坏或减量 PLY 当作有效全量样本。沿用研究许可边界和完整性要求。详见 F:\ML-SHARP\workspace\PROGRESS_REPORT_2026-12-15.md 与 docs/experiments。

## 研究分支与备份

B-03A.1 是单图相对深度重投影，已在 PC 实验，尚未移植 Android。它与手机上的 3DGS 查看器有不同的几何表示。Live 多帧重建仍缺真实样本。面向 NRK 修图的深度能力单独评估，独立空间项目不直接合入正式应用。

G 和 O 盘的 NRK-Backups 下有两个互补恢复点。2026-12-16-Research-Lab-v0.8 保存 E 盘研究基线与 G 盘 B-03A.1。2026-12-17-Spatial-Android-1.2.2 补入 F 盘工程及本次导航。恢复请阅读各自报告，先克隆到空目录，避免覆盖工作区。发布前另行核对模型与第三方依赖的授权。
