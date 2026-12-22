# AG-02C · 主动水平移动拍摄的 Live 视差与遮挡验证

本目录为 NRK Spatial 项目 `AG-02C` 工单的独立隔离工作区，只读复用同级 `AG02/src`、`AG02B/src` 底层模块及 `ML-SHARP/test-library/live-20261219-1234/` 原片副本与冻结划分，未改动任何旧目录、原片或协作共享文件。

## 目录结构

- `config_ag02c_frozen.json`：冻结协议配置（保留原 25 条有效法线、`local_bg_mad <= 12.0` 等门槛；敏感性分析单独输出）。
- `src/`：
  - `__init__.py`：只读挂载 `AG02B/src` 与 `AG02/src`（`AG02C/src` 优先）。
  - `diagnose_a.py`：Step 2 方法 A 失败原因专项诊断脚本。
  - `tracking_chain.py`：浅层金字塔种子 KLT、严格块内相邻帧双向链（留出间隔强制断链）+ 关键帧纠偏、高通滤波腐蚀背景掩码 FFT 相位相关、远景相似变换分解与分层背景配准。
  - `disocclusion_c.py`：复用 AG-02B 法线露出带判据的外部 `H_bg` 测量接口，分离输出 `bg_texture_repro_status`、`static_geom_status` 与 `fusion_eligible`。
  - `pipeline_abc.py`：Stage 1 / Stage 2 严格隔离的 A/B/C 对照流水线与敏感度分析。
  - `visualize_abc.py`：6 联证据图与同对 A vs C 并排对照图生成器。
  - `cli.py`：一键运行入口。
- `tests/test_ag02c.py`：7 项自动化测试（原片哈希、留出断链、扰动留出帧零泄露、解析式纯旋转/横移双平面/动态前景、复跑确定性）。
- `outputs/`：冻结 5 样本划分引用、方法 A 诊断 JSON、Stage 1 冻结结果与 `.npz` 掩码、Stage 2 全留出帧结果、逐帧 JSON 与独立敏感度分析。
- `figures/`：14 份对照图与局部放大证据图。
- `AG02C_RESULTS.csv`、`AG02C_TEST_RESULTS.md`、`AG02C_REPORT.md`、`AG02C_HANDOFF.md`。

## 复跑命令

```powershell
Set-Location 'G:\NRK-Spatial\ResearchLab\research\spatial\live-multiframe\antigravity\AG02C'
$py = 'E:\NRK-Research-Lab\.venv\b01-depth\Scripts\python.exe'

# 1. 运行全部 7 项单元测试（含 10 份原片 SHA-256 校验与扰动零泄露测试）
& $py -B -m unittest tests/test_ag02c.py -v

# 2. 复现方法 A 失败诊断
& $py -B -m src.diagnose_a

# 3. 复现 5 样本 A/B/C 完整实验 + 独立留帧复核 + 敏感性分析 + 对照图
& $py -B -m src.cli `
  --data-dir 'G:\NRK-Spatial\ML-SHARP\test-library\live-20261219-1234' `
  --config 'G:\NRK-Spatial\ResearchLab\research\spatial\live-multiframe\antigravity\AG02C\config_ag02c_frozen.json' `
  --out-root 'G:\NRK-Spatial\ResearchLab\research\spatial\live-multiframe\antigravity\AG02C'
```
