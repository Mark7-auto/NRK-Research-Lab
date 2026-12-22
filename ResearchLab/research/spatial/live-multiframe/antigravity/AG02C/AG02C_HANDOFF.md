# AG-02C 交接报告（AG02C_HANDOFF.md）

- **任务编号**：AG-02C（主动水平移动拍摄的 Live 视差与遮挡验证）
- **原工单**：`协作/工单/AG-02C.md`
- **负责人**：前沿基米
- **完成时间**：2026-12-19 13:25（+08:00）
- **状态**：**待审阅**
- **工作目录**：`ResearchLab/research/spatial/live-multiframe/antigravity/AG02C/`（50 个文件，总占用 `162.52 MB`，远低于 `2 GiB` 限额；未修改任何旧实验、原片或 `协作/` 共享目录）

---

## 1. 核心结论与局限

1. **三段耳机首选与是否进入 AG-03**：
   - 最值得优先使用的样本是 **`N-3619`**：参考帧 **`#50 (1.6668 s)`**，首选候选帧 **`#56 (1.8690 s, dt=+0.2022 s)`**（次选基线同对帧 `#57`），独立同侧参考核验帧 `#59 (1.9690 s, dt=+0.3022 s)`。
   - **暂不直接进入全量 AG-03 自动融合（主冻结门槛下 `0 / 3` `fusion_eligible`）**：保留原冻结门槛（`>= 25` 条有效法线、`local_bg_mad <= 12.0`）时，三段耳机均卡在 Stage 1 法线计数门控（`N-3619` 方法 C `16` 条、宽 `11.5 ± 1.34 px`、面积 `265 px`；`N-3642` `15` 条、宽 `27.0 ± 1.47 px`、面积 `317 px`；`N-3635` `10` 条、宽 `7.5 ± 1.29 px`、面积 `104 px`）。
   - **独立敏感度探针（未改动主结论）**：在 `local_bg_mad <= 16.0` 下，`N-3619` 的同侧独立留出帧 `#59` 成功实现单帧独立对齐（`48` 内点、`bg_mad=13.96`），达到 **`ZNCC = 0.863, vs_ref = 66.49, strip_mad = 17.79`**（距 `15.0` 仅差 `2.8` 灰度级），证实手机 Live Photo 主动水平移动确实能揭示真实静态背景。
2. **三个核心问题回答**：
   - **旧方法 A 为何失败？**：① 原生 `1296×1728` 下 `133–216 px` 大位移超出 5 层直接 KLT 捕获范围（`N-3635/3642` 存活仅 `3.0%`，`bg_inliers=0` 崩塌；`N-3619` 存活 `20.1%`，歪斜拟合 `rot=-7.74°`）；② `N-3619` `781` 条定向边界中 `394` 条因光滑木板纹理不足被淘汰、`346` 条因多深度室内书架+歪斜 `H_bg` 导致 `local_bg_mad > 12` 被淘汰；③ 平移过程最低清晰度比降至 `0.315–0.481`。
   - **方法 B/C 改善了什么？**：相邻帧双向链+浅层 3 层金字塔关键帧纠偏使 640p 有效几何帧数暴增 **`4.0×–8.5×`**（`N-3619`: `2→17`，`N-3635`: `5→20`，`N-3642`: `2→11`），链式漂移压至 **`0.025–0.056 px`**；原生背景内点在 `N-3619` 从 `20` 升至 **`68/60`**（伪旋转 `-7.74° → +0.04°`），在 `N-3642` 从 **`0`（全黑失败）救活至 `57/39`**（分层 C 将远景相似误差从 `13.22` 压至 `3.00 px`）。
   - **低视差误报对照组（`N-3457`、`N-3700`）**：正交分离 `bg_texture_repro_status`、`static_geom_status` 与 `fusion_eligible` 后，基线 `A_same` 虽然局部纹理复现 `ZNCC = 0.906–0.960`，但因 `static_geom_status = not_suitable`，两者均准确判为 **`fusion_eligible = False`**。
3. **局限与实测/模拟区分**：
   - 本批属“已知样本复查 + 严格帧级隔离”（非盲测新样本），未跨文件配对，也未估算厘米位移或强行归因 EIS；`N-3635` 基线帧 `#48` 跨留出间隔已按协议强制断链（`chain_broken_by_holdout_gap`）。
   - `tests/test_ag02c.py` 中 `test_04/05/06` 为解析式合成单测，仅验证几何逻辑，不计入实拍统计。

---

## 2. 改动清单（全部相对 `G:\NRK-Spatial`，仅限 `AG02C/`）

- `ResearchLab/research/spatial/live-multiframe/antigravity/AG02C/config_ag02c_frozen.json`
- `ResearchLab/research/spatial/live-multiframe/antigravity/AG02C/src/__init__.py`
- `ResearchLab/research/spatial/live-multiframe/antigravity/AG02C/src/diagnose_a.py`
- `ResearchLab/research/spatial/live-multiframe/antigravity/AG02C/src/tracking_chain.py`（含高通滤波腐蚀背景掩码 FFT 相位相关 + 浅层 3 层金字塔种子 KLT 修复）
- `ResearchLab/research/spatial/live-multiframe/antigravity/AG02C/src/disocclusion_c.py`
- `ResearchLab/research/spatial/live-multiframe/antigravity/AG02C/src/pipeline_abc.py`
- `ResearchLab/research/spatial/live-multiframe/antigravity/AG02C/src/visualize_abc.py`
- `ResearchLab/research/spatial/live-multiframe/antigravity/AG02C/src/cli.py`
- `ResearchLab/research/spatial/live-multiframe/antigravity/AG02C/tests/test_ag02c.py`
- `ResearchLab/research/spatial/live-multiframe/antigravity/AG02C/README.md`
- `ResearchLab/research/spatial/live-multiframe/antigravity/AG02C/AG02C_TEST_RESULTS.md`
- `ResearchLab/research/spatial/live-multiframe/antigravity/AG02C/AG02C_REPORT.md`
- `ResearchLab/research/spatial/live-multiframe/antigravity/AG02C/AG02C_HANDOFF.md`

---

## 3. 证据相对路径

- **主报告**：`ResearchLab/research/spatial/live-multiframe/antigravity/AG02C/AG02C_REPORT.md`
- **测试记录**：`ResearchLab/research/spatial/live-multiframe/antigravity/AG02C/AG02C_TEST_RESULTS.md`
- **主结果表（20 行：5 样本 × A/B/C 变体）**：`ResearchLab/research/spatial/live-multiframe/antigravity/AG02C/AG02C_RESULTS.csv`
- **诊断与冻结产物**：`outputs/method_a_diagnosis.json`、`outputs/frozen_split_5.json`、`outputs/stage1_abc_frozen.json`、`outputs/stage2_abc_results.json`、`outputs/per_frame/`、`outputs/sensitivity_c_auto.json`、`outputs/sensitivity_holdout_mad16_probe.json`、`outputs/stage1_masks/`
- **关键对照图（`figures/` 共 14 张）**：
  - `figures/N-3619_compare_A_vs_C_same_pair.png`
  - `figures/N-3642_compare_A_vs_C_same_pair.png`
  - `figures/N-3619_C_auto_rejected_stage1_strip.png`
  - `figures/N-3642_C_auto_rejected_stage1_strip.png`
  - `figures/N-3635_C_auto_rejected_stage1_strip.png`
  - `figures/N-3457_A_same_reproduced_above_error.png`
  - `figures/N-3700_A_same_reproduced_above_error.png`

---

## 4. 测试结果与复跑命令

- **自动化测试**：`7 / 7 PASS`（`70.246s`，全部 10 份原片 SHA-256 校验通过，包含 `N-3619` 扰动留出帧零泄露与复跑确定性测试）。
- **实验耗时**：诊断 `~20s`，完整 5 样本 A/B/C 流水线 `97.81s`。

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

---

## 5. 待决问题

1. **是否批准下一步将“全局单一平面 `H_bg`”升级为“局部深度分层多平面/区域背景对齐”**，以消除多深度室内书架场景的 `drop_bg_mad` 瓶颈，并配合 2–3 段更慢、背景纹理更简洁的补拍样本验证零放宽门槛下的 `fusion_eligible` 通过率。
2. **是否以 `N-3619`（`#50 → #56`）为基准先做离线单点可行性审阅**：在正式进入 AG-03 前由 Codex 拍板。
