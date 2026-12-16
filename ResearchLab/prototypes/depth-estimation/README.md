# B-01 单帧深度估计原型（Depth Anything V2 Small）

独立、可复用的单帧相对深度原型，仅用于验证 B-01 的深度估计能力、质量、资源消耗与数据接口。不包含 Freeze Motion 运镜、人物分割或视频生成逻辑。

## 固定环境

- 路径：`E:\NRK-Research-Lab`
- 隔离 venv：`E:\NRK-Research-Lab\.venv\b01-depth`（Python 3.12.10）
- 模型/缓存：`E:\NRK-Research-Lab\.cache\b01-depth`
- 输出：`E:\NRK-Research-Lab\outputs\b01-depth`
- 测试图库（只读）：`F:\ML-SHARP\test-library\images`

直接依赖见 `requirements.txt`，完整冻结见 `requirements-lock.txt`（其中 torch 记录的是本地安装的 cu128 wheel 来源，wheel URL 为 SJTU PyTorch 镜像，SHA-256 `0ad925202387f4e7314302a1b4f8860fa824357f9b1466d7992bf276370ebcff`）。torch 2.8.0+cu128 在安装后已从 `.cache/b01-depth/tmp` 删除，不保留临时 wheel。

## 模型与许可证

- 模型：`depth-anything/Depth-Anything-V2-Small-hf`（DepthAnything V2 Small，DPT + DINOv2，FP32）
- 固定 revision：`5426e4f0f36572d16453bbda7a8389317b1bef99`
- `model.safetensors`：99,173,660 字节，SHA-256 `3152477ce0d8d6978d76b995120de97cb5b928701fd0f817769f59e249a16b70`
- 来源与许可：模型卡 `https://huggingface.co/depth-anything/Depth-Anything-V2-Small-hf` 标注 `apache-2.0`；代码仓库 `https://github.com/DepthAnything/Depth-Anything-V2` 的 LICENSE 为 Apache-2.0（Small 变体）。本地许可证副本：`.cache/b01-depth/models/Depth-Anything-V2-Small-hf/LICENSE-Depth-Anything-V2.txt`。
- 模型权重、缓存、venv 和测试照片均不入 Git；仅作研究原型，不构成正式产品法律审计。

## 使用

在 PowerShell 中设置隔离目录，模型就绪后使用离线环境变量：

```powershell
$root = 'E:\NRK-Research-Lab'
$py = "$root\.venv\b01-depth\Scripts\python.exe"
$env:HF_HUB_OFFLINE = '1'; $env:TRANSFORMERS_OFFLINE = '1'
$env:TORCH_HOME = "$root\.cache\b01-depth\torch"
$env:TMP = "$root\.cache\b01-depth\tmp"; $env:TEMP = $env:TMP
$env:PIP_CACHE_DIR = "$root\.cache\b01-depth\pip"

# 环境与模型校验（不会下载）
& $py "$root\prototypes\depth-estimation\run_b01.py" env
& $py "$root\prototypes\depth-estimation\run_b01.py" verify-model

# 六张指定样本，GPU FP32，预热后重复 3 次
& $py "$root\prototypes\depth-estimation\run_b01.py" run `
  --run-id b01_main_fp32_20261216 `
  --samples 10 02 06 19 20 09 --repeats 3 --device cuda

# 输入尺度实验（样本 10 与 06）
& $py "$root\prototypes\depth-estimation\run_b01.py" run --run-id b01_res392_20261216 --samples 10 06 --target-size 392
& $py "$root\prototypes\depth-estimation\run_b01.py" run --run-id b01_res518_20261216 --samples 10 06 --target-size 518
& $py "$root\prototypes\depth-estimation\run_b01.py" run --run-id b01_res770_20261216 --samples 10 06 --target-size 770

# 预览拼图与验收检查
& $py "$root\prototypes\depth-estimation\run_b01.py" sheet --run-dir "$root\outputs\b01-depth\b01_main_fp32_20261216"
& $py "$root\prototypes\depth-estimation\tests\run_checks.py" --main-run "$root\outputs\b01-depth\b01_main_fp32_20261216"
```

首次模型准备（仅在模型尚未就绪时，单独审批/执行）：

```powershell
& $py "$root\prototypes\depth-estimation\tools\fetch_model.py" `
  "$root\.cache\b01-depth\models\Depth-Anything-V2-Small-hf"
```

`fetch_model.py` 固定仓库、revision 与 SHA-256，不启用 `trust_remote_code`，只使用 safetensors 权重。

## 输出结构与字段

每次运行位于 `outputs/b01-depth/<run_id>/`，每个样本独立目录 `outputs/b01-depth/<run_id>/<sample_id>/`：

- `depth_raw.npy`：模型原始浮点输出（FP32，保持模型输出空间尺寸；不做归一化、裁剪或平滑）。
- `depth_aligned.npy`：映射回原图方向/尺寸（EXIF 转置后的原始宽高）的浮点深度；`bicubic, align_corners=False`（`processor.post_process_depth_estimation`）。
- `depth_16bit.png`：16-bit 灰度 PNG；0 = 低深度（远），65535 = 高深度（近）；按原始深度 p1/p99 截断后线性映射（查看 `normalization_bounds`）。
- `depth_gray.png`：同一归一化的 8-bit 灰度预览，亮 = 近。
- `depth_color.png`：固定 256 色表预览（深蓝 = 远，暖白 = 近）。
- `comparison.png`：原图 | 灰度 | 伪彩三联预览图（保持原图宽高比）。
- `run.json`：单样本完整记录（required keys 见 `b01_depth/pipeline.py` 的 `REQUIRED_RUN_KEYS`）。

运行根目录还会生成 `run_meta.json`、`benchmark_summary.json`、`performance_summary.csv`。`model_load_ms` 为一次进程加载一次模型的时间，所有样本记录同一数值；`total_ms` = preprocess + h2d + 预热后推理中位数 + postprocess + export，不含模型加载；`total_including_load_ms` 另加模型加载。`peak_ram_mb` 取 Windows 进程 PeakWorkingSetSize；`peak_vram_*` 为 torch CUDA allocator 统计（不含 CUDA context 开销），CPU 运行记 null。

## 深度含义与约束

- 输出是**相对逆深度**：数值越大表示越近；不是米制距离，不能直接用于物理尺度测量。`depth_direction` 字段固定记录该约定；样本 06 的天空-建筑对比检查在测试脚本中。
- EXIF 方向在加载时通过 `ImageOps.exif_transpose` 应用；原始文件只读，不修改 EXIF/像素/文件名。
- `--target-size S` 使用 `S x S` 的处理器目标尺寸，配合 `keep_aspect_ratio=True, ensure_multiple_of=14` 保留比例并取整到 14 的倍数；实际输入 shape 记录在 `actual_model_input_shape`。
- 不支持 CUDA 时可使用 `--device cpu`。CPU 运行不伪造 VRAM 数据（null）。
- 模型、深度结果与测试照片不进入 Git；`outputs/`、`.cache/`、`.venv/` 已由 `.gitignore` 忽略。

## 测试

`tests/run_checks.py` 覆盖：输出完整性、raw NPY 与数值有效性、16-bit PNG IHDR 位深、对齐尺寸与 comparison 尺寸、EXIF（含合成的 orientation=6 照片）、输入 SHA-256 不变、重复推理差异、深度方向、模型 SHA、旧 run 不覆盖保护、无效输入报错、模型就绪后的离线 CPU 运行、392/518/770 尺度实验记录。结果写入 `outputs/b01-depth/test_results.json` 与 `test_results.txt`。
