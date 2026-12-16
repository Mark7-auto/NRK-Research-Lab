# B-02.5 Git 状态与修改文件清单

- 记录日期：2026-12-16
- 仓库：`E:\NRK-Research-Lab`
- 分支：`main`
- HEAD：`f28b2a8a8d3d4cd7b7c4ddca603e72fdd3b53018`（初始提交，未创建新提交）
- 本次任务未执行 `git add` / `git commit` / `git push` / 任何破坏性 Git 操作；所有改动保留在工作区，等待用户审阅。

## 1. `git status --short`（任务结束时）

```text
 M ROADMAP.md
 M STATUS.md
?? docs/charter/NRK_Research_Lab_未来规划与执行基线_V1.1.md
?? docs/charter/NRK_Research_Lab_研究方向及许可边界补充_2026-12-16.md
?? docs/experiments/
?? prototypes/
?? research/
```

说明：

- `docs/charter/` 两个文件、`docs/experiments/`、`prototypes/`、`research/` 中的大部分内容是 B-00 / B-01 / B-02 / A-01 阶段累积的未提交成果；不是本次 B-02.5 新产生的仓库状态。
- `ROADMAP.md`、`STATUS.md` 在本任务中做了少量增量更新（B-02.5 状态/结论与 ROADMAP V0.5）。
- `git diff --stat`：`ROADMAP.md` +15/−4 左右，`STATUS.md` 增加 B-02.5 记录（具体行数由 `git diff --stat` 实时给出；两文件此前已有 B-00–B-02 阶段改动未提交）。
- 当前未跟踪的 `research/spatial/freeze-motion/` 中还包含 B-00–B-02 报告；本任务只新增 `B025*` 文件并更新 `B01_EVIDENCE_SUPPLEMENT.md`。
- `prototypes/` 中还包含 B-01（`depth-estimation/`）与 B-02（`depth-refinement/`）原型；本任务只新增 `prototypes/reprojection-benchmark/`。
- `docs/charter/...V1.1` 与 `...补充_2026-12-16.md` 是前序阶段归档/记录，未在 B-02.5 中改动。

## 2. 本任务新增 / 更新文件

### 原型代码（新增）

| 文件 | 说明 |
|---|---|
| `prototypes/reprojection-benchmark/README.md` | 使用说明、环境、命令、输出与限制 |
| `prototypes/reprojection-benchmark/b025/__init__.py` | 包标记 |
| `prototypes/reprojection-benchmark/b025/camera.py` | 相机几何、逆深度映射、锚点、运动与视差统计 |
| `prototypes/reprojection-benchmark/b025/algorithms.py` | P0–P4 重投影方法 |
| `prototypes/reprojection-benchmark/b025/metrics.py` | 合成/真实指标与空洞分类 |
| `prototypes/reprojection-benchmark/b025/synthetic.py` | S0–S7 合成场景与真值 |
| `prototypes/reprojection-benchmark/b025/real_data.py` | B-01/B-02 深度与真实 RGB 读取 |
| `prototypes/reprojection-benchmark/tools/audit_camera.py` | 相机参数审计 |
| `prototypes/reprojection-benchmark/tools/run_b025.py` | 主实验入口（synth/real360/motion/final720/all） |
| `prototypes/reprojection-benchmark/tools/summarize_b025.py` | 汇总 CSV |
| `prototypes/reprojection-benchmark/tools/dev_smoke.py` | 开发冒烟脚本 |
| `prototypes/reprojection-benchmark/tests/run_tests.py` | 13 项自动化测试 |

### 研究文档与图件（新增 / 更新）

| 文件 | 说明 |
|---|---|
| `research/spatial/freeze-motion/B025_CAMERA_GEOMETRY_AUDIT.md` | 相机几何审计、参数表、06 anchor 饱和分析 |
| `research/spatial/freeze-motion/B025_CAMERA_PARAMETERS.json` | 机器可读审计参数（78,011 B） |
| `research/spatial/freeze-motion/B025_REPROJECTION_BENCHMARK.md` | 主报告（方法、合成/真实/运动/细化结果、11 项验收回答、限制） |
| `research/spatial/freeze-motion/B025_ALGORITHM_COMPARISON.csv` | 聚合对比表（106 行数据） |
| `research/spatial/freeze-motion/B025_SYNTHETIC_COMPARISON.png` | S0–S7 × P0–P4 对照图 |
| `research/spatial/freeze-motion/B025_REPROJECTION_COMPARISON.png` | 720p 重投影对照图 |
| `research/spatial/freeze-motion/B025_REPROJECTION_COMPARISON_minus4.png` | 720p −4° 重投影对照图 |
| `research/spatial/freeze-motion/B025_HOLE_COMPARISON.png` | 空洞/遮挡对照图 |
| `research/spatial/freeze-motion/B025_PORTRAIT_EDGE_COMPARISON.png` | 人像边缘 ROI 对照图 |
| `research/spatial/freeze-motion/B025_TEST_RESULTS.json` | 13/13 测试结果（JSON） |
| `research/spatial/freeze-motion/B01_EVIDENCE_SUPPLEMENT.md` | B-01 证据补充（11 项）更新 |
| `research/spatial/freeze-motion/B025_GIT_STATUS.md` | 本文件 |

### 运行输出（新增）

- 输出根目录：`outputs/b025-reprojection/`（约 132.7 MB，预算 3 GiB 内）
  - `synthetic/`：`B025_synthetic_results.csv` 等（432 行结果）
  - `real360/`：`real360_results.csv`（252 行）
  - `motion/`：`motion_results.csv`（150 行）
  - `final720/`：`P0/`、`P1/`、`P2/`、`P3/`、`P3_nocull/`、`P4/`、`refine/R0|R3|R4/` 与 `final720_r0_results.csv`、`final720_refine_results.csv`
  - `tests/B025_TEST_RESULTS.json`
  - `run_all.log`、`run_final720.log`、`run_motion.log`

## 3. 未改动范围确认

- 未修改 `F:\ML-SHARP\` 下任何文件（含 ML-SHARP Android 工程、QNN 流程、模型/权重）；未运行 SHARP/QNN 模型。
- 未修改 `outputs/b01-depth/` 和 `outputs/b02-depth-refinement/` 内的原始深度、日志或图像；本任务只读取。
- 未修改 NRK 正式 Android/Web 工程、FilmStage、Local Worker 或任何公开服务。
- 未下载新模型/大型依赖；仅使用 B-01 虚拟环境现有 numpy/pillow/torch 与 Python 标准库；未安装 scipy、psutil、opencv、skimage。
- 未上传任何私人照片、输出图或模型到第三方平台。
- 未提交或推送 Git；未修改全局 Python/CUDA 环境。
- 未生成视频、未进行 Live 多帧融合、未启动 B-03/B-04/人物 matte。

## 4. 已知注意点

- `outputs/b025-reprojection/` 与 `outputs/b01-depth/`、`outputs/b02-depth-refinement/` 均为本地实验数据；私人照片派生的 PNG 图件不得提交 Git 或上传。
- `B025_ALGORITHM_COMPARISON.csv` 同时包含 360p / 720p 与 refine 子集；引用数字时注意 `benchmark`、`n`、`variant`、`p_fraction` 列，避免把 360p 与 720p 的数值混用。
- 本轮 `B-02.5` 完成后停止；下一步由用户审阅决定，不自动进入 B-03/B-04。
