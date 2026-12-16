# B-02.6 未跟踪/私有资产清单

- 日期：2026-12-16
- 范围：B-02.6 完成时的研究仓库未跟踪资产与相关本地输出（含私人照片的图件只在本地 outputs；不得提交 Git 或上传第三方平台）
- 磁盘：E 盘剩余约 85.0 GB；本轮新增 outputs 约 28.4 MB（预算 3 GiB 内；B-02.6 未新增依赖/模型/大下载）

## 1. Git 状态中的未跟踪顶层项（来自 `git status --short`）

```text
?? docs/charter/NRK_Research_Lab_未来规划与执行基线_V1.1.md
?? docs/charter/NRK_Research_Lab_研究方向及许可边界补充_2026-12-16.md
?? docs/experiments/
?? prototypes/
?? research/
```

（以上含之前工单新增；B-02.6 只新增 `prototypes/adaptive-camera/`、`research/spatial/freeze-motion/B026_*`、`outputs/b026-adaptive-camera/`，以及补证/最小修改 `B01_EVIDENCE_SUPPLEMENT.md`、`B025_EVIDENCE_SUPPLEMENT.md`、`B025_REPROJECTION_BENCHMARK.md`。）

## 2. `research/spatial/freeze-motion/` 中的文本/数据文件（B-02.6 新增）

| 文件 | 大小（约） | 说明 |
|---|---:|---|
| `B026_ADAPTIVE_CAMERA_REPORT.md` | 26.8 KB | 自适应相机/深度标定综合报告（7 阶段、验收问答、产物/复现/限制） |
| `B026_DEPTH_MAPPING_REPORT.md` | 19.7 KB | A0–A4 / D0–D4 定义与 06/10/09 结果，10 个问题回答 |
| `B026_CAMERA_BENCHMARK.csv` | 55.4 KB | 193 行 × 21 列汇总表（stage2/3/4/5/6） |
| `B026_ANCHOR_COMPARISON.csv` | 6.5 KB | 15 行锚点对比 |
| `B026_MAPPING_COMPARISON.csv` | 10.3 KB | 30 行映射对比 |
| `B026_PARAMETERS.json` | 5.5 KB | 参数、定义、阶段记录、图件/产物路径 |
| `B026_TEST_RESULTS.json` / `.txt` | 3.0 / 2.0 KB | 14/14 PASS 测试结果 |
| `B026_GIT_STATUS.md` | — | Git 状态与修改文件清单（本工单） |
| `B026_UNTRACKED_ASSET_INVENTORY.md` | — | 本文件 |

相关既有/修改文档：`B01_EVIDENCE_SUPPLEMENT.md`（6.4 KB，B-02.6 补正报告文件名）、`B025_EVIDENCE_SUPPLEMENT.md`（14.5 KB，B-02.5 口径补证）、`B025_REPROJECTION_BENCHMARK.md`（23 KB，追加第 14 节 B-01 正式证据引用）。

## 3. 含私人照片/渲染的图件（仅本地，未放 research）

### 3.1 B-02.6 图件（`outputs/b026-adaptive-camera/figures/`，共约 14.2 MB）

- `B026_ANCHOR_COMPARISON.png`（646,921 B）
- `B026_06_ARCHITECTURE_COMPARISON.png`（2,170,210 B）
- `B026_PORTRAIT_COMPARISON.png`（1,610,611 B）
- `B026_INDOOR_COMPARISON.png`（1,286,196 B）
- `B026_MAPPING_COMPARISON.png`（1,483,512 B）
- `B026_SAFE_CROP_COMPARISON.png`（1,902,781 B）
- `B026_518_770_COMPARISON.png`（1,816,548 B）
- `B026_HOLE_COMPARISON.png`（722,948 B）
- `B026_SEQUENCE_CONTACT_SHEET.png`（2,194,712 B）

### 3.2 B-02.6 原始输出（`outputs/b026-adaptive-camera/b026_main_20261216/`，总计约 28.4 MB 含 figures/tests）

- 主 CSV/元数据（文本，无私人图像）：`stage1_anchor.csv` 106,697 B、`stage1_anchor_meta.csv` 3,974 B、`stage1_mapping.csv` 201,406 B、`stage1_mapping_meta.csv` 7,262 B、`stage2_general.csv` 246,786 B、`stage2_target_bands.csv` 62,798 B、`stage3_p3.csv` 60,832 B、`stage4_crop.csv` 115,436 B、`stage5_resolution.csv` 14,856 B、`stage6_sequence.csv` 24,667 B、`sequence_meta.json` 1,218 B
- 含私人图像/渲染：`real360/`、`final720/`、`synthetic/` 选中图和 `sequence/{06,10,19}/frame_00.png … frame_12.png`（39 帧）、`sequence_meta.json` 中记录的预览元数据、`B026_SEQUENCE_VIEWER.html`（离线查看器，无外链/CDN，引用本地 frame 图）
- 测试：`tests/B026_TEST_RESULTS.json`（3,005 B）、`tests/B026_TEST_RESULTS.txt`（2,006 B）
- 日志：`run_stage1_anchor.log` 等（运行日志，如有）

### 3.3 历史含私人图像的研究图（保持原处，未移动/未删除；仅提醒勿误提交）

`research/spatial/freeze-motion/` 中仍存在（来自 B-02/B-02.5，属既有未跟踪文件）：

- `B02_EDGE_COMPARISON.png`（1,749,926 B）、`B02_HOLE_ANALYSIS.png`（6,688,455 B）、`B02_REPROJECTION_CONTACT_SHEET.png`（6,446,657 B）
- `B025_HOLE_COMPARISON.png`（2,106,548 B）、`B025_PORTRAIT_EDGE_COMPARISON.png`（1,211,081 B）、`B025_REPROJECTION_COMPARISON.png`（4,230,893 B）、`B025_REPROJECTION_COMPARISON_minus4.png`（4,526,768 B）、`B025_SYNTHETIC_COMPARISON.png`（1,723,286 B）
- `B025_FIGURES/`（5 张 B-02.5 副本，untracked）

> 这些 PNG 含私人照片/缩略图；本轮按要求未删除历史结果，未移动它们。后续若进行 Git 提交，只能选择文本/代码/CSV/报告，禁止 `git add -A` 或提交这些图像；`outputs/` 已被 `.gitignore` 忽略。

## 4. 其他原型与输出（历史，未修改）

| 目录 | 大小 | 状态 |
|---|---:|---|
| `outputs/b01-depth/` | 795.0 MB | 只读引用；含 6 样本运行输出与 392/518/770 实验、离线 CPU 测试，未覆盖 |
| `outputs/b02-depth-refinement/` | 1,387.6 MB | 只读引用；含 R0–R5 细化、ROI、重投影，未覆盖 |
| `outputs/b025-reprojection/` | 132.3 MB | 只读引用；含 360p/720p/合成/运动带输出，未覆盖 |
| `outputs/b026-adaptive-camera/` | 28.4 MB | B-02.6 新增 |
| `.venv/b01-depth/` | 7,383.5 MB（7.21 GB） | B-01 隔离环境（Python 3.12.10、torch 2.8.0+cu128、transformers 4.57.6 等），B-02.6 未新增安装 |
| `.cache/` | 95.1 MB | 模型缓存（Depth Anything V2 Small） |
| 外部私人测试图库 | `F:\ML-SHARP\test-library\images\`，22 文件，159.1 MB | 只读；未复制入仓库 |

## 5. 本轮清理

- 已删除 B-02.6 调试临时文件 `outputs/b026-adaptive-camera/_center_s4.png` 与 `prototypes/adaptive-camera/**/__pycache__`。
- 未删除任何历史实验输出、历史图件、B-01/B-02/B-02.5 证据或原始数据。
