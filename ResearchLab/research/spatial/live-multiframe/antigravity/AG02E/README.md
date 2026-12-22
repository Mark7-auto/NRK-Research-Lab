# AG-02E · 预留 Live 帧验证空间补色

本目录为 `AG-02E` 独立验证工作区，仅写于 `G:\NRK-Spatial\ResearchLab\research\spatial\live-multiframe\antigravity\AG02E\`。所有历史资源只读，零导入历史导出脚本（`C04M`/`C04J`），禁用字节码写入（`python -B` / `PYTHONDONTWRITEBYTECODE=1`）。

> **数据性质说明**：本轮复用 `experiments/C04I/data/{4,14,17,10}.npy` 与 `experiments/C04M/data/z{4,14,17,10}.npy`，与 `C-04N` 共用严格帧划分（首尾各 7 帧预留、内侧各隔开 2 帧缓冲）。由于历史 `C04M` 曾看过部分帧，本轮属于**重新隔离复测**，不能声称全新盲样。

## 目录结构

| 路径 | 说明 |
| :--- | :--- |
| `frozen_eval_config.json` | 冻结评估配置（共用帧划分、预冻结 ROI、对齐/曝光门控、串色/接缝/断线/前景误补规则） |
| `AG02E_RESULTS.csv` | 主门槛汇总表（13 行：7 自然露出 + 6 人为遮去已知背景） |
| `src/__init__.py` | 路径定义（零历史代码导入） |
| `src/protocol.py` | 帧划分协议、严格不相交断言、原始索引过滤（严禁截断到端点）、SHA-256 |
| `src/isolated_c04m.py` | 独立零副作用隔离版 C04M 图集重建 + 入口级硬屏蔽屏障 + 公平同层邻域估色基线 |
| `src/metrics.py` | 双方向接缝梯度、墙木双向串色、门框竖线断线/偏移、缺口内前景误补与外部前景改动 |
| `src/holdout_eval.py` | 目标区外静态背景对齐（含往返 `fb` 误差与空间支持距离）、曝光补偿、可复用 `score_npz_atlas` |
| `src/score_c04n.py` | 面向 `experiments/C04N/data/{编号}_{M,N}.npz` 的可复跑盲评入口 |
| `src/visualize_e.py` | 冻结 ROI 总览与局部放大对照图生成 |
| `src/run_all.py` | 全流程实验编排入口 |
| `tests/test_ag02e.py` | 7 项自动化测试（含真·端到端原始输入扰动零泄漏校验） |
| `outputs/iso_c04m/` | 隔离版 `{4,14,17,10}_M.npz`（`depth/color/wt/types`）与 `donor_manifest.json` |
| `outputs/frozen_manifest.json` | 配置与 8 份只读输入文件 SHA-256 |
| `outputs/io_manifest.json` | 实际读取的训练帧、丢弃越界候选帧、留出帧、未触碰缓冲帧与不相交断言 |
| `outputs/natural_disocclusion_results.json` | 主门槛下的自然遮挡露出评估 |
| `outputs/masked_known_bg_results.json` | 人为遮去已知背景评估（对中心 GT 及预留帧 GT） |
| `outputs/holdout_spatial_sensitivity_4.json` | 独立敏感性诊断（仅放宽 `max_roi_nearest_inlier_px=260`，其余门控冻结） |
| `outputs/c04n_blind_score.json` | 运行时 `C04N/data/` 盲评快照（已读到 `*_M.npz`，`*_N.npz` 待交付） |
| `figures/` | 13 张 ROI 总览及实拍真值 vs 预测放大对照图 |
| `_inspect/` | 冻结 ROI 前仅基于训练中心帧生成的 4 张网格叠加图 |

## 复跑命令

工作目录：`G:\NRK-Spatial\ResearchLab\research\spatial\live-multiframe\antigravity\AG02E`

```powershell
$env:PYTHONDONTWRITEBYTECODE = '1'
$env:PYTHONPATH = 'G:\NRK-Spatial\experiments\C04K\deps'

# 1) 复跑 AG-02E 全流程（隔离版 C04M 重建 + 自然露出 + 人为遮挡 + 敏感性诊断 + C04N 快照）
E:\NRK-Research-Lab\.venv\b01-depth\Scripts\python.exe -B -m src.run_all

# 2) 运行全部 7 项自动化测试（零字节码）
E:\NRK-Research-Lab\.venv\b01-depth\Scripts\python.exe -B -m unittest discover -s tests -v

# 3) C-04N 的 {id}_M.npz 与 {id}_N.npz 均交付后，用完全相同的冻结配置执行 M/N 同区盲评
E:\NRK-Research-Lab\.venv\b01-depth\Scripts\python.exe -B -m src.score_c04n `
  --c04n-data G:\NRK-Spatial\experiments\C04N\data `
  --config G:\NRK-Spatial\ResearchLab\research\spatial\live-multiframe\antigravity\AG02E\frozen_eval_config.json `
  --out G:\NRK-Spatial\ResearchLab\research\spatial\live-multiframe\antigravity\AG02E\outputs\c04n_blind_score.json
```
