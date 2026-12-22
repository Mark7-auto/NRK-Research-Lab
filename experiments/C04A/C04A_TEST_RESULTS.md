# C-04A 测试与核验结果

- 实验日期：2026-12-18
- 工作目录：`G:\NRK-Spatial\experiments\C04A`
- 平台：Windows 桌面 Chrome（ANGLE Intel UHD Graphics Direct3D11，1264×805，DPR 1）+ 真实本地 PLY + 正式生产查看器资源语义
- 边界：**全部测试为桌面实验，不是 Android 真机结果**；未修改原始 PLY/正式 Android 工程/Web 工程/ResearchLab 历史结果；未重跑模型推理；未下载模型；未构建或安装 APK；未操作手机；未上传样本/图片/录像；未提交或推送 Git。

## 1. 测试矩阵

| 编号 | 测试项 | 方法/证据 | 结果 | 备注 |
|---|---|---|---|---|
| T01 | 三份样本路径、大小、SHA-256、顶点数 | PowerShell `Get-FileHash` + PLY header/审计 | **PASS** | 三份均 66,061,086 B、1,179,648 顶点；结束时重新计算哈希与实验开始时一致（原 PLY 未被修改） |
| T02 | 不使用已知损坏文件 `output_06_newpost.ply` | 全脚本固定样本表 | **PASS** | 06 使用 `outputs/quality-compare/windows-fp32/06_architecture_blue_sky/` 下的 66,061,086 B 完整文件；未出现的旧 QNN optimized(589,824 点) 也未使用 |
| T03 | PLY 字段/编码/四元数/坐标变换审计 | `scripts/ply_audit.py` → `data/ply_audit_summary.json` | **PASS** | x,y,z,f_dc_0..2,opacity,scale_0..2,rot_0..3；scale=exp、alpha=sigmoid、rot=(w,x,y,z) 单位四元数；PLY→viewer (-x,-y,z) |
| T04 | 样本采样映射 4096 点与浏览器导出一致 | `scripts/validate_geometry.py` | **PASS** | mapping max abs diff 0.0；4096/4096 exact<1e-6；可见采样点数 2616=控制器期望 2616；layer=654 |
| T05 | Production/robust 视差定义与几何复算 | `validate_geometry.py` + 参数导出 | **PASS** | portrait 水平 prod=robust=0.0099999352（期望 0.0099999352），near -0.0048313/ far 0.0051686；垂直 0.0060000732（期望 0.0060000732）；details medianAbs 0.0045695、p95Abs 0.0055240、rmsAbs 0.0040072 |
| T06 | 0%–8% 目标网格（0/0.5/1/1.5/2/3/4/5/8%，左右上下） | `scripts/build_experiments.py` → 102 grid 行 + 浏览器 96 张非零 grid 渲染 | **PASS（数据完整）** | 三样本×8 目标×4 方向=96 个非零 grid 行 + 每样本 2 个 0% 行=102；0% 行复用 `base` 图；所有 pose、角度、平移、锚点、prod/robust、crop、超限标志记录在 CSV；arch 高角分支问题见报告 §3.3 |
| T07 | P0–P4 轨迹对照（1/2/3% × 正负） | `build_experiments.py` → 90 行；浏览器渲染 30 张轨迹图（每样本 P0–P4 的 2%/3% sign +1） | **PASS** | 3 样本 × 5 协议 × 3 目标 × 2 sign = 90；P2 在 arch 2–3% 双方向接近/达 robust 目标；P1/P3/P4 漂移范围已记录 |
| T08 | 绝对角度扫描（1/2/3/5/6/8/12° × 4 方向） | `scripts/make_angle_sweep.py` + 浏览器渲染 84 张 | **PASS** | 3 样本×28=84；全部 anchorInFrame=true、drift=0；记录 prod/robust/kept/crop/代理指标 |
| T09 | 真实 PLY 浏览器渲染完整性 | 浏览器逐位姿截 PNG；PIL 验证 | **PASS** | 213 张 1264×805 PNG 均可解码（129 张 base+grid+trajectory 基准 + 84 张角度扫描）；无空图/截断文件 |
| T10 | 局部放大裁剪生成与可读性 | `scripts/make_visual_evidence.py`；PIL 验证 | **PASS** | 257 张 PNG 可解码，尺寸约 360×300 至 620×745；含 portrait 4 区、macro 3 区、arch 4 区的 limits 与 damage 拼图 |
| T11 | 桌面性能与内存采样 | 每样本 43 个 benchmark；同步 `app.render(); gl.finish(); gl.readPixels(1×1)`；`performance.memory` / `measureUserAgentSpecificMemory` / WebGL 纹理字节 | **PASS** | portrait p50 12.16 ms、macro 22.19 ms、arch 35.95 ms；详见 §3；早先仅 `gl.finish()` 的 0.12–2.7 ms 异步假象已弃用 |
| T12 | 对照图/总览图可解码 | PIL 验证 | **PASS** | `figures/` 44 张全部可解码（含视频播放器校验截图） |
| T13 | 三段连续对照录像 | 浏览器 canvas captureStream + MediaRecorder；`video_server.mjs` 桌面 Chrome 验证 | **PASS（含元数据限制）** | 3 个 WebM（portrait 5,657,072 B / macro 4,727,728 B / arch 5,557,091 B）1264×805；浏览器 `readyState=4`、无 error、可 seek 到 1.4 s；`duration` 因 MediaRecorder WebM 缺时长元数据为 Infinity/null，JSON 记录 `durationMs=12400` |
| T14 | 输出预算与写入边界 | `Get-ChildItem` 递归统计；Git 状态检查 | **PASS** | 全部新产物位于 `G:\NRK-Spatial\experiments\C04A`；最终总大小见 §4（约 518 MiB，远小于 5 GiB）；未修改任何原始 PLY/正式工程/历史结果文件；未提交 Git |
| T15 | 样本定量指标与主观观察分离 | 报告与表格口径核对 | **PASS（限制已标注）** | F/E/G/I 标为定性；I 未做逐帧闪烁统计；所有像素代理指标非感知质量真值；arch 为 FP32 样本，不能外推 QNN 06 |
| T16 | Android 真机验证 | — | **N/A（未授权/未执行）** | 本轮仅桌面诊断；未构建 APK、未安装、未连接手机 |

## 2. 关键测试结果摘要

### 2.1 样本核验（T01–T02）

| 样本 | 文件 | 字节数 | 顶点数 | SHA-256（实验开始/结束时一致） |
|---|---|---|---|---|
| test_10_portrait | `G:\NRK-Spatial\ML-SHARP\outputs\dimensity\test_10_portrait.ply` | 66,061,086 | 1,179,648 | `b58d1b1bf6806094cf701daefe94707d2fc52bd033730fc56e4e9ae35bb5d56d` |
| test_02_macro | `G:\NRK-Spatial\ML-SHARP\outputs\dimensity\test_02_macro.ply` | 66,061,086 | 1,179,648 | `643bc04b57821dbde9df75073355d3e0f8afa4f0f837de86b393d3f02963d672` |
| 06_architecture_blue_sky | `G:\NRK-Spatial\ML-SHARP\outputs\quality-compare\windows-fp32\06_architecture_blue_sky\06_architecture_blue_sky.ply` | 66,061,086 | 1,179,648 | `4684f312d5f6c9f61f482692ed4797e28566de1442048815a702942c1411638d` |

- portrait/macro：v1.2.2 Android QNN full（dimensity）本地输出。
- architecture：Windows FP32 CUDA 输出（RTX 4060 Laptop，27.790 s，exit 0）；**不是 QNN 样本**。
- `output_06_newpost.ply`（63,486,254 B）未使用；旧的 589,824 顶点 QNN optimized 也未使用。

### 2.2 几何与采样校验（T04–T05）

- 4096 采样映射：`floor((i+0.5)*1179648/4096)`；浏览器导出结果与 Python 复算 **max abs diff 0.0 / mean 0.0 / 4096 of 4096 exact<1e-6**。
- portrait 可见采样点 2616 = 控制器 calibration visibleCount 2616；层大小 654。
- 水平视差校准：production 与 robust 均为 `0.0099999352`；近层中位 `-0.0048313041`、远层中位 `0.0051686311`。
- 垂直视差校准：`0.0060000732`；近层中位 `0.00289881`、远层中位 `-0.00310127`。
- 细节：`medianAbs=0.00456946`、`p95Abs=0.00552396`、`rmsAbs=0.00400721`、近层深度中位 2.8811345、远层深度中位 22.577190。

### 2.3 网格与轨迹数据完整性（T06–T07）

- 根 `C04A_CAMERA_COMPARISON.csv`：192 行数据（102 grid + 90 trajectory），37 列，UTF-8 BOM；无缺行/空关键字段。
- Grid：三样本 0%/0.5%/1%/1.5%/2%/3%/4%/5%/8% × 4 方向（每样本另含 0% 基线与两条 0% 行）；全部包含 pose、production 视差、robust 视差/保留率、锚点像素、drift、crop、`exceeds_auto_6deg`/`exceeds_gyro_3deg`、目标达成标志。
- Trajectory：3 样本 × P0/P1/P2/P3/P4 × 1/2/3% × sign ±1 = 90 行。
- **重要已发现问题（已写入报告，不是测试失败，而是 production 指标特性）**：arch `h_left` grid 2%/3% 等由独立二分落入 54–63° 高角分支；P0 低分支 2% 为 8.835°，P2 3% 双方向为 8.449°/10.463° 且 robust 3.042%/2.977%。使用 robust/轨迹交叉验证；详见 `C04A_MOTION_RANGE_REPORT.md` §3.3、§5。

### 2.4 渲染与视觉证据完整性（T08–T12）

- 渲染：213 = 每样本 71（base 1 + grid 32 + trajectory 10 + 扫角 28）× 3；全部 1264×805、可解码。其中 129 张属于浏览器 benchmark 位姿（43/样本：base 1 + grid 32 + trajectory 10），84 张为绝对角扫描。
- 裁剪图：257 张可解码；覆盖 portrait `car_bg`/`face_hair`/`right_bg_hair`/`shoulder_arm`，macro `background_left`/`branch`/`needles_drops`，architecture `columns_entrance`/`plants_foreground`/`skyline_edge`/`spire_sky`；每区含四方向 0/1/2/3/5% limits 与 damage 拼图。
- 总览/对照图：44 张可解码；含每样本 horizontal/vertical overview、trajectory P0–P4、角扫描 0–6°/8–12°（h/v）、裁剪拼图、`video-player-check.png`。
- 角扫描 84 张：所有 `anchorInFrame=true`、锚点漂移 0；每行记录 production/robust 视差、保留率、crop、frameBlack/lostBase/changedPix/hf。
- 观察范围（桌面目视）：portrait ±3° 内基本可用、5° 起明显；macro 1° 保守、2° 起明显、3° 严重、5° 大片碎片；architecture ±12° 主体无 splat 破碎但边界裁切增长。定性/定量细节见运动报告和破损分类。

### 2.5 录像校验（T13）

| 文件 | 字节数 | 分辨率 | 浏览器校验 | 实际录制时长（JSON） |
|---|---|---|---|---|
| `videos/test_10_portrait__motion_sweep.webm` | 5,657,072 | 1264×805 | readyState=4，无错误，可 seek | 12.4 s（12400 ms） |
| `videos/test_02_macro__motion_sweep.webm` | 4,727,728 | 1264×805 | readyState=4，无错误，可 seek | 12.4 s（12400 ms） |
| `videos/06_architecture_blue_sky__motion_sweep.webm` | 5,557,091 | 1264×805 | readyState=4，无错误，可 seek | 12.4 s（12400 ms） |

- 内容顺序：base → 左 2° → 左 5° → base → 右 5° → 上仰 5° → base → 下俯 5° → base（每段约 2.8 s，叠加标题与时间轴标注）。
- 录制方式：Chrome canvas captureStream + MediaRecorder（VP9 WebM，无音轨）；已由本地 `video_server.mjs`（端口 52840）在 Chrome 打开并截图验证（`figures/video-player-check.png`）。
- 已知限制：MediaRecorder 输出未写 WebM duration 元数据，HTMLVideoElement 的 `duration` 读作 Infinity/null；这不是文件损坏（可解码/可 seek），实际时长依据录制脚本与 JSON。可选的 `ffmpeg -c copy` 重封装可修复元数据，但本轮不修改原始录像。

## 3. 性能记录（T11，桌面）

| 样本 | 同步渲染 p50 / p95 / max (ms) | 等效 fps (p50) | CPU issue p50 | JS heap peak | process memory | WebGL texture |
|---|---|---|---|---|---|---|
| test_10_portrait | 12.16 / 19.25 / 19.38（mean 14.67，min 11.345） | 82.2 | 0.115 ms | 172,509,474 B（164.5 MiB） | 190,652,890 B（181.8 MiB） | 42,538,208 B（40.6 MiB） |
| test_02_macro | 22.19 / 24.90 / 26.03（mean 22.406，min 20.09） | 45.1 | — | 382,106,569 B（364.4 MiB） | 200,247,777 B（191.0 MiB） | — |
| 06_architecture_blue_sky | 35.95 / 40.50 / 41.03（mean 32.841，min 8.18） | 27.8 | — | 367,443,811 B（350.4 MiB） | 196,226,940 B（187.1 MiB） | — |

- 计时方法：`app.render(); gl.finish(); gl.readPixels(1×1)` 同步回读；每个样本覆盖 43 个 benchmark 位姿（base 1 + grid 32 + trajectory 2%/3% 10）。该方式反映包括 GPU 执行在内的相对桌面渲染成本，未计 JS/rAF 调度、上传/下载或长时间稳定性。
- 内存读取：`performance.memory` 有浏览器粒度与缓存影响；`measureUserAgentSpecificMemory` 含浏览器自身/worker/canvas，不能当作 PLY 独占内存或 Android 真机内存。GPU 为 Intel UHD 集显 ANGLE D3D11；**不可外推为 Android 真机性能**。

## 4. 边界与预算核验（T14）

- 全部本轮新增/修改文件均位于 `G:\NRK-Spatial\experiments\C04A\`；不在其中写入。
- 原始 PLY：三份哈希在实验结束时重新计算，与开始时一致（见 T01）。
- 未运行模型推理/下载模型；未修改 ML-SHARP 推理流程、ResearchLab 历史实验、正式 Android/Web 工程、未构建/安装 APK、未操作手机、未提交/推送 Git、未上传任何样本/图片/录像（仅本机 loopback 服务器供桌面浏览器访问）。
- 预算：`experiments\C04A` 递归统计 **约 517.9 MiB（543.1 MB，660 个文件）**，远小于 5 GiB。完整文件逐项大小与 SHA-256 见 `C04A_FILE_MANIFEST.txt`（659 个文件条目，manifest 自身不列入）。
- 仓库中 `git status` 原有的 C03/C03.1 遗留改动与根目录未跟踪项不是本轮产生；本轮只在 `experiments/C04A/` 新增内容（详见 `C04A_MODIFIED_FILES.md`）。

## 5. 已知失败/弃用尝试与处理

| 项目 | 现象/原因 | 处理 |
|---|---|---|
| `scripts/analyze_results.py` | 旧 schema 原型，直接重跑在 `pose_json` KeyError | **不是本轮交付链路**；`recompute_image_metrics.py` 仅复用其稳定的 `image_metrics()` 函数，重算已成功并写入 `data/C04A_image_metrics.json`；失败运行留痕于 `logs/analyze_results_rerun.log` |
| C03/C03.1 桌面服务器 FOV | 旧桌面服务器读取 intrinsic `fy` 字节偏移错误，回退 FOV=50°（生产 `PlyPreviewServer.kt` 正常） | C04A 实验服务器 `experiment_server.mjs` 按生产 row-major 规则读 fy；正确 FOV 20.31°/8.61°/63.43°；C04A 渲染不复用旧桌面取景；已在运动报告和参数 JSON 说明 |
| 性能计时早期版本 | 仅 `gl.finish()` 在 postrender 后异步返回 0.12–2.7 ms，误导 | 弃用；改用 `render()+gl.finish()+readPixels(1×1)` 同步计时，每样本重跑 43 个 benchmark；`app.stats.frame.renderTime` 是时间戳不是耗时，未采用 |
| 初始 rAF/最小化窗口 | 浏览器窗口曾最小化致 rAF 降至约 1 fps；早期脚本 `sampleInfo` 读取方式不兼容 | 恢复窗口；改用 `window.__nrkControls` 直接 API；基准改为显式同步渲染并分块执行避免 CDP 10 s evaluate 超时 |
| arch 首次录像 | 18.35 s 首版与最终 12.4 s 方案不一致 | 以同文件名重录为 12.4 s / 5,557,091 B，早期版本已被覆盖，不列入交付 |
| 旧 `desktop_server.mjs` / 早先 C03 输出 | 旧桌面对照使用 FOV 50 的取景，与生产不一致 | 仅保留为历史/外部目录内容，不用于 C04A 结论；C04A 独立目录使用生产 FOV 复现 |

## 6. 复现方法与文件

- Python 环境：本机原有虚拟环境/运行时 Python（`python.exe`）；依赖 numpy、Pillow；脚本通过 `scripts/c04a_common.py` 使用相对本目录的绝对路径（实验目录固定在 `G:\NRK-Spatial\experiments\C04A`）。
- Node：本机 Node.js（v26 系列）运行 `experiment_server.mjs` / `video_server.mjs`；浏览器自动化通过 Windows 桌面 Chrome + 实验 harness `scripts/c04a_harness.js`（由页面注入 `window.__nrkControls`/`__c04aApi`）执行。
- 主要脚本顺序：`ply_audit.py` → `validate_geometry.py` → `build_experiments.py` → `experiment_server.mjs` + 浏览器 `runCapturePlan`/`benchmarkPose`/`recordSweep` → `make_angle_sweep.py` + 浏览器 84 张 → `make_visual_evidence.py` → `recompute_image_metrics.py` → `make_overview_sheets.py` / `make_sweep_sheets.py` → `make_parameters_json.py`。
- 参数/定义：`C04A_PARAMETERS.json`；完整数据：`C04A_CAMERA_COMPARISON.csv`；图：`figures/`；原始渲染：`renders/`；裁剪：`crops/`；录像：`videos/`；日志：`logs/`；完整文件清单：`C04A_FILE_MANIFEST.txt`。
- 复跑提醒：重现渲染/录像需要桌面浏览器驱动 `scripts/c04a_harness.js`，不是纯 CLI 脚本；不要直接运行遗留 `analyze_results.py`（已知 KeyError）。所有结果均限于桌面，Android 复测需另立任务。
