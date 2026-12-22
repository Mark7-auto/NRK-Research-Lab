# AG-02B 研究报告 · Live Photo 独立留帧复核与法线连续露出带测量

> **任务编号**：AG-02B  
> **负责人**：前沿基米（NRK Spatial 前沿算法研究）  
> **审阅方**：Codex  
> **日期**：2026-12-19  
> **冻结配置 SHA-256**：`3da7022ed4090a5195a144ba1d0aa596dac9286f90c5f11c807f22014331d0da`  
> **Stage 1 冻结产物 SHA-256**：`9e54d9b0fbbbb3106cb51e05a8134afa9573ea9523cfdd6b565059a6ceb76615`

---

## 0. 核心结论总览（严格区分三个层次）

| 评估层次 | 实测结论（31 份真实 OPPO Find X9 Ultra Live Photo） | 说明与证据边界 |
| :--- | :--- | :--- |
| **层次一：可测静态视差**（Stage 1，仅选择帧，保留原 v2 `dyn_max=0.35` 基准） | `31/31` 解码成功；自动分类 `2 candidate`（`LP-06, LP-09`）、`10 uncertain`、`19 not_suitable`。`LP-06` 与 `LP-09` 均为**手持近景物体大幅移动伪正例**（`dyn_outlier = 30.8%`）；**可靠 `>= 1%` 静态平移视差候选为 `0 / 31`**。 | 与 AG-02 一致：31 份日常无引导随手拍中，静态场景最大实测视差仅 `0.46%`（`LP-17`）与 `0.53%`（`LP-23`），多数为 `< 0.2%` 纯旋转/微基线。 |
| **层次二：可复核新增静态背景**（Stage 2，全部预留独立验证帧 + 沿深度边界法线实测连续露出带） | **实际复核 `8 / 31`**（固定 8 份 `LP-01, 05, 06, 09, 15, 17, 18, 30`，无新增 `candidate`；其余 `23 / 31` 未复核）。在 6 份非动态前景复核样本中，**通过独立留帧法线复核的新增静态背景为 `0 / 6`**（上轮的 `LP-15` 与 `LP-17` 在严格留出帧上均为 `0/6` 通过、同侧 `0/3`）。动态反例 `LP-09` 虽在 `1/2` 留出帧上因手与相机移开露出一小条静态地面（`9.0 ± 1.26 px`），但属于**前景自身移动**导致的背景揭露，按协议必须排除在静态多帧重建正例之外。 | 详见第 3、4 节逐帧留出数据与证据图。 |
| **层次三：是否足够进入 AG-03 多帧融合** | **否（`0 / 31`）**。当前 31 份无引导日常样本在严格独立留帧复核下无任何样本达到多帧背景融合门槛。 | **重要边界**：本结论仅限于当前 31 份无引导随手拍样本与当前门槛，**不构成永久终止 Live Photo 路线的依据**；是否适合“主动横向平移引导拍摄”需待执行 [AG02B_CAPTURE_GUIDE.md](file:///G:/NRK-Spatial/ResearchLab/research/spatial/live-multiframe/antigravity/AG02B/AG02B_CAPTURE_GUIDE.md) 设计的 8 段对照样本后客观裁决。 |

---

## 1. 协议冻结与帧级隔离声明

### 1.1 时间戳预划分机制（Stage 0）
为彻底解决 AG-02 中验证帧取自分析池的问题，本轮在读取任何图像像素之前，仅从 31 份样本内嵌 MP4 的真实 PTS 时间戳与 XMP `PresentationTimestampUs` 出发（[split_protocol.py](file:///G:/NRK-Spatial/ResearchLab/research/spatial/live-multiframe/antigravity/AG02B/src/split_protocol.py)），确定性地将每段视频划分为互不相交的三组：
- **`verify_indices`（独立留出验证帧）**：在参考锚点保护窗（`±0.28 s`）之外，沿前后两侧时间轴各自均匀预留最多 3 帧（相邻留出帧间距 `>= 0.18 s`），每样本预留 `1–6` 帧。
- **`guard_indices`（时间隔离带）**：距离任意 `verify_idx` 时间差 `< 0.060 s`（30 fps 下约 ±2 帧）的相邻帧，既不进入选择池也不进入验证池。
- **`selection_indices`（选择帧池）**：其余帧，作为 Stage 1 唯一可见数据。

全部 31 份样本均通过了 `selection ∩ verify = ∅`、`selection ∩ guard = ∅`、`verify ∩ guard = ∅` 及最小时间间隔 `min_sel_ver_gap_s >= 0.060 s`（实测 `0.0664–0.0800 s`）的硬断言，划分清单落盘于 [frozen_split_manifest.json](file:///G:/NRK-Spatial/ResearchLab/research/spatial/live-multiframe/antigravity/AG02B/outputs/frozen_split_manifest.json)。

### 1.2 防泄露铁证与诚实边界说明
- **防泄露实测验证**：自动化测试 `test_03_perturb_verify_frames_zero_effect_on_stage1` 将真实样本 `LP-17` 全部 `verify_indices` 帧像素覆写为随机白噪声后重跑 Stage 1，全部选优帧号、几何指标、分类结果与冻结的法线露出带掩码/ROI **逐项 100% 不变**。
- **诚实边界说明（帧级隔离 ≠ 样本级零泄露）**：因为这 31 份样本已在上一轮 AG-02 中完整分析并人工看过，本轮只能实现严格的**帧级隔离（frame-level holdout）**，不能宣称“样本级零泄露”。真正的样本级独立验证需留待新拍摄的引导对照样本。

---

## 2. 全量 31 样本重算与动态外点阈值敏感性（`0.35` vs `0.25`）

完整 31 行指标见：[AG02B_RESULTS.csv](file:///G:/NRK-Spatial/ResearchLab/research/spatial/live-multiframe/antigravity/AG02B/AG02B_RESULTS.csv)。

### 2.1 三类口径分开统计

| 统计口径 | 数量 | 说明 |
| :--- | :---: | :--- |
| **31 份全量样本** | `31` | `31/31` 解码成功且时间戳划分有效 |
| **实际进入 Stage 2 留帧复核数** | `8` | 固定复核 8 份（`LP-01, 05, 06, 09, 15, 17, 18, 30`）；本轮未产生其他新增 `candidate` |
| **未进入 Stage 2 复核数** | `23` | 均在 Stage 1 判定为 `not_suitable` 或弱 `uncertain`，未做留帧验证 |
| **复核中明确拒判 / 证据不足数** | `7`（加动态反例 `LP-09` 后为 **`8/8`**） | `2` 份 Stage 1 背景单应性失败（`LP-01, LP-05`），`5` 份独立留帧一致性失败（`LP-06, LP-15, LP-17, LP-18, LP-30`），`1` 份动态前景移开揭露地面反例（`LP-09`） |

### 2.2 动态外点阈值 `0.35` vs `0.25` 敏感性分析（纯 Stage 1，未用留出帧调参）

| 阈值配置 | `candidate` | `uncertain` | `not_suitable` | 变化样本 |
| :--- | :---: | :---: | :---: | :--- |
| **原始 v2 基准（`dyn_max = 0.35`）** | `2` (`LP-06, LP-09`) | `10` | `19` | — |
| **收紧对照（`dyn_max = 0.25`）** | **`0`** | `12` | `19` | `LP-06` (`dyn=30.8%`)、`LP-09` (`dyn=30.8%`) 均由 `candidate` 降为 `uncertain` |

**审慎声明**：在当前 31 份样本中缺乏真实强静态正例，因此**不能依据这两个动态反例宣称任何分类准确率，也不将 `dyn_max = 0.25` 固化为通用最优阈值**（收紧该阈值在真实大视差近景静态场景中是否会误伤召回率，必须在后续强静态正例上验证）。

---

## 3. 沿遮挡边界法线实测连续露出带 & 全部留出验证帧结果

为解决上轮仅用前景深度分位与亮度差、目测 `4–6 px` 的局限，本轮在 Stage 1 中仅用 `t_ref` 与 `t_best`（原生分辨率）实现沿深度跳变边界法线的有方向连续露出带测量（[normal_strip.py](file:///G:/NRK-Spatial/ResearchLab/research/spatial/live-multiframe/antigravity/AG02B/src/normal_strip.py)），冻结 `frozen_strip_mask` 与 `frozen_roi_xyxy` 后，在 Stage 2 对**全部预留验证帧**（不择优）逐一评估。详细逐帧数据见 [stage2_holdout_results.json](file:///G:/NRK-Spatial/ResearchLab/research/spatial/live-multiframe/antigravity/AG02B/outputs/stage2_holdout_results.json)。

### 3.1 8 份复核样本汇总表（严禁拿近远层位移替代露出宽度）

| 样本 | Stage 1 状态 (`0.35/0.25`) | `nf_pct` / `dyn` | 法线有效点数 | 露出带宽度中位数 (`P25–P75`, `P90`) [原生 px] | 误差估计 (`±px`) | 去重面积 (`px` / `%画幅`) | **全部留出帧通过/总数** | **同侧留出帧通过/总数** | 同侧中位 `bgMAD` / `ZNCC` / `stripMAD` | Stage 2 自动结论 & 人工审定 |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :--- |
| **`LP-17`** | `unc / unc` | `0.46% / 0.3%` | `179` | `5.0` (`3.0–10.0`, `16.0`) | `±1.18` | `1141` (`0.0658%`) | **`0 / 6`** | **`0 / 3`** | `5.25 / 0.339 / 54.82` | **`rejected_holdout_failed`**（静态微视差仅出现在视频首端极短瞬间，留出帧中多仍被机身遮挡） |
| **`LP-15`** | `unc / unc` | `0.23% / 2.9%` | `156` | `6.0` (`4.0–8.0`, `16.0`) | `±1.13` | `1191` (`0.0687%`) | **`0 / 6`** | **`0 / 3`** | `9.66 / 0.693 / 22.45` | **`rejected_holdout_failed`**（最接近帧 `f#65` `ZNCC=0.844` 但 `stripMAD=15.52>15`，伴树枝微晃） |
| **`LP-06`** | `cand / unc` | `11.29% / 30.8%` | `40` | `32.5` (`21.8–58.0`, `60.0`) | `±1.16` | `1318` (`0.0766%`) | **`1 / 3`** | **`1 / 3`** | `38.43 / 0.199 / 64.62` | **`rejected_holdout_failed`**（动态反例：左手托持徕卡相机大幅上移旋转 + 26% 缩放） |
| **`LP-09`** | `cand / unc` | `9.85% / 30.8%` | `46` | `9.0` (`5.0–50.5`, `59.0`) | `±1.26` | `977` (`0.0568%`) | **`1 / 2`** | **`1 / 2`** | `7.76 / 0.601 / 18.23` | 自动标 `verified_new_bg`，**人工审定为动态前景移开反例（排除）**（见 3.2 节） |
| `LP-18` | `not / not` | `0.14% / 1.5%` | `66` | `3.0` (`2.0–4.0`, `8.0`) | `±1.36` | `220` (`0.0127%`) | **`0 / 6`** | **`0 / 3`** | `9.63 / 0.461 / 43.10` | **`rejected_holdout_failed`** |
| `LP-30` | `not / not` | `0.20% / 1.2%` | `32` | `4.0` (`3.0–5.3`, `16.0`) | `±1.22` | `202` (`0.0117%`) | **`0 / 6`** | **`0 / 3`** | `6.34 / 0.504 / 23.08` | **`rejected_holdout_failed`**（低纹理天空，覆盖率 25%） |
| `LP-01` | `unc / unc` | `1.52% / 2.0%` | `0` | `0.0` | `—` | `0` (`0%`) | **`0 / 6`** | **`0 / 3`** | `—` | **`rejected_stage1_strip`**（`H_bg_best_failed`，运动模糊） |
| `LP-05` | `not / not` | `0.14% / 1.1%` | `0` | `0.0` | `—` | `0` (`0%`) | **`0 / 6`** | **`0 / 3`** | `—` | **`rejected_stage1_strip`**（`H_bg_best_failed`，24.9% 缩放） |

### 3.2 重点样本逐帧深度剖析（`LP-17`, `LP-15`, `LP-06`, `LP-09`）

1. **`LP-17`（静置 LOMO 相机）** — 证据图：[LP-17_rejected_holdout_failed.png](file:///G:/NRK-Spatial/ResearchLab/research/spatial/live-multiframe/antigravity/AG02B/figures/LP-17_rejected_holdout_failed.png)
   - Stage 1 沿 LOMO 相机右缘法线测出 `5.0 ± 1.18 px`（P25–P75：`3.0–10.0 px`，去重面积 `1141 px = 0.0658%`）的窄带露出。
   - **全部 6 个独立留出帧（`0/6` 通过）**：同侧 3 帧中，`f#27 (dt=-0.23s)` 与 `f#18 (dt=-0.53s)` 的 `strip_vs_ref_mad` 仅 `6.44 / 6.64`（露出带仍被黑色机身遮挡）；最接近 `t_best=0.0s` 的 `f#8 (dt=-0.87s)` 虽已开始移开（`vs_ref=25.01`），但位移幅度不足以完整露出冻结带（`ZNCC=0.517, stripMAD=40.49`）。异侧 3 帧（`f#56, 67, 78`）全数失败（`ZNCC=0.104–0.328`）。
   - **修正 AG-02 认知**：AG-02 中 `LP-17` 在 `f#4` 获得 `0.982` 高相关，源于 `f#4` 位于分析池内且紧邻 `t_best=0`。一旦采用严格时间留出验证，`LP-17` 无法在独立留出帧上稳定复现该窄带露出。

2. **`LP-15`（秋日树林前后层）** — 证据图：[LP-15_rejected_holdout_failed.png](file:///G:/NRK-Spatial/ResearchLab/research/spatial/live-multiframe/antigravity/AG02B/figures/LP-15_rejected_holdout_failed.png)
   - Stage 1 沿树干边界测出 `6.0 ± 1.13 px`（P25–P75：`4.0–8.0 px`，去重面积 `1191 px = 0.0687%`）。
   - **全部 6 个独立留出帧（`0/6` 通过）**：同侧 3 帧中，`f#42 (dt=+0.40s)` 尚未移够（`ZNCC=0.283`）；`f#53 (dt=+0.77s)` 接近门槛（`ZNCC=0.693, MAD=22.45`）；超出 `t_best=63` 的 `f#65 (dt=+1.17s)` 达到 `ZNCC=0.844, bgMAD=9.66`，但 `stripMAD=15.52` 略超 `15.0`（存在细枝微晃与虚化边缘误差）。异侧 3 帧（`f#5, 10, 15`）全数失败（`ZNCC=0.188–0.215`）。
   - **结论**：即便存在极微弱真实树干视差，露出面积仅占画幅 `0.0687%` 且全留出帧 `0/6` 达标，不具备进入融合的实用价值。

3. **`LP-09`（动态前景反例：手持徕卡相机向左上移开）** — 证据图：[LP-09_verified_new_bg.png](file:///G:/NRK-Spatial/ResearchLab/research/spatial/live-multiframe/antigravity/AG02B/figures/LP-09_verified_new_bg.png)
   - 本样本揭示了一个极有价值的**方法学警示**：在 ROI `(1080,1260)-(1261,1441)`（右手掌外缘与灰色柏油地面交界），当用户把右手和徕卡相机向左上方挪开时，原本被手掌挡住的灰色地面在 `t_best=f#22` 和独立留出帧 `f#24 (dt=+0.25s)` 上**确实露出了同一块静止地面**（`ZNCC=0.766, stripMAD=6.93, bgMAD=10.49`），使像素级留出复核在 `1/2` 同侧帧上自动达标（另一同侧帧 `f#19` 因尚未移开而失败 `ZNCC=0.435`）。
   - **为什么必须排除**：`LP-09` 的 `dyn_outlier = 30.8%` 且肉眼清晰可见是**前景物体（手+相机）主动大幅移动**而非相机平移。若将此类样本送入静态多帧高斯融合，前景物体会产生严重重影。这证明**像素级背景露出一致性无法单独替代前置动态前景门控**，两者必须联合使用。

4. **`LP-06`（动态前景反例：左手托持徕卡相机大幅上移旋转）** — 证据图：[LP-06_rejected_holdout_failed.png](file:///G:/NRK-Spatial/ResearchLab/research/spatial/live-multiframe/antigravity/AG02B/figures/LP-06_rejected_holdout_failed.png)
   - 同侧 3 个留出帧中仅 `f#25` 勉强通过，`f#37`（`ZNCC=0.009, bgMAD=38.43`）与 `f#48`（`ZNCC=0.199, bgMAD=50.96`）彻底崩塌，`1/3` 明确拒判。

其余 4 份复核证据图索引：
- [LP-18_rejected_holdout_failed.png](file:///G:/NRK-Spatial/ResearchLab/research/spatial/live-multiframe/antigravity/AG02B/figures/LP-18_rejected_holdout_failed.png)
- [LP-30_rejected_holdout_failed.png](file:///G:/NRK-Spatial/ResearchLab/research/spatial/live-multiframe/antigravity/AG02B/figures/LP-30_rejected_holdout_failed.png)
- [LP-01_rejected_stage1_strip.png](file:///G:/NRK-Spatial/ResearchLab/research/spatial/live-multiframe/antigravity/AG02B/figures/LP-01_rejected_stage1_strip.png)
- [LP-05_rejected_stage1_strip.png](file:///G:/NRK-Spatial/ResearchLab/research/spatial/live-multiframe/antigravity/AG02B/figures/LP-05_rejected_stage1_strip.png)

---

## 4. 引导拍摄对照设计（交付即用）

已按工单要求撰写一页可直接交付用户的引导拍摄单：[AG02B_CAPTURE_GUIDE.md](file:///G:/NRK-Spatial/ResearchLab/research/spatial/live-multiframe/antigravity/AG02B/AG02B_CAPTURE_GUIDE.md)，涵盖：
- 2 个静态多层场景（室内近景桌面静物 + 室外静止立柱/建筑），固定焦段 `1x` 与起始构图；
- 每场景 4 组严格对照（静止 / 纯转动 / 横移约 10 cm / 横移约 20 cm），共 8 段 Live Photo；
- 明确了快门前后缓冲动作节奏、关闭水印与保留原件规范、可选 20 cm 终点高分辨率独立参考照、阴性/阳性对照验收门槛与失败排查流程。

本轮按工单要求**只设计、不等补拍**，等待 Codex 复核并决定是否进入下一阶段采拍验证。
