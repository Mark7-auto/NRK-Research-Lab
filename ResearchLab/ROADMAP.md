# NRK Research Lab 阶段计划表

> 2026-12-17：本表保留 V0.7 原始规划。空间项目当前进度与下一个 APK 的候选验收点见 [项目入口](docs/SPATIAL_PROJECT.md)。

- 文档版本：V0.7（2026-12-16 B-03A 后更新）
- 创建日期：2026-12-15
- 状态：`PROPOSED`（待用户审阅批准）
- 依据：`docs/charter/NRK_Research_Lab_项目章程与技术预研路线_V1.0.md`（2026-12-07）；`docs/charter/NRK_Research_Lab_未来规划与执行基线_V1.1.md`（2026-12-15）
- 说明：阶段先后顺序为建议顺序，不构成固定日期承诺。表中“粗估（人日）”是按单人开发的粗略估算，仅用于排期讨论，不是承诺或报价。2026-12-16 实际进展、B-00 结论与 B-01/B-02/B-02.5/B-02.6 原型结果以 `STATUS.md`、`research/spatial/freeze-motion/` 下文档及 `B01_DEPTH_ESTIMATION_REPORT.md`、`B02_DEPTH_REFINEMENT_REPORT.md`、`B02_REPROJECTION_REPORT.md`、`B025_REPROJECTION_BENCHMARK.md`、`B025_CAMERA_GEOMETRY_AUDIT.md`、`B026_ADAPTIVE_CAMERA_REPORT.md`、`B026_DEPTH_MAPPING_REPORT.md`、`B03A_FREEZE_MOTION_REPORT.md` 为准。

## 0. 状态标签

| 标签 | 含义 |
|---|---|
| `CONFIRMED` | 用户已经确认的产品原则或决定 |
| `VERIFIED` | 已实际运行并有证据 |
| `DOC-VERIFIED` | 官方文档明确说明，但尚未本地运行 |
| `HYPOTHESIS` | 合理假设，待验证 |
| `PROPOSED` | 建议方案，尚未批准/实施 |
| `BLOCKED` | 存在明确阻塞条件 |
| `REJECTED` | 评估后不采用 |
| `DEFERRED` | 暂缓 |
| `UNKNOWN` | 信息不足 |

## 1. 阶段总览

| 阶段 | 名称 | 目标 | 核心交付 | 通过门槛/验收要点 | 前置依赖 | 当前状态 |
|---|---|---|---|---|---|---|
| P0 | 项目建立与资料审计 | 建立独立工作区和可信技术清单 | 独立仓库、`OPEN_SOURCE_AUDIT.md`、`LICENSE_MATRIX.md`、`ARCHITECTURE_OPTIONS.md`、`PROJECT_STATUS.md` | 关键结论有上游来源；代码/权重/数据/依赖授权分开记录；维护状态与硬件支持有记录；无未经批准的大型下载和安装 | 仓库位置已确认 | 进行中（仓库与基础文档已建立，审计未开始） |
| P1 | Live Analyzer 设计与轻量原型 | 量化普通 Live 图的有效视差与可用性 | 独立分析器、20–30 个样本报告、指标定义与限制、失败案例、JSON 与可视化 | 原始文件只读；能区分旋转与平移；不确定时标记 `uncertain`；可重复运行；不上传素材 | 用户提供 20–30 张 Live 图样本；依赖经审计批准 | `BLOCKED`（等待样本与批准） |
| P2 | 单帧与多帧重建对照实验 | 证明多帧是否有增益 | 对照实验报告、可复现脚本、输出与截图、推荐方案 | 有失败案例；不把主观评价当几何真值；结果注明硬件与模型版本；确认多帧有稳定增益才继续 | P1 结论；模型选型与许可审计 | `PROPOSED` |
| P3 | Local Worker 通信原型 | 验证网页与本机服务能安全通信 | Worker 原型、最小网页测试页、API 文档、安全与浏览器测试报告 | 不依赖开发者电脑；不开放公网监听；未授权来源不能提交任务；关闭 Worker 不影响 NRK 基础网页功能；失败/取消不崩溃 | P0 架构选项；P2 单帧引擎（可先用简单图像任务） | `PROPOSED` |
| P4 | 模型管理与通用计算模块 | Worker 可管理多个独立 AI 模型 | Model Manager 原型、模型目录规范、任务状态机、资源管理测试 | 模型可独立安装/更新/回滚；更新 Worker 不清空用户模型；不静默下载 GB 级模型 | P3 | `PROPOSED` |
| P5 | Imaging Research 模块扩展 | 验证 Worker 对其他摄影功能的复用价值 | 各子方向独立立项与实验报告 | 每项单独立项、单独实验、单独审计；不因 Worker 存在默认全部实现 | P4 或与 P3/P4 并行（按子方向批准） | `DEFERRED`（按需立项） |
| P6 | 跨设备协同与成果集成评估 | 研究手机、网页、电脑之间的任务协同并形成集成建议 | 局域网发现、配对、加密传输、任务恢复、结果回传、手机预览、安全与断线测试、集成建议 | 认证/授权/加密/撤销完整；不把本机 API 直接暴露到局域网；安全与断线测试通过 | P3、P4、P5 | `PROPOSED` |

## 2. P0 项目建立与资料审计（细化）

审计口径（每个候选项目）：官方仓库与文档、当前维护状态、最近提交与 Release、代码许可证、模型权重许可证、数据集许可证、第三方依赖许可证、预编译二进制/安装包条款、商业使用条件、再分发与修改义务、Windows 与目标 GPU 支持、安装与运行复杂度、真实可复现的功能、对 NRK 的具体价值。禁止仅凭项目简介宣称已支持商用或目标硬件；外部信息须标注来源与日期。

| 任务ID | 任务 | 交付物 | 验收要点/备注 | 依赖 | 粗估（人日） | 状态 |
|---|---|---|---|---|---|---|
| RL-P0-01 | 建立独立仓库与基础文档 | `E:\NRK-Research-Lab`、`README.md`、`ROADMAP.md`、`STATUS.md`、`.gitignore` | 与 NRK 正式项目隔离；不创建大量空模块 | — | 0.5 | 进行中 |
| RL-P0-02 | 章程存档与版本登记 | `docs/charter/` 原文 | 保留章程 V1.0 原文与日期 | — | 0.1 | 进行中 |
| RL-P0-03 | SHARP / ML-Sharp-QNN 专项审计 | `third-party/project-audits/sharp-audit.md` 等 | 代码/权重/数据集/依赖/二进制条款分列；维护状态与硬件支持；区分已实测与文档声明；已知：Android 移植 GPL-3.0，Apple 权重限非商业研究/学术 | — | 1 | `PROPOSED` |
| RL-P0-04a | 空间重建类候选审计：Brush、Splat Local、OOOSplat、COLMAP/GLOMAP、VGGT、DepthSplat、gsplat、OpenSplat | `OPEN_SOURCE_AUDIT.md`（可拆分） | 逐项按审计口径；未知标 `UNKNOWN` | — | 3 | `PROPOSED` |
| RL-P0-04b | 深度与查看器类：Depth Anything V2、SuperSplat Viewer、Spark、Three.js 高斯方案 | `OPEN_SOURCE_AUDIT.md` | 重点：WebGPU/WebGL 与移动浏览器内存、模型压缩、触控交互 | — | 1.5 | `PROPOSED` |
| RL-P0-04c | Worker 与模型管理类：ComfyUI、Immich、Ollama、Stability Matrix、LocalSend | `OPEN_SOURCE_AUDIT.md` | 只借鉴对应设计；GPL/AGPL 许可义务专项评估 | — | 1.5 | `PROPOSED` |
| RL-P0-05 | 许可证矩阵 | `LICENSE_MATRIX.md` | 代码/权重/数据/依赖分别列；含商用条件与再分发义务；关键结论附上游来源 | RL-P0-03、04 | 1 | `PROPOSED` |
| RL-P0-06 | 架构选项 | `ARCHITECTURE_OPTIONS.md` | 2–3 个 Worker/引擎架构候选，含取舍与推荐 | RL-P0-03~05 | 1 | `PROPOSED` |
| RL-P0-07 | 项目状态基线与待确认事项 | `PROJECT_STATUS.md`（或更新 `STATUS.md`） | 覆盖章程交付清单；明确区分已实测/文档确认/推测/待验证 | — | 0.5 | `PROPOSED` |

P0 小计（不含等待审批）：约 10 人日，可按批次分批交付。

### 2.1 2026-12-16 实际进展登记（A-01 / B-00）

- **A-01（Windows FP32 与 Android QNN 质量对照）**：阶段已结项。已完成主报告、补充来源与许可记录；未核实/待补事项：06 的 QNN 全量 PLY 缺失（`INSUFFICIENT`）、QNN DLC 上游转换链与 QNN SDK 2.48.0 许可全文未核实、部分第三方依赖许可未核实、QNN context `.bin` 哈希本地不可得。证据与结论以 `F:\ML-SHARP\outputs\quality-compare\QUALITY_COMPARISON_REPORT.md` 与 `STATUS.md` 为准；A-01 阶段未重跑模型、未改代码/权重。
- **B-00（Freeze Motion 技术选型与授权审计）**：已完成五份文档（`research/spatial/freeze-motion/FREEZE_MOTION_TECHNICAL_RESEARCH.md`、`FREEZE_MOTION_LICENSE_MATRIX.md`、`FREEZE_MOTION_ARCHITECTURE.md`、`FREEZE_MOTION_BENCHMARK_PLAN.md`、`FREEZE_MOTION_B01_PROPOSAL.md`）；用户已批准进入 B-01（2026-12-16）。结论摘要：首选自研单帧 2.5D 路线；深度首选 Depth Anything V2 Small（Apache-2.0）；人像 matte 首期候选 MODNet（Apache-2.0），通用备选 BiRefNet（MIT，数据条款待复核）；没有同时满足授权清晰、8GB 可跑、单图输入的成熟 3DGS 单帧替代。
- **B-01（单帧深度估计原型）**：已完成并验收（条件通过）。原型 `prototypes/depth-estimation/`；Depth Anything V2 Small FP32 CUDA 六样本运行成功，预热推理中位 31.3–49.5 ms，峰值 VRAM allocated 250.5–264.0 MB，进程 RAM 1.40–1.43 GB；392/518/770 尺度对照与 14/14 验收测试通过；新增磁盘约 8.1 GB（预算 10 GiB 内）；未修改正式项目/ML-SHARP，未上传素材。用户阶段决定：518 默认、770 高质量实验、392 轻量实验；暂不引入独立人物 Matte，不引入新深度模型。报告 `research/spatial/freeze-motion/B01_DEPTH_ESTIMATION_REPORT.md`，证据补充 `B01_EVIDENCE_SUPPLEMENT.md`，测试记录 `outputs/b01-depth/test_results.txt`。
- **B-02（深度细化与重投影验证）**：已完成，等待用户审阅。独立原型 `prototypes/depth-refinement/`；六样本 × R0–R5 细化 + R0/R3/R4 最小重投影（0/±1/±2/±4°，720p）；自动化测试 14/14 PASS。结论：传统细化未显著改善重投影空洞/撕裂（R3 ±4° 无覆盖 22.11% vs R0 22.01%；R0/R3/R4 差异多在 0.2pp 内），当前相对深度 + 简化 z-buffer 不支持稳定小幅视差，暂不建议直接进入完整 B-04；R3 可保留为实验首选，R4 为保守对照，人物 matte 建议另行评估。报告 `research/spatial/freeze-motion/B02_DEPTH_REFINEMENT_REPORT.md`、`B02_REPROJECTION_REPORT.md`；输出 `outputs/b02-depth-refinement/`（本轮约 0.68 GB，预算 3 GiB 内）；未修改 ML-SHARP/正式项目，未上传私人素材，未下载新模型。
- **B-02.5（Reprojection Validation，2026-12-16）**：已完成并等待审阅。相机几何审计确认 B-02 实现一致、无确定公式错误；06 anchor 在 720p 下饱和至 Z_far=10 造成 ±4° 大位移/边界外露。合成 S0–S7 与真实六样本 360p/720p、运动带 0.5–6%、R0/R3/R4 对照完成（13/13 测试 PASS，输出 `outputs/b025-reprojection/` 约 132.7 MB）。结论：P0 点采样孔明显；P1 最平衡；P2 覆盖最满但更软/错误覆盖更高；P3 遮挡最保守但遗漏更多；P4 与 P1 几乎等价；R3/R4 改善仅约 0.16–0.48pp；当前相对深度 + 简化 z-buffer 仅在约 0.5%–2% 基线支持下限很小视差，不支持稳定视差，不建议直接进入完整 B-04。报告 `research/spatial/freeze-motion/B025_REPROJECTION_BENCHMARK.md`、`B025_CAMERA_GEOMETRY_AUDIT.md`；B-01 证据补充 `B01_EVIDENCE_SUPPLEMENT.md` 已补齐。
- **B-02.6（自适应虚拟摄影机与深度标定，2026-12-16）**：已完成并等待审阅。独立原型 `prototypes/adaptive-camera/`；A0–A4 / D0–D4 审计（06/10/09）与六样本阶段结果：主方案 **S2 = A1（中心 50% 深度中位）+ D3_LOG（P2/P98 对数压缩）+ P1 Bilinear Splatting**；自适应目标视差（0.25%–3%）下 1% 六样本总无覆盖最大 0.238%、内部最大 0.197%，固定 ±4° S2 总无覆盖 15.06%–17.41%（实际相对视差 44.3%）；1.05× 固定居中裁切仅减少边界外露（0.281%→0.018%），内部无覆盖基本不变（0.129%→0.119%）；518 默认、770 仅实验；06/10/19 的 13 帧序列平均总无覆盖 0.09%–0.18%、锚点漂移 0；14/14 测试 PASS。结论：约 0.5%–2% 目标视差（推荐 1%）+ 可选 1.05× 安全裁切可在有限范围支持小幅视差；**本轮不进入完整 B-04、不宣称完整渲染质量**。报告 `research/spatial/freeze-motion/B026_ADAPTIVE_CAMERA_REPORT.md`、`B026_DEPTH_MAPPING_REPORT.md`；参数/汇总 `B026_PARAMETERS.json`、`B026_CAMERA_BENCHMARK.csv`、`B026_ANCHOR_COMPARISON.csv`、`B026_MAPPING_COMPARISON.csv`；测试 `B026_TEST_RESULTS.json/.txt`；输出与图件（含私人内容）`outputs/b026-adaptive-camera/`（约 28.4 MB）；B-02.5 口径补证 `B025_EVIDENCE_SUPPLEMENT.md`，B-01 证据 `B01_EVIDENCE_SUPPLEMENT.md`。
- **B-03A（首版 Freeze Motion 可观看原型，2026-12-16）**：已完成并等待用户观看验收。独立原型 `prototypes/freeze-motion-preview/`（固定 B-02.6 的 S2 = A1 + D3_LOG + P1；720p 深度平面；1.05× 固定居中裁切——不是安全区自动推导）；15 条 3 s / 30 fps / H.264 yuv420p BT.709 / 无音轨 MP4（10/19/06 × 0.5%/1%/1.5%/2% + 02/09/20 × 1%），离线 viewer、中心 0° 参考、诊断图、关键帧、接触表；**17/17 测试 PASS**。实测可见视差 0.5247–0.5261% / 1.0493–1.0523% / 1.5768–1.5870% / 2.0988–2.1081%；中心参考 PSNR≥38.48 dB、锚点漂移 0 px；裁切后最大无覆盖 0.415%；单条 29.0–48.4 s（CPU 渲染 214.7–349.2 ms/帧），15 条 5.35 MB，进程峰值内存 860–1048 MB；首轮保留于 `outputs/b03a-freeze-motion_run1/`。已知 P1 在 θ 过零的帧 44→45 离散尖峰（最高约邻帧中位数的 10.2×）未修复，报告 §5.3 记录；不是模型能力证明、不是自由运镜、无音频/补洞/人物 matte/完整 B-04，未修改 ML-SHARP 或正式 NRK，未新增模型/依赖，未上传素材，未提交 Git。报告 `research/spatial/freeze-motion/B03A_FREEZE_MOTION_REPORT.md`、`B03A_VISUAL_REVIEW_CHECKLIST.md`、`B03A_GIT_STATUS.md`；输出 `outputs/b03a-freeze-motion/`（约 159.9 MB）。
- **B-03A 之后门禁**：B-02、B-02.5、B-02.6、B-03A 均已完成并停止；**不自动进入 B-03B、B-04、B-05 或人物 matte 开发**，后续方向与范围由用户审阅报告/观看四条优先视频后决定；不新增模型/依赖，不把相对深度当作几何真值，不把无覆盖比例等同于深度误差；输出与图件中的私人内容仅本地保存、不得提交 Git 或上传第三方平台。
- 本文件原有 RL-P0 任务表仍为初始计划；与 B-00 重叠的审计内容已由上述文档部分覆盖，实际状态以 `STATUS.md` 及各研究文档为准，未改动其他阶段条目。

## 3. P1 Live Analyzer 设计与轻量原型（细化）

约束：先做设计与依赖审计；依赖（FFmpeg/FFprobe、ExifTool、OpenCV 等候选）经审计批准后再安装；不下载大型模型；样本只读副本、匿名编号；不把未经验证的阈值包装成精确结论。

| 任务ID | 任务 | 交付物 | 验收要点/备注 | 依赖 | 粗估（人日） | 状态 |
|---|---|---|---|---|---|---|
| RL-P1-01 | 样本设计与收集 | 样本登记表（匿名编号、场景类别、设备、拍摄方式、主体距离、是否失败案例） | 20–30 张真实 Live 图，覆盖近距静物/室内/人像/街拍/建筑/远景/明显横移/原地转动/基本固定/动态物体；另备普通视频与静态照片对照 | 用户提供样本副本 | 0.5（不含用户收集时间） | `BLOCKED` |
| RL-P1-02 | 容器与格式识别方案 | 《Live 文件结构识别》研究报告 | Apple/Android/OPPO/vivo 不假设结构相同；先识别容器、主图、视频轨、元数据 | — | 1 | `PROPOSED` |
| RL-P1-03 | 依赖审计与安装方案 | 依赖清单（版本、许可、体积、离线完整性、是否需要安装） | 未经批准不安装；优先轻量依赖 | — | 0.5–1 | `PROPOSED` |
| RL-P1-04 | 主图、视频与元数据提取 | 只读提取脚本 + 说明 | 原始文件字节不变（哈希校验）；可重复运行 | RL-P1-02/03 | 1 | `PROPOSED` |
| RL-P1-05 | 视频基础信息与帧抽取 | 解析结果（容器、编码、分辨率、时长、fps、码率）与帧列表 | 解析失败要有明确原因 | RL-P1-04 | 0.5 | `PROPOSED` |
| RL-P1-06 | 清晰度与重复度 | 模糊程度、清晰帧比例、帧间相似度、候选关键帧初筛 | 指标定义写入文档 | RL-P1-05 | 1 | `PROPOSED` |
| RL-P1-07 | 相机旋转与平移分离 | 旋转量、平移方向与相对幅度、轨迹可视化；置信度 | 无可靠尺度时只输出相对运动指标，不伪造厘米级位移；区分原地旋转与真实平移 | RL-P1-05 | 1.5 | `PROPOSED` |
| RL-P1-08 | 视差与深度层次 | 全局/局部视差、近景/远景视差差异、置信度 | 明确不可估计的情况 | RL-P1-07 | 1.5 | `PROPOSED` |
| RL-P1-09 | 动态区域检测 | 人物/车辆等动态区域比例 | 用于避免动态污染判定；方法可替换 | RL-P1-05 | 1 | `PROPOSED` |
| RL-P1-10 | 颜色与曝光一致性 | 主图与视频帧的曝光/色彩差异指标 | 说明测量口径 | RL-P1-04 | 0.5 | `PROPOSED` |
| RL-P1-11 | 关键帧选择与有效视角计数 | 候选关键帧数量、分布、有效视角数 | 去重与多样性兼顾 | RL-P1-06/07 | 0.5 | `PROPOSED` |
| RL-P1-12 | 可信度与降级判定 | `recommended_mode`（`single_frame` / `live_enhanced` / `multi_view` / `uncertain`）、`confidence`、`warnings`；`uncertain` 条件清单 | 阈值由实验确定；不确定时明确标记，不强行推荐 | RL-P1-07~11 | 1 | `PROPOSED` |
| RL-P1-13 | 输出与可视化 | 每样本 JSON 报告、关键帧缩略图、运动轨迹可视化、结论摘要、可重复运行 CLI | JSON 结构参考章程 8.6；字段可扩展但需版本记录 | RL-P1-04~12 | 1 | `PROPOSED` |
| RL-P1-14 | 样本报告与指标定义 | 20–30 个样本报告、指标定义与限制、失败案例 | 不上传用户素材；失败案例必须保留 | RL-P1-01~13 | 2 | `PROPOSED` |

P1 小计：约 13–15 人日（不含用户收集样本的时间）。

## 4. P2 单帧与多帧重建对照实验（细化）

门禁：只有代表性样本中能稳定带来可观察质量增益且计算成本可接受时，才建议继续多帧路线（章程 9.4）。新模型必须先通过 P0 审计、获批准后才下载。

| 任务ID | 实验组/任务 | 输入 | 交付/验收要点 | 依赖 | 粗估（人日） | 状态 |
|---|---|---|---|---|---|---|
| RL-P2-01 | 实验协议与输入登记 | — | 统一输入/参数/硬件记录模板；失败案例保留；不报告虚假精确误差 | P1 | 1 | `PROPOSED` |
| RL-P2-02 | A 组：单帧基线 | 高分辨率主图 | 复用 ML-SHARP 既有数据并按本协议复测：Android QNN 5 轮中位 14.042 s、输出 589,824 顶点/33,030,941 B；Windows CUDA 参考 p0-a.ply 1,179,648 顶点/66,061,086 B；标注模型版本与许可（仅研究） | RL-P2-01 | 2 | `PROPOSED` |
| RL-P2-03 | B 组：单帧 + 单目深度先验 | 主图 + 深度先验 | 量化深度先验带来的变化；模型候选 Depth Anything V2 等先审计 | RL-P0、RL-P2-01 | 2–4 | `PROPOSED` |
| RL-P2-04 | C 组：主图 + 2–4 关键帧 | 主图 + 少量关键帧 | 与 A 组对比是否有增益；引擎候选举例：Brush、Splat Local 等（待审计） | RL-P1、RL-P2-02 | 3–5 | `PROPOSED` |
| RL-P2-05 | D 组：主图 + 8–16 候选帧 | 主图 + 更多帧 | 继续增加帧数是否继续改善 | RL-P2-04 | 2–4 | `PROPOSED` |
| RL-P2-06 | E 组：完整多视角素材上限 | 有足够基线的多视角素材 | 给出多视角上限参照 | 需素材；审计通过 | 2–4 | `PROPOSED` |
| RL-P2-07 | 质量与资源对比、门禁结论 | 全组结果 | 评价维度：几何结构稳定性、近远景相对位置、轮廓漂浮/破碎、遮挡关系、纹理细节、新视角拉伸伪影、颜色一致性、耗时、峰值 RAM/VRAM、输出大小、硬件可复现性；给出“继续/降级/转向 S1 或专用采集”的结论 | RL-P2-01~06 | 2 | `PROPOSED` |

P2 小计：约 14–22 人日（模型未定，估算仅覆盖接入与实验执行）。

## 5. P3 Local Worker 通信原型（细化）

安全硬约束：默认只监听 `127.0.0.1`；不默认对公网/局域网开放；只允许明确授权的 NRK 来源；配对 + 短期会话令牌；校验 Origin/Host；防范 DNS rebinding、CSRF、恶意网页滥用；不提供任意命令执行或任意路径文件读取；输入由用户明确选择；输出路径受控；支持断开配对、撤销授权、关闭服务。

| 任务ID | 任务 | 交付物 | 验收要点/备注 | 依赖 | 粗估（人日） | 状态 |
|---|---|---|---|---|---|---|
| RL-P3-01 | Worker 骨架与启动/退出 | `prototypes/local-worker/` 可运行原型 | 默认绑定回环；显式启动/停止；异常退出可恢复 | RL-P0-06 | 2 | `PROPOSED` |
| RL-P3-02 | 核心 API | `GET /health`、`GET /capabilities`、`GET /models`（可先返回空/占位）、`POST /jobs`、`GET /jobs/{id}`、`POST /jobs/{id}/cancel`、`GET /jobs/{id}/result`、`WS /events` | 接口草案，行为写入 API 文档；明确错误码与超时 | RL-P3-01 | 2 | `PROPOSED` |
| RL-P3-03 | 任务队列与状态机 | 状态机实现与测试 | 状态：`queued` → `running` → `succeeded` / `failed` / `canceled`（含 `canceling`）；失败/取消不崩溃 | RL-P3-02 | 1.5 | `PROPOSED` |
| RL-P3-04 | 引擎适配（首个简单任务） | 一个简单图像任务（例如空间单帧引擎调用现有 Windows `sharp.exe`，或更简单的图像操作；需先通过许可确认） | 文件传输、输出路径、超时、资源释放明确 | RL-P3-03；许可确认 | 2 | `PROPOSED` |
| RL-P3-05 | 配对与来源校验 | 配对流程、短期会话令牌、Origin/Host 白名单、撤销授权 | 未授权来源无法提交任务；令牌不过期不过度持久化；不记录敏感路径 | RL-P3-02 | 2 | `PROPOSED` |
| RL-P3-06 | 浏览器兼容性测试 | Chrome / Edge 最小测试页 + 兼容性报告 | 验证公网 HTTPS 网页访问本机 HTTP/WS 的限制；关注本地网络访问权限、CORS、Host 校验；不能假设配置 CORS 即可 | RL-P3-02 | 1.5 | `PROPOSED` |
| RL-P3-07 | 失败/取消/断线/崩溃测试 | 测试记录 | Worker 关闭后基础网页不受影响；资源可回收 | RL-P3-03~06 | 1 | `PROPOSED` |
| RL-P3-08 | API 文档与安全报告 | `docs/architecture/worker-api.md`、安全与浏览器测试报告 | 明确本轮不开放公网监听 | RL-P3-01~07 | 1 | `PROPOSED` |

P3 小计：约 13 人日。

## 6. P4 模型管理与通用计算模块（细化）

| 任务ID | 任务 | 交付物 | 验收要点 | 依赖 | 粗估（人日） | 状态 |
|---|---|---|---|---|---|---|
| RL-P4-01 | 模型目录规范与清单 | 模型目录规范、`models/MODEL_INDEX.md`（模型/版本/来源/哈希/代码许可/权重许可/大小/硬件要求/状态） | 按需下载；每条记录可追溯 | P0、P3 | 1 | `PROPOSED` |
| RL-P4-02 | 哈希校验与下载/安装 | Model Manager 下载/校验/安装 | 验证来源与哈希；不在未经确认时自动下载数 GB 模型 | RL-P4-01 | 2 | `PROPOSED` |
| RL-P4-03 | 卸载、更新与回滚 | 模型生命周期命令与测试 | 更新 Worker 不清空用户模型；可查看占用空间并卸载；可回滚 | RL-P4-02 | 2 | `PROPOSED` |
| RL-P4-04 | 环境隔离与硬件能力检测 | 硬件检测与隔离方案 | CPU/GPU/显存/内存/驱动/运行时版本可读；敏感信息不外泄 | P3 | 2 | `PROPOSED` |
| RL-P4-05 | 资源调度与模型加载/释放 | 任务队列 + 资源记录 | 记录峰值 RAM/VRAM；任务结束释放资源 | RL-P3-03 | 2 | `PROPOSED` |
| RL-P4-06 | 安装/更新/回滚/资源管理测试 | 测试报告 | 覆盖失败与回滚场景 | RL-P4-01~05 | 2 | `PROPOSED` |

P4 小计：约 11 人日。

## 7. P5 Imaging Research 模块扩展（细化）

按章程建议顺序，每个子方向单独立项、单独审计依赖与许可、单独设定验收；表中不预设全部都要做。

| 顺序 | 子方向 | 研究内容 | 前置 | 状态 |
|---|---|---|---|---|
| 1 | 深度估计与深度蒙版 | 人物/主体/背景分割；单目/相对深度；深度引导曝光与色彩；景深与焦外模拟；空间局部调整 | P0 审计；独立 EXP | `PROPOSED` |
| 2 | AI 降噪 | RAW/线性 RGB/JPEG/HEIF 降噪；多帧降噪；纹理保留与细节重建；高 ISO 噪声模型 | 独立 EXP | `PROPOSED` |
| 3 | 超分辨率 | 传统插值 vs AI 超分；细节恢复与纹理幻觉；RAW/JPEG 输入差异；放大倍率；批量与内存优化 | 独立 EXP | `PROPOSED` |
| 4 | RAW 高质量处理 | 解码库与格式兼容；高位深线性数据；去马赛克；高光恢复；色彩矩阵/配置文件；GPU 加速；批量转换 | 独立 EXP | `PROPOSED` |
| 5 | 光学效果模拟 | 逆光眩光、孔雀翎状光斑、圣光/放射光、镜头鬼影、光圈与焦外、镀膜色彩偏移、深度感知光效、真实镜头对照 | 独立 EXP | `PROPOSED` |
| 6 | Live 图编辑 | 主帧选择、视频帧筛选、多帧降噪、动态物体识别、视频稳定、色彩一致性、同步编辑、空间信息提取 | 与 P1/P2 结论联动 | `PROPOSED` |

估算：每个子方向 3–10 人日不等（取决于模型与数据），需单独评估。

## 8. P6 跨设备协同与成果集成评估（细化）

| 任务ID | 任务 | 交付物 | 验收要点 | 依赖 | 粗估（人日） | 状态 |
|---|---|---|---|---|---|---|
| RL-P6-01 | 局域网设备发现 | 发现方案与原型 | 只在显式开启的局域网模式生效 | P3 安全方案 | 1.5 | `PROPOSED` |
| RL-P6-02 | 二维码配对与设备认证 | 配对原型 | 配对可撤销；令牌短期有效 | RL-P6-01 | 2 | `PROPOSED` |
| RL-P6-03 | 加密传输 | 传输加密方案与实现 | 传输不经过 NRK 公网服务器；符合章程安全要求 | RL-P6-02 | 2 | `PROPOSED` |
| RL-P6-04 | 任务提交、断线恢复与结果回传 | 端到端原型 | 局域网不稳定/设备休眠/中断场景有处理 | RL-P3、RL-P6-03 | 2.5 | `PROPOSED` |
| RL-P6-05 | 手机端预览 | 手机预览结果 | 结果正确加载、可交互；性能可接受 | RL-P6-04 | 1.5 | `PROPOSED` |
| RL-P6-06 | 安全与断线测试 | 测试报告 | 覆盖未授权、断线、重连、撤销、超时 | RL-P6-01~05 | 1.5 | `PROPOSED` |
| RL-P6-07 | 成果集成评估建议 | 集成建议文档（API、数据格式、依赖、许可证、性能、测试、回滚、维护成本） | 按章程第 17 节逐项对照；明确是否值得进入正式项目 | 全阶段 | 1.5 | `PROPOSED` |

P6 小计：约 12.5 人日。

## 9. ML-SHARP 现有原型（S1 储备轨道）

以下为 `F:\ML-SHARP` 既有交付的剩余待办，定位于 Spatial S1 单帧基线与 Cross-platform / Worker 储备，不阻塞 P0/P1。证据与产物保留在 `F:\ML-SHARP\outputs`，不入本仓库 Git。

| 任务ID | 待办 | 现状/依据 | 价值 | 依赖 | 优先级（建议） | 状态 |
|---|---|---|---|---|---|---|
| RL-S1-01 | 大图解码前降采样 | 46.2 MB 图 Decode 4502 ms（已测最大阶段短板）；解码在 `app/src/main/cpp/core/prep_input.cpp` 与 `pipeline_core.c:568 sharp_prep_image`（C/C++，stb_image + EXIF） | 缩短端到端时间 | 无 | 高 | `PROPOSED` |
| RL-S1-02 | 非高通设备友好提示 | APK 已放开安装（manifest `required=false`），但缺 HTP 时仅报通用 QNN 初始化失败（`PipelineManager.kt:310`） | 可诊断性 | 无 | 中 | `PROPOSED` |
| RL-S1-03 | 应用内分阶段计时 + `run.json` 导出 | 交付待办；现有 P0 仅外部日志记录 | 符合实验记录规范，便于对照复测 | 无 | 高 | `PROPOSED` |
| RL-S1-04 | 局域网查看器硬化 | 现有 `serve.py` 仅绑定 `127.0.0.1:8787` 回环；对外提供前必须加入认证、Origin/Host 校验与受控输出目录 | 对应 P3/P6 | P3 安全方案 | 中 | `PROPOSED` |
| RL-S1-05 | 模型备份/恢复脚本 | 交付待办 | 可恢复性 | 无 | 低 | `PROPOSED` |
| RL-S1-06 | release 签名 | 交付待办；`E:\NRKDev\android-user\debug.keystore` 存在性未确认（被 CC Safety Net 文件规则拦截，不可绕过） | 分发基础设施 | 用户确认 keystore 可用 | 低 | `BLOCKED` |
| RL-S1-07 | 双指缩放/平移真机验证 | 交付待办 | 交互可用性 | 手机连接（当前 adb 无设备） | 中 | `BLOCKED` |
| RL-S1-08 | 一键编译端到端验证 | 清空 `bin` 后重编 5 个模型 | 可用性 | 手机连接 | 高 | `BLOCKED` |
| RL-S1-09 | 连续 10 次长稳 + meminfo/thermal 采样 | 交付待办；P0 仅 5 轮 | 稳定性 | 手机连接 | 中 | `BLOCKED` |
| RL-S1-10 | 大图优化后复测 | 依赖 RL-S1-01 | 性能确认 | RL-S1-01 + 手机连接 | 中 | `BLOCKED` |

## 10. 里程碑与门禁（建议）

| 里程碑 | 完成条件 | 不通过时的动作 |
|---|---|---|
| M0（P0 完成） | 审计表、许可证矩阵、架构选项、状态文档可用；结论有上游来源；未批准下载/安装为 0 | 补齐缺失结论后再进入 P1 |
| M1（P1 完成） | Live Analyzer 可重复运行；20–30 份样本报告；能区分旋转与平移；`uncertain` 条件明确；失败案例保留 | 修订指标/样本方案；不进入 P2 |
| M2（P2 决策门） | 多帧方案在代表性样本上稳定带来可观察增益且成本可接受 | 不强行多帧：优先发展 S1 单帧空间照片、深度增强或专用 Spatial Capture |
| M3（P3 完成） | Worker 回环原型可用；未授权来源不能提交；Chrome/Edge 验证有记录；失败/取消不崩溃 | 修订安全与通信方案后再进入 P4/P6 |
| M4（P4 完成） | 模型可独立安装/更新/回滚；更新 Worker 不清模型；资源与空间管理有测试 | 补齐模型生命周期测试 |
| M5（P6 完成） | 手机/网页/电脑协同原型、安全与断线测试、正式项目集成建议 | 明确暂缓或收窄方向 |

## 11. 建议执行顺序（第一轮）

1. 审阅并批准本计划与技术规划（`docs/architecture/2026-12-15-technical-plan.md`）。
2. 启动 P0 审计，优先 RL-P0-03（SHARP / ML-Sharp-QNN），再做 RL-P0-04a/b/c 与许可证矩阵；全程只查文档与上游仓库，不下载大型模型、不安装大规模依赖。
3. 并行向用户收集 20–30 张 Live 图样本副本（RL-P1-01），此步骤当前 `BLOCKED`。
4. P1 先交付容器识别方案与依赖审计（RL-P1-02/03），经批准后再安装依赖并编码原型。
5. ML-SHARP 的 S1 待办按上表优先级在获得批准后穿插进行；真机相关任务等手机连接（当前 `adb devices` 为空）。

## 12. 待用户确认事项

1. 20–30 张真实 Live Photo 样本（含失败案例）是否已有可提供的副本？样本放在哪里、是否允许长期保留？
2. 是否批准立即开始 P0 审计（仅文档/上游调研，无大型下载、无安装）？
3. 是否优先同时推进 ML-SHARP S1 待办（如 RL-S1-01 大图降采样），还是等 P0/P1 有结论后再排？
4. 后续安装依赖（FFmpeg/ExifTool/OpenCV 等）与下载模型需逐项批准；请确认审批方式。
5. B-02 / B-02.5 / B-02.6 报告与原型审阅结论；是否批准后续 B-03/B-04，是否另立人物 matte 工单。
6. B-03A 四条优先视频（`10_M2_010`、`10_M4_020`、`19_M2_010`、`06_M2_010`）的观感验收：1.0% 是否足够自然、1.5% 是否更合适、2.0% 首个失效模式；θ 过零尖峰是否需在下一阶段处理；是否继续人物 matte/背景补全/完整渲染方向。
7. 手机何时可连接（供 RL-S1-07/08/09/10 真机验证）？
