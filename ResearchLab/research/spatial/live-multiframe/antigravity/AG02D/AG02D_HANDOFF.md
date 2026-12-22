# AG-02D 交接报告（待 Codex 审阅）

- **任务编号**：`AG-02D` · 真实 Live 帧取色与耳机遮挡边缘修补
- **负责成员**：前沿基米
- **交接时间**：`2026-12-19`
- **当前状态**：`待审阅`
- **唯一写入目录**：`G:\NRK-Spatial\ResearchLab\research\spatial\live-multiframe\antigravity\AG02D\`

---

## 1. 核心结论与限制

1. **自然遮挡露出独立验证仍为 `0` 通过（主门槛严格未降）**：
   - `N-3619 50→56` 使用 `local_h` 后首次通过 Stage 1（`31` 法线、`680 px`、`w_med=17.0 px`），但 `keyboard_ctrl` 对照区占 `322 px`，耳机本体仅 `19` 法线 / `204 px`（`cable=0`）。Stage 2 记账为 `res=6 / skip=0 / al_fail=5 / cmp=1 / pass=0`，唯一完成对齐比较的 `f#59`（已标 `known_sample_recheck`）因 `bg_mad=23.28>15.0`、`zncc=0.647<0.70`、`strip_mad=37.93>15.0` 失败。
   - `N-3619 50→57`、`N-3635 37→21`、`N-3642 22→28` 均在 Stage 1 未通过，验证帧全部按 `skipped_stage1` 记账，不计作像素对比失败。
2. **`mad=16` 敏感性探针已补齐独立复跑脚本**（`src/mad16_probe.py`），严格与主门槛分离：`N-3619`、`N-3642`、`N-3635` 的预留验证帧中各有 `1` 帧完成对齐比较，`passed` 均为 `0`。
3. **局部配准对比揭示弱纹理欠约束问题**：`N-3619 50→56` 上 `bg_wood_board` 的 `local_h` 误差较低（`0.886 px`），但 `bg_back_wall`（仅 `19` 候选点）的 `local_h` 出现病态形变（`scale_iso=0.526, rot=-12.435°, shear=-0.484`），而 `local_affine` 稳定（`scale_iso=1.028, rot=-0.207°`）。`N-3635` 受运动模糊影响（清晰度比 `0.626`）回退至 `layered_h`。
4. **模拟有真值缺口基准与自然验证严格分开**：
   - 在隐藏目标区像素（经 `test_03` 随机噪声扰动零泄漏校验）与公平递增半径邻域基线对比下，**真实供体在纹理区显著胜出**：`N-3619 headband` `MAE=9.22` vs `32.40`、`N-3635 earcup` `MAE=15.33` vs `20.98`；前景污染均为 `0 px`。
   - **关键失败反例**：`N-3642 headband` 真实供体 `MAE=56.92` vs 公平邻域 `MAE=8.23`，因块级门控未做供体侧前景/深度遮挡剔除，供体 `f#25` 的白色前景灯臂被错误重投影进缺口。
   - **共同支持区 vs 全掩码**：本轮 6 组模拟缺口全部达到 `coverage_real_pct=100.0%`、`n_seam_est_pixels=0`、`n_rejected_pixels=0`，故 `common_supported` 与 `full_gap` 结果完全重合；`real_plus_seam_est` 与 `real_frame_reproj` 一致。
5. **低视差误补对照全部拦截**：`N-3457` 与 `N-3700` 均被 `static_geom=not_suitable` 拦截（`cov_real=0.0%`、`reject_pct=100.0%`、`fg_contam=0`）。
6. **对 C-04C 联合工作的建议**：**暂缓联合**。当前不宜将真实 Live 帧自动修补接入 C-04C 或 3D Gaussian 融合，需先补齐供体侧遮挡/深度剔除与配准自由度退化保护。

---

## 2. 真实实验 vs 模拟基准 vs 解析单测区分

| 类别 | 对应输出 / 用例 | 可支持的结论范围 |
| :--- | :--- | :--- |
| 真实自然露出独立留出验证 | `outputs/natural_disocclusion_per_roi.json`、`outputs/mad16_probe/`、`outputs/control_false_fill_guard.json` | 融合可用性与误补拦截判断（当前 `passed=0`，低视差 100% 拦截） |
| 真实帧受控模拟有真值缺口基准 | `outputs/simulated_gap_benchmark.json`、`outputs/short_sequence_flicker.json`、`outputs/*_gap_maps.npz` | 选择帧内真实供体重投影 vs 邻域估色的量化对比与失败模式分析（**不当作自然融合通过**） |
| 解析单元测试 | `tests/test_ag02d.py::test_05_analytical_real_donor_beats_neighbor_with_exposure_shift` | 仅验证校色与重投影代码逻辑正确（**不作真实场景结论**） |

---

## 3. 改动与新增文件（相对 `G:\NRK-Spatial`）

全部新增均位于 `ResearchLab/research/spatial/live-multiframe/antigravity/AG02D/` 下，未触碰任何工程外文件、原片、旧实验、`协作/`、Android 或 PLY：

- **配置与冻结区域**：`config_ag02d_frozen.json`、`frozen_rois.json`
- **源码**：`src/__init__.py`、`src/mad16_probe.py`、`src/local_align.py`、`src/gap_inpainting.py`、`src/visualize_d.py`、`src/runner.py`、`src/cli.py`
- **测试**：`tests/test_ag02d.py`
- **结果表与输出**：`AG02D_RESULTS.csv`、`outputs/frozen_hashes.json`、`outputs/mad16_probe/mad16_probe_results.json`、`outputs/alignment_model_comparison.json`、`outputs/natural_disocclusion_per_roi.json`、`outputs/simulated_gap_benchmark.json`、`outputs/short_sequence_flicker.json`、`outputs/control_false_fill_guard.json`、`outputs/*_gap_maps.npz`（6 份）
- **可视化对照图**：`figures/`（13 张 PNG）及 `_inspect/`（3 张 ROI 网格叠加图）
- **文档**：`README.md`、`AG02D_REPORT.md`、`AG02D_TEST_RESULTS.md`、`AG02D_HANDOFF.md`

---

## 4. 关键证据路径与复跑命令

- 主报告：[AG02D_REPORT.md](file:///G:/NRK-Spatial/ResearchLab/research/spatial/live-multiframe/antigravity/AG02D/AG02D_REPORT.md)
- 汇总表：[AG02D_RESULTS.csv](file:///G:/NRK-Spatial/ResearchLab/research/spatial/live-multiframe/antigravity/AG02D/AG02D_RESULTS.csv)
- 测试记录：[AG02D_TEST_RESULTS.md](file:///G:/NRK-Spatial/ResearchLab/research/spatial/live-multiframe/antigravity/AG02D/AG02D_TEST_RESULTS.md)
- 复跑说明：[README.md](file:///G:/NRK-Spatial/ResearchLab/research/spatial/live-multiframe/antigravity/AG02D/README.md)
- 关键反例对照图：[N-3642_headband_gap_benchmark.png](file:///G:/NRK-Spatial/ResearchLab/research/spatial/live-multiframe/antigravity/AG02D/figures/N-3642_headband_gap_benchmark.png)
- 最佳实帧胜出图：[N-3619_headband_gap_benchmark.png](file:///G:/NRK-Spatial/ResearchLab/research/spatial/live-multiframe/antigravity/AG02D/figures/N-3619_headband_gap_benchmark.png)
- 配准形变对比图：[N-3619_50_56_align_models.png](file:///G:/NRK-Spatial/ResearchLab/research/spatial/live-multiframe/antigravity/AG02D/figures/N-3619_50_56_align_models.png)

```powershell
# 工作目录：G:\NRK-Spatial\ResearchLab\research\spatial\live-multiframe\antigravity\AG02D
E:\NRK-Research-Lab\.venv\b01-depth\Scripts\python.exe -m src.mad16_probe
E:\NRK-Research-Lab\.venv\b01-depth\Scripts\python.exe -m src.cli
E:\NRK-Research-Lab\.venv\b01-depth\Scripts\python.exe -m unittest tests/test_ag02d.py -v
```

## 5. 测试与资源核验

- **测试结果**：`Ran 5 tests in 18.094s — OK`（`5 / 5 PASS`，含 10/10 manifest SHA-256、留帧不相交、目标区随机白噪声扰动零泄漏、重复运行确定性、解析单测 `test_05`）。
- **实验耗时**：`python -m src.cli` `72.16 s`（exit `0`）。
- **磁盘占用**：写入文档前 `40` 个文件、`7.71 MB`（远低于 `2 GiB` 上限）。

## 6. 遗留问题与待 Codex 审阅决策

1. **供体侧遮挡剔除**：下一轮是否授权接入供体帧自身深度/可见性掩码与像素级局部块置信度，专门解决 `N-3642 headband` 这类供体前景错填问题？
2. **弱纹理区域配准退化**：是否将 `local_h` 的最小候选点/空间格数与剪切/缩放范围写入冻结门控，不满足时自动退回 `local_affine` / `layered_h`？
3. **验证样本扩充**：当前 `N-3619 #59` 已成已知复查样本，是否安排补充锁曝光、更高视差与稳定清晰的独立 Live Photo 样本作为真正未见验证集？
4. **与 C-04C 节奏**：本报告建议暂缓自动融合与 C-04C 联合，等待供体遮挡剔除与新样本独立验证通过后再评估。
