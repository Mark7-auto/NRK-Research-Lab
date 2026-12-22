# AG-02E 交接报告（待 Codex 审阅）

- **任务编号**：`AG-02E` · 预留 Live 帧验证空间补色
- **负责成员**：前沿基米
- **完成时间**：`2026-12-21`
- **当前状态**：`待审阅`
- **唯一写入目录**：`G:\NRK-Spatial\ResearchLab\research\spatial\live-multiframe\antigravity\AG02E\`
- **数据声明**：本轮属于**重新隔离复测**（历史 `C04M` 曾看过部分帧，不能声称全新盲样）。零字节码写入，零历史导出脚本导入。

---

## 1. 核心结论与局限

1. **隔离版 C04M 与帧划分严格合规**：四组样本均先按共用 `train_set` 过滤原始候选帧（绝不截断到端点），`outputs/io_manifest.json` 与 `outputs/iso_c04m/donor_manifest.json` 自动断言训练/留出/缓冲帧严格无交集。
2. **人为遮去已知背景（真·端到端扰动位级零泄漏校验）：Live 实拍供体在门框/墙面/门板上大幅优于同层邻域估色且 `0.0%` 串色**：
   - `4 mask_wood_frame_vis`（`566 px`）：**`live MAE=3.48` vs `nb MAE=33.68`（`9.7×`）**、`PSNR 33.97` vs `13.61 dB`、双方向接缝 `1.439` vs `6.730`、串色 `0.0%` vs `17.84%`。
   - `4 mask_wall_upper`：`0.63` vs `4.69`；`4 mask_door_panel_vis`：`2.26` vs `7.26`；`14 mask_headset_back_wall`：`3.34` vs `6.25`；`10 mask_bldg_facade_bg`：`13.23` vs `25.46`。
   - 弱纹理对照 `17 mask_lamp_wall_bg` 诚实拒填 `97.18%`（仅 `2.82%` 有效供体）。
3. **自然遮挡露出评估（主门槛严格未降 + 独立 `near260` 敏感性诊断）**：
   - 主门槛（`max_roi_nearest_inlier_px=120.0`）下，人像 `4` 因肩后为纯白墙缺少角点导致 `wall_right_of_neck`/`wood_frame`/`door_panel` 全拒评；`14`/`10` 因极端端点大视差/模糊全拒评；`17` `8/14` 帧合格且 `0 px` 误补。
   - 独立 `near260` 敏感性诊断（其余几何/光度门控完全冻结：`inliers>=18, reproj<=1.8px, fb<=1.0px, bg_mad<=14.0`）在 `4` 的 `h=0..6` 共 `7/14` 帧上直接复现了 **`C04M` 墙色侵占木框/门板缺陷**：`wood_frame` 串色 `61.27%`、断线 `6–8 px`、`T1` MAE `41.05–45.20` vs `T2` MAE `69.72–74.16`；`door_panel` `T1` `24.01–34.25` vs `T2` `51.66–59.29`，放大图肉眼清晰可见灰白延伸块与浅色误补条带。
4. **已知局限（诚实说明）**：
   - 放大图显示在首端极端帧 `h=0, 1` 下，**人物移动的脸颊、白领和黑衣前景进入评估框**（影响 `4` 的 `natural_disocclusion` 与 `mask_wood_frame_vis` 的 `vsHoldout` `MAE=28.24`）。在无预留帧前景分割/深度的条件下，绝对 MAE 混入了移动前景遮挡，不能全额视作纯背景误差。
   - `natural_disocclusion` 的 `fg_outside_changed_max` 受粗矩形保护框与待补 ROI 重叠影响；`masked_known_bg` 全部严格为 `0 px`。
   - **是否支持合入？** 支持“Live 实拍多帧供体”方向（受控已知背景 `9.7×` 胜出），**不支持当前 `C04M` 的无约束 `T2` 延伸策略合入默认路径**。
5. **C-04N 状态**：运行时 `experiments/C04N/data/` 已存在 `*_M.npz` 但缺少 `*_N.npz`（已存档快照至 `outputs/c04n_blind_score.json`），未轮询。

---

## 2. 实测 vs 模拟 vs 解析单测区分

| 类别 | 对应输出 / 用例 | 可支持结论 |
| :--- | :--- | :--- |
| 真实预留帧自然露出评估 | `outputs/natural_disocclusion_results.json`、`outputs/holdout_spatial_sensitivity_4.json`、`outputs/c04n_blind_score.json` | 主门槛可评估性与 `C04M` `T1/T2` 串色/断线问题定位 |
| 真实帧人为遮去已知背景 | `outputs/masked_known_bg_results.json`、`AG02E_RESULTS.csv` | 严格隐藏输入与零泄漏条件下，Live 供体 vs 同层邻域估色量化对比 |
| 解析单元测试 | `tests/test_ag02e.py::test_06_analytical_metrics_catch_bleed_seam_and_in_gap_fg` | 仅校验双方向接缝、串色、断线与缺口内暗色前景误补指标实现正确 |

---

## 3. 改动清单（相对 `G:\NRK-Spatial`）

全部新增均位于 `ResearchLab/research/spatial/live-multiframe/antigravity/AG02E/`，未触碰任何原片、PLY、旧实验、`C04N`、共享入口、Android 或 Git：

- `frozen_eval_config.json`、`AG02E_RESULTS.csv`、`README.md`、`AG02E_REPORT.md`、`AG02E_TEST_RESULTS.md`、`AG02E_HANDOFF.md`
- `src/`：`__init__.py`、`protocol.py`、`isolated_c04m.py`、`metrics.py`、`holdout_eval.py`、`score_c04n.py`、`visualize_e.py`、`run_all.py`
- `tests/test_ag02e.py`
- `outputs/`：`frozen_manifest.json`、`io_manifest.json`、`iso_c04m/{4,14,17,10}_M.npz`、`iso_c04m/donor_manifest.json`、`natural_disocclusion_results.json`、`masked_known_bg_results.json`、`holdout_spatial_sensitivity_4.json`、`c04n_blind_score.json`
- `figures/`（13 张 PNG）及 `_inspect/`（4 张仅训练中心帧网格叠加图）

---

## 4. 关键证据路径与复跑命令

- 实验报告：[AG02E_REPORT.md](file:///G:/NRK-Spatial/ResearchLab/research/spatial/live-multiframe/antigravity/AG02E/AG02E_REPORT.md)
- 测试记录：[AG02E_TEST_RESULTS.md](file:///G:/NRK-Spatial/ResearchLab/research/spatial/live-multiframe/antigravity/AG02E/AG02E_TEST_RESULTS.md)
- 汇总表：[AG02E_RESULTS.csv](file:///G:/NRK-Spatial/ResearchLab/research/spatial/live-multiframe/antigravity/AG02E/AG02E_RESULTS.csv)
- 隔离审计：[io_manifest.json](file:///G:/NRK-Spatial/ResearchLab/research/spatial/live-multiframe/antigravity/AG02E/outputs/io_manifest.json)
- 门框遮挡放大图（`9.7×` 胜出）：[4_mask_wood_frame_vis_masked_zoom.png](file:///G:/NRK-Spatial/ResearchLab/research/spatial/live-multiframe/antigravity/AG02E/figures/4_mask_wood_frame_vis_masked_zoom.png)
- 木框自然露出串色放大图：[4_wood_frame_sens260_natural_zoom.png](file:///G:/NRK-Spatial/ResearchLab/research/spatial/live-multiframe/antigravity/AG02E/figures/4_wood_frame_sens260_natural_zoom.png)
- 门板自然露出误补放大图：[4_door_panel_sens260_natural_zoom.png](file:///G:/NRK-Spatial/ResearchLab/research/spatial/live-multiframe/antigravity/AG02E/figures/4_door_panel_sens260_natural_zoom.png)

```powershell
# 工作目录：G:\NRK-Spatial\ResearchLab\research\spatial\live-multiframe\antigravity\AG02E
$env:PYTHONDONTWRITEBYTECODE = '1'
$env:PYTHONPATH = 'G:\NRK-Spatial\experiments\C04K\deps'

# 全流程复跑 & 7 项测试
E:\NRK-Research-Lab\.venv\b01-depth\Scripts\python.exe -B -m src.run_all
E:\NRK-Research-Lab\.venv\b01-depth\Scripts\python.exe -B -m unittest discover -s tests -v

# C-04N 的 *_N.npz 交付后，同配置盲评命令
E:\NRK-Research-Lab\.venv\b01-depth\Scripts\python.exe -B -m src.score_c04n `
  --c04n-data G:\NRK-Spatial\experiments\C04N\data `
  --config G:\NRK-Spatial\ResearchLab\research\spatial\live-multiframe\antigravity\AG02E\frozen_eval_config.json `
  --out G:\NRK-Spatial\ResearchLab\research\spatial\live-multiframe\antigravity\AG02E\outputs\c04n_blind_score.json
```

## 5. 测试结果与资源

- **测试**：`Ran 7 tests in 12.153s — OK`（`7 / 7 PASS`，含端到端原始输入扰动零泄漏 `test_03` / `test_04` 与 C-04N 挂起接口 `test_07`）。
- **实验耗时**：`48.27 s`（退出码 `0`）。
- **磁盘占用**：写入 4 份文档前 `39` 个文件、`9.51 MB`（远低于 `2 GiB` 上限）。

## 6. 待决问题

1. 待 `C-04N` 交付 `{4,14,17,10}_N.npz` 及供体清单后，是否直接用本冻结 `src.score_c04n` 执行同区 M/N 盲评？
2. 针对 `h=0, 1` 留出帧移动前景进入评估框的问题，后续工单是否授权在留出端引入独立前景深度/运动掩码以剥离纯背景误差？
3. 对于纯白墙人像背景（角点距 ROI `186–198 px`），后续冻结门控是否采用局部几何内点覆盖 + 已知可见门缝残差联合校验，替代单一 `120 px` 欧氏距离阈值？
