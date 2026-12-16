# B-02 Git 状态与修改清单

- 记录时间：2026-12-16（B-02 完成后）
- 仓库：`E:\NRK-Research-Lab`
- 分支：`main`
- HEAD：`f28b2a8a8d3d4cd7b7c4ddca603e72fdd3b53018`
- 操作边界：本轮未执行 `git add`、`git commit`、`git push`、`git reset` 或任何破坏性 Git 操作；未修改 ML-SHARP、NRK 正式 Android/Web、FilmStage；未修改 B-01 原始输出。

## 1. `git status --short`（B-02 完成时）

```text
 M ROADMAP.md
 M STATUS.md
?? docs/charter/NRK_Research_Lab_未来规划与执行基线_V1.1.md
?? docs/charter/NRK_Research_Lab_研究方向及许可边界补充_2026-12-16.md
?? docs/experiments/
?? prototypes/
?? research/
```

## 2. `git diff --stat`（已跟踪文件仅 STATUS.md、ROADMAP.md 有修改）

```text
 ROADMAP.md | 18 +++++++++++++++----
 STATUS.md  | 32 +++++++++++++++++++++++----------
 2 files changed, 36 insertions(+), 14 deletions(-)
```

- 修改内容仅限最小状态登记：
  - `STATUS.md`：更新当前阶段；新增 B-02 已完成行与 B-01 条件通过/证据补充说明；更新阻塞与下一步、待确认事项（B-02 等待审阅、不自动进入 B-03/B-04）。
  - `ROADMAP.md`：版本号 V0.3→V0.4；说明补 B-02 报告；2.1 节补 B-02 实际结果与 B-02 后门禁；待确认项更新。

## 3. B-02 新增文件（均未提交）

### 研究文档（`research/spatial/freeze-motion/`）
- `B02_DEPTH_REFINEMENT_REPORT.md`（主报告：细化实验、14 个验收问题、六样本结果、ROI 观察）
- `B02_REPROJECTION_REPORT.md`（重投影验证报告：几何假设、R0/R3/R4 统计、空洞分析、6–10/14 问题回答、限制）
- `B02_ALGORITHM_COMPARISON.csv`（36 条算法×样本指标）
- `B02_EDGE_COMPARISON.png`（12 个 ROI × 原图 + R0–R5 对照）
- `B02_REPROJECTION_CONTACT_SHEET.png`（6 样本 × R0/R3/R4 × 7 视角）
- `B02_HOLE_ANALYSIS.png`（0°、+4°、−4° 空洞分类叠加）
- `B02_PARAMETERS.json`（细化与重投影的完整参数快照）
- `B02_TEST_RESULTS.txt`、`B02_TEST_RESULTS.json`（14/14 自动化测试；与 `outputs/b02-depth-refinement/test_results.*` 同 SHA-256）
- `B01_EVIDENCE_SUPPLEMENT.md`（B-01 验收证据补充）
- `B02_GIT_STATUS.md`（本文件）

### 原型代码（`prototypes/depth-refinement/`）
- `README.md`、`run_b02.py`
- `b02_refine/{__init__,algorithms,config,io_utils,metrics,reprojection,visualize,worker}.py`
- `tests/run_checks.py`

### 实验输出（本地，不提交 Git/不上传；`outputs/` 目录）
- `E:\NRK-Research-Lab\outputs\b02-depth-refinement\b02_refine_20261216b\`：主细化运行（首选；36 条成功）
- `E:\NRK-Research-Lab\outputs\b02-depth-refinement\b02_refine_20261216\`：保留的失败运行（worker 全部成功但汇总脚本 `roi` NameError 崩溃，按要求不删除历史）
- `E:\NRK-Research-Lab\outputs\b02-depth-refinement\b02_reprojection_20261216\`：重投影验证（views/、reprojection_stats.json、repro_meta.json 等）
- `E:\NRK-Research-Lab\outputs\b02-depth-refinement\test_results.json/.txt`、`_tests/`（含合成测试与离线测试输出）
- 临时分析脚本 `_tmp_*.py` 已删除；主运行/报告引用的数据均为正式输出。

## 4. B-01 原始数据保护

- B-01 输出 `E:\NRK-Research-Lab\outputs\b01-depth\` 仅被读取；未写入、未覆盖。
- B-02 主运行与测试结果中 `inputs_unchanged=True`；14/14 测试中 `inputs_unchanged` 对最新 run 的 24 个输入文件哈希校验通过。
- 未修改 B-01 的 `depth_raw.npy`、`depth_aligned.npy`、`run.json` 等原始文件。
- 未修改模型权重（Depth Anything V2 Small revision `5426e4f0f36572d16453bbda7a8389317b1bef99`，本地 `model.safetensors` SHA-256 `3152477ce0d8d6978d76b995120de97cb5b928701fd0f817769f59e249a16b70`）。
- 未新增模型/依赖；复用 `E:\NRK-Research-Lab\.venv\b01-depth`。
- 未上传任何素材到外部平台。

## 5. 测试与交付确认

- 自动化测试：14/14 PASS（`outputs/b02-depth-refinement/test_results.txt`；副本 `research/spatial/freeze-motion/B02_TEST_RESULTS.txt`，SHA-256 `B8C9FBA10D2D0407494D78E0F576CBC24ED1A3E5EABCC3F43EA30C78FF3CB5DD`）。
- 报告引用的截图路径均存在：`B02_EDGE_COMPARISON.png`、`B02_REPROJECTION_CONTACT_SHEET.png`、`B02_HOLE_ANALYSIS.png`（位于 `research/spatial/freeze-motion/`）。
- 本轮新增磁盘约 0.68 GB；E 盘剩余 85.23 GB（预算 3 GiB 内）。
- B-02 完成后停止，不自动进入 B-03/B-04，不提交/推送 Git。
