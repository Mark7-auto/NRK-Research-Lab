# DEEPSEEK_HANDOFF_AUDIT_2026-12-17

本文件是 `DEEPSEEK_HANDOFF.md` 的只读审计补充，不替代原交接文档。日期：2026-12-17。

## 本次已完成（只读）

- 通读了 `DEEPSEEK_HANDOFF.md`、`README.md`、`ResearchLab/STATUS.md`、`ResearchLab/docs/SPATIAL_PROJECT.md`、`ResearchLab/prototypes/freeze-motion-b03a1/README.md`、`ML-SHARP/workspace/sharp-android-build.ps1`。
- 运行了原交接指定的自检：`E:\NRK-Research-Lab\.venv\b01-depth\Scripts\python.exe -B G:\NRK-Spatial\tools\smoke.py`，退出码 0。
  - 合成遮挡与填补测试 PASS；
  - 02/06/09/10/19/20 六个样本零位姿 CUDA 中心帧检查通过；
  - 留样 APK、B-03A 的 15 条参考视频哈希和 FFmpeg 路径检查通过。
- 未修改代码，未编译 APK，未安装/卸载/覆盖手机应用，未操作 adb/手机，未跑模型推理。

## 已核实的工程状态

- `G:\NRK-Spatial`：`main` 分支，工作区干净（`git status -sb` 仅 `## main`），无远端；当前 HEAD `fcf2d8b`（单一整合提交），454 个跟踪文件；仓库约 12.8 GB（ML-SHARP 约 9.65 GB、ResearchLab 约 2.8 GB，旧 `.git` 约 5 MB）。`.gitignore` 已忽略 `ML-SHARP/test-library/`、`ML-SHARP/outputs/`、`ResearchLab/outputs/`，私人数据未入库。
- 留样 APK：`ML-SHARP\delivery\2026-12-17-OPPO-preview-1.2.2\ML-Sharp-QNN-1.2.2-3-preview-40a696ae.apk`，148,060,798 字节；SHA-256 `40a696ae736120a0e00608f7585b0ed7aa8c1800845be27a2baaa3673d6a06c0`（与交接一致）。源码 `applicationId=com.sharp.qnn`、`versionCode=3`、`versionName=1.2.2`。
- 关键文件均存在：`app/src/main/assets/viewer/{controls.js,controls.css,index.html,index.js}`；`ui/preview/{PlyPreviewDialog.kt,PlyPreviewServer.kt}`；`pipeline/{PipelineManager.kt,OrtBridge.kt}`；`app/src/main/cpp/ort_bridge/CMakeLists.txt`；`ML-SHARP/workspace/sharp-android-build.ps1`；`ML-SHARP/workspace/PROGRESS_REPORT_2026-12-15.md`。
- `ML-SHARP/workspace` 的四个 `.ps1` 脚本语法解析均为 0 错误；`sharp-android-build.ps1` 默认只构建并把产物写到 `ML-SHARP\outputs\local-builds` 下带时间戳的文件，只有传入 `-Install` 才会 adb 安装。
- 工具链路径存在：`E:\NRKDev\toolchain\jdk21`、`E:\NRKDev\toolchain\gradle-8.14.3\bin\gradle.bat`、`E:\NRKDev\Sdk`、`E:\NRK-Research-Lab\.venv\b01-depth\Scripts\python.exe`、`F:\ML-SHARP\workspace\.venv-cuda\Scripts\python.exe`。
- B-03A.1：`ResearchLab\prototypes\freeze-motion-b03a1\v1` 与 `v2` 各有 15 条 MP4；`v2\index.html` 实际加载 `G:/NRK-Spatial/ResearchLab/outputs/b03a-freeze-motion/videos`，该目录存在 15 条原版视频；`G:\NRK-Backups` 存在两个恢复点目录 `2026-12-16-Research-Lab-v0.8` 与 `2026-12-17-Spatial-Android-1.2.2`。

## 未验证 / 阻塞（新会话需要注意）

1. **调试签名未核对**：检查 `E:\NRKDev\android-user\debug.keystore` 被 CC Safety Net 拦截（规则 `secret.ext-pattern.keystore`），按规则未重试或绕过。真正构建前需要用户确认签名配置或换允许的核对方式。
2. **APK 重建一致性未验证**：现有 APK 是留样，未做“从 G 源码重建并与留样比对”的测试；仓库为单一整合提交，历史在备份点中。
3. **设备当前状态未检查**：本轮遵守要求没有动 adb/手机；后续安装前必须重新确认设备、已安装版本与用户同意。
4. **O:\NRK-Backups 不可访问/不存在**：只核实了 G 盘两个备份目录；O 盘第二个恢复点未核实。
5. **B-03A.1 质量数字未重算**：README 的 v1/v2 降幅数字属于既有实验记录；本次 smoke 仅复跑合成测试、零位姿与哈希校验，未重新计算 15 条片的质量指标，也未测试视频播放观感。

## 文档小偏差

- `ResearchLab/prototypes/freeze-motion-b03a1/README.md` 仍写“v2/index.html 依赖 E 盘原视频”，但当前 `v2/index.html` 实际指向 G 盘 `ResearchLab/outputs/b03a-freeze-motion/videos`（15 条存在）。属于迁移后的残留描述。
- 旧报告、JSON、阶段脚本中保留 E/F 盘绝对路径，按交接视为历史路径；新开发和重跑必须只写 G 盘路径，运行前先核对输出位置。

## 建议的下一步（待用户确认后再做）

1. **首选**：在现有 Android PLY 查看器上做“自动小幅运镜 + 陀螺仪浏览”交互原型，使用已有 PLY，不重跑推理；在 `controls.js` 引入统一相机控制层，触控优先，自动/传感器暂停与恢复避免突跳，传感器不可用时保留触控，记录帧时间、漂移、恢复行为和回中。
2. 先用桌面/浏览器环境验证相机状态机与回退行为并补自动化检查；两项交互验证通过后再按交接建议从 G 盘源码构建新测试 APK，构建不带 `-Install`，安装前再次取得用户明确同意并保留原 APK 不覆盖数据。
3. B-03A.1 深度重投影继续留在 PC 研究线，不直接套到 3DGS；视频导出等交互验证后再评估。
4. 后续新代码与文档只使用 `G:\NRK-Spatial`；旧路径文档按需补“历史路径”说明，不做批量改写。
5. 确认 O 盘备份是否应存在；若需要，从 G 盘备份点补到独立位置。

## 待用户确认

- 是否批准先做“查看器自动运镜 + 陀螺仪浏览”原型。
- 自动运镜默认幅度与启动方式（例如 0.5% 或 1.0%，默认开启还是按钮切换）。
- 陀螺仪范围：小角度环视，还是更大的绕主体浏览；是否需要回中。
- 本轮是否只做交互原型，APK 构建/真机安装另行确认。
- 调试签名如何核对（当前路径被安全规则拦截）。
