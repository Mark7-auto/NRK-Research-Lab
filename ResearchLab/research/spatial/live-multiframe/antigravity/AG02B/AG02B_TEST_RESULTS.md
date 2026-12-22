# AG-02B 自动化测试与复现记录（AG02B_TEST_RESULTS.md）

- **执行成员**：前沿基米
- **测试日期**：2026-12-19
- **运行目录**：`ResearchLab/research/spatial/live-multiframe/antigravity/AG02B/`

---

## 1. 运行环境与离线边界核查

| 项目 | 实测值 |
| :--- | :--- |
| Python | `3.12.10` (`E:\NRK-Research-Lab\.venv\b01-depth\Scripts\python.exe`) |
| PyTorch / GPU | `torch 2.8.0+cu128`, `NVIDIA GeForce RTX 4060 Laptop GPU` (8 GB) |
| 依赖合规 | 全程离线，0 新装包、0 外网请求，只读复用 `AG02/src` 与本地 `Depth-Anything-V2-Small-hf` 缓存 |
| 冻结配置 SHA-256 | `3da7022ed4090a5195a144ba1d0aa596dac9286f90c5f11c807f22014331d0da` |
| 31 样本输入哈希 | `31 / 31` 与 `live_manifest.json` 完全一致 |
| `AG02B/` 总磁盘占用 | `65.79 MB`（29 个文件，含冻结 `.npz` 掩码与 8 组证据图，远低于 `2 GiB` 限额） |

---

## 2. 自动化测试结果（5 / 5 PASS，耗时 `20.353s`）

测试文件：[test_ag02b.py](file:///G:/NRK-Spatial/ResearchLab/research/spatial/live-multiframe/antigravity/AG02B/tests/test_ag02b.py)

> **实测与模拟区分说明**：`test_04` 与 `test_05` 为**解析式合成图像单元测试**，仅用于验证沿法线连续露出带测量与留出帧拒判代码在已知几何真值下的正确性，**不作为真实 Live Photo 场景结论依据**；真实样本结论全部来自 31 份实拍样本的独立实验。

| 编号 | 测试用例 | 类型 | 验证内容 | 结果 |
| :--- | :--- | :--- | :--- | :---: |
| `test_01` | `test_01_all_31_input_hashes_unchanged` | 真实数据完整性 | 校验 `live-raw/` 全部 31 份原片 SHA-256 未被修改 | PASS |
| `test_02` | `test_02_split_disjoint_and_time_gap` | 协议隔离断言 | 验证 `selection / guard / verify` 三集合两两无交集、覆盖全帧且最小时间间隔 `>= 0.06s` | PASS |
| `test_03` | `test_03_perturb_verify_frames_zero_effect_on_stage1` | **真实样本防泄露测试** | 对真实样本 `LP-17` 将全部 `verify_indices` 帧像素覆写为随机白噪声后重跑 Stage 1，断言 `ref_idx`、`best_idx`、`status_v2_035`、`status_dyn_025`、`best_nf_pct_axis`、`best_static_h_p90_px`、`best_gric_diff`、`cross_frame_dir_consistency` 以及冻结的 `stage1_strip_ok`、`width_median_px`、`unique_area_px`、`frozen_roi_xyxy` **逐项 100% 一致** | PASS |
| `test_04` | `test_04_normal_strip_synthetic_ground_truth` | 解析式几何单测 | 构造已知 `10 px` 横向遮挡解除合成图像对与独立留出帧，验证实测连续宽度中位数落在 `10 ± 2.0 px`、去重面积 `> 500 px` 且留出帧 `frame_pass=True`（`ZNCC > 0.80, MAD < 10.0`） | PASS |
| `test_05` | `test_05_pure_rotation_and_moving_fg_rejected` | 解析式几何单测 | 验证零视差（等效纯旋转对齐后）产出 `0 px` 露出带，且前景反向回遮的留出帧被明确拒判 | PASS |

---

## 3. 全量 31 样本批处理耗时与复跑命令

- **全量运行耗时**：`224.64s`（约 `3m 45s`，含 Stage 0 时间戳预划分 + Stage 1 31 份重算与 8 份原生法线露出带冻结 + Stage 2 全部预留验证帧评估 + 8 份证据图 + CSV 汇总）。

```powershell
Set-Location 'G:\NRK-Spatial\ResearchLab\research\spatial\live-multiframe\antigravity\AG02B'
$py = 'E:\NRK-Research-Lab\.venv\b01-depth\Scripts\python.exe'
& $py -B -m unittest tests/test_ag02b.py -v
& $py -B -m src.cli `
  --manifest 'G:\NRK-Spatial\ML-SHARP\test-library\live-raw\live_manifest.json' `
  --config 'G:\NRK-Spatial\ResearchLab\research\spatial\live-multiframe\antigravity\AG02B\config_ag02b_frozen.json' `
  --out-root 'G:\NRK-Spatial\ResearchLab\research\spatial\live-multiframe\antigravity\AG02B'
```
