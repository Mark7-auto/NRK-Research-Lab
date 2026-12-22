# AG01_PROJECT_AUDIT — NRK Spatial 工程审计与可复用资产报告

- **任务代号**：NRK Live Spatial Reconstruction / AG-01
- **审计日期**：2026-12-18
- **工程根目录**：`G:\NRK-Spatial`
- **报告性质**：只读工程审计（未修改任何源码、历史实验数据、Android 工程或 Git 状态）
- **状态标签约定**：
  - `VERIFIED`：本轮直接读取源码、配置、日志或实验数据文件确认的事实
  - `DOC-VERIFIED`：既有项目文档/报告中明确记录但本轮未重新跑实机/推理复测的事实
  - `HYPOTHESIS`：基于实测数据的技术推断，待实验验证
  - `BLOCKED` / `GAP`：明确缺失的输入、能力或阻塞条件

---

## 1. 工程结构与当前实际进度总览

`G:\NRK-Spatial` 为 2026-12-17 整合后的统一本地 Git 仓库（`main` 分支，HEAD `fcf2d8b`，454 个跟踪文件，总占用约 12.8 GB；`ML-SHARP/test-library/`、`ML-SHARP/outputs/`、`ResearchLab/outputs/` 已被 `.gitignore` 忽略，`VERIFIED`）。

### 1.1 四大核心子目录定位

| 目录 | 定位 | 关键内容与状态 |
|---|---|---|
| `ML-SHARP/` | 单帧 3DGS 端侧与桌面参考基线 | `workspace/vendor/ml-sharp`（Apple 上游参考 `aed6527`）、`workspace/vendor/ML-Sharp-QNN`（Android QNN + ORT 工程 `com.sharp.qnn` v1.2.2(3)）、`delivery/2026-12-17-OPPO-preview-1.2.2/`（留样 APK）、`test-library/`（19–21 张静态测试图）、`outputs/`（A-01 与天玑测试 PLY） |
| `ResearchLab/` | 独立空间摄影预研实验室 | `ROADMAP.md` / `STATUS.md`、技术规划与章程、`prototypes/`（`depth-estimation` B-01 → `depth-refinement` B-02 → `reprojection-benchmark` B-02.5 → `adaptive-camera` B-02.6 → `freeze-motion-preview` B-03A → `freeze-motion-b03a1` B-03A.1）、`research/spatial/freeze-motion/` 完整报告与许可证矩阵 |
| `experiments/C04A/` | 单帧 3DGS 视角极限与轨迹诊断实验 | 真实 PLY 在 SuperSplat 下的姿态网格（`0.5%–8%` 视差）、角度扫描（`1°–12°`）、5 种相机轨迹（`P0–P4`）定量图像损伤与性能指标 |
| `tools/` | 离线验证与多媒体工具 | `smoke.py`（自检脚本）、`ffmpeg-win-x86_64-v7.1.exe`、`spatial-tests/`（`camera-controller.test.mjs` 21/21 单测、桌面复刻服务 `desktop_server.mjs`、移动视口检查、录屏） |

### 1.2 交接文档与当前源码进度差异核对（`VERIFIED`）

| 历史文档记载 | 当前源码 / 产物实际状态 |
|---|---|
| `ROADMAP.md` / `STATUS.md` 仍保留 `E:\NRK-Research-Lab`、`F:\ML-SHARP`、`G:\NRK-B03A1` 盘符 | 所有代码与数据已整合至 `G:\NRK-Spatial`；仅部分旧报告与 Python/HTML 仍残留历史绝对路径（如 `DEEPSEEK_HANDOFF_AUDIT_2026-12-17.md` 已指出 `v2/index.html` 现已指向 `G:/NRK-Spatial/ResearchLab/outputs/...`） |
| `DEEPSEEK_HANDOFF.md` 将“自动运镜 + 陀螺仪浏览”列为待启动第一件事 | **已完成桌面端开发与自检**：`C-01`（`virtual-camera.js`）、`C-02`（自动运镜）、`C-03`（陀螺仪）、`C-03.1`（陀螺空间环绕 + 中断保护 + 21/21 单测 + 桌面真 PLY 验证）已落地至 `ML-Sharp-QNN` 查看器资产与 `ML-SHARP/outputs/local-builds/sharp-20261217-125428072.apk`；仅 **Android 真机安装与实测尚未执行** |
| `PROGRESS_REPORT_2026-12-15.md` 主要记录 JPEG/PNG 预处理与 `prep_input.cpp` | **HEIC/HEIF 直接输入已落地**：`PipelineManager.kt` 第 162 行调用 `HeifInput.kt` 中的 `prepareImage()`，通过 Android `ImageDecoder` 解码 HEIC/HEIF 并保留原始 EXIF 焦距元数据 |
| `STATUS.md` 未展开单帧 3DGS 大角度定量退化曲线 | `experiments/C04A/` 已完成 3 个典型样本（人像、微距、建筑）的系统化视角边界扫描与 `P0–P4` 轨迹定量分析 |

---

## 2. 已有核心成果与技术边界审计

### 2.1 Apple ML-SHARP 单帧空间重建（桌面 FP32 与 Android QNN/ORT）

#### 架构与表示本质（`VERIFIED`，源码 `ml-sharp/src/sharp/models/`）
- `RGBGaussianPredictor`（`predictor.py`）接收 `1536×1536` RGB 图像与 `disparity_factor = f_px / W`，由 `MonodepthDensePredictionTransformer`（`monodepth.py`）结合图像特征预测**两层（`num_layers = 2`）**基础高斯与残差，经 `GaussianComposer`（`composer.py`）在 `768×768×2` 网格上合成固定 **`1,179,648` 个 3D 高斯点**（`66,061,086 B` 二进制小端 PLY，每顶点 14 个 float 属性：`x,y,z, f_dc_0..2, opacity, scale_0..2, rot_0..3`，外加 `intrinsic`、`extrinsic`、`image_size`、`disparity` 元数据）。
- 关键结构特征：SHARP 仅用**两层前向预测（主可见层 + 次遮挡补偿层）**表达单帧场景，其第二层只能近似极有限的边缘遮挡，无法凭空恢复真实被遮挡的多层几何。

#### Android 端侧管线与性能基线（`VERIFIED` 源码 + `DOC-VERIFIED` 实测）
- **高通 QNN 主路径**：`PipelineManager.kt` 串联 9 阶段（`prepareImage` → `runPre` → `PE` → `IE` → `Merge` → `REST_A` → `REST_B` → `REST_C` → `runPost`），5 个 W8A16 DLC 在 Hexagon HTP V81（OPPO Find X9 Ultra / PMA110）上按需加载与释放上下文（`QnnContext_free`），关闭默认 `plyOptimize`（GaussSimplify 0.5 合并）后，约 10–12 秒生成完整 1,179,648 顶点模型（`PROGRESS_REPORT_2026-12-15.md` 记录常规测试图 9.8–10.9 s；50MP HEIC 实测 11–12 s）。
- **HEIC/HEIF 输入实现（`HeifInput.kt`）**：
  - 支持 `.heic` / `.heif` / `.hif` 扩展名及 `ftyp` box（`heic/heix/hevc/hevx/mif1/msf1`）嗅探；
  - 读取 `ExifInterface` 的 `TAG_FOCAL_LENGTH_IN_35MM_FILM` 与 `TAG_FOCAL_LENGTH`，并基于**原始显示分辨率 `(w, h)`** 计算 `f_px`（保证与后续 PLY `intrinsic` 单位一致）；
  - 使用 Android `ImageDecoder`（`SRGB`）解码并限制长边 `≤ 3072 px` 以约束原生 float RGB 内存峰值，转写临时 PNG 后送入 `QnnJni.prepImage`。
  - **关键审计发现**：`HeifInput.kt` 与 `ml-sharp/src/sharp/utils/io.py` 当前**只读取静态主图像帧**，完全忽略了 Android Motion Photo 尾部追加的 MP4 数据流、XMP `Camera:MotionPhoto` / `MicroVideoOffset` 元数据，以及 Apple Live Photo 配套 `.mov` 文件。
- **天玑 9300 兼容路径**：`OrtBridge.kt` + `ort_bridge.cpp` 封装 ONNX Runtime 1.32.0 CPU 兜底（5 个 ONNX 模型总计 ~2.63 GB，未随 APK 打包），在 vivo V2309A 上跑通全流程耗时 `214,275 ms`（约 3.5 分钟，旧优化开配置），且 NNAPI 分区在 `rest_seg_b/c` 上失败（`OP_FAILED`）。表明**移动端 NPU 算力仅能勉强承载单帧级推理，多帧重型神经网络在天玑甚至高通上均面临严峻延迟与内存墙**。

#### 已知单帧质量边界（`VERIFIED`，A-01 与 `C04A`）
1. **浅景深/虚化与复杂纹理丢失**：A-01 对照证实 `10_portrait_by_car`、`02_macro_pine_droplets` 的背景大面积变黑/细节丢失属于 **SHARP 模型自身对虚化区域的固有简化**，并非 QNN 量化主因（`DOC-VERIFIED`）。
2. **`C04A` 视角边界定量崩溃规律（`VERIFIED`，`experiments/C04A/data/C04A_visual_metrics.csv`）**：
   - 在推荐的 `1%–2%` 投影视差内，`baseInteriorToBlackPct`（初始前景/可见区域内部出现黑洞的比例）尚处于可控范围：人像 `10_portrait` 为 `0.12%–0.36%`，微距 `02_macro` 为 `0.33%–1.10%`。
   - 一旦将摄影机移动扩大到 **3°–8°（对应目标 2–3× 及以上视角扩展）**，单帧模型内部撕裂与黑洞迅速恶化：

| 样本 (`C04A_visual_metrics.csv`) | `1%` 视差内部黑洞 | `2%` 视差内部黑洞 | `3°` 扫描内部黑洞 | `5°` 扫描内部黑洞 | `8°` 扫描内部黑洞 | 核心失效现象 |
|---|---|---|---|---|---|---|
| `test_10_portrait`（人像，FOV_y 20.31°） | `0.120%–0.145%` | `0.310%–0.359%` | `3.680%–4.302%` | `1.564%–7.807%` | `3.947%–14.068%` | 向右扫时人物/车体边缘后方严重露黑，锐度与亮度明显跌落 |
| `test_02_macro`（微距，FOV_y 8.61°） | `0.329%–0.381%` | `1.009%–1.099%` | `20.253%–25.294%` | `24.837%–29.991%` | `41.800%–42.622%` | 松针前景与虚化背景之间出现大面积撕裂与漏空，高斯点扩散 |
| `06_architecture_blue_sky`（建筑，FOV_y 63.43°） | `6.399%–7.305%` | `12.451%–85.989%`（左向需 54.7°） | `5.297%–5.549%` | `8.777%–9.257%` | `13.726%–14.477%` | 远景建筑按“1%–2% 近远层视差”反推需极大转角，直接撞穿单帧视锥边界 |

   - **核心启示**：单纯在 3DGS 查看器中靠 `VirtualCamera` 解算器将目标视差从 `1%` 提到 `3%–5%` 是不够的；没有真实被遮挡背景像素的注入，视角一放大就会暴露出高达 10%–40% 的内部无覆盖黑洞与几何撕裂。

### 2.2 统一虚拟摄影机与 SuperSplat 查看器（`C-01`–`C-03.1`）

- 查看器已升级为 **SuperSplat Viewer 1.11.0**（PlayCanvas Engine 2.15.1，MIT），在移动端 1.18M 顶点实测可打开（`PROGRESS_REPORT_2026-12-15.md`），桌面端（Intel UHD 集显浏览器）P50 同步渲染耗时 `12.16 ms`（人像）至 `22.19 ms`（微距，约 45–82 fps，`C04A_performance_summary.json`）。
- `virtual-camera.js` 实现了工程上极其成熟的相机控制架构：
  - `initialPose` / `basePose` / `currentPose` 三层分离，避免自动运镜与陀螺仪产生累计漂移；
  - `solveParallax()` 对 PLY 采样最多 4096 个点，按深度最近 25% 与最远 25% 中位数计算实际投影视差 `|far_disp - near_disp|`（`near-far-quarter-median/width`）；
  - `orbitPoseAroundAnchor()` 以锚点为中心做轨道环绕，保持锚点投影稳定（`C04A` 验证 `P0` 轨道漂移 `0.0 px`，而纯横向平移 `P1` 在 2% 视差下产生 `16.7–21.4 px` 主体漂移）。

### 2.3 PC ResearchLab 2.5D 研究线（`B-00`–`B-03A.1`）

- **B-01**：Depth Anything V2 Small（Apache-2.0，24.78M 参数，99 MB）在 RTX 4060 Laptop 8 GB 上 FP32 推理中位 `31.3–49.5 ms`，峰值显存仅 `250.5–264.0 MB`（`VERIFIED`）。
- **B-02 / B-02.5 / B-02.6**：证明了仅靠单目相对深度 + 简化 z-buffer 无法支撑 `±4°` 视差（无覆盖率达 `15%–22%`），必须使用 `A1（中心50%中位）+ D3_LOG（P2/P98对数压缩）+ P1（双线性 splat）` 并将目标视差控制在 `0.5%–2%`。
- **B-03A.1**：改用相对坐标投影 + GPU 连续深度衰减加权前向散射 + 局部背景延展（`24×8` 窗口，按深度三次方偏向较远像素），消除了帧 44→45 过零尖峰（中心帧差降幅中位数 `76.4%–81.1%`），最大空洞 `0.415%`。但其本身明确指出：**“只延展已有颜色，不推断真实遮挡背景”**——若要突破 `2%` 视差进入 `2–3×` 移动范围，必须引入来自 Live 多帧的真实背景样本或多层 LDI 补全。

---

## 3. 可复用模块清单（直接支撑 Live 多帧研究）

| 可复用资产 | 当前位置 | 可复用能力 | 许可与边界 |
|---|---|---|---|
| **C04A 浏览器渲染与评估脚手架** | `experiments/C04A/scripts/`（`c04a_common.py`, `c04a_harness.js`, `analyze_results.py`, `experiment_server.mjs`） | 无头加载 PLY 到真实 SuperSplat，精确复现 `VirtualCamera` 投影、计算 `robustParallax`、`baseInteriorToBlackPct`、`hfLapVarRatio`、`subjectDriftPx` | 自研脚本；**第一轮实验可直接复用**做单帧 vs 多帧融合 PLY 的客观量化对比 |
| **PLY 解析与高斯工具集** | `ML-SHARP/workspace/vendor/ml-sharp/src/sharp/utils/gaussians.py`, `camera.py`, `gsplat.py` | 读写 14 属性 SHARP PLY、提取 `intrinsic`/`extrinsic`/`disparity`、PyTorch + gsplat 可微光栅化渲染 | Apple Software License（代码允许修改/用于研究；**不得用于商业产品，权重受 AML-R 限制**） |
| **B-01 深度估计封装** | `ResearchLab/prototypes/depth-estimation/b01_depth/` | Depth Anything V2 Small 本地缓存与 FP32 CUDA 推理管线（~35ms/帧，260MB VRAM） | **Apache-2.0**（代码与 Small 权重均可商用），可直接用于视频帧快速深度先验提取 |
| **B-02.5 / B-02.6 / B-03A.1 几何与重投影模块** | `ResearchLab/prototypes/reprojection-benchmark/b025/`, `adaptive-camera/b026/`, `freeze-motion-b03a1/renderer.py` | 合成遮挡几何 S0–S7 单测、连续加权前向 splat CUDA/PyTorch 内核、自适应视差解算与联系表生成 | 自研代码，可直接用于路线 D（2.5D LDI + 多帧背景补全）原型与测试 |
| **VirtualCamera 视差标定内核** | `ML-Sharp-QNN/app/src/main/assets/viewer/virtual-camera.js` | 点云视差标定与无漂移轨道轨迹公式；支持 Node 单测 | `ML-Sharp-QNN` 仓库为 GPL-3.0；若用于商业线需保持模块边界清晰或基于自主推导的数学式重写（`c04a_common.py` 已有对应 Python 移植） |
| **多媒体基础工具** | `tools/ffmpeg-win-x86_64-v7.1.exe` | 视频解码、时间戳/流信息探测、无损帧提取与评测视频编码 | LGPL/GPL 命令行外部工具（具体构建配置需按 P0 核查），零安装即可做 PC 实验 |
| **HEIC 与 EXIF 焦距解析参考** | `ML-Sharp-QNN/.../HeifInput.kt`、`prep_input.cpp`、`ml-sharp/src/sharp/utils/io.py` | `pillow_heif`（PC）与 `ImageDecoder`（Android）解码、EXIF Orientation 纠正及 35mm 等效焦距换算 | PC `ml-sharp` 已预装 `pillow_heif`（待核对 `.venv-cuda` 依赖） |

---

## 4. 关键缺口、许可证红线与硬件硬约束

### 4.1 关键工程与数据缺口（`GAP` / `BLOCKED`）
1. **真实 Live Photo 样本量为零**：`ML-SHARP/test-library/` 仅含 19–21 张静态照片，`ROADMAP.md` 中 `P1 Live Analyzer` 长期处于 `BLOCKED`。**缺少包含完整高分辨率主图 + 嵌入式/配对短视频 + 时间戳元数据的真实 OPPO/vivo/iPhone Live Photo 样本，是当前最大阻塞。**
2. **缺少保留真实新视角的客观真值对照集**：既有静态图只有单视角 GT，无法直接量化“遮挡解除区域恢复是否真实（而不是靠平滑/虚化掩盖）”。需要采集或筛选带有轻微横向位移的 Live Photo（以其尾帧或额外移位实拍图作为 Held-out Ground Truth）。
3. **主图与视频帧对齐链路空白**：工程内尚无 Motion Photo（XMP `MicroVideoOffset` / `Container:Directory`）与 Apple Live Photo（`.heic` + `.mov` + `still-image-time`）的容器解析与帧间配准代码。
4. **Android C-03.1 真机未验证**：查看器触控与陀螺仪环绕尚未经过 PMA110 实机触控与传感器噪声测试（非本轮范围，但影响后续真机端到端体验判断）。

### 4.2 许可证红线（`VERIFIED`）
- **Apple `ml-sharp` 权重（`sharp_2572gikvuh.pt`）**：受 **AML-R（Apple Machine Learning Research Model License）** 约束，**严格限定非商业科学研究与学术开发**，禁止任何商业化或产品开发，且衍生模型同受限制。
- **`ML-Sharp-QNN` 仓库**：**GPL-3.0** 强传染性开源协议。
- **Depth Anything V2**：仅 **Small（`vits`）** 为 **Apache-2.0**；Base/Large/Giant 为 **CC-BY-NC-4.0**。
- **战略含义**：`NRK Live Spatial Reconstruction` 的**多帧分析、位姿估计、动态遮挡掩码、背景融合与质量门控模块必须坚持选用 Apache-2.0 / MIT / BSD-3-Clause 组件构建**，使其既能作为研究原型增强 SHARP（研究线），也能无缝迁移至 B-03A.1 或未来商业级单帧引擎（产品线）。

### 4.3 算力与端侧硬约束
- **PC 研究环境（`VERIFIED`）**：Windows 主机，**NVIDIA RTX 4060 Laptop 8 GB VRAM**（空闲约 7 GB）、Python `.venv-cuda`（torch 2.8.0+cu128）及 `.venv-b01-depth`。任何要求 `> 8 GB` 显存的方案（如大分辨率多帧全注意力模型）在本地研究机上都会触发 OOM 或严重降分辨率。
- **Android 目标平台**：
  - 高通旗舰（Snapdragon 8 系列 / Hexagon HTP）可在 ~10–12 s 完成单次 SHARP 推理；但若执行 N 帧 SHARP（如 5 帧 × 11 s ≈ 55 s），端到端体验不可接受，且 QNN HTP 不支持反向传播/PyTorch 动态优化（如 3DGS 训练）。
  - 联发科天玑 9300（ORT CPU ~214 s）更无法承受重型多帧神经网络。
  - **结论**：移动端可部署路径只能是“轻量光流/特征匹配 + 几何对齐 + 局部背景增补/渲染”或由 PC `Local Worker` 承担重计算。
