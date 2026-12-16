# B-01 单帧深度估计原型报告（Depth Anything V2 Small）

- 日期：2026-12-16
- 状态：已完成（原型、六样本运行、尺度实验、验收测试均已执行）；**B-02 未启动**
- 执行基线：`docs/charter/NRK_Research_Lab_未来规划与执行基线_V1.1.md`
- 工单：B-01「独立单帧深度估计引擎最小原型」（用户 2026-12-16 批准，仅做深度估计，不含定格运镜、人物分割、视频生成）
- 工作区：`E:\NRK-Research-Lab`（NRK 正式 Android/Web 项目与 `F:\ML-SHARP` 均未修改）
- 原型：`E:\NRK-Research-Lab\prototypes\depth-estimation\`

## 1. 结论摘要

1. **模型可用。** Depth Anything V2 Small（FP32，`depth-anything/Depth-Anything-V2-Small-hf`）在本机 RTX 4060 Laptop 8GB 上可离线运行；六张指定样本全部成功输出深度图、16-bit PNG 与三联预览，14/14 项验收检查通过。
2. **速度。** 预热后单张推理中位数：竖图/4:3 图 31.3–49.5 ms（518 目标尺寸下输入高 518–770，宽 518–602）；模型首次前向 32–224 ms；包含模型加载、预处理、对齐、导出（npy/PNG）的 `total_ms` 为 0.35–2.67 s/张；六张总 wall time 13.32 s，其中导出占主要时间（最大 2.51 s，09 的 4096×3512 图）。
3. **显存/内存。** 518 目标尺寸下 CUDA allocator 峰值 allocated 250.5–264.0 MB、reserved 372–426 MB；进程 `PeakWorkingSetSize` 1.40–1.43 GB。尺度提高到 770 时 allocated 427–453 MB、reserved 706–710 MB。8 GB 显存有充足余量。
4. **深度含义。** 模型输出是**相对逆深度（affine-invariant relative inverse depth）**：数值越大越近，不是米制距离；未做/不能做绝对尺度校准。可视化按每张图 p1/p99 截断映射，原始浮点值保留在 `depth_raw.npy` / `depth_aligned.npy`。
5. **质量观察。** 在六张样本的 `comparison.png` 与主 contact sheet 中，主体/背景层次总体清晰：02 微距枝干与背景分离明显，06 建筑轮廓与天空（天空≈0）正确，09 室内前后层次合理，10 虚化人像背景被压到低值，19/20 闪光人像可分辨人物与室内背景。它是相对深度/层次估计，不是精确几何真值；对细丝、发丝、透明/反光表面与强虚化背景只能作为近似层次使用。
6. **尺度实验（10 与 06）。** 392/518/770 三档下，770 在发丝、尖顶、拱门等细节上更清晰，392 更平滑，518 为默认值。770 的推理约比 518 慢 2.4–2.8 倍（121–138 ms vs 39–50 ms），峰值显存约增至 1.7 倍。若后续需要精细边缘可选 770；作为通用默认建议 518。
7. **为 B-02 准备的结论。** 该模型适合作为 Freeze Motion 的**分层/运动强度依据**（近远层次、主体/背景区分），但不得当作精确深度测量；B-02 前仍需单独设计并批准运动策略、matte 方案与可接受误差标准。本工单到此停止。

## 2. 环境与合规执行记录

### 2.1 硬件与软件环境

| 项 | 值 |
|---|---|
| CPU | Intel Core i9-14900HX（24 核 / 32 线程） |
| 内存 | 约 31.6 GB |
| GPU | NVIDIA GeForce RTX 4060 Laptop GPU，8 GB（8188 MiB） |
| 驱动 | 580.97 |
| PyTorch | 2.8.0+cu128（wheel SHA-256 `0ad925202387f4e7314302a1b4f8860fa824357f9b1466d7992bf276370ebcff`；临时 wheel 安装后已删除） |
| Python / 依赖 | Python 3.12.10；transformers 4.57.6、safetensors 0.8.0、Pillow 13.0.0、NumPy 2.5.5（完整见 `requirements-lock.txt`） |
| CUDA | `torch.cuda.is_available() == True` |

隔离 venv：`E:\NRK-Research-Lab\.venv\b01-depth`；模型/缓存：`E:\NRK-Research-Lab\.cache\b01-depth`。详细依赖见 `prototypes/depth-estimation/requirements.txt` 与 `requirements-lock.txt`。

### 2.2 模型来源、固定版本与校验

| 项 | 值 |
|---|---|
| 模型 ID | `depth-anything/Depth-Anything-V2-Small-hf` |
| Revision | `5426e4f0f36572d16453bbda7a8389317b1bef99` |
| 权重文件 | `model.safetensors`，99,173,660 字节 |
| SHA-256 | `3152477ce0d8d6978d76b995120de97cb5b928701fd0f817769f59e249a16b70`（已由 `fetch_model.py` 校验，测试再次验证） |
| 许可 | 模型卡与代码仓库 LICENSE 标注 Apache-2.0（Small 变体）；本地副本 `.cache\b01-depth\models\Depth-Anything-V2-Small-hf\LICENSE-Depth-Anything-V2.txt` |
| 框架 | DPT + DINOv2 backbone，hidden 384，patch 14，FP32；无 `trust_remote_code` |

模型文件与缓存均不入 Git。B-01 只使用这一模型，未下载、替换或额外测试其他模型。

### 2.3 输入样本（只读，来自测试图库）

`F:\ML-SHARP\test-library\images\` 中由用户指定的六张（manifest SHA-256 校验一致，测试前后原图 SHA 不变）：

| 样本 ID | 文件 | 原图尺寸（EXIF 后） | EXIF 方向 | 场景 |
|---|---|---|---|---|
| 10 | `10_portrait_by_car.jpg` | 3072×4536 | 1 | 强虚化人像（车旁） |
| 02 | `02_macro_pine_droplets.jpg` | 3072×4096 | 1 | 微距松枝/水滴，浅景深 |
| 06 | `06_architecture_blue_sky.jpg` | 2944×3924 | 1 | 建筑 + 天空 |
| 19 | `19_flash_facecream_portrait.jpg` | 1024×1364 | 1 | 闪光灯人像（近景，面部涂霜） |
| 20 | `20_flash_dorm_portrait.jpg` | 1024×1364 | 1 | 闪光灯人像（宿舍书桌） |
| 09 | `09_christmas_room.jpg` | 4096×3512 | 1 | 室内圣诞布置（横图） |

### 2.4 合规边界执行

- 未修改 NRK 正式 Android/Web 项目，未修改 `F:\ML-SHARP` 源码、权重或 QNN 流程。
- 未上传任何照片、模型、深度图或输出；未安装除 B-01 原型依赖外的软件；未进行网络下载之外的外部提交。
- 未提交 Git commit；未删除历史结果（本轮只新增 B-01 原型、输出与文档；`outputs/`、`.cache/`、`.venv/` 由 `.gitignore` 忽略）。
- 测试照片只读，未改文件名/像素/EXIF。

## 3. 原型实现

### 3.1 代码结构

```
E:\NRK-Research-Lab\prototypes\depth-estimation\
├── run_b01.py                    # CLI：run / env / verify-model / sheet
├── b01_depth\
│   ├── __init__.py
│   ├── imaging.py                # EXIF 方向、RGB 读取、归一化、16-bit PNG、三联图
│   ├── estimator.py              # 模型校验/加载、保比例预处理、CUDA 计时、后处理
│   └── pipeline.py               # run 目录管理、逐样本运行、汇总 CSV/JSON、contact sheet
├── tools\fetch_model.py          # 固定 revision/SHA 的模型下载与 manifest
├── tests\run_checks.py           # 14 项验收检查
├── requirements.txt / requirements-lock.txt
└── README.md                     # 环境、命令、输出字段、约束与测试说明
```

### 3.2 处理流程

1. 读取 manifest 与原始图像，应用 EXIF 方向（`ImageOps.exif_transpose`），记录原图尺寸与方向；原文件只读。
2. 使用 transformers `DPTImageProcessor` 预处理：`size=(S,S)`、`keep_aspect_ratio=true`、`ensure_multiple_of=14`；实际输入形状不是正方形，按原图比例取整到 14 的倍数并记录在 `actual_model_input_shape`。默认 S=518。
3. 模型 FP32 加载（进程内一次），CUDA 上前向；用 CUDA Event 计时；1 次冷启动 + `repeats` 次重复运行（默认 3 次）。
4. 后处理使用 `processor.post_process_depth_estimation`：bicubic 插值、`align_corners=False`，对齐回原始（EXIF 后）尺寸。
5. 输出：
   - `depth_raw.npy`：模型输出空间 FP32 原始深度（未归一化）。
   - `depth_aligned.npy`：对齐原图尺寸的 FP32 深度。
   - `depth_16bit.png`：16-bit 灰度 PNG（0=低/远，65535=高/近）；按每张 `depth_aligned` 的 p1/p99 截断后线性映射。
   - `depth_gray.png`：同一归一化的 8-bit 灰度预览；`depth_color.png`：固定 256 色伪彩（深蓝远→暖白近）。
   - `comparison.png`：原图 | 灰度 | 伪彩 三联图（统一宽高比）。
   - `run.json`：样本完整 timing、资源、SHA、归一化边界、输出列表等。
6. 运行根目录写出 `run_meta.json`、`benchmark_summary.json`、`performance_summary.csv`；`sheet` 子命令生成 contact sheet。

### 3.3 输出字段与统计口径

- `total_ms = preprocess_ms + h2d_ms + 预热后推理中位数 inference_ms + postprocess_ms + export_ms`，**不含**模型加载；`total_including_load_ms` 另加 `model_load_ms`（约 181.7 ms，每进程一次）。
- `peak_ram_mb` 是 Windows 进程 `PeakWorkingSetSize`（含 CUDA host 库等），不是模型净占用。
- `peak_vram_allocated_mb` / `peak_vram_reserved_mb` 是 PyTorch CUDA allocator 峰值统计（不含 CUDA context 开销）；CPU 运行时为 `null`（不伪造）。
- `normalization_bounds` 记录每张图 p1/p99；`depth_direction` 固定记录“larger = nearer (relative inverse depth; not metric)”。

## 4. 主运行结果（默认目标尺寸 518，CUDA FP32）

运行 ID：`b01_main_fp32_20261216`，输出：`E:\NRK-Research-Lab\outputs\b01-depth\b01_main_fp32_20261216\`。

- 模型记录：`model_name=depth-anything/Depth-Anything-V2-Small-hf`，`revision=5426e4f0f36572d16453bbda7a8389317b1bef99`，`model_sha256=3152477ce0d8d6978d76b995120de97cb5b928701fd0f817769f59e249a16b70`；权重/sha 检查通过。
- `repeats=3`；重复推理的 `max_abs_diff` 全为 **0**（确定性）。

| 样本 | 模型输入 shape | preprocess (ms) | 首次推理 (ms) | 预热中位 (ms) | 中位范围 (ms) | postprocess (ms) | export (ms) | total (ms) | peak RAM (MB) | VRAM alloc/res (MB) | 输出合计 (MB) |
|---|---|---:|---:|---:|---|---:|---:|---:|---:|---|---:|
| 10 portrait | 1×3×770×518 | 139.8 | 224.1 | 49.5 | 42.7–59.6 | 19.1 | 2079.2 | 2288.3 | 1404 | 264.0 / 372.0 | 67.5 |
| 02 macro | 1×3×686×518 | 111.3 | 40.3 | 39.6 | 39.5–39.6 | 12.2 | 2509.6 | 2673.2 | 1404 | 251.7 / 426.0 | 71.1 |
| 06 architecture | 1×3×686×518 | 108.6 | 52.4 | 44.7 | 44.6–44.8 | 9.9 | 1619.8 | 1783.9 | 1404 | 254.9 / 426.0 | 58.6 |
| 09 christmas room | 1×3×518×602 | 124.7 | 32.1 | 31.3 | 31.3–31.3 | 12.9 | 2477.8 | 2647.2 | 1425 | 250.5 / 426.0 | 77.9 |
| 19 flash facecream | 1×3×686×518 | 22.8 | 37.9 | 38.1 | 38.0–38.1 | 2.9 | 284.7 | 349.1 | 1404 | 258.9 / 426.0 | 9.2 |
| 20 flash dorm | 1×3×686×518 | 22.5 | 37.4 | 37.6 | 37.3–37.6 | 2.4 | 337.7 | 400.7 | 1404 | 262.9 / 426.0 | 10.1 |

补充：

- 模型加载：`model_load_ms ≈ 181.7 ms`（一次进程加载，表中未计入 total）。
- 六张连续批量前向（仅 forward，无预处理/后处理/导出）：总计 232.68 ms，均值 38.78 ms。
- 主运行 `total_wall_ms = 13322.3 ms`；六个样本 `run.json` 全部 `status=ok`；主输出目录合计 294.3 MB（含 npy、PNG、三角图等）。
- 每样本的 `comparison.png` 是原图/灰度/伪彩三联图；主拼图：`outputs/b01-depth/b01_main_fp32_20261216_contact_sheet.png`（1500×4065）。

### 4.1 定性质量观察（非定量，无深度真值）

- **02 微距松枝**：前景枝干与下垂针叶、水滴处于高值（亮/暖色），背景大幅降为低值（暗/冷色），层次分离清楚；针叶细丝在 518 尺度下略软，未做超分辨率评估。该样本的主题近、背景远的关系符合预期，说明模型在强浅景深样张上可提供可用的前景/背景层次。
- **06 建筑**：天空几乎为最低深度（测试中天空 top10% 均值 0.0000，建筑主体中下部均值 1.4794），建筑轮廓、尖顶、拱门及前方灌木层次正确；远处玻璃幕墙高楼被压到低值；细栏杆/玻璃反光处不确定。
- **09 室内**：圣诞树、礼物与前景桌面较亮/暖，房间后墙与暗部较低；大光比与反射表面缺少依据，只表示相对层次。
- **10 强虚化人像**：人物（头发、肩、服装）形成清晰亮层，背景被压到低值；发丝和轮廓边缘平滑但无真实几何细节；背景是“远”而非可重建深度。该结果说明可用作人像分层/景深运动输入，不能当作真实背景几何。
- **19 闪光人像（面部涂霜）**：面部、手、水壶与桌面为高值，室内背景低；闪光导致的局部强对比没有造成整体层次反转；小物体/面部细节在相对深度上仅给粗层次。
- **20 闪光人像（宿舍）**：人物、椅子/桌面为高值，书架与窗帘背景分层可见；人物与桌面边界清楚；密集纹理区只能提供中低可信度层次。

**质量判断**：该模型适合给出“近/中/远”的相对层次与轮廓过渡（尤其对人像、微距主体与建筑），但不应当被宣称为精度足够的几何深度。没有 LiDAR/多视几何真值，无法给出绝对误差或 mAEs；视觉检查只确认“无严重反转、层次合理、无大面积崩溃”。

## 5. 输入尺度对照实验（样本 10 与 06）

目的：确认 input target size 对质量、显存、耗时的折中。三组均使用相同模型、FP32、CUDA、`repeats=3`。

| 目标尺寸 S | 样本 | 模型输入 shape | 预热中位 inference (ms) | 首帧冷启动 (ms) | peak VRAM alloc/res (MB) | total (ms) |
|---:|---|---|---:|---:|---|---:|
| 392 | 10 portrait | 1×3×574×392 | 29.5 | 213.4 | 194.8 / 252.0 | 2395.6 |
| 392 | 06 architecture | 1×3×518×392 | 20.3 | 21.5 | 187.8 / 306.0 | 1813.9 |
| 518 | 10 portrait | 1×3×770×518 | 50.2 | 235.2 | 264.0 / 372.0 | 2393.1 |
| 518 | 06 architecture | 1×3×686×518 | 39.4 | 40.3 | 251.7 / 426.0 | 1822.0 |
| 770 | 10 portrait | 1×3×1134×770 | 138.0 | 416.2 | 452.8 / 706.0 | 2407.0 |
| 770 | 06 architecture | 1×3×1022×770 | 121.2 | 121.7 | 427.1 / 710.0 | 1994.4 |

观察（对照 `comparison.png`）：

- 770 对发丝、针叶细丝、尖顶/拱门等高频边缘最清晰，392 最平滑；518 居中。三档都保留整体明暗层次与主体/背景关系，无大范围结构变化。
- 推理耗时增长约 2.4–2.8×（518→770），峰值显存分配约 1.7×（约 250→430–450 MB）；端到端 `total_ms` 因导出占主导，对 10/06 差异较小（约 2.0–2.4 s）。
- 输出文件：`b01_res392_20261216/`（124.4 MB）、`b01_res518_20261216/`（126.1 MB）、`b01_res770_20261216/`（130.7 MB）；这些目录存于本机 outputs，不入 Git。
- **建议**：B-02 默认使用 518；若后续运动/裁切需要更细边缘，可为最终输出单独跑 770，并把“质量—耗时—显存”作为显式配置项。

## 6. 验收测试（14/14 PASS）

运行命令：`tests/run_checks.py --main-run outputs\b01-depth\b01_main_fp32_20261216`。结果保存在 `outputs\b01-depth\test_results.json` 与 `test_results.txt`。全部 PASS：

| 检查 | 结果 |
|---|---|
| 六样本完整输出与 required keys | PASS（6/6 status=ok） |
| raw depth NPY（FP32/shape/有限值/非常数） | PASS（10:(770,518)；02/06/19/20:(686,518)；09:(518,602)） |
| 16-bit PNG IHDR | PASS（bit depth=16，color type=0，max=65535） |
| 对齐/三联图尺寸 | PASS（对齐至各自原图尺寸；三联图=3W×(H+40)） |
| EXIF 方向 | PASS（真实样本 orient=1；合成 orient=6 80×60→60×80） |
| 输入文件不被修改 | PASS（SHA 与 manifest/前后记录一致） |
| 重复推理确定性 | PASS（3 次 repeat：max_abs_diff=0；中位数 49.54/39.55/44.74/38.07/37.57/31.28 ms） |
| 深度方向 | PASS（06 天空 top10% 均值 0.0000，中下区 1.4795；符合 larger=near） |
| 模型 SHA-256 | PASS |
| 既有 run 不覆盖保护 | PASS（拒绝已有非空 run 目录） |
| prepare_run_dir 防护 | PASS |
| 无效输入报错 | PASS（不可读图片给出明确错误） |
| 离线 + CPU 路径 | PASS（HF_HUB_OFFLINE=1 / TRANSFORMERS_OFFLINE=1；测试样本 17，S=392，input=[1,3,392,588]，inference=194.5 ms；VRAM=null） |
| 392/518/770 尺度运行与 shape | PASS |

## 7. 资源与磁盘

| 项 | 值 |
|---|---|
| 模型权重 | ~99 MB（FP32 safetensors） |
| 主流程 GPU 峰值（PMA 默认 518） | allocated 250.5–264.0 MB，reserved 372–426 MB（torch allocator） |
| 进程 RAM 峰值 | 1.40–1.43 GB（Windows PeakWorkingSetSize） |
| `.venv`（torch cu128 等） | 7.21 GB |
| `.cache/b01-depth`（模型、manifest、pip 缓存等） | 0.09 GB |
| `outputs/b01-depth`（全部运行、含 smoke/offline 测试） | 0.78 GB |
| `prototypes/depth-estimation`（代码） | 远小于 0.01 GB |
| 新增磁盘合计（不含既有 assets） | 约 8.1 GB < 10 GiB 预算 |
| E 盘剩余（检查时） | 86.7 GB |

说明：torch wheel（3.46 GB）安装后已从 `.cache/b01-depth/tmp` 删除；未额外下载其他模型。`.cache/`、`.venv/`、`outputs/` 被 `.gitignore` 忽略，不进入 Git。

## 8. 限制、未验证项与风险

1. **深度类型限制**：输出为单张相对逆深度，无绝对尺度、无米制信息；不同图片之间数值不可直接比较。`normalization_bounds` 只是可视化用的每图 p1/p99 截断，不是模型校准。
2. **无几何真值**：没有 LiDAR/多视立体重建真值，无法报告 RMSE/δ 等精度指标；`comparison.png` 与 contact sheet 仅支持定性判断。
3. **单模型/单精度**：仅验证 Depth Anything V2 Small 的 FP32；未测 FP16/BF16、INT8、ONNX/TensorRT、其他分辨率模型或 Large/Base 变体。
4. **场景边界**：强虚化背景的深度只是估计层，不能重建背景几何；发丝、细枝、玻璃、镜面、烟雾/透明物体、低纹理墙面的边界可能错；过曝/低光/闪光案例只覆盖两张。
5. **平台范围**：仅 Windows 11 + CUDA 12.8（torch 2.8.0+cu128）上的 RTX 4060 Laptop；离线 CPU 仅测试了一张低分辨率样本的可用性（无性能质量对照）；未测 Android/其他 GPU。
6. **下游未做**：未进入 Freeze Motion 运动生成、人物分割/matting、视频合成、相机轨迹、B-02；未评估该深度用于运镜时的实际观感/伪影。
7. **许可**：仅做研究原型内使用；模型代码/权重许可为 Apache-2.0（Small）；组件许可证与第三方声明不构成本项目的法律意见，正式产品前需再审核。
8. **环境依赖体积**：torch cu128 占 7.21 GB，是本阶段最大依赖；如果进入下一阶段，需确认是否复用该隔离 venv 或进一步裁剪依赖。

## 9. 交付物位置

| 内容 | 路径 |
|---|---|
| 本报告 | `research/spatial/freeze-motion/B01_DEPTH_ESTIMATION_REPORT.md` |
| 原型代码与说明 | `prototypes/depth-estimation/`（`README.md`、`run_b01.py`、`b01_depth/`、`tools/fetch_model.py`、`tests/run_checks.py`、`requirements*.txt`） |
| 主运行与六张深度结果 | `outputs/b01-depth/b01_main_fp32_20261216/`（每样本含 `depth_raw.npy`、`depth_aligned.npy`、`depth_16bit.png`、`depth_gray.png`、`depth_color.png`、`comparison.png`、`run.json`） |
| 主三联拼图 | `outputs/b01-depth/b01_main_fp32_20261216_contact_sheet.png` |
| 尺度实验 | `outputs/b01-depth/b01_res392_20261216/`、`b01_res518_20261216/`、`b01_res770_20261216/` |
| 测试记录 | `outputs/b01-depth/test_results.json`、`test_results.txt` |
| 环境/运行元数据 | `outputs/b01-depth/<run>/run_meta.json`、`benchmark_summary.json`、`performance_summary.csv`；模型本地缓存 `.cache/b01-depth/models/Depth-Anything-V2-Small-hf/` |

注：`outputs/` 与 `.cache/` 被 Git 忽略，只留在本机磁盘；原型代码、README 和本报告为仓库交付物。

## 10. 复现命令（摘要）

```powershell
$root = 'E:\NRK-Research-Lab'
$py = "$root\.venv\b01-depth\Scripts\python.exe"
$env:HF_HUB_OFFLINE = '1'; $env:TRANSFORMERS_OFFLINE = '1'
$env:TORCH_HOME = "$root\.cache\b01-depth\torch"
$env:TMP = "$root\.cache\b01-depth\tmp"; $env:TEMP = $env:TMP
$env:PIP_CACHE_DIR = "$root\.cache\b01-depth\pip"

& $py "$root\prototypes\depth-estimation\run_b01.py" run `
  --run-id b01_main_fp32_20261216 --samples 10 02 06 19 20 09 --repeats 3 --device cuda
& $py "$root\prototypes\depth-estimation\run_b01.py" sheet --run-dir "$root\outputs\b01-depth\b01_main_fp32_20261216"
& $py "$root\prototypes\depth-estimation\tests\run_checks.py" --main-run "$root\outputs\b01-depth\b01_main_fp32_20261216"
```

尺度实验：`run_b01.py run --run-id b01_res392_20261216 --samples 10 06 --target-size 392`（518/770 同理）。

## 11. 建议的下一步（不自动执行）

- B-01 已完成，**停在本工单**，不开始 B-02。请用户审阅本报告与原型；如批准进入 B-02，先确认：(1) 是否沿用本隔离 venv 与模型；(2) 默认分辨率 518 还是 770；(3) 是否需要先做人物 matte（另立工单/模型许可审计，不在 B-01 范围内）；(4) 运动合成/视频生成阶段的质量与安全验收标准。
- 若继续 Freeze Motion，建议先以相对深度分层驱动小视差动效做最小可视验证，再用用户评审结果决定是否引入第二模型或升级到 B-02 实验；禁止把相对深度当作精确几何或用于未经验证的相机运动。
