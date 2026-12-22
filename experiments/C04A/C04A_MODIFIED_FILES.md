# C-04A 修改文件清单

- 日期：2026-12-18
- 实验目录：`G:\NRK-Spatial\experiments\C04A`
- 本轮性质：**只读诊断与独立实验**。所有新增/修改产物仅写入 `G:\NRK-Spatial\experiments\C04A\`。
- 逐文件清单（路径、字节数、SHA-256）：见同目录 `C04A_FILE_MANIFEST.txt`（由脚本在最终状态生成，包含本清单与所有交付文档/数据/图/视频/裁剪/脚本/日志，不包含 manifest 自身）。

## 1. 明确未修改的内容

- **原始 PLY**：三份输入 PLY 均未写入，哈希见 `C04A_MOTION_RANGE_REPORT.md` 与 `C04A_TEST_RESULTS.md`，实验结束时重新计算一致。
- **模型推理/权重**：未运行模型推理、未新增/下载模型、未修改 ML-SHARP 推理代码或 ResearchLab 历史结果。
- **正式 Android/Web 工程**：未修改 `ML-SHARP/workspace/vendor/ML-Sharp-QNN/app/...` 任何文件。`experiment_server.mjs` 和 `c04a_harness.js` 只是独立实验脚本，通过读取未修改的正式查看器资源来复现渲染。
- **APK/手机/Git**：未构建或安装 APK、未连接或操作手机、未清除应用数据、未提交或推送 Git、未上传任何本地私人图片/PLY/录像。
- **既有工作区状态（非本轮产生）**：`git -C G:\NRK-Spatial status --short` 在本轮开始前显示 C03/C03.1 遗留修改与根目录旧交付物（例如 `ML-SHARP/.../viewer/controls.css`、`controls.js`、`virtual-camera.js`、`PlyPreviewServer.kt`、若干根目录 `C0*_*.md`、`ResearchLab/...` 与 `tools/spatial-tests/` 等）。这些是之前任务或未跟踪旧产物，**C04A 未改动它们**；本轮唯一的新增写入是整个 `experiments/C04A/` 目录。未执行任何 `git add/commit/push`。

## 2. 根目录交付物（本轮新建）

| 文件 | 说明 |
|---|---|
| `C04A_MOTION_RANGE_REPORT.md` | 有效运动范围、网格/绝对角扫描/P0–P4 对照、性能、九个问题回答、限制 |
| `C04A_GAUSSIAN_ANALYSIS.md` | PLY 结构只读审计（字段语义、尺度/不透明度/四元数、深度/可见性/极值） |
| `C04A_ARTIFACT_CLASSIFICATION.md` | A–I 破损原因分类、三样本汇总矩阵、定性/定量标注、证据索引 |
| `C04A_CAMERA_COMPARISON.csv` | 192 行×37 列：102 行 grid + 90 行 trajectory；poses、视差、锚点漂移、裁切、鲁棒性、安全帽标志 |
| `C04A_PARAMETERS.json` | 环境、FOV 规则、字段语义、目标/方向、生产限制、P0–P4 定义与精确 θ0、指标定义、样本统计与性能 |
| `C04A_TEST_RESULTS.md` | T01–T16 测试矩阵、结果、性能、边界/预算、失败/弃用尝试、复现说明 |
| `C04A_MODIFIED_FILES.md` | 本文件 |
| `C04A_FILE_MANIFEST.txt` | 最终逐文件清单（相对路径、bytes、SHA-256） |

## 3. 实验脚本 `scripts/`（30 个文件）

| 文件 | 作用 |
|---|---|
| `c04a_common.py` | 公共库：固定样本表、PLY 读取、坐标变换、相机投影、production/robust 视差、路径常量（`EXP=G:\NRK-Spatial\experiments\C04A`） |
| `ply_audit.py` | 只读 PLY 结构/统计审计 → `data/ply_audit_summary.json` 等 |
| `validate_geometry.py` | 采样映射、可见性、水平/垂直视差校准复算 |
| `build_experiments.py` | 生成 0%–8% grid 与 P0–P4 计划、求解位姿、写入 CSV/计划 JSON/浏览器计划 |
| `make_angle_sweep.py` | 生成三样本×4 方向×7 角度的绝对角扫描计划 |
| `make_visual_evidence.py` | 生成局部裁剪、limits/damage 拼图、连续对照录像（浏览器端） |
| `recompute_image_metrics.py` | 复用 `analyze_results.image_metrics()` 重算图像代理指标 → `data/C04A_image_metrics.json` |
| `analyze_results.py` | 旧版指标/汇总原型；仅其 `image_metrics()` 被复用，整脚本重跑因旧 schema `pose_json` KeyError 已弃用（见测试结果 §5） |
| `make_overview_sheets.py` | 生成水平/垂直总览、P0–P4 轨迹对照拼图 |
| `make_sweep_sheets.py` | 生成 0–6°/8–12° 绝对角扫描拼图 |
| `make_parameters_json.py` | 汇总参数、统计、精确 θ0、性能为 `C04A_PARAMETERS.json` |
| `experiment_server.mjs` | 独立实验 HTTP 服务器；按 production 规则读取 PLY intrinsic `fy`（20.31°/8.61°/63.43°），提供查看器静态资源与实验保存/读取接口 |
| `c04a_harness.js` | 浏览器端实验 harness：`window.__c04aApi` / `window.__nrkControls`；导出采样/校准、设置位姿、截图、同步渲染 benchmark、内存统计、录像 |
| `video_server.mjs` | 本地视频查看服务器（52840），用于验证/播放三段 WebM |
| `print_details.py` | 控制台打印 grid/trajectory 关键细节（审计/调试辅助） |
| `print_summary.py` | 控制台打印汇总计数/摘要 |
| `print_traj.py`、`print_traj_both.py`、`print_traj_compact.py` | 轨迹 P0–P4 的逐行/双 sign/紧凑汇总打印 |
| `print_angle_visual.py` | 角度扫描的 prod/robust/代理指标对表打印 |
| `print_audit.py`、`print_audit_core.py`、`print_audit_stats.py` | PLY 审计摘要/分位打印 |
| `report_numbers.py` | 生成 `logs/report_numbers.txt` 的 grid/robust/性能报告表 |
| `print_grid_compact.py` | 紧凑打印 grid 的精确角度/crop/robust 值 |
| `_check_mapping.py` | 早期样本坐标映射核对（用于发现 PLY→viewer 的 (-x,-y,z) 变换） |
| `_inspect_headers.py` | 早期三份 PLY header 快速检查 |

## 4. 数据 `data/`、日志 `logs/`

- `data/`（约 98 个文件）：各样本 `*_ply_audit.json`、`*_viewer_data.json`、`*_experiment_plan.json`、`*_browser_plan.json`、`*_browser_results.json`、`*_browser_results_chunk_*.json`、`*_process_memory.json`、`*_browser_baseline.png` 等；汇总 `ply_audit_summary.json`、`C04A_CAMERA_COMPARISON_all.csv`、`C04A_angle_sweep_summary.json`、`C04A_robust_summary.json`、`C04A_visual_metrics.csv/.json`、`C04A_image_metrics.json`、`C04A_benchmarks.json`、`C04A_performance_summary.json`、录像 `*__motion_sweep.json` 等。逐项见 manifest。
- `logs/`（7 个）：`report_numbers.txt`、`report_traj.txt`、`report_traj_both.txt`、`report_angle_visual.txt`、`report_audit.txt`、`analyze_results_rerun.log`、`visual_evidence_rerun.log`。

## 5. 视觉证据

- `renders/`：213 张 1264×805 PNG（每样本 base 1 + grid 32 + trajectory 10 + sweep 28）。
- `crops/`：257 张局部裁剪 PNG（portrait 4 区域、macro 3 区域、arch 4 区域；含 0/1/2/3/5% limits 与 damage 对应裁剪）。
- `figures/`：44 张汇总/对照/局部放大图 + `video-player-check.png`。
- `videos/`：3 个连续对照 WebM（每样本 12.4 s，1264×805，~2.8 s×4 方向段 + 渐变，含 base 返回）。
- `data/*_motion_sweep.json`：每段录像的标题、时间轴/关键帧元数据与实际 `durationMs=12400`。

## 6. 输出体积与清理

- 实验结束递归统计：总计约 **517.9 MiB（543.1 MB，660 个文件；主要为 213 张渲染 PNG 约 362 MiB、裁剪约 75 MiB、图约 62 MiB、视频约 15 MiB）**，远低于 5 GiB 预算。
- 早期未加样本前缀的 44 张草稿渲染、`*undefined*` JSON 与已被重录覆盖的早期录像均已清理/覆盖；最终目录中的 213 张渲染均带 `{sample}__` 前缀。
- `cache/` 为空目录，不参与任何交付内容。
