# AG-02B · Live 独立留帧复核与引导拍摄设计

本目录为 NRK Spatial 项目 `AG-02B` 工单的独立隔离工作区，只读复用同级 `AG02/src` 底层模块（容器解码、KLT 跟踪、基础几何、离线深度线索），未修改 `AG02/`、`ML-SHARP/test-library/live-raw/` 或仓库任何其他文件。

## 目录结构

- `config_ag02b_frozen.json`：冻结协议配置（保留原 AG-02 v2 筛查阈值作基准，新增时间戳预划分、时间隔离带与法线连续露出带测量参数；SHA-256 见 `outputs/frozen_split_manifest.json`）。
- `src/`：
  - `__init__.py`：通过 `__path__` 只读挂载 `AG02/src` 底层基础函数。
  - `split_protocol.py`：Stage 0 — 仅解码真实 PTS 时间戳进行预划分（`selection / guard / verify` 严格无交集 + `>= 0.06s` 时间隔离带）并校验 31 份输入 SHA-256。
  - `stage1_selection.py`：Stage 1 — 物理丢弃 `verify` 与 `guard` 帧，仅在 `selection` 帧池内完成筛查、动态外点 `0.35 vs 0.25` 对照与原生法线露出带冻结。
  - `normal_strip.py`：沿深度跳变边界法线实测有方向连续露出带（宽度中位数/P25–P75/P90、去重面积、不确定度估计）及 Stage 2 单帧留出复核。
  - `stage2_verify.py`：Stage 2 — 仅读取冻结的 Stage 1 产物，评估全部 `verify_indices`（严禁择优），报告全部通过与失败帧。
  - `visualize.py`：6 联图证据图生成器（含边界/法线叠图、露出带叠图与原生 ROI 放大）。
  - `cli.py`：三阶段一键执行入口。
- `tests/test_ag02b.py`：5 项自动化测试（含 31 样本哈希核查、划分无交集+时间间隔、扰动留出帧对 Stage 1 零影响测试、解析式 10px 露出带真值测试、纯旋转/重遮挡拒判测试）。
- `outputs/`：冻结划分清单、Stage 1 冻结结果与 `.npz` 掩码、Stage 2 全留出帧复核明细。
- `figures/`：8 份复核样本的 6 联图证据图。
- `AG02B_RESULTS.csv`、`AG02B_REPORT.md`、`AG02B_TEST_RESULTS.md`、`AG02B_CAPTURE_GUIDE.md`、`AG02B_HANDOFF.md`。

## 复跑命令

```powershell
Set-Location 'G:\NRK-Spatial\ResearchLab\research\spatial\live-multiframe\antigravity\AG02B'
$py = 'E:\NRK-Research-Lab\.venv\b01-depth\Scripts\python.exe'

# 1. 运行自动化测试（含防泄露扰动测试与 31 样本哈希校验）
& $py -B -m unittest tests/test_ag02b.py -v

# 2. 复现全量 31 样本三阶段流水线（Stage 0 -> Stage 1 -> Stage 2）
& $py -B -m src.cli `
  --manifest 'G:\NRK-Spatial\ML-SHARP\test-library\live-raw\live_manifest.json' `
  --config 'G:\NRK-Spatial\ResearchLab\research\spatial\live-multiframe\antigravity\AG02B\config_ag02b_frozen.json' `
  --out-root 'G:\NRK-Spatial\ResearchLab\research\spatial\live-multiframe\antigravity\AG02B'
```
