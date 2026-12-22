# AG-02C 自动化测试与复现记录（AG02C_TEST_RESULTS.md）

- **执行成员**：前沿基米
- **测试日期**：2026-12-19
- **运行目录**：`ResearchLab/research/spatial/live-multiframe/antigravity/AG02C/`

---

## 1. 运行环境与合规核查

| 项目 | 实测结果 |
| :--- | :--- |
| Python 解释器 | `3.12.10` (`E:\NRK-Research-Lab\.venv\b01-depth\Scripts\python.exe`) |
| PyTorch / GPU | `torch 2.8.0+cu128`, `NVIDIA GeForce RTX 4060 Laptop GPU` (8 GB) |
| 离线合规 | 0 新装依赖、0 下载上传、只读复用 `AG02/src`、`AG02B/src` 与本地 `Depth-Anything-V2-Small-hf` 缓存 |
| 输入原片完整性 | `ML-SHARP/test-library/live-20261219-1234/manifest.json` 全部 `10 / 10` 份原片副本 SHA-256 完全一致 |
| 磁盘占用 | `162.52 MB`（50 个文件，含 `.npz` 掩码、逐帧 JSON 与 14 张对照图，远低于 `2 GiB` 上限） |

---

## 2. 自动化测试结果（`7 / 7 PASS`，耗时 `70.246s`）

测试文件：[test_ag02c.py](file:///G:/NRK-Spatial/ResearchLab/research/spatial/live-multiframe/antigravity/AG02C/tests/test_ag02c.py)

> **实测与模拟区分声明**：`test_04`、`test_05`、`test_06` 为**解析式合成测试**，仅用于验证算法逻辑（纯旋转零露出、大全局位移下分层背景对齐+露出带宽真值、动态前景高外点标记），**不计入实拍样本统计**。

| 编号 | 测试用例 | 类型 | 验证内容 | 结果 |
| :--- | :--- | :--- | :--- | :---: |
| `test_01` | `test_01_all_manifest_hashes_unchanged` | 真实数据完整性 | 校验 `manifest.json` 全部 10 份副本 SHA-256 未改动 | PASS |
| `test_02` | `test_02_chain_breaks_at_holdout_gap` | 协议断链断言 | 模拟包含 3 帧留出/隔离间隔的时间轴，验证相邻链强制在间隔处断链并记录 `holdout_or_guard_gap` | PASS |
| `test_03` | `test_03_verify_perturbation_zero_effect_real_sample` | 真实样本防泄露 | 对真实样本 `N-3619` 将全部 `verify_indices` 像素覆写为随机白噪声后重跑 Stage 1，断言 `A_same/B_same/C_same/C_auto` 全部选优、内点数、法线数、带宽与面积 **逐项 100% 不变** | PASS |
| `test_04` | `test_04_analytical_pure_rotation_zero_strip` | 解析式单测 | 纯静止/零视差双平面场景产出 `0 px` 露出带 | PASS |
| `test_05` | `test_05_analytical_two_plane_horizontal_translation` | 解析式单测 | 全局背景平移 `-40 px` + 前景相对位移 `+12 px` 合成场景，高通腐蚀背景掩码 FFT + 浅层 3 层金字塔种子 KLT 准确恢复 `H_bg`、连续露出带宽度误差 `<= 2.5 px` 且独立验证帧通过 | PASS |
| `test_06` | `test_06_analytical_dynamic_foreground_flagged` | 解析式单测 | 静止背景 + 40% 独立运动前景刚体触发高 `dynamic_outlier_ratio > 0.30` | PASS |
| `test_07` | `test_07_repeat_run_determinism_real_sample` | 真实样本确定性 | 真实样本 `N-3619` 连续两次执行 Stage 1，全部关键指标完全一致 | PASS |

---

## 3. 实验运行耗时与复跑命令

- **方法 A 失败诊断耗时**：`~20s`（`src.diagnose_a`）。
- **完整 5 样本 A/B/C 实验耗时**：`97.81s`（含 Stage 1 冻结、Stage 2 全留出帧独立评估、敏感度网格与 14 张对照图）。

```powershell
Set-Location 'G:\NRK-Spatial\ResearchLab\research\spatial\live-multiframe\antigravity\AG02C'
$py = 'E:\NRK-Research-Lab\.venv\b01-depth\Scripts\python.exe'
& $py -B -m unittest tests/test_ag02c.py -v
& $py -B -m src.diagnose_a
& $py -B -m src.cli `
  --data-dir 'G:\NRK-Spatial\ML-SHARP\test-library\live-20261219-1234' `
  --config 'G:\NRK-Spatial\ResearchLab\research\spatial\live-multiframe\antigravity\AG02C\config_ag02c_frozen.json' `
  --out-root 'G:\NRK-Spatial\ResearchLab\research\spatial\live-multiframe\antigravity\AG02C'
```
