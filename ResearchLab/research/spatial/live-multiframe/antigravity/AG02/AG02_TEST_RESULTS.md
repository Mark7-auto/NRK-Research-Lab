# AG-02 自动化测试与复现记录（AG02_TEST_RESULTS.md）

> **执行成员**：前沿基米（NRK Spatial 前沿算法研究）  
> **工单来源**：`ResearchLab/research/spatial/live-multiframe/AG02_WORK_ORDER.md`  
> **测试日期**：2026-12-18  
> **运行目录**：`G:\NRK-Spatial\ResearchLab\research\spatial\live-multiframe\antigravity\AG02`

---

## 1. 运行环境与离线依赖确认

本次实验严格遵守工单离线边界：**未下载任何新模型、未安装任何新 Python 包、未访问外网**。

| 组件 | 实测版本 / 路径 | 说明 |
| :--- | :--- | :--- |
| Python 解释器 | `3.12.10` (`E:\NRK-Research-Lab\.venv\b01-depth\Scripts\python.exe`) | 复用 ResearchLab 现有虚拟环境 |
| PyTorch / CUDA | `torch 2.8.0+cu128` (`CUDA=True`) | GPU 加速特征提取、金字塔 KLT 与 RANSAC |
| GPU 设备 | `NVIDIA GeForce RTX 4060 Laptop GPU` (8 GB VRAM) | 单卡离线推理 |
| 数值与图像库 | `numpy 2.5.5`、`Pillow 13.0.0`、`transformers 4.57.6` | 本地无 `cv2`，采用纯 PyTorch/NumPy 实现几何跟踪与配准 |
| 深度线索模型 | `Depth-Anything-V2-Small-hf` (Apache-2.0) | 复用本地缓存 `ResearchLab/.cache/b01-depth/models/Depth-Anything-V2-Small-hf` |
| 视频解码 | `imageio-ffmpeg` 内置 `ffmpeg` 二进制（离线） | 解析 OPPO Motion Photo 内嵌 MP4 容器与真实 PTS / 旋转元数据 |

---

## 2. 自动化测试结果（9/9 PASS）

测试文件：[test_ag02.py](file:///G:/NRK-Spatial/ResearchLab/research/spatial/live-multiframe/antigravity/AG02/tests/test_ag02.py)

> **方法学说明**：下表中 `test_04`、`test_05`、`test_06` 为**解析式数值仿真单元测试**，仅用于验证几何估计器与分类决策逻辑在理想可控条件下的正确性，**不作为真实 Live Photo 场景的实验结论依据**；真实样本结论全部来自 `LP-01`..`LP-31` 的独立实验。

| 用例编号 | 用例名称 | 测试类型 | 验证目标 | 结果 |
| :--- | :--- | :--- | :--- | :---: |
| `test_01` | `test_01_decode_error_handling` | 工程健壮性 | 非法路径与损坏 MP4 容器能被优雅捕获并返回 `decoded_ok=False` | PASS |
| `test_02` | `test_02_rotation_and_timestamps_real_sample` | 真实样本解码 | 真实 OPPO Live Photo 旋转元数据、真实 PTS 时间戳及 XMP `PresentationTimestampUs` 解析 | PASS |
| `test_03` | `test_03_low_texture_degradation` | 退化边界 | 纯色/低纹理图像自动降级为 `not_suitable`，不产生虚假视差 | PASS |
| `test_04` | `test_04_pure_rotation_not_misclassified` | 解析式几何单测 | 大景深三维场景在 `3.5°` 纯旋转下，`H` 拟合完美且不被误判为 `candidate` | PASS |
| `test_05` | `test_05_local_moving_object_not_misclassified_as_candidate` | 解析式几何单测 | `80%` 纯旋转背景 + 单象限 `20%` 局部动态物体（`14 px` 偏移）不被误判为 `candidate` | PASS |
| `test_06` | `test_06_true_translation_detected_as_candidate` | 解析式几何单测 | 多深度三维场景在 `0.08 m` 横向平移下稳定识别为 `candidate` | PASS |
| `test_07` | `test_07_repeat_run_determinism` | 确定性复现 | 同一真实样本连续两次执行，状态与核心指标完全一致（固定随机种子） | PASS |
| `test_08` | `test_08_all_31_input_hashes_unchanged` | 数据只读完整性 | 校验 `live-raw/` 下全部 31 个原始文件 SHA-256 与 `live_manifest.json` 完全一致 | PASS |
| `test_09` | `test_09_static_watermark_crop_detection` | 静态水印防护 | 自动识别 OPPO 底部烘焙静态水印栏（`LP-01` 裁剪约 `11.7%`），对无水印样本（`LP-17`）裁剪 `0%` | PASS |

**测试汇总**：`Ran 9 tests in 15.329s — OK`。

---

## 3. 批量实验性能、资源与边界核查

| 检查项 | 实测结果 | 工单要求 | 是否达标 |
| :--- | :--- | :--- | :---: |
| 31 样本完整运行耗时（含 8 样本原生分辨率遮挡验证 + 10 组敏感度扫描 + 7 组对照图） | 约 `3m 14s`（单样本均值 `~5.4 s`） | 无超时/轻量运行 | 达标 |
| `AG02/` 目录新增总磁盘占用 | `19.86 MB`（含代码、CSV、逐帧 JSON、对照图与 v1 归档，共 76 个文件） | `<= 2 GiB` | 达标（`< 1%`） |
| 原始 31 样本 SHA-256 校验 | `31/31` 完全未改动 | 严禁修改原始文件 | 达标 |
| 隐私与敏感字段检查 | `AG02_RESULTS.csv` 及报告仅使用 `LP-01`..`LP-31` 编号，不含 GPS、绝对隐私路径或私有 EXIF | 不导出 GPS/隐私字段 | 达标 |
| 写入边界检查 | 所有新增文件仅位于 `G:\NRK-Spatial\ResearchLab\research\spatial\live-multiframe\antigravity\AG02\` | 严格隔离工作区 | 达标 |

---

## 4. 一键复现命令

在 PowerShell 中执行以下命令即可完整复现测试、31 样本批量实验与敏感度扫描（所有命令均只读访问 `live-raw/`，不修改任何外部文件）：

```powershell
# 1. 运行全部 9 项自动化测试（含 31 个原始样本 SHA-256 完整性校验）
Set-Location 'G:\NRK-Spatial\ResearchLab\research\spatial\live-multiframe\antigravity\AG02'
$py = 'E:\NRK-Research-Lab\.venv\b01-depth\Scripts\python.exe'
& $py -B -m unittest tests/test_ag02.py -v

# 2. 复现 v2_watermark_masked 全量 31 样本分析 + 原生遮挡验证 + 敏感度扫描 + 可视化
& $py -B -m src.cli run-batch `
  --manifest 'G:\NRK-Spatial\ML-SHARP\test-library\live-raw\live_manifest.json' `
  --config 'G:\NRK-Spatial\ResearchLab\research\spatial\live-multiframe\antigravity\AG02\config_v2_watermark_masked.json' `
  --out-dir 'G:\NRK-Spatial\ResearchLab\research\spatial\live-multiframe\antigravity\AG02\outputs\full31' `
  --per-frame-dir 'G:\NRK-Spatial\ResearchLab\research\spatial\live-multiframe\antigravity\AG02\outputs\per_frame' `
  --csv-out 'G:\NRK-Spatial\ResearchLab\research\spatial\live-multiframe\antigravity\AG02\AG02_RESULTS.csv' `
  --figures-dir 'G:\NRK-Spatial\ResearchLab\research\spatial\live-multiframe\antigravity\AG02\figures' `
  --sensitivity-out 'G:\NRK-Spatial\ResearchLab\research\spatial\live-multiframe\antigravity\AG02\outputs\sensitivity\sensitivity_report.json'
```
