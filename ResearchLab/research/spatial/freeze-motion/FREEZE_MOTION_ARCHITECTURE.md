# Freeze Motion 独立原型架构设计

- 任务编号：NRK Research Lab / B-00
- 日期：2026-12-16
- 状态：设计文档（未实现代码；不修改 NRK 正式项目/现有 ML-SHARP）
- 关联文档：`FREEZE_MOTION_TECHNICAL_RESEARCH.md`、`FREEZE_MOTION_LICENSE_MATRIX.md`、`FREEZE_MOTION_BENCHMARK_PLAN.md`、`FREEZE_MOTION_B01_PROPOSAL.md`

## 1. 架构目标与非目标

### 1.1 目标

- 从单张普通照片（JPEG/PNG）或 Live 图关键帧生成 3 秒、720p、30 FPS、保留原始画幅的定格运镜短视频（MP4）。
- 小幅度水平环绕：±1°、±2°、±4° 三档实验；主体姿态稳定、前景/背景产生自然视差。
- 本地离线处理，低运营成本；模块可替换、可测试、可审计。
- Windows 优先，核心算法与平台解耦，未来可迁移 Android/Web。

### 1.2 非目标（第一版）

- 不追求 360° 重建。
- 不强制输出可编辑 3D 资产。
- 不在 B-00/B-01 实现路线 B（单帧 3DGS）或路线 C（Live 多帧重建）。
- 不接入 SHARP/ML-Sharp-QNN 权重到 Freeze Motion。
- 不修改 NRK 正式 Android/Web/FilmStage/ML-SHARP 工程。

## 2. 总体方案（路线 A 主架构）

```
输入单图/关键帧
   │
   ▼
[Input Normalizer] ── EXIF 方向/尺寸/焦距/画幅记录
   │
   ├──────────────► [Depth Estimator] ── Depth Anything V2 Small（主）/ ZoeDepth（备）
   │                        │
   │                        ▼
   │                 [Depth Post-Processor] ── 上采样 + RGB 引导边缘对齐 + 归一化
   │                        │
   └──────────────► [Subject Matte] ── MODNet（人像首期候选）/ BiRefNet（通用备选）
                            │
                            ▼
                    [Layer Builder] ── 前景 alpha 层 + 背景层 + 深度网格/LDI + 空洞掩膜
                            │
                            ▼
                    [Camera Planner] ── ±1°/±2°/±4° 水平轨迹（90 帧 @30fps）
                            │
                            ▼
                    [Parallax Renderer] ── 分层深度重投影 + 遮挡检测 + 合成
                            │
                            ▼
                    [Disocclusion Handler] ── 小角度策略 / Live 背景 / 轻量补全（后续）
                            │
                            ▼
                    [Video Encoder] ── H.264 MP4（720p/30fps/3s）
                            │
                            ▼
                    [QA / Metrics + Run Manifest]
```

### 2.1 模块职责

| 模块 | 输入 | 输出 | 职责与约束 |
|---|---|---|---|
| Input Normalizer | 原始图片路径 | 规范化图像、元数据 JSON | EXIF 方向；保留原画幅；记录原图尺寸、焦距、裁切/缩放策略；不修改原文件 |
| Depth Estimator | 规范化 RGB | 相对深度/视差图 | 模型适配器接口；默认 DA V2 Small；输出原始与归一化深度 |
| Depth Post-Processor | 深度图 + RGB | 对齐后的深度图 | 尺寸对齐；边缘保持滤波（guided/joint bilateral）；记录参数 |
| Subject Matte | RGB | alpha matte（可带 trimap） | 人像优先 MODNet；通用前景备选 BiRefNet；失败可退回背景-only 模式并标注 |
| Layer Builder | RGB、深度、matte | 分层场景（前景层、背景层、可选 LDI） | 前景/背景分离；背景深度网格；遮挡/空洞掩膜；记录层数 |
| Camera Planner | 目标角度档位、画幅、帧数 | 逐帧相机内外参 JSON | 水平小角度环绕；平滑轨迹；不重新估计场景 |
| Parallax Renderer | 分层场景 + 相机轨迹 | 90 帧 RGB 序列 | 深度感知重投影；z-buffer/遮挡处理；空洞标记 |
| Disocclusion Handler | 渲染帧 + 空洞掩膜（+ 可选 Live 帧） | 补全后的帧 | 首期限制角度并标记空洞；后续接入 Live 背景或 inpainting |
| Video Encoder | 帧序列/管道帧 | MP4 + 编码信息 | 720p/30fps/H.264；记录编码器、码率、许可与版本 |
| QA / Metrics | 帧、输入、深度、matte、空洞掩膜、运行日志 | 指标 JSON + 评分表 | 质量与性能指标，禁止虚构数据；记录环境与模型哈希 |
| Run Manifest | 各模块元数据 | 单次运行清单 | 记录模型/版本/哈希、参数、耗时、输出路径；隐私数据本地存放 |

### 2.2 接口与数据契约（建议，非本轮实现）

```
run/
├── manifest.json            # 任务参数、模型版本/哈希、耗时、环境、许可记录
├── input/
│   ├── canonical.png        # 规范化图像（原图不修改）
│   └── input_meta.json      # 尺寸、EXIF、FOV、裁切策略
├── depth/
│   ├── depth_raw.png|npy    # 原始深度/逆深度
│   └── depth_aligned.png    # 对齐后深度（16-bit PNG 或 npz）
├── matte/
│   └── alpha.png            # 8-bit/16-bit 软 matte
├── layers/
│   ├── background_mesh.npz  # 顶点/深度/UV/颜色（或实现中定义的网格格式）
│   ├── foreground_alpha.png
│   └── hole_masks/          # 逐帧或模板空洞掩膜
├── camera/
│   └── camera_path.json     # 每帧内参/外参/角度
├── frames/                  # 可选，90 帧 PNG/JPEG
├── output/
│   └── freeze_motion_720p30_3s.mp4
└── metrics/
    ├── performance.json
    └── quality_ratings.json
```

`manifest.json` 最小字段建议：

```json
{
  "schema": "nrk.freeze-motion.run.v0",
  "task_id": "B-01/B-02",
  "created_at": "ISO-8601",
  "input": {"file_name": "...", "width": 0, "height": 0, "exif_orientation": 1, "fov_deg": null},
  "models": [{"role": "depth", "name": "Depth-Anything-V2-Small-hf", "version_or_sha": "...", "license": "Apache-2.0"}],
  "params": {"angle_deg": 2.0, "frames": 90, "fps": 30, "resolution": [1280, 720]},
  "timings_ms": {},
  "peak_memory": {"ram_mb": null, "vram_mb": null},
  "outputs": [],
  "status": "ok|failed|blocked",
  "notes": ""
}
```

### 2.3 错误处理与降级

- 模型许可证/来源未记录：拒绝运行并记录 `BLOCKED`。
- 深度估计失败/输出 NaN：`failed`，保留输入与日志，不输出视频。
- matte 不可用或质量过低：降级为背景-only（记录降级原因，并在质量评分中标注），不假装完成人物分层。
- 空洞比例超阈值（按角度档位定义，见 benchmark 文档）：标记对应档位失败或降级角度；不得静默隐藏。
- 输出编码失败：保留帧序列以便重试，不覆盖已有文件（输出路径带时间戳/运行 ID）。
- 不联网、不上传、不写入 ML-SHARP 目录或正式项目目录。

## 3. 三种路线架构对比

### 3.1 路线 A 原型（推荐）

- 上述主架构；所有阶段显式落盘/日志；深度与 matte 模型独立适配器。
- 渲染核心与平台无关（数学层），Windows 上可用 NumPy/PyTorch/自定义 CPU/GPU 实现；Android 未来用 Vulkan/OpenGL ES/WebGPU 重写或复用 C++ 核心。
- 可逐步扩展：LDI 多层、Live 背景补全、更多 matte/深度模型。

### 3.2 路线 B 原型（储备，不实施）

```
单图 → 单帧 3DGS 模型（候选：Flash3D/LGM；SHARP 仅研究基线不可产品化）
     → 高斯点云（PLY/splat）
     → 3DGS 渲染器（SuperSplat Viewer/Spark 或自研） 
     → 小角度相机轨迹渲染 → 视频编码
```

- 接口差异：模型输出为 3DGS，相机轨迹需与 3DGS 坐标系对齐；质量受模型训练域、视角外推与权重许可影响。
- 目前缺口：授权清晰且 8GB 可跑的成熟候选缺失；LGM ~10GB 显存；Flash3D 权重/依赖待核。
- 设计上保留 `Renderer` 适配层，未来若模型许可与性能满足，可替换路线 A 的渲染层；B-01 不投入。

### 3.3 路线 C 增强模块（仅可行性）

- 在路线 A 的 `Disocclusion Handler` 后增加 `Live Background Sampler`：
  - 输入关键帧 + 相邻帧/视频；
  - 对齐静态背景（需处理防抖/曝光/滚动快门）；
  - 为空洞区域提供真实背景候选；
  - 输出置信度掩膜，低置信不替换。
- 该模块独立于单帧主链路，不阻塞 B-01/B-02；实施前需用户提供 Live 样本并另行设计。

## 4. 跨平台复用设计

- **模型推理层**：统一 `DepthEstimator` / `Segmenter` 接口，具体后端（PyTorch/ONNX/ORT Mobile/NNAPI/QNN/TFLite）按平台选择；Windows 首期用 PyTorch/ONNX Runtime。
- **几何/渲染层**：纯数学/数组接口：输入分层深度网格或 LDI、相机参数，输出帧与空洞掩膜；桌面先实现，未来 C++/Rust 核心或 WebGPU 移植到 Android/Web。
- **编码层**：接口 `encode(frames, fps, size, codec) → file`；桌面 FFmpeg，Android 可换 MediaCodec；两端都记录编码器/许可。
- **UI/任务层**：未来接 Local Worker（仅 127.0.0.1 或显式授权局域网）和手机端；本轮不实现。
- **3DGS 预览兼容**：如未来路线 B 成立，SuperSplat Viewer/Spark 可作为预览；与路线 A 的 2.5D 输出是不同数据格式，不强行共用。

## 5. 复用 NRK 其他能力的模块化边界

- `DepthEstimator` + 后处理 → 景深/人像虚化、重新打光、3D 照片。
- `Subject Matte` → 抠图、换背景、局部调整。
- `Layer Builder`/`Camera Planner` → 空间照片、回忆视频、动态壁纸。
- `QA/Metrics` → 所有视觉模型的回归测试与选型。
- `Run Manifest` → 研究/合规追踪（模型版本与许可证据）。

## 6. 安全、隐私与合规要求

- 输入照片仅在本地处理；不上传、不写入公共目录；测试样本来自用户授权的 test-library，路径不可随意外传。
- 模型/权重来源与许可证逐项写入 `manifest.json`；`UNKNOWN` 许可的模型不得进入产品评估链。
- 不把研究原型代码复制到 NRK 正式 Android/Web 项目，除非另行过审。
- 日志/指标不包含完整原图 base64 或可识别个人的额外信息；保留本地路径即可。
- 所有输出去向本地，默认无网络。

## 7. 风险与待验证假设

- `HYPOTHESIS`：DA V2 Small 深度质量足以支撑 ±2° 视差；B-01 需实测。
- `HYPOTHESIS`：分层 matte + 深度网格在强虚化/微距样本上的边缘变形可接受；B-02 需按 benchmark 验证。
- `UNKNOWN`：Android 迁移时的模型转换/算子支持与性能。
- `UNKNOWN`：Live 背景补全对普通 Live 的低基线/人物运动鲁棒性。
