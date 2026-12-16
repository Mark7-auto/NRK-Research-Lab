# ML-SHARP 项目进展报告

- 日期：2026-12-15
- 范围：2026-11-29 上次交付之后至 2026-12-15 22:29
- 设备：
  - PMA110（OPPO Find X9 Ultra / SM8850 / Android 17 / QNN HTP V81），本轮主测试机
  - V2309A（vivo / 天玑 9300 / MT6989 / Android 16 / arm64），天玑兼容验证机
- 当前 APK：`F:\ML-SHARP\workspace\vendor\ML-Sharp-QNN\app\build\outputs\apk\debug\app-debug.apk`，148,060,798 字节，2026-12-15 22:27:44 构建，debug 签名（可调试）

## 1. 结论摘要

1. **生成精度问题已定位并修复**：旧版默认开启 PLY 优化（GaussSimplify 合并比 0.5），把模型输出的 1,179,648 个高斯点合并成 589,824 个，造成细节与精度明显下降。现已把 PLY 优化默认关闭，默认输出恢复为 1,179,648 个顶点、66,061,086 字节，与 Windows 官方 FP32 参考输出同规格。建筑样张在 PMA110 上复测通过（用户已确认“建筑的测试过了”）。
2. **预览已从自研 WebGL2 渲染器升级为 SuperSplat Viewer**（1.11.0，内含 PlayCanvas Engine 2.15.1），与 Hugging Face Space `notaneimu/ml-sharp-3d-viewer` 使用同一引擎；已加入本应用定制的触控层：固定且可隐藏的摇杆、单指旋转/平移切换、双指捏合缩放、双指平移、滚轮缩放、视角重置。单指旋转、摇杆显隐、摇杆移动已在 PMA110 上真机验证；双指缩放/平移和单指平移模式尚未做真机专项验证。摇杆速度最终系数为 0.55（范围 0.4–18，约为最初 0.35 版的 1.6 倍）。
3. **天玑 9300 兼容（方案 A：简单兼容，主开发仍以高通 QNN 为主）已落地**：ONNX 导出完成；主 App 增加 ONNX Runtime CPU 兜底，有 QNN HTP 时仍优先 QNN；在 V2309A 真机上用 ORT CPU 跑通了完整流程（测试图 `test.jpg`，949,417 字节旧合影）：总耗时 214,275 ms（约 3 分 34 秒），日志与产物已保存。该次测试时 PLY 优化默认仍为开，输出为 33,030,941 字节 / 589,824 顶点；之后默认值改为关闭，天玑设备尚未用新默认值复测（预期输出 66,061,086 字节 / 1,179,648 顶点）。
4. **测试图库已建立**：从手机相册筛选并整理 19 张照片（18 张常规 + 1 张 200MP 压力图），本地目录 `F:\ML-SHARP\test-library\images\`，手机目录 `/sdcard/Pictures/SHARP-Test/library/`；已写入 manifest 与 README，旧的合影不再作为默认测试图。
5. **质量边界发现**：清晰、主体明确的照片（建筑、棚拍人物）效果良好；强虚化背景的人像（10_portrait_by_car.jpg）和微距（02_macro_pine_droplets.jpg）推理成功，但背景大面积发黑或丢失。是否属于 SHARP 模型对虚化区域的固有限制、以及量化是否放大该问题，尚需用同图 Windows FP32 参考和 HF Space 对照确认。
6. **文档与协作**：NRK Research Lab 独立仓库 `E:\NRK-Research-Lab` 已建立（commit `f28b2a8`，README/ROADMAP/STATUS/ADR/技术规划/章程）；ML-SHARP 作为其单帧空间表示原型与基线实验资产，暂未开始 P0 审计和 Live Analyzer。当前 ML-Sharp-QNN 仓库有 12 个已修改文件 + 9 项未跟踪内容未提交，详见第 6 节。

## 2. 关键产物与位置

| 产物 | 路径 | 说明 |
|---|---|---|
| 最新 APK | `F:\ML-SHARP\workspace\vendor\ML-Sharp-QNN\app\build\outputs\apk\debug\app-debug.apk` | 148,060,798 B，2026-12-15 22:27:44，含最终摇杆速度 0.55 |
| 进度报告 | `F:\ML-SHARP\workspace\PROGRESS_REPORT_2026-12-15.md` | 本文件 |
| 更新计划 | `F:\ML-SHARP\workspace\DEEPSEEK_PLAN_V2_2026-12-15.md` | 下一阶段计划（V2） |
| 旧计划 | `F:\ML-SHARP\workspace\DEEPSEEK_PLAN.md` | 2026-11-28 历史版本，已加 V2 指引 |
| 测试图库 | `F:\ML-SHARP\test-library\images\`、`manifest.json`、`README.md`、`contact-sheet.jpg` | 19 张图；手机 `/sdcard/Pictures/SHARP-Test/library/` |
| 天玑 ONNX | `F:\ML-SHARP\outputs\dimensity\onnx\` | 5 个 ONNX 模型，见 4.1 |
| 天玑基准 App | `F:\ML-SHARP\outputs\dimensity\benchapp\`、`bench_report.jsonl` | ONNX Runtime 分阶段基准 |
| 天玑全流程证据 | `F:\ML-SHARP\outputs\dimensity\ort_full_test_logcat.txt`、`test_output_ort.ply` | V2309A 旧默认 PLY 优化开启时输出（33,030,941 B） |
| 新预览截图 | `F:\ML-SHARP\outputs\dimensity\android_new_ply_preview3.png`、`ctrl_rot.png`、`ctrl_hide.png`、`ctrl_joystick.png` | 1.18M PLY 渲染、旋转、摇杆显隐、摇杆移动 |
| 新样张输出 | `F:\ML-SHARP\outputs\dimensity\test_10_portrait.ply`、`test_02_macro.ply`、`test_15_studio.ply` 及对应 `*_preview.png` | 均 66,061,086 B / 1,179,648 顶点 |
| 参考查看器 | `F:\ML-SHARP\outputs\dimensity\ref-viewer\` | 从 HF Space 获取的 SuperSplat Viewer 1.11.0 资产与对照文件 |
| 研究实验室 | `E:\NRK-Research-Lab` | git 仓库，commit f28b2a8 |

## 3. 本期工作详述

### 3.1 测试图库

- 要求：不再只用旧合影，建立可持续的测试图库；默认选图可在 manifest 中配置策略。
- 本地目录 `F:\ML-SHARP\test-library\`：
  - `images/`：19 张
  - `manifest.json`：每张图的来源、场景、类型、分辨率、大小、用途、注意事项；顶部写入 `selection_policy`（默认从当前图库自动选图；不再默认使用旧合影）
  - `README.md`：用途、目录结构、默认选图策略、隐私与不覆盖原图等规则
  - `contact-sheet.jpg`：总览图
- 清单（文件大小字节）：

| 名称 | 大小 |
|---|---:|
| 01_autumn_lake.jpg | 20,857,715 |
| 02_macro_pine_droplets.jpg | 19,262,018 |
| 03_forest_path_dusk.jpg | 20,915,260 |
| 04_train_platform.jpg | 7,774,384 |
| 05_bike_flowers.jpg | 1,574,055 |
| 06_architecture_blue_sky.jpg | 698,669 |
| 07_cat_on_path.jpg | 1,734,934 |
| 08_night_storefront.jpg | 469,125 |
| 09_christmas_room.jpg | 1,082,833 |
| 10_portrait_by_car.jpg | 405,037 |
| 11_badges_still_life.jpg | 713,493 |
| 12_lake_boat.jpg | 1,049,303 |
| 13_ginkgo_wall.jpg | 6,601,365 |
| 14_roses_bokeh.jpg | 12,969,761 |
| 15_studio_portrait.jpg | 5,911,921 |
| 16_building_crane.jpg | 4,833,088 |
| 17_small_old_photo.jpg | 375,555 |
| 18_sunset_city.jpg | 8,110,333 |
| stress_01_200mp_golden_pagoda.jpg | 51,117,569 |

- 说明：`stress_01_200mp_golden_pagoda.jpg` 是多层金色宝塔的 200MP 压力图（早期素材分类时曾误标为 autumn lake，已更正）；`01_autumn_lake.jpg` 是另选的秋日湖景（8192×6144）。
- 手机端拷贝路径 `/sdcard/Pictures/SHARP-Test/library/`；旧合影 `p0-a.jpg`（949,417 B）仍在手机旧目录，但不再作为默认测试图。图库包含个人照片，仅本地私有测试使用，不应上传或提交到公开仓库。

### 3.2 生成精度修复（本轮最重要修复）

**现象**：同一张建筑照片，App 输出 33,030,941 字节、589,824 个高斯点，细节与“精度”不如 HF Space；Windows 官方参考同样图片为 66,061,086 字节、1,179,648 个高斯点。

**定位过程与证据**：
- 原生 `sharp_post` 源码 `app/src/main/cpp/core/pipeline_core.c:420-557` 中 `composer_run(delta, &init.base, ..., 768, 768, 2, &cp, 1)` 每像素 L=2，输出应为 768×768×2 = 1,179,648 个高斯点；`composer.c` 的 `np = L*bh*bw` 亦为 1,179,648，说明后处理本身没有减半。
- 旧 `SettingsRepository.kt:221-227` 默认 `plyOptimize=true, plyMergeRatio=0.5, plyMergeCap=0.5, plyPruneThreshold=0.1, plySorNeighbors=10, plySorStdRatio=2.0`；`PipelineManager.kt` 据此在 Stage 9 调用 `QnnJni.nativeOptimizePly` → `ply_optimize.cpp` → GaussSimplify；kNN merge ratio=0.5 正好把 1,179,648 合并到 589,824。
- 排查中曾实现 `NativePost` 桥接当前源码 `sharp_post` 的 native 构建（想排除预编译 `libsharp_qnn.so` 与源码不一致），实测点云生成 Stage 8 为 1145 ms，但随后 Stage 9 仍把结果减半；确认根因是默认 PLY 优化后，`NativePost` 无必要，已撤销（删除 `NativePost.kt`、`ort_bridge/sharp_post_jni.cpp`、`ort_bridge/stb_impl.cpp`，CMake 与 `PipelineManager` 恢复调用 `QnnJni.runPost`）。

**修改**：
- `app/src/main/java/com/sharp/qnn/data/SettingsRepository.kt`：将 `plyOptimize` 的两处默认值由 `true` 改为 `false`（DataStore 中当时只有 `sharp_models.preferences_pb`，无旧的优化开关持久化值，默认值立即生效）。
- 保留 PLY 优化作为可选项：用户仍可在设置里手动开启（开启后会按 0.5 合并，输出回到 589,824 点）。当前证据表明它显著损失细节，V2 计划中要求：若保留，需明确标注“性能/体积优先，可能损失细节”，并考虑调整默认合并比或增加三档。

**PMA110 验证（Android 17，QNN HTP）**：
- 冷启动测试 hook：`am start -S -n com.sharp.qnn/.MainActivity --es sharp_test_image /sdcard/Pictures/SHARP-Test/library/06_architecture_blue_sky.jpg`
- 日志：Stage 0 Decode 106 ms；Stage 1 Preprocess 39 ms；Stage 2 Patch Encoding 2678 ms；Stage 3 Image Encoding 72 ms；Stage 4 Feature Merge 207 ms；Stage 5 Feature Fusion 1530 ms；Stage 6 Disparity Estimation 1432 ms；Stage 7 Gaussian Delta 1529 ms；Stage 8 Point Cloud Generation 1163 ms；`PLY optimization disabled, skipping`；总计 10,855 ms；`SHARPTEST: Pipeline test result=true error=null`。
- 输出 `cache/sharp_work/output.ply` = 66,061,086 B，PLY 头 `element vertex 1179648`。
- 用新查看器打开后渲染效果明显改善，截图见 `android_new_ply_preview3.png`。用户已确认建筑样张测试通过（m01690）。

**新图库样张结果（均在 PMA110 / QNN / PLY 优化关闭）**：

| 样张 | 类型 | 推理总耗时 | 输出规格 | 结果观察 |
|---|---|---:|---|---|
| 06_architecture_blue_sky.jpg | 建筑清晰场景 | 10,855 ms | 66,061,086 B / 1,179,648 顶点 | 细节明显好于旧版，用户确认通过 |
| 10_portrait_by_car.jpg | 人像 + 强虚化背景 | 10,162 ms | 66,061,086 B / 1,179,648 顶点 | 人物主体保留，但背景大面积发黑/丢失 |
| 02_macro_pine_droplets.jpg | 微距（虚化背景） | 9,805 ms | 66,061,086 B / 1,179,648 顶点 | 水滴和树枝主体可见，右侧及虚化区域大量丢失发黑 |
| 15_studio_portrait.jpg | 棚拍人物 | 10,128 ms | 66,061,086 B / 1,179,648 顶点 | 人物细节和画面完整度良好 |

产物：`F:\ML-SHARP\outputs\dimensity\test_10_portrait.ply`、`test_02_macro.ply`、`test_15_studio.ply` 及对应 `*_preview.png`；日志中 `PLY optimization disabled, skipping`、`Pipeline test result=true`。

**注意**：
- 旧 `output_06_current_from_app.ply`（33,030,941 B）来自关闭优化之前的旧 APK；`output_06_newpost.ply`（63,486,254 B）是 PowerShell 重定向二进制损坏的文件，均不要作为有效样本。
- 1,179,648 顶点下内存占用与旧版不同，本轮尚未做系统化内存采样（P1 待办）。

### 3.3 预览升级（SuperSplat Viewer）与交互改造

**参考与资产**：
- 用户提供参考：<https://huggingface.co/spaces/notaneimu/ml-sharp-3d-viewer>。该 Space 的 README 说明使用 SuperSplat Viewer v1.11.0（内含 PlayCanvas Engine 2.15.1，revision 70fef1e）客户端渲染，自己只做服务端推理和打包下载；Space 端默认按 35mm 焦距算 FOV（截图显示 63.4°）。
- 已通过镜像获取 viewer 资产并放入 `app/src/main/assets/viewer/`：
  - `index.html`：32,135 B（展示页）
  - `index.css`：8,328 B
  - `index.js`：3,406,309 B（单文件模块打包，含引擎与 worker/wasm，无需额外文件）
  - `LICENSES.txt`：SuperSplat Viewer 与 PlayCanvas Engine 的 MIT 许可文本（另含 meshoptimizer MIT 文本）
  - 旧的自研 `splat.js`（25,280 B）保留但已不被页面引用，作为回退/对照备用。
- 许可：SuperSplat Viewer / PlayCanvas Engine 为 MIT；README 依赖表中保留并更新来源说明。

**本地服务（`PlyPreviewServer.kt`）**：
- 在保留 `/index.html`、`/scene.ply` 基础上新增路由：`/index.css`、`/index.js`、`/settings.json`；`PlyPreviewDialog.kt` 地址改为 `http://127.0.0.1:<port>/index.html?content=/scene.ply&settings=/settings.json&noanim`。
- `settings.json` 由服务器动态生成：`camera.fov`、`camera.position = [0,0,0]`、`camera.target = [0,0,5]`、`startAnim = "none"`、`background.color = [11,11,16,255]`、`animTracks = []`。
- FOV 计算：读取 PLY 二进制元数据，解析 `intrinsic` 的 9 个 float（行优先 3×3）与 `image_size` 的 2 个 uint，取 `fy = intrinsic[4]`、`height = image_size[1]`，按 `fov = 2 * atan(height / (2 * fy))`（度）计算并限制在 5°–120°，异常时回退 50°。建筑样张得到 43.60°。Space 截图中的 63.4° 是按默认 35mm 焦距算出的结果，取景来源不同，暂不作为本应用 FOV 定义依据；如后续需要严格对齐可再复核横/纵向 FOV 约定。
- 请求处理：实测发现 App 内 WebView 通过本地服务加载 3.4MB `index.js` 时出现响应截断/连接重置（201 → 2,685,227 字节），原因是 HTTP 请求头未读完即关闭连接触发 RST；已在响应前循环读取请求头直到空行，修复后完整下载。PLY 本身走原有流式输出。

**定制触控层（新增 `controls.js` + `controls.css`，index.html 引入）**：
- 背景：SuperSplat 自带交互在手机 WebView 中分为 Fly/Orbit 两种模式，摇杆位置会跟随触摸点动态出现，且没有“固定 + 可隐藏”的摇杆方案，也不符合“单指移动/旋转”的直觉。
- 实现（`controls.js`）：
  - 在 canvas 上以 capture 阶段监听 `pointerdown/move/up/cancel` 和 `wheel`，命中 canvas 时阻止事件继续传给 SuperSplat 自带输入层；禁用 `viewer.inputController.update`。
  - 接管 `cameraManager.update`：每帧按摇杆向量计算移动速度，沿相机 forward/right 方向移动位置；保持 SuperSplat 的相机状态与渲染管线（`cameraManager.camera`）。
  - 摇杆：固定屏幕左下角 dipper/dock；点击“隐藏摇杆 / 显示摇杆”切换，持久化 key `nrk_joystick_hidden`；摇杆外圈 122px、内圈可拖动，拖动时按向量平滑移动。
  - 单指：默认旋转视角（控制相机朝向），点击按钮可切换为平移模式（沿相机平面移动位置），按钮文字显示当前模式；持久化 key `nrk_single_mode`。
  - 双指：两指中点位移 → 平移；两指距离比例 → 缩放（沿视线前后移动，速度受距离影响）。
  - 滚轮（桌面/外接鼠标）：缩放；双击/回到初始按钮（若页面有）保持可用。底部工具栏文案改为本应用的操作说明。
  - 摇杆移动速度最终：`clamp(abs(camera.distance) * 0.55, 0.4, 18) * dt`；历史：初版 0.35（用户反馈偏慢）→ 0.9（用户反馈过快）→ 0.55（最终）。
- 定制按钮 UI：新增“隐藏摇杆/显示摇杆”“单指: 旋转/单指: 平移”两个半透明圆角按钮，位于左侧，和原有“单指拖动：旋转 · 双指捏合：缩放 · 双指拖动：平移 · 摇杆：前后/左右移动”提示一致。相关截图：`ctrl_rot.png`、`ctrl_hide.png`、`ctrl_joystick.png`。
- 调试入口（`BuildConfig.DEBUG` 才生效）：
  - `sharp_test_ply`：直接打开 `PlyPreviewDialog`（用于验证 PLY/预览）
  - `sharp_test_image`：直接触发一次 pipeline（用于无人值守生成测试）
  - 这两个 hook 同时解决了之前 `am start` 未触发的问题；同时增加 `onNewIntent` 处理并在 modelStore 未加载时等待最多 60 秒。

**已验证（PMA110，Android 17，WebView）**：
- 1,179,648 顶点建筑 PLY 渲染成功，画面完整且清晰（`android_new_ply_preview3.png`）。
- 单指拖动旋转：`input swipe 720 1500 980 1500 600` 后视角明显改变（`ctrl_rot.png`）。
- 点击“隐藏摇杆”：摇杆消失、按钮变为“显示摇杆”，底部提示出现（`ctrl_hide.png`）；再点恢复。
- 摇杆：`input swipe 371 2503 371 2400 1200` 后视角前移（`ctrl_joystick.png`）。
- 之前还验证了桌面 Chrome（本地 HTTP 服务，127.0.0.1:8791）中 SuperSplat 可正常加载同一 PLY 的场景。

**尚未验证 / 已知差异**：
- 双指捏合缩放、双指平移、单指平移模式的真机专项验证尚未完成（代码已实现，逻辑清晰；需按 V2 计划补测）。
- HF Space 移动端页面显示 “AR / VR” 按钮，本应用 WebView 未提供 WebXR/AR 入口（只保留 info/settings/fullscreen），不追求与 Space 完全一致的按钮集。
- HF Space 生成的建筑画面 FOV 显示 63.4°（按 35mm 默认）；本应用按 PLY 内参自动计算为 43.6°，取景与 Space 可能不同；用户已接受建筑测试效果。

### 3.4 天玑 9300 / MT6989 兼容（方案 A）

**用户决定**：优先高通 QNN；天玑只做简单兼容，软件栈以 ONNX Runtime CPU 兜底为主。

**已落地代码**：
- `app/src/main/java/com/sharp/qnn/pipeline/OrtBridge.kt`：Kotlin JNI 封装（加载 `libort_bridge.so`，暴露 ONNX Runtime C API 的会话创建/推理/释放）。
- `app/src/main/cpp/ort_bridge/`：`CMakeLists.txt`（C++17，链接 `libonnxruntime.so` 与 log/android）、`ort_bridge.cpp`（JNI 使用 ORT C API 运行单输入/多输出 ONNX 模型）。
- `app/src/main/jniLibs/arm64-v8a/libonnxruntime.so`：从 onnxruntime-android 1.32.0 AAR 中取出的 arm64 库。
- `app/build.gradle.kts`：增加 externalNativeBuild（CMake，目标 `ort_bridge`）；打包上述 so。
- `app/src/main/java/com/sharp/qnn/pipeline/PipelineManager.kt`：增加 backend 判断：
  - QNN 可用且 QNN 核心模型齐全 → 走原 QNN HTP 流程（主路径不变）。
  - 否则若 `files/ort_models/{pe,ie,rest_a,rest_b,rest_c}.onnx` 齐全 → 走 ONNX Runtime CPU 兜底（不编 DLC、Context，直接跑 ONNX 阶段；输出仍是 raw 中间文件，后处理 `sharp_post` 复用原逻辑）。
  - 否则抛 `ERR_ORT_MODELS_MISSING` 并提示模型放置位置。
  - `hasOrtModels()` 供 UI 判断。
- `HomeScreen.kt`：运行按钮可用条件放开为 QNN 模型齐全或 ORT 模型齐全；缺少 QNN 模型时若 ORT 可用则不再显示“未找到 QNN 模型”的阻塞提示。
- `I18n.kt` / `strings.xml` / `values-zh/strings.xml`：新增 `err_ort_models_missing` 双语文案。
- 已知：ORT 路径尚未在 UI 中做专门提示“当前为兼容模式”；模型需要用户自行放入 `files/ort_models`（未随 APK 打包，总大小约 2.6GB ONNX）。V2 计划补充模型导入引导/说明。

**ONNX 导出**（`F:\ML-SHARP\outputs\dimensity\onnx\`）：
- 命令：`F:\ML-SHARP\workspace\.venv-cuda\Scripts\python.exe F:\ML-SHARP\workspace\vendor\ML-Sharp-QNN\build_rest_pipeline.py -t onnx -a all -o F:\ML-SHARP\outputs\dimensity`
- 依赖与环境：`.venv-cuda`（Python 3.13.17）补充安装 onnx 1.23.2、onnxruntime 1.32.0、onnxsim 0.8.1、flatbuffers、ml_dtypes、protobuf（从清华镜像安装）；需要在 `ML-Sharp-QNN` 下为 `src` 建到 `vendor\ml-sharp\src` 的 junction，并为 `sharp_2572gikvuh.pt` 建硬链接（2,809,738,232 B）；这些是 untracked 大文件/链接，提交前必须移除或忽略。
- 导出耗时约 70.5 秒，5 个 ONNX 文件：

| 文件 | 大小（B） |
|---|---:|
| patch_encoder.onnx | 1,215,168,347 |
| image_encoder.onnx | 1,215,168,192 |
| rest_seg_a.onnx | 125,862,817 |
| rest_seg_b.onnx | 28,596,054 |
| rest_seg_c.onnx | 31,862,721 |

**独立基准 App**（`F:\ML-SHARP\outputs\dimensity\benchapp\`）：
- 自建最小 Android 工程（`com.nrk.sharpbench`，AGP 8.7.3，Gradle 8.14.3，minSdk 31，targetSdk 36，arm64-v8a），直接加载 ONNX Runtime Android AAR 1.32.0（`libs/onnxruntime-android-1.32.0.aar`，59,335,382 B），用各模型真实输入形状的 float32 零张量做加载/单次推理计时，逐项记录到 JSONL；规避 Java direct buffer 256MB 堆限制时改用 native `BigBuf`（JNI 分配 direct buffer）并对大输入生效。
- 结果（`bench_report.jsonl`，V2309A / MT6989 / Android 16）：
  - CPU 正常（Java direct buffer，>256MB 失败）：patch_encoder 加载 2948 ms + 推理 4497 ms = 7584 ms；image_encoder 3042 + 4501 = 7637 ms；rest_seg_a 286 + 6149 = 6605 ms；rest_seg_b/c 因 603,979,795 字节 direct buffer 失败，换 BigBuf 后 rest_seg_b 117 + 42,796 = 43,165 ms，rest_seg_c 91 + 40,080 = 40,638 ms。
  - XNNPACK 无明显收益：rest_seg_a 607 + 6688 = 7364 ms；image_encoder 3076 + 15,882 = 19,111 ms；patch_encoder 2508 + 15,836 = 18,430 ms。
  - NNAPI（MediaTek NeuralNetworks HAL/shim）：能编译出 98 个分区（831 节点中 638 个被支持），但无 flag 时内存压力导致进程被杀；`USE_FP16` 时 patch_encoder 加载 62,220 ms + 推理 21,031 ms = 83,424 ms，image_encoder 加载 62,428 + 推理 21,181 = 83,766 ms，rest_seg_a 2677 + 3192 = 6072 ms，rest_seg_b 失败 `OP_FAILED`，rest_seg_c 失败 `OP_FAILED`；`USE_FP16|USE_NCHW` 下 rest_seg_a 更慢（1431/19,219），rest_b/c 仍失败。结论：NNAPI 在此设备/ORT 版本上不可作为可用后端。
  - 其他：`adb` 推送与存储：5 个 ONNX 共约 2.63GB，设备可用存储 58GB；加载超 600MB 输入的 Java heap 限制 256MB（`largeHeap` 512MB 也不足）因此主 App 中 ORT 也必须使用 native/直接缓冲路径。

**主 App 天玑全流程实测（V2309A，ORT CPU backend）**：
- 安装 main APK 到 V2309A（`10ADBL33RR001X4`），将 5 个 ONNX 推送到 `/data/local/tmp` 后由 `run-as com.sharp.qnn` 拷入 `files/ort_models/`，测试图 `files/test_images/test.jpg`（949,417 B，旧合影 p0-a）。
- 日志（`F:\ML-SHARP\outputs\dimensity\ort_full_test_logcat.txt`）：`Using ONNX Runtime CPU backend`，完整流程成功：
  - Stage 0 Decode 696 ms
  - Stage 1 Preprocess & Split 152 ms
  - Stage 2 Patch Encoding 134,894 ms
  - Stage 3 Image Encoding 5,103 ms
  - Stage 4 Feature Merge 255 ms
  - Stage 5 Feature Fusion 5,054 ms
  - Stage 6 Disparity Estimation 30,133 ms
  - Stage 7 Gaussian Delta 32,593 ms
  - Stage 8 Point Cloud Generation 1,244 ms
  - Stage 9 PLY Optimize 4,144 ms（当时默认仍为开）
  - 总计 214,275 ms；`SHARPTEST: Pipeline test result=true error=null`
- 输出：当时默认 PLY 优化开启，`output.ply` 33,030,941 B / 589,824 顶点；已拉取到 `F:\ML-SHARP\outputs\dimensity\test_output_ort.ply`。第二天默认关闭后，天玑尚未复测（预期 1,179,648 顶点 / 66,061,086 B）。
- 限制：约 3.5 分钟生成，远慢于 QNN 的约 10 秒；兼容模式只是可用，不是主开发平台。模型不随 APK 分发；维保文件 `HomeScreen` 的 QNN 模型提示在 ORT 模型存在时被隐藏，但设置页/权限流程仍需实测走查。

### 3.5 与 NRK Research Lab 的关系

- 本轮早前按用户要求创建了独立仓库 `E:\NRK-Research-Lab`（`git init -b main`，commit `f28b2a8`）：
  - `README.md`、`ROADMAP.md`、`STATUS.md`、`.gitignore`
  - `decisions/ADR-0001-project-boundary.md`
  - `docs/architecture/2026-12-15-technical-plan.md`
  - `docs/charter/NRK_Research_Lab_项目章程与技术预研路线_V1.0.md`
- 定位：ML-SHARP 作为空间方向的单帧基线/技术储备原型，QNN 继续作为主开发平台；本轮 SuperSplat 预览、ONNX 兼容与精度修复直接提升该基线的可用性。Research Lab 的 P0 审计、P1 Live Analyzer 等尚未启动（需要样本/用户确认）；未有大规模模型下载。
- 许可证提醒：SHARP 权重受 Apple 研究/非商业条款约束，ML-Sharp-QNN 仓库 GPL-3.0；SuperSplat Viewer/PlayCanvas 为 MIT，onnxruntime 为 MIT。正式产品化前需继续保留上游许可合规记录。

### 3.6 环境与构建

- 主机：`G:\dsh2` 工作目录；Android 工具链位于 `E:\NRKDev\`（JDK 21、Gradle 8.14.3、Android SDK、NDK 28.2.13676358、CMake 3.22.1）；Python 环境 `F:\ML-SHARP\workspace\.venv-cuda`（torch 2.8.0+cu128、onnx/onnxruntime 等，NVIDIA RTX 4060 Laptop 8GB）。
- 构建命令（PowerShell，offline + 绕过失效代理）：
  - `JAVA_HOME=E:\NRKDev\toolchain\jdk21`，`ANDROID_HOME=E:\NRKDev\Sdk`，`GRADLE_USER_HOME=E:\NRKDev\cache\gradle`
  - `E:\NRKDev\toolchain\gradle-8.14.3\bin\gradle.bat --no-daemon --offline "-Dhttp.nonProxyHosts=*" "-Dhttps.nonProxyHosts=*" assembleDebug`（工作目录 `F:\ML-SHARP\workspace\vendor\ML-Sharp-QNN`）
- ADB：`E:\NRKDev\Sdk\platform-tools\adb.exe`。本轮 PMA110 序列号 `3B167H00A7100000`，V2309A 序列号 `10ADBL33RR001X4`。写报告时执行 `adb devices` 显示 `List of devices attached` 为空（设备已断开/拔出）；不影响已保存的测试结果。
- 常用测试 hook 命令：
  - 生成：`adb shell am start -S -n com.sharp.qnn/.MainActivity --es sharp_test_image /sdcard/Pictures/SHARP-Test/library/<file>`
  - 预览：`adb shell am start -S -n com.sharp.qnn/.MainActivity --es sharp_test_ply /data/user/0/com.sharp.qnn/cache/sharp_work/output.ply`
  - 注意在 PowerShell 中传输二进制 PLY 不要用 `>` 重定向（用 Python subprocess `adb exec-out` 或 `adb pull` 到文件）。

### 3.7 本轮主要文件改动（git 状态）

仓库：`F:\ML-SHARP\repo\ML-Sharp-QNN`（工作区与 `F:\ML-SHARP\workspace\vendor\ML-Sharp-QNN` 为同一份源码）；最近提交 `510f0b5 Build offline without QNN SDK/NDK, add in-app 3D preview`。

- 已修改（12）：`README.md`、`app/build.gradle.kts`、`app/src/main/assets/viewer/index.html`、`app/src/main/java/com/sharp/qnn/MainActivity.kt`、`data/SettingsRepository.kt`、`pipeline/PipelineManager.kt`、`ui/home/HomeScreen.kt`、`ui/preview/PlyPreviewDialog.kt`、`ui/preview/PlyPreviewServer.kt`、`util/I18n.kt`、`res/values-zh/strings.xml`、`res/values/strings.xml`（`git diff --stat`：816 insertions, 114 deletions）。
- 未跟踪（9）：`app/src/main/assets/viewer/{LICENSES.txt,controls.css,controls.js,index.css,index.js}`、`app/src/main/cpp/ort_bridge/`、`app/src/main/java/com/sharp/qnn/pipeline/OrtBridge.kt`、`sharp_2572gikvuh.pt`、`src/`。
- 提醒：`sharp_2572gikvuh.pt`、`src/` 是权重硬链接/源码 junction（后者链接到 `vendor/ml-sharp/src`），提交前需移除或加入 `.gitignore`；`libonnxruntime.so` 是否已加入索引/忽略需在提交前检查。测试大文件、APK、模型不要进 Git 仓库。

## 4. 当前问题与风险

| 项 | 现状 | 影响 / 建议 |
|---|---|---|
| 虚化照片背景发黑 | 10_portrait、02_macro 背景丢失明显；15_studio 良好 | 先用 Windows FP32 同图对照确认是模型限制还是量化/后处理；再决定是否引入预处理/裁剪或标注限制；HF Space 对照也可做 |
| 预览手势覆盖不足 | 旋转/摇杆/显隐已验证；双指缩放/平移和单指平移模式未真机专项验证 | 按 V2 测试矩阵补测并修 bug；必要时调整手柄命中区域 |
| 摇杆速度 | 最终 0.55（范围 0.4–18），用户上一轮反馈 0.9 过快 | 请用户复测 0.55；如需再调，保持 0.4–0.6 之间 |
| 1.18M 顶点内存/性能 | 生成时间约 10–11 秒；未重新采样高 PSS | 计划增加内存/温度采样与 10 次稳定性；评估是否把 PLY 优化做成显式“省内存模式” |
| 天玑兼容 | ORT CPU 214 秒成功（旧默认 PLY 优化）；新默认未复测；模型需手工放入 `files/ort_models` | 补一次新默认全流程 + 使用说明；保持 QNN 主路径，不做天玑深度优化 |
| 模型/许可/文件管理 | ONNX 2.6GB 不随 APK；权重硬链接与 src junction 在仓库内 | 提交前清理 untracked 大文件；文档写清模型来源与许可 |
| 旧文档过时 | `README.md`/`DEEPSEEK_PLAN.md` 仍描述旧自研预览与 589,824 顶点 | 已在本轮更新计划 V2，并在旧文件顶部加指引；README 建议随后按 V2 更新正文 |
| 设备离线 | 报告生成时 adb 无设备 | 用户连接设备后再做真机补测 |
| 大图解码慢 | 46MB 图 Decode 约 4.5 秒（旧 P0 数据） | 继续 P1 大图降采样优化，暂未改 |

## 5. 下一步

详细任务、验收标准与风险见同目录 `DEEPSEEK_PLAN_V2_2026-12-15.md`。短期优先级：

1. **质量对照**：用同一张 10_portrait / 02_macro / 06_architecture 在 Windows 官方 FP32 流程并渲染，判断虚化背景丢失是模型固有还是精度/量化路径导致。
2. **预览手势补测**：在 PMA110 真机验证双指捏合缩放、双指平移、单指平移模式，并检查横竖屏与隐藏摇杆后手势不穿透错误控件。
3. **收尾与提交**：清理 `sharp_2572gikvuh.pt` / `src` junction 等 untracked 内容，必要时更新 `.gitignore`，提交代码；更新 README 的预览/OR T说明；把最终 APK 另存到 `outputs/android/`。
4. **天玑新默认复测**：用当前 APK + ONNX 模型在 V2309A 复跑一次，记录新默认 PLY 输出（预期 66MB / 1,179,648 顶点）与耗时/内存。
5. **继续 P1**：1.18M 顶点稳定性和内存、46MB 大图解码降采样、release 签名与一键编译端到端验证。

## 6. 验证记录索引（便于复查）

- PMA110 建筑验证（新默认）：`android_new_ply_preview3.png`；`android_new_ply_preview.png`（旧 33MB 版对照）；`android_new_ply_preview2.png`（主界面）。
- 预览控件：`ctrl_rot.png`、`ctrl_hide.png`、`ctrl_joystick.png`。
- 新样张：`test_10_portrait_preview.png`、`test_02_macro_preview.png`、`test_15_studio_preview.png`；对应 PLY 文件在上一节。
- HF Space 参考：`ref-viewer/` 下 `viewer_index.html`、`viewer_index.css`、`viewer_index.js`、`viewer_README.md`。
- 天玑：`bench_report.jsonl`、`ort_full_test_logcat.txt`、`test_output_ort.ply`、`onnx/`、`benchapp/`。
- 构建日志未单独保存为标准日志文件，关键构建结果已在本报告记录；APK 本身保存于上表路径。

---

（报告由本轮对话中的实际测试记录与源码状态整理；未标注为“已验证”的项均为尚未完成或待确认。）
