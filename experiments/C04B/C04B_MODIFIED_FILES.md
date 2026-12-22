# C-04B 新增与修改文件清单

- 日期：2026-12-18
- 实验根目录：`G:\NRK-Spatial\experiments\C04B\`
- 本轮性质：独立实验原型与评测。**除 `G:\NRK-Spatial\experiments\C04B\` 外，未新增、修改或删除仓库内任何文件，未写入 `G:\NRK-Backups`、C04A、Android 工程、Web 工程、ResearchLab 或 AG-01 目录。**

## 1. 根目录交付文档与数据

- `C04B_ADAPTIVE_CAMERA_REPORT.md` — C-04B 总结报告
- `C04B_GEOMETRY_AUDIT.md` — C04B-01 摄影机几何与 FOV/pan 审计
- `C04B_ANCHOR_ANALYSIS.md` — C04B-02 A0–A5 锚点评测分析
- `C04B_SOLVER_ANALYSIS.md` — C04B-03 求解器、风险分级与 T0–T4 轨迹分析
- `C04B_VISUAL_REVIEW.md` — 真实渲染掩码、局部放大、连续交互与对照视频审阅
- `C04B_CAMERA_BENCHMARK.csv` — 1860 行轨迹网格 + 关联 WebGL 实测掩码数据
- `C04B_PARAMETERS.json` — 5 样本输入参数、锚点、风险阈值与实测性能汇总
- `C04B_TEST_RESULTS.md` — T01–T08 自动化测试与回归报告
- `C04B_MODIFIED_FILES.md` — 本文件
- `C04B_FILE_MANIFEST.txt` — 逐文件大小与 SHA-256 清单
- `C04B_HANDOFF.md` — 供 Codex 与下一轮接手的 DeepSeek 阅读的交接文档

## 2. 独立实验源码与测试

- `src/virtual-camera.js` — C-04B 自适应虚拟摄影机核心实现（A5 前景分簇锚点、风险分级、T4 混合轨迹、单调低角度安全求解、正负限幅、`panByPixels` `tanV` 修复）
- `src/controls.js` — 独立实验控制层副本（扩展流式读取 PLY `opacity` 与 `scale_0..2` 并传给 `VirtualCamera`）
- `tests/c04b-camera.test.mjs` — 11 项 Node.js 自动化单元测试
- `tests/run_all_checks.py` — 完整端到端回归与 SHA-256/预算校验脚本

## 3. 实验脚本（`scripts/`）

- `c04b_common.py`、`step1_inspect_inputs.py`、`step2_geometry_audit.py`、`step2_browser_fov_verify.mjs`
- `step3_render_bases.mjs`、`make_roi_grid.py`、`step3_anchor_benchmark.py`
- `step4_trajectory_benchmark.py`、`step4b_select_and_summarize.py`
- `c04b_server.mjs`、`c04b_cdp.mjs`、`c04b_harness.js`
- `step5_render_and_measure.mjs`、`step5b_compute_visual_metrics_and_crops.py`、`print_mask_summary.py`
- `step5c_continuous_interaction_and_videos.mjs`、`step5d_fix_videos.mjs`、`step5d_video_temporal_metrics.py`
- `step6_build_deliverables.py`

## 4. 产物目录统计

- `data/`：4096 点采样缓存、审计/锚点/掩码/实时交互 JSON 及 CSV
- `renders/`：240 张真实 WebGL2 渲染 PNG（215 张 1264×805 + 25 张 360×792）
- `crops/`：90 张局部细节放大 PNG
- `figures/`：17 张对比与局部拼图 PNG
- `videos/`：5 段 T0 vs T4 并排对照 H.264 MP4（含 4.0 s / 24 fps / 96 帧）
- `logs/`：几何表、锚点表、轨迹表与回归日志
