# B-02.6 Git 状态与修改文件清单

- 采集日期：2026-12-16（B-02.6 完成时）
- 仓库：`E:\NRK-Research-Lab`
- 分支：`main`
- HEAD：`f28b2a8`（`docs: bootstrap NRK Research Lab with charter, roadmap, technical plan, ADR`，历史 bootstrap；未创建新 commit）
- 未执行：`git add` / `git commit` / `git push` / `git reset` / `git checkout` / `git clean` / `git stash`（按要求不做破坏性 Git 操作、不自动提交/推送）
- Git 可执行文件：`C:\Program Files\Git\cmd\git.exe`

## `git status --short`（实际输出）

```text
 M ROADMAP.md
 M STATUS.md
?? "docs/charter/NRK_Research_Lab_\346\234\252\346\235\245\350\247\204\345\210\222\344\270\216\346\211\247\350\241\214\345\237\272\347\272\277_V1.1.md"
?? "docs/charter/NRK_Research_Lab_\347\240\224\347\251\266\346\226\271\345\220\221\345\217\212\350\256\270\345\217\257\350\276\271\347\225\214\350\241\245\345\205\205_2026-12-16.md"
?? docs/experiments/
?? prototypes/
?? research/
```

## `git diff --stat`（跟踪文件）

```text
 ROADMAP.md | 20 ++++++++++++++++----
 STATUS.md  | 34 ++++++++++++++++++++++++----------
 2 files changed, 40 insertions(+), 14 deletions(-)
```

说明：B-02.6 只更新了 `STATUS.md` 与 `ROADMAP.md` 两个跟踪文件（追加 B-02.6 完成记录、门禁与交付索引）；其余文件均为之前任务或本轮新增的未跟踪文件。`outputs/`、`.venv/`、`.cache/` 等被 `.gitignore` 忽略，不在 git status 中显示；它们仍保存在本地。

## 本工单修改/新增文件

### 修改（跟踪文件）

- `STATUS.md`：更新当前阶段（B-02.6 待审阅）、新增 B-02.6 已完成行、更新关键阻塞/下一步/待用户确认。
- `ROADMAP.md`：版本 V0.5→V0.6；在 2.1 节新增 B-02.6 实际进展登记与门禁；更新基线引用。

### 新增（未跟踪，B-02.6 相关）

- 原型：`prototypes/adaptive-camera/`
  - `README.md`、`b026/core.py`、`b026/run_b026.py`、`b026/__init__.py`、`tests/run_checks.py`、`tools/summarize_b026.py`、`tools/make_figures.py`
- 研究文档/数据：`research/spatial/freeze-motion/`
  - `B026_ADAPTIVE_CAMERA_REPORT.md`、`B026_DEPTH_MAPPING_REPORT.md`
  - `B026_CAMERA_BENCHMARK.csv`、`B026_ANCHOR_COMPARISON.csv`、`B026_MAPPING_COMPARISON.csv`、`B026_PARAMETERS.json`
  - `B026_TEST_RESULTS.json`、`B026_TEST_RESULTS.txt`
  - `B026_GIT_STATUS.md`（本文件）、`B026_UNTRACKED_ASSET_INVENTORY.md`
  - 本工单补齐/更新：`B01_EVIDENCE_SUPPLEMENT.md`（补正报告文件名）、`B025_EVIDENCE_SUPPLEMENT.md`（B-02.5 口径正式补证；B-02.6 引用）、`B025_REPROJECTION_BENCHMARK.md`（追加第 14 节 B-01 正式证据引用）
- 输出（被 `.gitignore` 忽略，仅本地）：`outputs/b026-adaptive-camera/`
  - `b026_main_20261216/stage1_anchor.csv`、`stage1_anchor_meta.csv`、`stage1_mapping.csv`、`stage1_mapping_meta.csv`、`stage2_general.csv`、`stage2_target_bands.csv`、`stage3_p3.csv`、`stage4_crop.csv`、`stage5_resolution.csv`、`stage6_sequence.csv`、`sequence_meta.json`、`run_stage*.log`
  - `b026_main_20261216/sequence/{06,10,19}/frame_00.png…frame_12.png`、`sequence/B026_SEQUENCE_VIEWER.html`
  - `b026_main_20261216/synthetic/`、`real360/`、`final720/` 等图/数据
  - `tests/B026_TEST_RESULTS.json`、`tests/B026_TEST_RESULTS.txt`
  - `figures/`（9 张含私人照片的图件，见 inventory）

## 历史实验未被修改/覆盖的证明

- 本工单全部输出写入新目录 `outputs/b026-adaptive-camera/`（唯一主运行 `b026_main_20261216`）；没有写入 `outputs/b01-depth/`、`outputs/b02-depth-refinement/`、`outputs/b025-reprojection/`、`outputs/quality-compare/`。
- 自动化测试 `historical_outputs_present` 检查结果 `PASS`：B-01、B-02、B-02.5 输出目录和 B-02.6 主 CSV 均存在且未被覆盖。
- 原始深度只读读取：`b01-depth/b01_main_fp32_20261216/*/depth_aligned.npy`、`b01-depth/b01_res518_*`、`b01_res770_*`；未对 B-01 原始浮点或模型做任何修改。
- 原始图像只读：`F:\ML-SHARP\test-library\images\` 的六张样本 JPEG；`input_files_unchanged` 测试 `PASS`（SHA-256 与 manifest 一致）。
- 全量测试结果：**14/14 passed; failed=0**（`research/spatial/freeze-motion/B026_TEST_RESULTS.txt`）。
- 没有新增模型/依赖下载，没有运行 SHARP/QNN，没有访问 NRK 正式 Android/Web/FilmStage，没有修改 ML-SHARP，没有联网上传。

## Git 相关风险提示

- `research/` 本身目前为未跟踪目录；其中 B-02.5 的历史 PNG（含私人照片缩略图）仍留在 `research/spatial/freeze-motion/`。**不要执行 `git add -A` 把私人图像加入提交**；如后续版本控制需要，应仅挑选文本/代码/CSV 并先移除 PNG 或改用 outputs 私有路径（本轮按要求未删除历史图，未移动/删除 B-02.5 图件）。
- 工作区状态安全：HEAD 未变，未 staged 任何文件，未执行破坏性 Git 操作。
