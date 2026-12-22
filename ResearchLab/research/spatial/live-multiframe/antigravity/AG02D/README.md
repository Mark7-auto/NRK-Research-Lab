# AG-02D · 真实 Live 帧取色与耳机遮挡边缘修补

本目录为 `AG-02D` 独立实验工作区，仅写于 `G:\NRK-Spatial\ResearchLab\research\spatial\live-multiframe\antigravity\AG02D\`。所有输入样本均只读复用 `G:\NRK-Spatial\ML-SHARP\test-library\live-20261219-1234\manifest.json` 中的五份副本（`N-3619`、`N-3635`、`N-3642`、`N-3457`、`N-3700`），并只读复用 `AG02B` / `AG02C` 代码与划分结果。

## 目录结构

| 路径 | 说明 |
| :--- | :--- |
| `config_ag02d_frozen.json` | 冻结主配置（沿用 AG-02B/C 主门槛：`25` 法线、`local_bg_mad<=12.0`、`reveal_diff>=12.0`、`zncc>=0.70`、`strip_mad<=15.0`） |
| `frozen_rois.json` | 基于参考帧原生 `1296×1728` 网格叠加预先冻结的解剖学 ROI（`headband`/`earcup`/`cable`）、对照区（`keyboard_ctrl`）与背景深度层（`bg_wood_board`/`bg_back_wall`/`bg_bookshelf`） |
| `AG02D_RESULTS.csv` | 汇总结果表（12 行数据：4 自然露出 + 6 模拟有真值缺口 + 2 低视差误补对照） |
| `src/__init__.py` | 通过 `__path__` 只读扩展复用 `AG02C/src`、`AG02B/src`、`AG02/src` |
| `src/mad16_probe.py` | 独立可复现的 `mad=16` 敏感性探针脚本（与主门槛严格分离） |
| `src/local_align.py` | 原生分辨率 `global_h` / `layered_h` / `local_affine` / `local_h` 配准对比、分解与共视静态背景校色 |
| `src/gap_inpainting.py` | 严格隔离目标区像素的模拟缺口修补基准（`raw_missing`/`neighbor_bg_est`/`real_frame_reproj`/`real_plus_seam_est`）与短序列闪烁测量 |
| `src/visualize_d.py` | ROI 总览、对齐残差放大图、6 宫格缺口修补对比图生成 |
| `src/runner.py` / `src/cli.py` | 全流程实验编排与 CLI 入口 |
| `tests/test_ag02d.py` | 5 项自动化测试（哈希校验、留帧隔离、目标区扰动零泄漏、重复运行确定性、解析合成单测） |
| `outputs/` | JSON 审计输出与 6 份 `*_gap_maps.npz`（含 `gap_mask`、`source_map`、`conf_map`、`donor_corr_xy`） |
| `outputs/mad16_probe/mad16_probe_results.json` | `mad=16` 敏感性探针输出 |
| `figures/` | 13 张本地对照图与冻结 ROI 示意图 |
| `_inspect/` | 冻结 ROI 前使用的 3 张参考帧坐标网格叠加图（留档备查） |
| `AG02D_REPORT.md` | 完整中文实验报告 |
| `AG02D_TEST_RESULTS.md` | 环境、测试与产物核验记录 |
| `AG02D_HANDOFF.md` | 供 Codex 审阅的正式交接报告 |

## `*_gap_maps.npz` 字段说明

| 字段 | 类型 | 含义 |
| :--- | :--- | :--- |
| `gap_mask` | `bool (H, W)` | 冻结的模拟缺口掩码 |
| `source_map` | `uint8 (H, W)` | 像素来源编码：`0=拒填/未填`、`1=真实供体帧取色`、`2=窄缝邻域估色`、`3=前景保护区` |
| `conf_map` | `float16 (H, W)` | 供体块级置信度 `[0, 1]`（仅在接受真实供体的像素上非零） |
| `donor_corr_xy` | `float16 (H, W, 2)` | 目标缺口像素映射到供体帧的 `(x, y)` 像素坐标，未映射为 `(-1, -1)` |

## 复跑命令

工作目录：`G:\NRK-Spatial\ResearchLab\research\spatial\live-multiframe\antigravity\AG02D`

Python 环境：`E:\NRK-Research-Lab\.venv\b01-depth\Scripts\python.exe`

```powershell
# 1) 独立复跑 AG-02C 的 mad=16 敏感性探针（严格独立于主门槛）
E:\NRK-Research-Lab\.venv\b01-depth\Scripts\python.exe -m src.mad16_probe

# 2) 复跑 AG-02D 完整实验（局部配准对比 + 自然露出分 ROI 验证 + 模拟缺口基准 + 短序列闪烁 + 误补对照）
E:\NRK-Research-Lab\.venv\b01-depth\Scripts\python.exe -m src.cli

# 3) 运行全部 5 项自动化测试
E:\NRK-Research-Lab\.venv\b01-depth\Scripts\python.exe -m unittest tests/test_ag02d.py -v
```

可选参数：`src.mad16_probe` 支持 `--data-dir`、`--ag02c-root`、`--out`、`--mad-max`、`--reveal-min`；`src.cli` 支持 `--data-dir`、`--config`、`--rois`、`--out-root`。

## 重要说明

- 本轮不修改任何原片、旧实验（`AG02`/`AG02B`/`AG02C`）、`协作/` 目录、Android 工程或 PLY 模型，也不执行 SHARP 推理或高斯融合。
- `outputs/mad16_probe/` 中的结果仅作敏感性参考，绝不用于修改或替代主门槛通过结论。
- 模拟有真值缺口基准（`simulated_gap_gt`）仅使用选择帧内部帧对，与自然遮挡露出独立留出验证严格分开报告。
- `N-3619 #59` 在 `AG-02C` 中已被观察过，在所有输出和文档中均标注为 `known_sample_recheck`。
