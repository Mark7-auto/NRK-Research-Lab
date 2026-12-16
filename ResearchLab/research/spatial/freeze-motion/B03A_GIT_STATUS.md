# B-03A Git 状态与变更记录

- 日期：2026-12-16
- 仓库：`E:\NRK-Research-Lab`
- 分支：`main`
- 当前 HEAD：`f28b2a8 docs: bootstrap NRK Research Lab with charter, roadmap, technical plan, ADR`
- 本次 B-03A 未执行 `git add` / `git commit` / `git push`（用户未要求提交；工作区改动全部保留在本地未提交状态）。

## `git status --short`（2026-12-16，B-03A 完成后）

```
 M ROADMAP.md
 M STATUS.md
?? docs/charter/NRK_Research_Lab_未来规划与执行基线_V1.1.md
?? docs/charter/NRK_Research_Lab_研究方向及许可边界补充_2026-12-16.md
?? docs/experiments/
?? prototypes/
?? research/
```

输出目录 `outputs/` 被 `.gitignore` 忽略，不出现在 `git status` 中；测试结果也证明 `outputs/` 下的历史输出没有被覆盖。

## B-03A 新增/修改的受版本管理文件

**原型（untracked，位于原有未追踪的 `prototypes/` 下新增子目录）：**

- `prototypes/freeze-motion-preview/README.md`
- `prototypes/freeze-motion-preview/b03a/config.py`
- `prototypes/freeze-motion-preview/b03a/core.py`
- `prototypes/freeze-motion-preview/b03a/viewer.py`
- `prototypes/freeze-motion-preview/b03a/run_b03a.py`
- `prototypes/freeze-motion-preview/tests/run_checks.py`

**研究交付（untracked，位于原有未追踪的 `research/spatial/freeze-motion/`）：**

- `research/spatial/freeze-motion/B03A_FREEZE_MOTION_REPORT.md`
- `research/spatial/freeze-motion/B03A_VISUAL_REVIEW_CHECKLIST.md`
- `research/spatial/freeze-motion/B03A_GIT_STATUS.md`（本文件）
- `research/spatial/freeze-motion/B03A_TEST_RESULTS.json`
- `research/spatial/freeze-motion/B03A_TEST_RESULTS.txt`
- `research/spatial/freeze-motion/B03A_VIDEO_BENCHMARK.csv`
- `research/spatial/freeze-motion/B03A_FRAME_METRICS.csv`
- `research/spatial/freeze-motion/B03A_CAMERA_PARAMETERS.json`
- `research/spatial/freeze-motion/B03A_PRIORITY_VIDEO_SHA256.txt`
- `research/spatial/freeze-motion/B03A_viewer.html`（离线查看器副本；指向输出目录，供记录）
- `research/spatial/freeze-motion/B03A_VIDEO_PREVIEW_CONTACT_SHEETS/`（按任务要求单独整理的 5 张 B-02.5 预览图副本：`B025_SYNTHETIC_COMPARISON.png`、`B025_PORTRAIT_EDGE_COMPARISON.png`、`B025_HOLE_COMPARISON.png`、`B025_REPROJECTION_COMPARISON.png`、`B025_REPROJECTION_COMPARISON_minus4.png`，未修改原件）

**状态文档（M）：**

- `STATUS.md`：追加 B-03A 已完成/待审阅状态、门禁更新（不自动进入 B-03B/B-04/B-05）。
- `ROADMAP.md`：版本号、相关说明与 B-03A 实际进展登记（只做最小更新，未改写其他阶段计划）。

> 注：`docs/charter/...V1.1.md`、补充文档、`docs/experiments/` 及 `prototypes/`、`research/` 的其余内容是前序阶段（A-01/B-00/B-01/B-02/B-02.5/B-02.6）的既有未提交改动；B-03A 没有修改它们的原有内容。`git status` 仅能显示未追踪目录为整目录，无法区分目录内历史新增文件与 B-03A 新增文件；B-03A 新增文件清单以上文为准。

## 未修改证明（自动化）

- `tests/run_checks.py` 的 `15_inputs_and_depths_unchanged`：6 张原图及其 B-01 深度文件的 SHA-256 与图库 manifest / B-02 记录一致。
- `16_history_not_overwritten`：`B03A_CAMERA_PARAMETERS.json` 中 `historical_guard_sha256` 记录的 4 个历史文件（`B026_ADAPTIVE_CAMERA_REPORT.md`、`B026_PARAMETERS.json`、`B026_TEST_RESULTS.json`、`b026/core.py`）当前哈希未变；已拒绝覆盖已有 `outputs/b03a-freeze-motion`；首轮输出目录 `outputs/b03a-freeze-motion_run1` 保留。
- `B-01` 与 `B-02/B-02.5/B-02.6` 的所有代码/模型/输出文件在 B-03A 期间未被写入；B-03A 只读取 `outputs/b01-depth/`、`.cache/b01-depth/models/`、`outputs/b02-depth-refinement/.../params.json`、`research/.../B026_PARAMETERS.json` 与图库 manifest。

## 私有输出（不入库）

- `E:\NRK-Research-Lab\outputs\b03a-freeze-motion\`：当前最终交付目录，约 **159.92 MB**（含 15 个 MP4、查看器、参考图、诊断图、关键帧、接触表、CSV/JSON、测试结果）；其中 15 个视频合计 **5.35 MB**（5,613,418 B）。
- `E:\NRK-Research-Lab\outputs\b03a-freeze-motion_run1\`：首轮输出（含 `process_peak_ram_mb=0.0` 的旧 CSV 与 `_smoke`），约 **179.21 MB**，保留未删。
- 两者合计约 **339.13 MB**，符合任务“新增产物控制在约 3 GiB 内”的要求（不含已存在的 B-01/B-02/B-02.5/B-02.6 资产）。
- 私人照片、深度图、视频、诊断图、接触表仅本地保存，未上传任何第三方平台或云端；未提交 Git。

## 四条优先视频（本地先看）

`E:\NRK-Research-Lab\outputs\b03a-freeze-motion\videos\` 下：

1. `10_M2_010.mp4`
2. `10_M4_020.mp4`
3. `19_M2_010.mp4`
4. `06_M2_010.mp4`

对应 SHA-256 与字节数记录：`research/spatial/freeze-motion/B03A_PRIORITY_VIDEO_SHA256.txt`。
