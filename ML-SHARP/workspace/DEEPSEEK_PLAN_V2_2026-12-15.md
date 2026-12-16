# ML-SHARP 开发计划 V2（2026-12-15 更新版）

> 本文件取代 2026-11-28 的 `DEEPSEEK_PLAN.md` 中“下一步计划/状态”部分；旧文件保留为历史记录。当前进展与证据详见 `PROGRESS_REPORT_2026-12-15.md`。

## 0. 当前基线（2026-12-15）

- 平台定位：高通 QNN HTP 为主开发平台；天玑 9300/MT6989 走 ONNX Runtime CPU 简单兼容模式（用户已确认方案 A）。
- 主测试机：PMA110（Find X9 Ultra / SM8850 / Android 17 / QNN HTP V81）。
- 兼容验证机：V2309A（vivo / 天玑 9300 / MT6989 / Android 16）。
- 当前 APK：`F:\ML-SHARP\workspace\vendor\ML-Sharp-QNN\app\build\outputs\apk\debug\app-debug.apk`，148,060,798 B，2026-12-15 22:27:44，debug 签名。
- 默认生成规格：**1,179,648 顶点 / 66,061,086 B PLY**（PLY 优化默认关闭）；建筑样张总耗时约 10.9 秒（PMA110）。
- 预览：SuperSplat Viewer 1.11.0（PlayCanvas Engine 2.15.1）+ 本应用触控层；单指旋转/平移切换、双指缩放/平移、固定可隐藏摇杆；摇杆速度系数 0.55（范围 0.4–18）。
- 测试图库：`F:\ML-SHARP\test-library\images\`，19 张（含 1 张 200MP 压力图），手机 `/sdcard/Pictures/SHARP-Test/library/`。
- 天玑兼容：ONNX 已导出 5 个模型；主 App 的 ORT CPU 兜底已在 V2309A 上完整跑通一次（旧默认 PLY 优化开启：214,275 ms / 33,030,941 B）；新默认尚未在 V2309A 复测。
- 研究实验室：`E:\NRK-Research-Lab`（commit f28b2a8）已建立，当前只完成文档与规划；ML-SHARP 作为空间单帧基线原型。

## 1. 下一阶段目标与边界

### 目标
1. 在不牺牲默认画质的前提下，完成 1.18M 顶点模式的稳定性、性能与内存验证。
2. 完成预览触控层全量真机验证与必要修复，使操作体验达到“固定可隐藏摇杆 + 单指旋转/平移切换 + 双指缩放/平移”的稳定可用状态。
3. 确认强虚化照片（人像/微距）背景丢失的原因（模型限制 vs 量化/后端/设置），给出可复现的结论和用户提示。
4. 收尾天玑兼容：新默认值下复测、使用说明、模型放置流程、失败提示；不投入深度性能优化（QNN 仍是主线）。
5. 整理代码与文档，完成一次干净的提交和可交付 APK 归档。

### 非目标（本轮不做）
- 不以天玑作为主开发平台，不继续深挖 MediaTek NeuroPilot/NNAPI 私有接口。
- 不重新设计 3DGS 渲染器，不替换 SuperSplat Viewer。
- 不做大规模模型下载或新模型集成（如 DepthSplat、VGGT 等）；NRK Research Lab 的 P0/P1 按原计划另行推进。
- 不做 AR/VR/WebXR 功能（HF Space 有 AR/VR 按钮，但本应用 WebView 不实现）。

## 2. 任务清单

状态标记：`[ ]` 待办、`[~]` 进行中、`[x]` 已完成（截至 2026-12-15）。

### P0：收尾与高风险验证（优先，预计 1–2 个工作日）

| ID | 任务 | 交付物 | 验收标准 | 依赖/注意 |
|---|---|---|---|---|
| P0-1 | 虚化样张质量对照 | 对照记录（写入报告附录）+ 三张同图的 Windows FP32 输出 PLY/截图；必要时同图 HF Space 结果 | 明确 10_portrait、02_macro 的背景丢失是否同样出现在 Windows FP32；给出结论与用户提示 | 需 Windows `sharp-local.ps1`/`.venv-cuda`、同图同 FOV；HF Space 上传需谨慎（不公开私有图） |
| P0-2 | 预览手势真机补测 | 测试记录 + 缺陷修复（如有） | 双指捏合缩放、双指平移、单指平移模式、滚动缩放、横竖屏切换均通过；操作不触发网页自带 fly 输入 | 连接 PMA110；用 `sharp_test_ply` 打开 66MB PLY |
| P0-3 | 摇杆速度与显隐复验 | 用户复测反馈；必要时调整系数 | 用户确认 0.55 速度合适；隐藏/显示摇杆状态重启预览保持 | 等用户实测 |
| P0-4 | 1.18M 模式稳定性/内存 | 5–10 次连续生成记录（时间、PSS、峰值、温度） | 无崩溃/卡死；形成可接受的内存占用基线；明确大图风险 | 连接 PMA110；可用 `dumpsys meminfo`、`/proc/meminfo`、`dumpsys thermalservice` |
| P0-5 | 清理并提交代码 | 一次干净的 git commit；更新 `.gitignore`（权重/模型/ONNX/构建产物） | `git status` 无不应提交的大文件；改动、测试 hook、文档一致；源码在 `F:\ML-SHARP\repo\ML-Sharp-QNN` | 不移除仓库源码，只清理 `sharp_2572gikvuh.pt` 硬链接与 `src/` junction；检查 libonnxruntime.so 是否应入库（建议不进 Git，改为下载/放置说明） |
| P0-6 | 文档同步与 APK 归档 | 更新 `README.md`、`DEEPSEEK_PLAN.md` 顶部指引（已完成）、复制 APK 到 `outputs/android/sharp-qnn-v1.2.2-debug-20261215.apk` | README 的预览/标题/步骤与新实现一致；APK 归档存在且 SHA-256 记录 | `README.md` 仍为旧自研预览描述，需改 |

### P1：体验与兼容完善（核心，预计 3–5 个工作日）

| ID | 任务 | 具体内容 | 验收标准 |
|---|---|---|---|
| P1-1 | 预览交互打磨 | 双指手势灵敏度/阻尼；摇杆死区与速度曲线；横屏布局；隐藏摇杆后的提示；重置视角/适配显示（可考虑增加“重置视角”按钮或保留双击/工具按钮）；控制状态恢复 | 真机操作跟手、无抖动/穿透；用户实际试用认可 |
| P1-2 | FOV 与初始视角核对 | 明确 SuperSplat 垂直/水平 FOV 语义；对照 HF Space 默认 63.4°（35mm）与本 App PLY 内参自动 FOV（建筑 43.6°）的取景差异；给出统一策略（优先保持与原始照片一致） | 同一照片初始视角与原图/参考尽量一致；记录公式与验证截图 |
| P1-3 | 天玑兼容收尾 | 用当前 APK（PLY 优化默认关）+ ONNX 模型在 V2309A 复测完整流程；输出预期 66,061,086 B / 1,179,648 顶点；记录阶段耗时与内存；补充模型放置说明与 UI 提示（如“天玑兼容模式，较慢”） | V2309A 复测成功；文档给出模型放置路径、大小、导出命令与耗时预期 |
| P1-4 | 大图解码优化（旧 P1 遗留） | 在 `prep_input.cpp`/`pipeline_core.c` 前对大 JPEG 解码降采样（结合目标 1536 预处理尺寸），减少 46MB 图的约 4.5 秒 Decode 开销 | 46MB/200MP 图 Decode 时间明显下降且输出质量不降（同图对比） |
| P1-5 | PLY 优化开关整理 | 保持默认关闭；在设置页文案标注“省空间/低内存模式，可能损失细节”；考虑将 merge ratio 调整为更温和默认（如 0.75）或提供关/中/强三档 | 设置项语义清楚；开启后用户可预期；默认输出保持 1.18M |
| P1-6 | Release 签名与构建 | 生成非 debug 签名的 release APK；确认 ProGuard 不裁剪 JNI/ORT；校验安装与模型导入路径 | release APK 在 PMA110 上安装并完整跑一次；记录签名方式（debug keystore 仅开发用） |

### P2：平台级加固与后续（之后）

| ID | 任务 | 说明 |
|---|---|---|
| P2-1 | QNN 端质量/性能对比 | 同图对比 Windows 官方 FP32、PMA110 QNN W8A16、V2309A ORT CPU 的输出差异（Gaussian 数、PSNR/目视、细节），量化损失评估；必要时探索更高精度 QNN 配置（不阻塞当前交付） |
| P2-2 | 稳定性与兼容性矩阵 | 多台高通设备/系统版本、10 次长稳、内存/热采样、低存储、权限拒绝等异常路径 |
| P2-3 | 一键构建端到端验证 | `sharp-android.ps1`/`sharp-android-build.ps1` 全链路（含新 NDK/CMake/ORT 库依赖）在干净环境跑通 |
| P2-4 | 本地 Worker / 浏览器交付 | 基于现有 `sharp-local.ps1`/`serve.py` 做 Local Worker 原型与局域网浏览器预览；同时遵守 NRK Research Lab 的配对与安全边界；与 Research Lab P3/P6 合并设计 |
| P2-5 | NRK Research Lab 联动 | P0 项目审计、P1 Live Analyzer（需用户提供 20–30 张 Live 样本）、P2 单帧/多帧重建对照实验；ML-SHARP 作为 S1 基线资产与对照结果提供方 |

## 3. 关键技术决策与约束

1. **精度优先**：默认关闭 PLY 优化；1,179,648 顶点为默认输出。原因：旧默认 0.5 合并直接损失一半高斯点，用户明确反馈精度不如网页版。性能/体积优化只作为显式可选项。
2. **预览以 SuperSplat Viewer 为核心**：与原 HF Space 同一引擎；自定义触控只包裹输入层，不改渲染内核，便于后续跟随 SuperSplat 升级。摇杆固定左下角并可隐藏；单指默认旋转、可切换平移；双指缩放/平移；摇杆速度按相机距离缩放，系数 0.55，范围 0.4–18。
3. **QNN 为主、ORT CPU 为兼容兜底**：主 App 保持 QNN HTP 主流程；HTP 不可用且 `files/ort_models` 齐全时自动切换 ORT CPU；不向用户承诺天玑性能。ONNX 模型不随 APK 打包，放置路径与导出方法写入文档。
4. **调试 hook 保留但仅 DEBUG**：`sharp_test_image`、`sharp_test_ply` 只在 `BuildConfig.DEBUG` 下生效；发布版不可用。`am start` 已加 `onNewIntent` 处理。
5. **提交卫生**：权重（2.8GB `sharp_2572gikvuh.pt`）、src junction、ONNX（2.6GB）、APK、PLY、截图等大文件不入 Git；`libonnxruntime.so` 建议通过文档说明从 AAR 获取/放置，或单独 LFS 策略，避免仓库膨胀。
6. **数据隐私**：`test-library` 为个人照片，仅本地/私有测试；不公开上传；报告/文档引用只写路径与结论，不嵌入图片。

## 4. 测试矩阵（下一阶段）

| 维度 | 用例 | 通过标准 |
|---|---|---|
| 生成质量 | 06_architecture（清晰）、15_studio_portrait、10_portrait_by_car、02_macro_pine_droplets、stress_01（200MP） | 06/15 质量良好；10/02 背景问题明确归因；stress_01 不崩溃且耗时可接受 |
| 输出规格 | 每次生成后检查 PLY 头与字节数 | 默认：1,179,648 顶点 / 66,061,086 B；PLY 优化开启时预期约 589,824 顶点 / 33,030,941 B |
| 预览手势 | 单指旋转；单指平移切换；双指捏合缩放；双指平移；摇杆移动；摇杆隐藏/显示；滚轮（桌面） | 相机可控、无穿透、状态持久化；不出现 SuperSplat fly 模式冲突 |
| 兼容后端 | V2309A ORT CPU 全流程 | 新默认输出正确；日志标识 `Using ONNX Runtime CPU backend`；耗时/内存记录 |
| 稳定性 | PMA110 连续 10 轮生成；前台/后台切换；旋转屏幕 | 无崩溃/OOM；PSS 与温度在记录范围；用户可接受 |
| 回归 | 旧 QNN 路径（PMA110）仍以 QNN 运行；Preview 使用 1.18M PLY | QNN 日志正常；`QNN HTP backend` 标识；无 ORT 被误触发 |

## 5. 风险与应对

| 风险 | 应对 |
|---|---|
| 虚化背景问题为模型固有 | 同图 Windows FP32 对照后，如在官方实现中同样出现，则在 UI/文档给出提示（如“虚化背景重建有限”）；如为量化导致，再评估 QNN 精度配置或后端选择 |
| 1.18M 顶点导致内存压力（尤其低端/大图） | 采样 PSS/HWM；必要时自动提示或让用户手动开启 PLY 优化“省内存模式”；后续考虑大图预降采样 |
| 双指手势在 WebView 被系统/Chrome 手势拦截 | 已使用 `touch-action:none` + capture pointer 事件；测试不同系统手势设置；必要增加 `overscroll-behavior` 设置 |
| 天玑 ONNX 模型过大、手工放置失败 | 文档写清 5 个文件与总大小约 2.6GB；错误提示已存在（`err_ort_models_missing`）；后续可做模型导入 UI/校验 |
| 仓库误提交大文件 | 先更新 `.gitignore`，再 `git status` 核对后提交；权重和 ONNX 绝不入库 |
| 设备离线/权限不稳定 | 记录序列号；测试脚本用 `-s` 指定设备；设备重连后先 `adb devices`/`adb wait-for-device` |

## 6. 本轮之后的立即行动（按顺序）

1. **P0-1 质量对照**：在 Windows 侧用官方 FP32 流程跑 10_portrait_by_car / 02_macro_pine_droplets / 06_architecture_blue_sky（同图同设置），将 PLY 与截图纳入 `outputs\dimensity\` 或 `outputs\quality-compare\`；更新报告结论。可用现有 `sharp-local.ps1` 与 `.venv-cuda\Scripts\sharp.exe`（之前 teaser 约 32.5 秒）。
2. **P0-2 预览手势补测**：连上 PMA110 后用 `sharp_test_ply` 打开 66MB PLY，按测试矩阵逐项验证双指缩放/双指平移/单指平移；记录截图（文件名如 `ctrl_pinch.png`、`ctrl_pan.png`）。
3. **P0-5/P0-6 收尾**：清理权重硬链接与 src junction；补 `.gitignore`；提交代码；更新 README 正文（预览说明、模型路径、天玑兼容说明）；归档 APK 与 SHA-256。
4. **P1-3 天玑复测**：V2309A 上用当前 APK + `files/ort_models` 重跑一次，确认新默认 66MB/1.18M 输出并记录耗时；最好用新图库里的清晰图/人像图做对比。
5. **P1-4 大图解码**：在 `prep_input.cpp`/`pipeline_core.c` 中添加解码前降采样逻辑（保持目标 1536 模型输入），用 `stress_01_200mp_golden_pagoda.jpg` 验证 Decode 时间。

## 7. 环境与命令速查

```powershell
# 环境
$env:JAVA_HOME      = 'E:\NRKDev\toolchain\jdk21'
$env:ANDROID_HOME   = 'E:\NRKDev\Sdk'
$env:GRADLE_USER_HOME = 'E:\NRKDev\cache\gradle'
$gradle = 'E:\NRKDev\toolchain\gradle-8.14.3\bin\gradle.bat'
$adb    = 'E:\NRKDev\Sdk\platform-tools\adb.exe'

# 构建（在 F:\ML-SHARP\workspace\vendor\ML-Sharp-QNN 目录）
& $gradle --no-daemon --offline "-Dhttp.nonProxyHosts=*" "-Dhttps.nonProxyHosts=*" assembleDebug

# 安装
& $adb -s <serial> install -r 'F:\ML-SHARP\workspace\vendor\ML-Sharp-QNN\app\build\outputs\apk\debug\app-debug.apk'

# 生成 + 日志（PMA110 示例）
& $adb -s <serial> logcat -c
& $adb -s <serial> shell am start -S -n com.sharp.qnn/.MainActivity --es sharp_test_image /sdcard/Pictures/SHARP-Test/library/<name>.jpg
& $adb -s <serial> logcat -d -v time -s SHARPTEST:V PipelineManager:V

# 预览（PMA110 示例）
& $adb -s <serial> shell am start -S -n com.sharp.qnn/.MainActivity --es sharp_test_ply /data/user/0/com.sharp.qnn/cache/sharp_work/output.ply

# 二进制安全拉取 output.ply（用 Python subprocess，不要用 PowerShell > 重定向）
F:\ML-SHARP\workspace\.venv-cuda\Scripts\python.exe -c "import subprocess; d=subprocess.run([r'E:\NRKDev\Sdk\platform-tools\adb.exe','-s','<serial>','exec-out','run-as','com.sharp.qnn','cat','cache/sharp_work/output.ply'],capture_output=True).stdout; open(r'F:\ML-SHARP\outputs\dimensity\out.ply','wb').write(d); print(len(d))"
```

- 模型路径：
  - QNN DLC（PMA110）：外部 `files/sharp_models/{dlc,bin}`，通过 App 模型页导入
  - ONNX（V2309A 兼容）：`files/ort_models/{pe,ie,rest_a,rest_b,rest_c}.onnx`，由本地 `outputs\dimensity\onnx\` 中对应文件重命名后推送
- 测试图库：本地 `F:\ML-SHARP\test-library\images\`；手机 `/sdcard/Pictures/SHARP-Test/library/`
- 默认选图：`F:\ML-SHARP\test-library\manifest.json` 的 `selection_policy`

## 8. 变更历史

| 日期 | 版本 | 内容 |
|---|---|---|
| 2026-11-28 | V1 | 初版计划（P0/P1/P2，QNN v1.2.x） |
| 2026-12-15 | V2 | 记录 SuperSplat 预览升级、PLY 优化默认关闭与 1.18M 顶点恢复、触控定制（摇杆/手势）、天玑 ONNX/ORT 兼容落地与实测、测试图库、质量边界发现；重排下一阶段任务与验收标准 |
