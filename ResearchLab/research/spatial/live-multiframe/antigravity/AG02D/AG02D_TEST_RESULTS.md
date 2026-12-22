# AG-02D 测试与核验记录

## 1. 运行环境

- **操作系统**：Windows
- **Python 解释器**：`E:\NRK-Research-Lab\.venv\b01-depth\Scripts\python.exe`（Python `3.12.10`）
- **PyTorch / CUDA**：`torch 2.8.0+cu128`，NVIDIA GeForce RTX 4060 Laptop GPU（8 GB）
- **离线深度线索**：`Depth-Anything-V2-Small-hf`（沿用既有本地缓存，无联网下载）
- **依赖安装**：无（复用现有虚拟环境）

## 2. 冻结输入与配置哈希

来自 `outputs/frozen_hashes.json`：

| 项目 | SHA-256 / 核验结果 |
| :--- | :--- |
| `config_ag02d_frozen.json` | `c9eb4b488f51414e4ccdef7b665de5da391b9dcfecbb8624b051a7bdf31909aa` |
| `frozen_rois.json` | `21f2ef0d037eb1e7a78ea4670ff880dee0ff66fd2e6127edfcc604c407f6b489` |
| `AG02C/outputs/frozen_split_5.json` | `0125ceafabce4cef9deb7c58545fa0d102a22a896a1090769b9e2512d79d84ef` |
| `AG02C/outputs/stage1_abc_frozen.json` | `ba515dde058e0bf4f21751cfd38a5c1cddf37203c4c38ed57e3500b081902a24` |
| `manifest.json` 全部样本副本 | `10 / 10` SHA-256 校验通过 |

## 3. 自动化测试结果

在修复 `src/gap_inpainting.py` 中 `_neighbor_bg_idw_fill` 固定半径 `14 px` 遗留黑洞的问题（改为递增半径 `(14, 28, 44)` 公平邻域基线）后，重新运行全套实验与自动化测试：

- **执行命令**：`E:\NRK-Research-Lab\.venv\b01-depth\Scripts\python.exe -m unittest tests/test_ag02d.py -v`
- **结果**：`Ran 5 tests in 18.094s — OK`（`5 / 5 PASS`）

| 测试用例 | 性质 | 验证内容 | 状态 |
| :--- | :--- | :--- | :--- |
| `test_01_all_manifest_hashes_unchanged` | 真实副本完整性 | `manifest.json` 共 10 份样本文件全部存在且 SHA-256 未变 | PASS |
| `test_02_selection_holdout_disjoint_for_gap_plans` | 留帧隔离 | `N-3619`（`56/53` 与 `52..55`）、`N-3635`（`21/24` 与 `22..25`）、`N-3642`（`28/25` 与 `24..27`）全部位于 `selection_indices`，与 `verify_indices`、`guard_indices` 严格不相交 | PASS |
| `test_03_target_gap_perturbation_zero_effect_real_sample` | 真实样本防泄漏 | 对真实 `N-3619 (56<-53)` 的隐藏目标缺口覆盖随机白噪声（`seed=777`），验证 `chosen_model`、`chosen_bg_inliers`、`chosen_reproj_med_px`、`color_transfer`、`n_real_filled_pixels`、`n_seam_est_pixels`、`n_rejected_pixels`、`source_map`、`conf_map` 及最终填充像素全部零变化 | PASS |
| `test_04_repeat_run_determinism_real_sample` | 真实样本确定性 | 对真实 `N-3619 (56<-53)` 连续运行两次基准，模型、内点数与全部评分指标完全一致 | PASS |
| `test_05_analytical_real_donor_beats_neighbor_with_exposure_shift` | **[解析单测]** | 在合成纹理双平面 + 曝光偏移（`0.88x + 6.0`）场景下，验证真实供体帧重投影优于邻域估色且前景污染 `0 px` | PASS |

> 注：`test_05` 为**解析单元测试**，仅用于校验校色与重投影实现逻辑正确，不作为真实场景结论依据；真实场景结论仅来自 `N-3619`/`N-3635`/`N-3642`/`N-3457`/`N-3700` 的实际实验输出。

## 4. 全流程复跑与磁盘占用

- **全流程实验（`python -m src.cli`）**：`72.16 s`，退出码 `0`（修复公平邻域基线后的最终运行）。
- **磁盘占用**：`AG02D/` 共 `40` 个文件、`7.71 MB`（含 `_inspect/` 3 张参考帧网格叠加图；不含本次新增的 4 份 Markdown 文档，远低于 `2 GiB` 上限）。
- **边界核查**：未修改任何原片、`AG02`/`AG02B`/`AG02C`、`协作/`、Android 工程或 PLY 文件；无 Git 写入、无手机操作、无上传下载、无 SHARP 推理或高斯融合。

## 5. 复现命令

工作目录：`G:\NRK-Spatial\ResearchLab\research\spatial\live-multiframe\antigravity\AG02D`

```powershell
E:\NRK-Research-Lab\.venv\b01-depth\Scripts\python.exe -m src.mad16_probe
E:\NRK-Research-Lab\.venv\b01-depth\Scripts\python.exe -m src.cli
E:\NRK-Research-Lab\.venv\b01-depth\Scripts\python.exe -m unittest tests/test_ag02d.py -v
```
