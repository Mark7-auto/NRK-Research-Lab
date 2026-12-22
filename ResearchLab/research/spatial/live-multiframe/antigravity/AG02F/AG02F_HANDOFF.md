# AG-02F 交接报告（待 Codex 审阅）

- **任务编号**：`AG-02F` · 局部配准与移动前景排除
- **负责成员**：前沿基米
- **完成时间**：`2026-12-21`
- **当前状态**：`待审阅`
- **唯一写入目录**：`G:\NRK-Spatial\ResearchLab\research\spatial\live-multiframe\antigravity\AG02F\`
- **数据声明**：重新隔离复测（历史 `C04M` 曾看过部分帧，非全新盲样）；严格区分源图集重投影与虚拟渲染，未将水平移动帧当成环绕角度真值。禁用字节码写入，零历史导出脚本导入。

---

## 1. 核心结论与局限

1. **查清了 `AG-02E` 无正式评分帧的完整原因（未降低任何主门槛）**：
   - **对齐饥饿原因**：旧 `ag02e_global` 全图 `2500` 角点配额被左侧书桌独占，导致 `4` 的 `wood_frame`（`2/14`）、`wall_right_of_neck`（`3/14`）、`door_panel`（`0/14`）因最近内点距 `>120 px` 拒评。改用局部 padded ROI `CLAHE+SIFT` (`local_planar_clahe`) 后，`4` 首端 **`h=0..6` 全部以 `44.2–73.1 px <= 120 px` 通过主门槛几何/光度检验**（`eval=7/14`），`17` 升至 `4/14`，人为遮挡基准对预留帧真值评分从 `0/14` 提升至 `4` 墙面 `7/14`（`live 3.03` vs `nb 5.46`）、木框 `6/14`（`17.42` vs `20.76`）、建筑 `14/14`（`11.20` vs `24.49`）。
   - **排除移动前景后的真相**：在 `ag02f_local_fgexcl` 排除移动脸颊、头发、衣领、黑衣与动态反光后，叠图 [4_wood_frame_MvsN_fg_excl_overlay.png](file:///G:/NRK-Spatial/ResearchLab/research/spatial/live-multiframe/antigravity/AG02F/outputs/mn_eval/figures/4_wood_frame_MvsN_fg_excl_overlay.png) 证实 **`4` 首端 `h=0..6` 仍被人物自身脸颊/衣领/肩膀完整覆盖（`true_bg_px = 0–6`）**。旧 `ag02e_global` 报告的 `3` 帧/`2` 帧可评分结果（`65.0 / 95.7`）**全是将移动人脸当成背景真值的假阳性**，现已全部修正为 `truly_occluded_by_moving_fg`，正式可评分为 `0`。
   - **尾端真正露出却无法对齐的物理原因**：在 `4` 尾端 `h=86`（诊断图 [4_tail86_diag_failure_fg_excl_overlay.png](file:///G:/NRK-Spatial/ResearchLab/research/spatial/live-multiframe/antigravity/AG02F/figures/4_tail86_diag_failure_fg_excl_overlay.png)），人物左移露出了 `981 px` 颈后背景，但右侧中景黑色挂衣（`z~2.55m`）随相机右移产生明显视差并滑入局部参照区，令 `static_bg_mad = 32.37 > 14.0` 且木框/门板右侧内点掉至 `0–10`，被主门槛正确拒评。
2. **核查门框支持 `1974 -> 34`**：`4_M.npz` 与 `4_N.npz` 层序均为 `[5.746, 3.775, 2.556]`、尺寸与坐标完全一致，均命中 `layer 0 (5.746m)`。缩减来自 `N` 的双边 Lab 阻断拒绝了 `M` 的 `1893 px` `T2` 墙色推断延伸（`M: 81 T1 + 1893 T2`，`N: 26 T1 + 8 T2`），非选层或坐标 bug。
3. **严格清单与隔离校验器已就位**：`src/manifest_verifier.py` 对 `M/N/O` 四组、NPZ 内嵌索引、SHA-256、读日志与 `donor_manifest.json` 执行 fail-closed 拒错审计。运行时检查 `experiments/C04O/data/` 尚缺 `donor_manifest.json`、`17_O.npz`、`10_O.npz`，已直接拒绝正式评分（未轮询）。`experiments/C04N/data/` 通过审计。

---

## 2. 实测 vs 模拟 vs 解析单测区分

| 类别 | 对应输出 / 用例 | 支持结论 |
| :--- | :--- | :--- |
| 真实预留帧自然露出评估 | `outputs/mn_eval/`、`outputs/per_frame_accounting_MvsN.csv`、`figures/4_tail86_diag_failure_*` | 主门槛下可对齐提升（`3→7`）、排除移动人脸假阳性（正式可评分 `0`）与 `h=86` 物理失败归因 |
| 真实帧人为遮去已知背景 | `outputs/masked_known_bg_results.json`、`outputs/masked_known_bg_summary.csv` | 门框/墙/门板/建筑 Live 实拍显著优于同层邻域（中心及预留实拍双验证）与硬屏障零泄漏 |
| 解析 / 注入单元测试 | `test_02`、`test_06`（合成皮肤/黑衣块）、`test_07` | 校验拒错机制与前景颜色规则（实背景零误判已在 `4:#45` 门板实测为 `0 px`） |

---

## 3. 改动与新增清单（相对 `G:\NRK-Spatial`）

全部新增均位于 `ResearchLab/research/spatial/live-multiframe/antigravity/AG02F/`，未改任何原片、PLY、旧目录、`C04N`/`C04O`、协作入口或正式工程：

- `frozen_eval_config.json`、`README.md`、`AG02F_REPORT.md`、`AG02F_TEST_RESULTS.md`、`AG02F_HANDOFF.md`
- `src/`：`__init__.py`、`protocol.py`、`manifest_verifier.py`、`local_align.py`、`metrics.py`、`cross_scorer.py`、`score_no.py`、`visualize_f.py`、`run_all.py`
- `tests/test_ag02f.py`
- `outputs/`：`frozen_manifest.json`、`c04n_audit.json`、`io_manifest.json`、`mn_eval/*`（含 `cross_eval_M_vs_N.json`、`per_frame_accounting_MvsN.csv`、`partition_summary_MvsN.csv` 及叠加图）、`masked_known_bg_results.json`、`masked_known_bg_summary.csv`、`blind_n_vs_o/score_n_o_rejected.json`
- `figures/`（含 6 张 `masked_zoom` 与 3 张 `#86` 尾端失败诊断图）及 `_inspect/`（1 张训练期移动前景标定图）

---

## 4. 关键证据路径与复跑命令

- 实验报告：[AG02F_REPORT.md](file:///G:/NRK-Spatial/ResearchLab/research/spatial/live-multiframe/antigravity/AG02F/AG02F_REPORT.md)
- 测试记录：[AG02F_TEST_RESULTS.md](file:///G:/NRK-Spatial/ResearchLab/research/spatial/live-multiframe/antigravity/AG02F/AG02F_TEST_RESULTS.md)
- 逐帧记账表：[per_frame_accounting_MvsN.csv](file:///G:/NRK-Spatial/ResearchLab/research/spatial/live-multiframe/antigravity/AG02F/outputs/mn_eval/per_frame_accounting_MvsN.csv)
- 分区汇总表：[partition_summary_MvsN.csv](file:///G:/NRK-Spatial/ResearchLab/research/spatial/live-multiframe/antigravity/AG02F/outputs/mn_eval/partition_summary_MvsN.csv)
- 门框前景排除叠图（证实 `#0..6` 无真实背景）：[4_wood_frame_MvsN_fg_excl_overlay.png](file:///G:/NRK-Spatial/ResearchLab/research/spatial/live-multiframe/antigravity/AG02F/outputs/mn_eval/figures/4_wood_frame_MvsN_fg_excl_overlay.png)
- 尾端 `#86` 失败放大图：[4_tail86_diag_failure_fg_excl_overlay.png](file:///G:/NRK-Spatial/ResearchLab/research/spatial/live-multiframe/antigravity/AG02F/figures/4_tail86_diag_failure_fg_excl_overlay.png)
- 门框人工遮挡+留出真值图：[4_mask_wood_frame_vis_masked_zoom.png](file:///G:/NRK-Spatial/ResearchLab/research/spatial/live-multiframe/antigravity/AG02F/figures/4_mask_wood_frame_vis_masked_zoom.png)

```powershell
# 工作目录：G:\NRK-Spatial\ResearchLab\research\spatial\live-multiframe\antigravity\AG02F
$env:PYTHONDONTWRITEBYTECODE = '1'
$env:PYTHONPATH = 'G:\NRK-Spatial\experiments\C04K\deps'

# 复跑 AG-02F 与 7 项测试
E:\NRK-Research-Lab\.venv\b01-depth\Scripts\python.exe -B -m src.run_all
E:\NRK-Research-Lab\.venv\b01-depth\Scripts\python.exe -B -m unittest discover -s tests -v

# C-04O 完整交付后（四组 O NPZ + donor_manifest.json 齐全）独立跑 N vs O 盲评：
E:\NRK-Research-Lab\.venv\b01-depth\Scripts\python.exe -B -m src.score_no `
  --n-dir G:\NRK-Spatial\experiments\C04N\data `
  --o-dir G:\NRK-Spatial\experiments\C04O\data `
  --out-dir G:\NRK-Spatial\ResearchLab\research\spatial\live-multiframe\antigravity\AG02F\outputs\blind_n_vs_o `
  --config G:\NRK-Spatial\ResearchLab\research\spatial\live-multiframe\antigravity\AG02F\frozen_eval_config.json
```

## 5. 测试结果与资源

- **测试**：`Ran 7 tests in 2.332s — OK`（`7 / 7 PASS`）
- **实验耗时**：`75.09 s`（退出码 `0`）
- **磁盘占用**：写入文档前 `65` 个文件、`30.47 MB`，`pyc_count=0`

## 6. 待决问题

1. 待 `C-04O` 补齐 `17_O.npz`、`10_O.npz` 与 `donor_manifest.json` 并交接验收时，可直接运行上列 `src.score_no` 命令输出独立 `N vs O` 同区对照。
2. 如需取得人像肩后门框/门板的无争议自然露出预留帧，建议按 `AG02F_REPORT.md` 第 5 节补拍锁曝光/小幅慢扫样本（确保门框旁无中景挂衣滑入参照面）及同机位无遮挡参考空场帧。
