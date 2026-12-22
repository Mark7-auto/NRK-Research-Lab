# NRK Research Lab 当前状态

2026-12-17 · [空间摄影开发入口与版本关系](docs/SPATIAL_PROJECT.md)

- [TL-P0 时间图层 · 局部尾灯长曝光](ROADMAP.md#tl-p0) 已列入总规划，等待一段固定机位夜间单车 Live 或短 MP4。尚未启动脚本开发与实测。
- Android 独立分支已归档至 a0b73bf。OPPO PMA110 安装包与 F 盘留样一致。设备连接状态以每次实际检查为准。
- B-03A 已完成初审，B-03A.1 已实现连续加权和局部背景延展。用户反馈效果不错。PC 结果、限制和复现命令见 [实验记录](prototypes/freeze-motion-b03a1/README.md)。
- 当前完成工程整理。下一候选是现有 3DGS 查看器的自动运镜和陀螺仪浏览。尚未进行 APK 重建或新真机功能验收。
- 真实 Live 样本、A-01 的 06 全量对照、QNN 上游与许可问题仍待解决。

## 2026-12-16 历史快照

以下记录保留原时点的进度和待办。与上方冲突时以上方为准。

- 更新日期：2026-12-16
- 当前阶段：P0（项目建立与资料审计）——进行中；A-01 阶段已结项；B-00 已审阅；B-01 单帧深度原型已验收（条件通过）；B-02 深度细化与重投影验证已完成待审阅；B-02.5 重投影验证已完成待审阅；B-02.6 自适应虚拟摄影机与深度标定已完成待审阅；B-03A 首版 Freeze Motion 可观看原型已完成待审阅（不自动进入 B-03B/B-04/B-05）
- 项目边界：研究实验室独立仓库；不修改 NRK 正式 Android / Web 项目

## 已完成（`VERIFIED`）

| 项 | 位置/结果 |
|---|---|
| 独立仓库与工作区 | `E:\NRK-Research-Lab`（用户确认建于 E 盘） |
| 章程存档 | `docs/charter/NRK_Research_Lab_项目章程与技术预研路线_V1.0.md` |
| 详细计划表 | `ROADMAP.md`（P0–P6 任务、交付、验收、依赖、粗估；S1 储备待办；里程碑） |
| 技术规划 | `docs/architecture/2026-12-15-technical-plan.md` |
| 边界与工作区决策 | `decisions/ADR-0001-project-boundary.md`（Accepted） |
| 基础导航与忽略规则 | `README.md`、`.gitignore` |
| V1.1 执行基线 | `docs/charter/NRK_Research_Lab_未来规划与执行基线_V1.1.md` |
| A-01 质量对照（部分完成） | 10/02 完成；06 的 QNN 全量 PLY 缺失（设备离线），标记 `INSUFFICIENT`。报告：`F:\ML-SHARP\outputs\quality-compare\QUALITY_COMPARISON_REPORT.md`（副本 `docs/experiments/2026-12-15-A01-quality-comparison.md`） |
| A-01 来源与许可补充（2026-12-16） | 报告第 9 节及 `docs/charter/NRK_Research_Lab_研究方向及许可边界补充_2026-12-16.md`。已核对：Windows FP32 官方权重 SHA-256、源码 commit 与许可证；Android QNN 5 个 W8A16 DLC 的本地 SHA-256 与 `android-qnn-assets.json` 5/5 一致；转换方式（README/脚本）；适用许可证。未重跑模型、未改代码/权重。 |
| A-01 阶段结项（2026-12-16） | 阶段结项。未核实/待补事项：06 的 QNN 全量 PLY 缺失（设备离线，`INSUFFICIENT`）；QNN DLC 上游转换链与 QNN SDK 2.48.0 许可全文未核实；部分第三方依赖许可未核实；QNN context `.bin` 哈希本地不可得。补证前不启动新的 QNN 运行/量化/编译；未重跑模型、未改代码/权重。 |
| B-00 Freeze Motion 技术选型与授权审计（2026-12-16） | 五份文档已生成于 `research/spatial/freeze-motion/`：`FREEZE_MOTION_TECHNICAL_RESEARCH.md`、`FREEZE_MOTION_LICENSE_MATRIX.md`、`FREEZE_MOTION_ARCHITECTURE.md`、`FREEZE_MOTION_BENCHMARK_PLAN.md`、`FREEZE_MOTION_B01_PROPOSAL.md`。已获用户批准进入 B-01（2026-12-16）。 |
| B-01 单帧深度估计原型（2026-12-16） | 已完成并验证（用户阶段结论：条件通过；默认 518，770 高质量实验，392 轻量实验）：独立原型 `prototypes/depth-estimation/`；模型 `depth-anything/Depth-Anything-V2-Small-hf`（revision `5426e4f0…`，SHA-256 已校验，Apache-2.0）；六样本 FP32 CUDA 运行（`outputs/b01-depth/b01_main_fp32_20261216/`），预热推理中位 31.3–49.5 ms、峰值 VRAM allocated 250.5–264.0 MB、进程 RAM 1.40–1.43 GB，六样本全部成功；392/518/770 尺度对照完成；验收测试 14/14 PASS（`outputs/b01-depth/test_results.txt`）；新增磁盘约 8.1 GB（预算内）。证据补充：`research/spatial/freeze-motion/B01_EVIDENCE_SUPPLEMENT.md`（六样本实际文件名/分辨率、环境、模型 revision/SHA/许可来源与官方值一致性、各尺寸输入 shape 与耗时显存、14 项测试名称、离线+CPU 验证）。报告：`research/spatial/freeze-motion/B01_DEPTH_ESTIMATION_REPORT.md`。未修改 ML-SHARP/正式 NRK，未上传素材，未提交 Git。 |
| B-02 深度细化与重投影验证（2026-12-16） | 已完成并验证：独立原型 `prototypes/depth-refinement/`（读取 B-01 深度，不修改 B-01 原始数据）；六样本 × R0–R5 细化（R1 bilinear、R2 bicubic、R3 self-guided、R4 joint bilateral、R5 median）+ R0/R3/R4 最小重投影（0/±1/±2/±4°，720p，统一 50° FOV 与 p1..p99→1/10..1/1 反深度假设）；14/14 自动化测试通过（`outputs/b02-depth-refinement/test_results.txt`）。结论：R3 边缘 Jaccard 最高（0.1643 vs R0 0.1420）、平滑区噪声最低，但 ±4° 重投影无覆盖 22.11% 与 R0 22.01% 基本一致；R4 更保守但同样未降低空洞/撕裂；当前相对深度 + 简化 z-buffer 不能支持稳定小幅视差，暂不建议进入完整 B-04，人物 matte 建议另行立项评估。报告：`research/spatial/freeze-motion/B02_DEPTH_REFINEMENT_REPORT.md`、`B02_REPROJECTION_REPORT.md`；数据/截图：`outputs/b02-depth-refinement/` 与 research 目录下 `B02_*` 文件；本轮新增约 0.68 GB（预算 3 GiB 内）。未修改 ML-SHARP/正式 NRK，未上传私人素材，未下载新模型，未提交 Git。 |
| B-02.5 重投影验证（2026-12-16） | 已完成并验证：独立原型 `prototypes/reprojection-benchmark/`（只读 B-01/B-02 深度，不改原件）；相机几何审计确认 B-02 实现一致、无确定公式错误，06 anchor 在 Z_far=10 饱和导致 ±4° 大位移/边界外露；合成 S0–S7（P0–P4）+ 真实六样本 360p/720p（R0 + R3/R4 于 ±2°/±4°）+ 运动带 0.5–6% 完成；13/13 测试 PASS（`research/spatial/freeze-motion/B025_TEST_RESULTS.json`）。结论：P0 点采样孔明显；P1 最平衡；P2 覆盖最满但更软/错误覆盖更高；P3 遮挡最保守但遗漏更多；P4 与 P1 几乎等价；R3/R4 改善仅约 0.16–0.48pp；当前相对深度仅在约 0.5%–2% 基线支持下限很小视差，不支持稳定视差/不建议直接进入完整 B-04。报告：`research/spatial/freeze-motion/B025_REPROJECTION_BENCHMARK.md`、`B025_CAMERA_GEOMETRY_AUDIT.md`；输出 `outputs/b025-reprojection/`（约 132.7 MB，预算 3 GiB 内）；`B01_EVIDENCE_SUPPLEMENT.md` 已补齐 B-01 证据 11 项。未修改 ML-SHARP/正式 NRK，未上传私人素材，未下载新模型，未提交 Git。 |
| B-02.6 自适应虚拟摄影机与深度标定（2026-12-16） | 已完成并验证：独立原型 `prototypes/adaptive-camera/`；锚点 A0–A4 / 映射 D0–D4 在 06/10/09 的审计、六样本自适应 vs 固定角度、0.25%–3% 目标视差扫描、P1 vs P3、1.00–1.10× 固定裁切安全区、06/10 的 518/770、06/10/19 的 13 帧连续视角全部完成；14/14 测试 PASS（`research/spatial/freeze-motion/B026_TEST_RESULTS.json`）。主方案 **S2 = A1（中心 50% 深度中位）+ D3_LOG（P2/P98 对数压缩）+ P1 Bilinear Splatting**；自适应 1% 六样本总无覆盖最大 0.238%、内部最大 0.197%，固定 ±4° S2 总无覆盖 15.06%–17.41%/实际视差 44.3%；1.05× 固定居中裁切把边界外露 0.281%→0.018% 但不修内部洞（0.129%→0.119%）；默认 518、770 仅实验；13 帧序列平均总无覆盖 0.09%–0.18%、锚点漂移 0。结论：小幅视差在约 0.5%–2% 目标范围（推荐 1%）+ 可选 1.05× 安全裁切下可行；**本轮不进入完整 B-04，不宣称完整渲染质量**。报告：`research/spatial/freeze-motion/B026_ADAPTIVE_CAMERA_REPORT.md`、`B026_DEPTH_MAPPING_REPORT.md`；汇总 `B026_CAMERA_BENCHMARK.csv` 等；图件（含私人内容）在 `outputs/b026-adaptive-camera/figures/`；输出 `outputs/b026-adaptive-camera/b026_main_20261216/`（约 28.4 MB 含图件）；未修改 ML-SHARP/正式 NRK，未上传私人素材，未下载新模型，未提交 Git。 |
| B-03A 首版 Freeze Motion 可观看原型（2026-12-16） | 已完成并验证（待用户观看验收）：独立原型 `prototypes/freeze-motion-preview/`；固定 B-02.6 的 S2（A1 + D3_LOG + P1）、720p 深度平面、1.05× 固定居中裁切；围绕锚点按 `θ(t)=−θmax·cos(πt)` 做小幅相机摆动（目标可见视差 0.5%/1.0%/1.5%/2.0%），生成 15 条 3 s / 30 fps / H.264 yuv420p BT.709 / 无音轨 MP4（10/19/06 各 4 档，02/09/20 各 1 条 1.0%），并生成离线 viewer、中心精确 0° 参考图、诊断图、关键帧与接触表；**17/17 自动化测试 PASS**（`research/spatial/freeze-motion/B03A_TEST_RESULTS.json`）。实测可见视差 0.5247–0.5261% / 1.0493–1.0523% / 1.5768–1.5870% / 2.0988–2.1081%，θmax 0.0349–0.2760°；中心参考 MAE ≤0.00058、PSNR ≥38.48 dB、锚点漂移 0 px；裁切后最大无覆盖 0.415%（06_M4，internal 0.387%）；单条端到端 29.0–48.4 s（CPU 渲染 214.7–349.2 ms/帧），15 条共 5.35 MB，进程峰值内存 860–1048 MB（首轮峰值内存测量 bug 已修复并全量重跑；首轮保留于 `outputs/b03a-freeze-motion_run1/`）。已知 P1 在 θ 过零（帧 44→45）的离散尖峰（最高约邻帧中位数的 10.2×）未修复，已记录在报告 §5.3；未引入新依赖/模型，未上传素材，未提交 Git，未进入 B-03B/B-04/B-05。报告：`research/spatial/freeze-motion/B03A_FREEZE_MOTION_REPORT.md`、`B03A_VISUAL_REVIEW_CHECKLIST.md`、`B03A_GIT_STATUS.md`；输出 `outputs/b03a-freeze-motion/`（约 159.92 MB）。首批观看：`videos/10_M2_010.mp4`、`10_M4_020.mp4`、`19_M2_010.mp4`、`06_M2_010.mp4`。 |

## 进行中（P0）

| 任务 | 状态 |
|---|---|
| RL-P0-03 SHARP / ML-Sharp-QNN 专项审计 | `PROPOSED`（未开始） |
| RL-P0-04a/b/c 其余候选开源项目审计 | `PROPOSED`（未开始） |
| RL-P0-05 许可证矩阵 | `PROPOSED`（未开始） |
| RL-P0-06 架构选项 | `PROPOSED`（未开始） |
| RL-P0-07 项目状态基线 | `PROPOSED`（未开始） |

## 关键阻塞

- Live Analyzer（P1）：`BLOCKED` —— 等待用户提供 20–30 张真实 Live Photo 样本副本（含失败案例）及存放位置/保留策略。
- ML-SHARP 真机任务（RL-S1-07/08/09/10）：`BLOCKED` —— 当前 `adb devices` 无设备连接。
- A-01 的 06_architecture_blue_sky 样本：`INSUFFICIENT` —— 本地缺失 QNN 1,179,648 顶点全量 PLY（设备离线；旧 589,824 顶点带 PLY 优化，不能同规格对照）。
- ML-SHARP release 签名（RL-S1-06）：`BLOCKED` —— `E:\NRKDev\android-user\debug.keystore` 存在性未确认（检查被环境文件安全规则拦截，未绕过）。
- 依赖安装与模型下载：需逐项用户批准；B-01 已按工单批准安装隔离 venv 依赖并下载 Depth Anything V2 Small（约 99 MB）；当前不再新增安装/下载。
- B-02 / B-02.5 / B-02.6 / B-03A 已完成（2026-12-16）：B-03A 待用户观看四条优先视频并审阅报告；不自动进入 B-03B、B-04、B-05 或人物 matte 开发；后续工单未批准前不启动新编码/模型/下载。
- 模型来源与许可（2026-12-16）：本地 QNN DLC 与 manifest 一致，但其上游转换链（是否由官方 `sharp_2572gikvuh.pt` 经 `build_rest_pipeline.py` 生成、校准集/版本）未核实；QNN SDK 2.48.0 许可全文未审阅；QNN 编译 context `.bin` 哈希本地不可得。按补充说明保守处理，补证前不启动新的 QNN 模型运行/量化/编译。

## 已实测基线（来自 ML-SHARP，`VERIFIED`）

- Android QNN 离线单帧推理（OPPO Find X9 Ultra / PMA110）：5 轮端到端 12.898–17.264 s，中位 14.042 s。
- 输出：旧默认（PLY 优化开）固定 589,824 顶点、33,030,941 B；2026-12-15 关闭默认 PLY 优化后为 1,179,648 顶点、66,061,086 B（10/02/06 已验证）。
- 大图短板：46.2 MB 图 Decode 4502 ms。
- App 内预览：已切换 SuperSplat Viewer 1.11.0（1.18M 顶点真机可打开）；旧自研 WebGL2 预览 589k 时 60–90 fps。
- Windows CUDA 参考：`p0-a.ply` 1,179,648 顶点、66,061,086 B。

## 12 月 16 日原定下一步

0. B-03A 已完成并交付：请先观看四条优先视频 `E:\NRK-Research-Lab\outputs\b03a-freeze-motion\videos\{10_M2_010,10_M4_020,19_M2_010,06_M2_010}.mp4`，并按 `research/spatial/freeze-motion/B03A_VISUAL_REVIEW_CHECKLIST.md` 反馈；报告 `research/spatial/freeze-motion/B03A_FREEZE_MOTION_REPORT.md`；原型 `prototypes/freeze-motion-preview/`；测试 17/17 PASS；离线 viewer `outputs/b03a-freeze-motion/viewer.html`。B-02.6 已完成并交付（报告 `research/spatial/freeze-motion/B026_ADAPTIVE_CAMERA_REPORT.md`、`B026_DEPTH_MAPPING_REPORT.md`；原型 `prototypes/adaptive-camera/`；测试 14/14 PASS；输出 `outputs/b026-adaptive-camera/` 含图件；参数/汇总 `B026_PARAMETERS.json`、`B026_CAMERA_BENCHMARK.csv`）。本轮停止，不自动进入 B-03B/B-04/B-05，不新增模型/依赖或上传私人素材。
1. 按 2026-12-16 补充说明：A-01 报告补充已提交；不重跑模型、不扩大范围；在 QNN DLC 上游转换链与 QNN SDK 许可边界补齐前，暂停新的 QNN 模型运行/量化/编译及任何对外上传，等待下一阶段指令。补跑 06 的 QNN 全量 PLY 也须待许可/来源确认后再执行（由用户决定）。
2. 用户审阅 A-01 报告与 V1.1 执行基线；设备重新连接后补跑 06 的 QNN 全量 PLY（关闭默认 PLY 优化）并完成同规格对照。
3. 按 V1.1 不并行展开多个功能；A-01 已阶段结项，后续工单由用户确认后启动。
4. 用户提供 Live 样本，解锁 P1。
5. 在获批前提下，继续 ML-SHARP 无需真机的待办。

## 12 月 16 日待确认项

- B-02 / B-02.5 / B-02.6 报告与证据审阅结论；是否批准后续 B-03/B-04，是否另立人物 matte 工单，以及重投影方案是否需要进一步小范围验证。
- B-03A 四条优先视频的观感验收：1.0% 是否足够自然、1.5% 是否更合适、2.0% 首个失效模式；θ 过零尖峰是否需在下一阶段处理；是否继续人物 matte/背景补全/完整渲染方向。
- Live 样本是否可提供、存放位置与保留期限。
- 是否先做 ML-SHARP S1 无设备待办（如 RL-S1-01）。
- 依赖安装与模型下载的审批方式。
- 手机何时连接。
