# AG-02F · 局部配准与移动前景排除

本目录为 `AG-02F` 独立研究与验证工作区，仅写于 `G:\NRK-Spatial\ResearchLab\research\spatial\live-multiframe\antigravity\AG02F\`。所有历史目录只读，禁用字节码写入（`python -B` / `PYTHONDONTWRITEBYTECODE=1`），零历史导出脚本导入。

> **数据声明**：沿用 `C04I/data/{4,14,17,10}.npy` 与 `C04M/data/z{4,14,17,10}.npy` 共用帧划分。因历史 `C04M` 曾看过部分帧，本轮属于**重新隔离复测**，不能声称全新盲样。水平实拍帧不能直接当作虚拟环绕角度真值；本目录严格区分**源图集重投影评分**与**虚拟视角渲染对照**。

## 目录结构

| 路径 | 说明 |
| :--- | :--- |
| `frozen_eval_config.json` | 冻结配置（沿用 AG-02E 区域与主门槛 `max_roi_nearest_inlier_px=120.0` 等，新增冻结局部 CLAHE+SIFT 参数与移动前景排除参数） |
| `src/__init__.py` | 只读路径常量 |
| `src/protocol.py` | 帧划分协议、严格不相交断言、原始索引过滤（不截断） |
| `src/manifest_verifier.py` | 拒错型清单/哈希/索引校验器（缺目录、缺或空 `donor_manifest.json`、缺样本、越界索引、SHA 不符均拒绝正式评分） |
| `src/local_align.py` | 保留 `align_holdout_ag02e_global` 基线；实现 `align_holdout_local_planar_clahe` 与 `build_moving_fg_exclusion_mask` |
| `src/metrics.py` | 颜色误差、双方向接缝、墙木双向串色、门框断线/偏移、缺口内暗色/错填前景、空集填 `NA` |
| `src/cross_scorer.py` | 跨图集双方法评价器（区分 `common_both`、`only_A`、`only_B`、`neither`、含回退渲染及 `masked_known_bg`） |
| `src/score_no.py` | 独立 CLI 评分脚本（支持 `--n-dir`、`--o-dir`、`--out-dir` 及拒错退出码 `2`） |
| `src/visualize_f.py` | 对齐叠图、移动前景排除拆解叠图、放大对比图与尾端失败图生成 |
| `src/run_all.py` | 主运行入口（基线 vs 新方法同门槛对照、人为遮挡评估、O 状态快照） |
| `tests/test_ag02f.py` | 7 项自动化测试（清单拒错、端到端扰动零泄漏、移动前景零误判/合成检出、C04N 核验、N/O 接口） |
| `outputs/frozen_manifest.json` | 冻结配置与 8 份输入 SHA-256 |
| `outputs/c04n_audit.json` | `experiments/C04N/data/` 四组 M/N 内嵌索引、read 日志及 `SHA256SUMS.txt` 严格审计结果 |
| `outputs/io_manifest.json` | 本轮实际读取与隔离记录 |
| `outputs/mn_eval/` | `M vs N` 双方法评估 JSON、逐帧记账 CSV (`per_frame_accounting_MvsN.csv`)、分区汇总 CSV (`partition_summary_MvsN.csv`) 及叠图 |
| `outputs/masked_known_bg_results.json` / `.csv` | 人为遮去已知背景基准（对中心 GT 及预留帧 GT） |
| `outputs/blind_n_vs_o/` | 运行时对 `C04O/data/` 的拒错检查结果（当前 `C04O` 尚缺 `donor_manifest.json`、`17_O.npz`、`10_O.npz`） |
| `figures/` | `masked_zoom` 对照图与 `#86` 尾端失败诊断叠图（`MvsN` 叠图位于 `outputs/mn_eval/figures/`） |

## 复跑命令

工作目录：`G:\NRK-Spatial\ResearchLab\research\spatial\live-multiframe\antigravity\AG02F`

```powershell
$env:PYTHONDONTWRITEBYTECODE = '1'
$env:PYTHONPATH = 'G:\NRK-Spatial\experiments\C04K\deps'

# 1) 运行 AG-02F 完整实验（C04N 审计 + AG02E vs AG02F 同门槛对照 + 人为遮挡 + C04O 拒错检查）
E:\NRK-Research-Lab\.venv\b01-depth\Scripts\python.exe -B -m src.run_all

# 2) 运行全部 7 项自动化测试（零字节码）
E:\NRK-Research-Lab\.venv\b01-depth\Scripts\python.exe -B -m unittest discover -s tests -v

# 3) 待 C-04O 完整交付（四组 *_O.npz + donor_manifest.json 齐全且隔离合格）后，独立目录跑 N/O 盲评：
E:\NRK-Research-Lab\.venv\b01-depth\Scripts\python.exe -B -m src.score_no `
  --n-dir G:\NRK-Spatial\experiments\C04N\data `
  --o-dir G:\NRK-Spatial\experiments\C04O\data `
  --out-dir G:\NRK-Spatial\ResearchLab\research\spatial\live-multiframe\antigravity\AG02F\outputs\blind_n_vs_o `
  --config G:\NRK-Spatial\ResearchLab\research\spatial\live-multiframe\antigravity\AG02F\frozen_eval_config.json
```
