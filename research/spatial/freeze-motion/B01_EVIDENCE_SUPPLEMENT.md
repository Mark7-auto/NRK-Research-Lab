# B-01 Evidence Supplement（B-02 开工前补齐）

- 依据：B-02 工单第三节「首先补齐 B-01 验收证据」
- 数据来源：`E:\NRK-Research-Lab\outputs\b01-depth\` 已有记录（未重跑模型、未修改 B-01 任何文件）
- 主运行：`b01_main_fp32_20261216`（status=ok，6/6 成功，2026-12-16T06:12:54Z–06:13:07Z）
- 原报告：`E:\NRK-Research-Lab\research\spatial\freeze-motion\B01_DEPTH_ESTIMATION_REPORT.md`

## 1. 六张样本实际文件名与分辨率

| # | 文件名 | 原始分辨率 (W×H) |
|---|---|---|
| 10 | `10_portrait_by_car.jpg` | 3072×4536 |
| 02 | `02_macro_pine_droplets.jpg` | 3072×4096 |
| 06 | `06_architecture_blue_sky.jpg` | 2944×3924 |
| 19 | `19_flash_facecream_portrait.jpg` | 1024×1364 |
| 20 | `20_flash_dorm_portrait.jpg` | 1024×1364 |
| 09 | `09_christmas_room.jpg` | 4096×3512 |

## 2. 实际 GPU、CPU、驱动及运行环境

- GPU：NVIDIA GeForce RTX 4060 Laptop GPU，8187.5 MiB，驱动 580.97（CUDA Version 13.0，`nvidia-smi`）
- CPU：Intel Core i9-14900HX，24 核 / 32 线程（B-01 环境检查记录）
- 系统：Windows 11 Home China 10.0.26300-SP0
- 推理环境：`.venv\b01-depth`，Python 3.12.10，PyTorch 2.8.0+cu128（CUDA 12.8，torch.cuda.is_available=True），transformers 4.57.6，precision fp32，device=cuda
- 主机内存：31.63 GB（检查时）

## 3. 模型 revision

`depth-anything/Depth-Anything-V2-Small-hf`，revision `5426e4f0f36572d16453bbda7a8389317b1bef99`（本地 `model_manifest.json` 记录）。

## 4. model.safetensors 实际 SHA-256

`3152477ce0d8d6978d76b995120de97cb5b928701fd0f817769f59e249a16b70`（99,173,660 bytes，`Get-FileHash` 与 manifest 一致）。

## 5. 模型许可来源

- 模型卡 license 字段：`apache-2.0`（https://huggingface.co/depth-anything/Depth-Anything-V2-Small-hf）
- 官方代码仓库 `DepthAnything/Depth-Anything-V2` 的 LICENSE 文件（README：Small 为 Apache-2.0，Base/Large/Giant 为 CC-BY-NC-4.0）；本地留存 `LICENSE-Depth-Anything-V2.txt`
- 本地路径：`E:\NRK-Research-Lab\.cache\b01-depth\models\Depth-Anything-V2-Small-hf\`
- 说明：仅研究评估；任何再分发/产品使用前仍需法务确认。

## 6. 是否与官方公开 SHA-256 一致

一致。本地实际值 `3152477ce0d8d6978d76b995120de97cb5b928701fd0f817769f59e249a16b70` 与任务提供的参考值完全相同，并与 B-01 manifest 记录相符。

## 7. 实际 392 / 518 / 770 输入 tensor shape

测试样本为 10（竖图 3072×4536）与 06（竖图 2944×3924）。处理器：DPTImageProcessor，size=518×518，keep_aspect_ratio=true，ensure_multiple_of=14；宽高分别向上取整到 14 的倍数，故实际 shape 如下：

| 目标短边 | 10 实际输入 | 06 实际输入 |
|---|---|---|
| 392 | `[1,3,574,392]` | `[1,3,518,392]` |
| 518（默认） | `[1,3,770,518]` | `[1,3,686,518]` |
| 770（高质量实验） | `[1,3,1134,770]` | `[1,3,1022,770]` |

（六张样本在 518 默认模式下的 shape：10 `[1,3,770,518]`；02/06/19/20 `[1,3,686,518]`；09 `[1,3,518,602]`。）

## 8. 各尺寸单独的推理耗时与显存

来自 `b01_res392_20261216` / `b01_res518_20261216` / `b01_res770_20261216` 的 run_meta.json（device=cuda，fp32；inference 为多次重复的均值，total 含 export）：

| 尺寸 | 样本 | inference (ms) | total (ms) | peak RAM (MB) | peak VRAM allocated (MB) | peak VRAM reserved (MB) |
|---|---|---|---|---|---|---|
| 392 | 10_portrait_by_car | 29.5 | 2395.6 | 1461.7 | 194.8 | 252.0 |
| 392 | 06_architecture_blue_sky | 20.3 | 1813.9 | 1461.7 | 187.8 | 306.0 |
| 518 | 10_portrait_by_car | 50.2 | 2393.1 | 1403.7 | 264.0 | 372.0 |
| 518 | 06_architecture_blue_sky | 39.4 | 1822.0 | 1403.7 | 251.7 | 426.0 |
| 770 | 10_portrait_by_car | 138.0 | 2407.0 | 1477.2 | 452.8 | 706.0 |
| 770 | 06_architecture_blue_sky | 121.2 | 1994.4 | 1477.2 | 427.1 | 710.0 |

## 9. 六张样本各阶段耗时（518 默认模式，主运行）

单位 ms；第一行为 FP32/CUDA 主运行。export 为全分辨率深度图导出（含对齐、16bit PNG、彩色图、对比图）耗时。

| 样本 | preprocess | h2d | inference (均值) | postprocess | export | total | peak RAM | VRAM alloc/res (MB) |
|---|---|---|---|---|---|---|---|---|
| 10_portrait_by_car | 139.8 | 0.66 | 49.5 | 19.0 | 2079.2 | 2288.3 | 1403.7 | 264.0 / 372.0 |
| 02_macro_pine_droplets | 111.3 | 0.55 | 39.6 | 12.2 | 2509.6 | 2673.2 | 1403.7 | 251.7 / 426.0 |
| 06_architecture_blue_sky | 108.6 | 0.98 | 44.7 | 9.9 | 1619.8 | 1783.9 | 1403.7 | 254.9 / 426.0 |
| 19_flash_facecream_portrait | 22.8 | 0.60 | 38.1 | 2.9 | 284.7 | 349.1 | 1403.7 | 258.9 / 426.0 |
| 20_flash_dorm_portrait | 22.5 | 0.56 | 37.6 | 2.4 | 337.7 | 400.7 | 1403.7 | 262.9 / 426.0 |
| 09_christmas_room | 124.7 | 0.59 | 31.3 | 12.9 | 2477.8 | 2647.2 | 1424.7 | 250.5 / 426.0 |

- 首次推理 cold：10 为 224.1 ms；02 40.2；06 52.4；19 37.9；20 37.4；09 32.1 ms（各样本首轮含首次 cold 成本）。
- 重复 3 次最大绝对差 `repeat_max_abs_diff=0.0`（所有样本）。
- 连续 batch 6 样本仅 forward：mean 38.78 ms，total 232.68 ms。

## 10. 14 项自动化测试具体名称

`outputs\b01-depth\test_results.txt`（14/14 PASS）：

1. `samples_present_and_ok`
2. `raw_depth_npy`
3. `depth_16bit_png`
4. `aligned_depth_and_comparison`
5. `exif_orientation`
6. `input_unchanged`
7. `repeat_inference`
8. `depth_direction_sky_vs_building`
9. `model_sha256`
10. `existing_run_not_overwritten`
11. `prepare_run_dir_guard`
12. `invalid_input_error`
13. `offline_after_model_ready_and_cpu_path`
14. `resolution_experiments_392_518_770`

## 11. 是否完成离线推理验证

是。`offline_after_model_ready_and_cpu_path` PASS：设置 `HF_HUB_OFFLINE=1` / `TRANSFORMERS_OFFLINE=1` 后，使用已就绪本地模型在 CPU 上跑通，run_id `b01_test_offline_cpu_1797401678`，输入 `[1,3,392,588]`，inference 194.5 ms。输出目录 `E:\NRK-Research-Lab\outputs\b01-depth\b01_test_offline_cpu_1797401678`（另有一份较早的 `b01_test_offline_cpu_1797401642` 亦保留）。说明：该测试验证的是离线+CPU 路径，未单独测试离线 GPU 路径。

## 备注（数据完整性）

本次补充只读取上述既有文件，没有重跑 B-01 模型、未修改 B-01 输出与模型文件。以上数值均可由 `outputs\b01-depth\` 下的 `run_meta.json`、`performance_summary.csv`、`test_results.txt` 复核。
