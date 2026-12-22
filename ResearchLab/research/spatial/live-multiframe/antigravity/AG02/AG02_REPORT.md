# NRK Live Spatial Reconstruction — AG-02（R1-A）真实 Live Photo 视差与新增静态背景验证报告

> **研究成员**：前沿基米（NRK Spatial 前沿算法研究）  
> **审阅对象**：Codex / 项目负责人  
> **实验样本**：31 张真实 OPPO Find X9 Ultra (`PMA110`) Motion Photo（`LP-01`..`LP-31`，涵盖 14 mm–230 mm 焦段，含 1 张编辑后变体 `LP-31`）  
> **日期**：2026-12-18

---

## 0. 开篇执行摘要（直答核心结论）

| 核心问题 | 实证结论（31 张真实 OPPO Live Photo） |
| :--- | :--- |
| **1. 有效解码样本数** | **`31 / 31`**（`decode_failed = 0`，100% 正确提取内嵌 MP4、旋转元数据与真实 PTS） |
| **2. 可靠静态平移视差候选数** | 自动化静态几何门控（`v2_watermark_masked`）检出 **`2 / 31` `candidate`**（`LP-06`、`LP-09`）、`8 / 31` `uncertain`、`21 / 31` `not_suitable`。**但经视觉审计与第三帧验证，`LP-06` 与 `LP-09` 均为“手持近景物体大幅移动”伪正例**；在当前 31 张普通无引导随手拍样本中，**具备可靠强静态平移视差（`>= 1%` 画幅）的真实样本为 `0 / 31`**。 |
| **3. 遮挡解除新增静态背景验证数** | 在 8 张进入原生分辨率三帧验证（`t_ref / t_best / t_verify`）的样本中：**`LP-06`、`LP-09` 均未通过验证**（`ver_zncc = 0.108–0.132`）；**仅 `2 / 31` 处于 `uncertain` 区间的样本（`LP-17`、`LP-15`）通过了第三帧一致性验证**（`ver_zncc = 0.982` / `0.954`）。视觉放大核查确认两者确有真实但极窄的新增背景露出（原生约 `4–6 px`，占画幅 `0.35%–0.46%`），**远不足以支撑“扩大 2–3× 可用空间移动范围”的工程目标**。 |
| **4. 实证发现的三大核心误判风险** | ① **OEM 烘焙静态水印底栏陷阱**（`LP-01`..`LP-12`, `LP-31` 的 MP4 帧自带约 `11.7%` 高度的静止白底水印栏，未屏蔽时在 `v1_frozen` 中制造了 **6 个高达 `114 px` 的虚假 `candidate`**）；<br>② **手持近景刚体大幅运动伪装成静态视差**（`LP-06`、`LP-09`，占画面 `31%–33%`，可同时骗过 `H` 残差、`GRIC`、`depth_rho` 和跨帧方向一致性，需靠动态外点收紧与第三帧 `t_verify` 拦截）；<br>③ **大光流纯旋转 / 变焦 / EIS 裁切**（如 `LP-05` `68 px` 光流 + `21.3%` 缩放、`LP-25` `46 px` 纯旋转、`LP-30` `56 px` 低纹理天空，剔除单应性后真实视差均 `<= 0.20%`）。 |
| **5. 是否建议继续投入 AG-03** | **不建议直接基于当前 31 张“普通无引导随手拍 Live Photo”启动 AG-03 多帧高斯融合研发**（触发 AG-01 预设的 Gate-1 止损条件）。建议改为两步走：① 立即将 **静态水印屏蔽 + 运动门控 + 自动降级单帧 SHARP** 固化为产品级安全底线；② 先开展 **AG-02B 极小规模“轻量横向平移引导拍摄”对照实验（5–8 张）**，再决定是否立项“引导拍摄版 AG-03”。 |
| **6. 推翻本建议的明确证据条件** | 若在 5–8 张“用户在拍摄瞬间刻意横向轻微平移约 10–20 cm”的引导 Live Photo 中，超过 `50%` 样本在关闭或默认开启防抖下仍能稳定输出 **`>= 1.0%` 静态视差** 且在第三帧验证出 **`>= 15 px` 原生宽度** 的清晰新增静态背景，则说明瓶颈在于“无引导随手拍习惯”而非手机 Live Photo 硬件/EIS 限制，可转入“引导模式 AG-03”；反之，若引导拍摄依然被 EIS 抹平或出现严重卷帘/模糊，则应正式终止 Live Photo 多帧背景补充路线。 |

---

## 1. 实验设计与方法透明说明

### 1.1 样本划分与协议防泄露
严格遵循工单协议，31 张真实样本在编写任何阈值前即固定划分为两批：
- **调参验证集（`debug6`，6 张）**：`LP-25, LP-26, LP-27, LP-29, LP-30, LP-31`（覆盖纯旋转、轻微手持抖动、低纹理天空、编辑后变体）。仅用于打通流程与检查 5 层金字塔 KLT 对 `40–60 px` 大光流的跟踪能力，随后冻结参数配置 [`config_v1_frozen.json`](file:///G:/NRK-Spatial/ResearchLab/research/spatial/live-multiframe/antigravity/AG02/config_v1_frozen.json)。
- **留出评估集（`holdout25`，25 张）**：`LP-01`..`LP-24` 与 `LP-28`，在冻结阈值后一次性跑完并输出完整指标。

### 1.2 核心算法管线（纯 PyTorch/NumPy GPU 实现）
因本地环境无 `cv2` 且严禁安装新包，本原型在 [`src/`](file:///G:/NRK-Spatial/ResearchLab/research/spatial/live-multiframe/antigravity/AG02/src) 中实现了端到端确定性管线：
1. **容器解析与真实时间戳**（`src/container.py`）：提取 OPPO Motion Photo 内嵌 MP4、解码旋转元数据（`-90°`/`0°`）与真实 PTS；优先按 XMP `PresentationTimestampUs` 定位主照片参考帧 `t_ref`（结合清晰度邻域微调）。
2. **网格分层特征与 5 层金字塔 KLT + 前后向一致性**（`src/tracking.py`）：在 `4×4` 网格上分层提取 Shi-Tomasi 角点，使用 5 层高斯金字塔 KLT 进行前向+后向跟踪（前后向误差阈值 `<= 1.5 px`），记录跟踪数与 16 宫格覆盖率。
3. **全局运动剥离与视差几何度量**（`src/geometry.py`）：
   - 采用 DLT + RANSAC 分别估计单应性 `H`（吸收纯旋转、缩放、平移平面、EIS 全局裁切）与基础矩阵 `F`（允许非平面三维视差）。
   - 计算静态子集 `H` 残差（中位数与 P90）、`F` 极线残差、Torr `GRIC(H) - GRIC(F)`（`> 0` 说明三维非共面模型显著优于单应性）、动态外点占比（`F` 外点率）、缩放偏差（`zoom_scale_dev`）。
   - 结合离线缓存 `Depth-Anything-V2-Small` 相对逆深度（`src/depth_cue.py`），计算近景与远景 `H` 残差向量的净差值 `nf_mag_px` 及其占对应画幅轴向的百分比 `nf_pct_axis`（**仅报告 `px` 与 `%`，不虚构厘米物理尺度**）、残差幅值与逆深度的 Spearman 相关系数 `depth_rho`、去单格留一法稳定性 `loo_ratio`，以及多关键帧间视差主轴的跨帧方向一致性 `cross_frame_dir_consistency`。
4. **独立第三帧遮挡解除验证**（`src/disocclusion.py`）：在**原生分辨率**（`1296×1944` / `1296×1728`）下，仅用背景深度层特征拟合背景单应性 `H_bg`，将 `t_best` 与独立验证帧 `t_verify` 反向映射至 `t_ref` 坐标系；严格排除画幅外缘 6% 边框区域，仅在前景边缘附近筛选“背景对齐稳定（`bg_mad <= 15`）+ 前景遮挡区出现显著新纹理（`fg_reveal_mad >= 16`）+ `t_best` 与 `t_verify` 独立像素一致（`ver_zncc >= 0.70` 且 `ver_mad <= 15`）”的 ROI。

### 1.3 重大实证发现与 `v1_frozen` → `v2_watermark_masked` 变更全披露

在首次使用冻结配置 `config_v1_frozen.json` 跑完全量 31 样本时，系统输出了 `7` 个 `candidate`（`LP-01, 03, 04, 05, 07, 08, 09`）。但在人工复核 `v1` 对比图时，我们立即发现了一个**此前任何文档都未预料到的真实工程陷阱**：

> **OPPO Find X9 Ultra 拍出的带哈苏相框 Live Photo（`LP-01`..`LP-12` 及 `LP-31`，共 13/31 张），其内嵌 MP4 视频流的每一帧底部都硬编码烘焙了约 `11.7%` 高度的静止白底水印栏（`OPPO Find X9 Ultra | HASSELBLAD`）！**

该水印栏在整段视频中时间标准差 `temporal_std = 0.00`（完全静止），而上方真实画面随手持晃动存在 `15–90 px` 的正常全局光流。当未屏蔽该水印栏时，RANSAC 拟合的单应性矩阵 `H` 会锁死在静止高对比度水印文字上（`flow = 0`），导致上方原本纯旋转/缩放的真实画面产生高达 `10–114 px` 的**虚假非平面残差**，且因为水印位于底部（常被单目深度模型赋予高逆深度），竟然还能同时通过 `GRIC`、`depth_rho` 和 `dir_cons` 检查！

为彻底消除这一非物理干扰且**不触碰任何分类阈值**，我们在 [`src/container.py`](file:///G:/NRK-Spatial/ResearchLab/research/spatial/live-multiframe/antigravity/AG02/src/container.py) 中新增了纯无监督的**静态底栏检测器**（检测图像底部连续行满足高亮/纯黑且跨帧时间标准差 `<= 0.8` 灰度级的静止条带，仅当高度占 `3%–22%` 时自动裁去），并生成 [`config_v2_watermark_masked.json`](file:///G:/NRK-Spatial/ResearchLab/research/spatial/live-multiframe/antigravity/AG02/config_v2_watermark_masked.json)（**所有几何与分类阈值与 `v1_frozen` 100% 保持一致，仅开启 `mask_static_watermark: true`**）。未去水印的 `v1` 原始结果完整归档于 `outputs/full31_v1_unmasked/` 以备核查。

#### `v1_frozen`（未去水印）vs `v2_watermark_masked`（自动去静态水印）对照表

| 样本 ID | 水印裁切占比 | `v1` 状态 & `nf_pct_axis` | `v2` 状态 & `nf_pct_axis` | 变化机理说明 |
| :--- | :---: | :--- | :--- | :--- |
| `LP-01` | `11.72%` | `candidate` (`15.45%` / `100.2 px`) | `uncertain` (`1.03%` / `5.9 px`) | 去除静止底栏后虚假 `100 px` 视差崩塌；残余 `1.03%` 伴随 `4.2%` 缩放且背景对齐失败 |
| `LP-03` | `11.72%` | `candidate` (`3.97%` / `19.4 px`) | `not_suitable` (`0.01%` / `0.06 px`) | 100% 为水印伪影，真实画面几乎纯旋转/静止 |
| `LP-04` | `11.72%` | `candidate` (`1.95%` / `8.6 px`) | `not_suitable` (`0.08%` / `0.36 px`) | 100% 为水印伪影（连 `v1` 的 `verified_new_bg` 也是水印边缘错位假象！） |
| `LP-05` | `11.56%` | `candidate` (`17.74%` / `114.0 px`) | `not_suitable` (`0.10%` / `0.59 px`) | `68 px` 光流 + `21.3%` 变焦缩放，去水印后真实视差归零 |
| `LP-07` | `11.72%` | `candidate` (`8.68%` / `37.0 px`) | `not_suitable` (`0.09%` / `0.53 px`) | 100% 为水印伪影，真实画面低纹理覆盖不足 |
| `LP-08` | `11.72%` | `candidate` (`2.26%` / `10.2 px`) | `uncertain` (`0.10%` / `0.41 px`) | 去水印后真实视差骤降 25 倍 |
| `LP-10` | `11.72%` | `uncertain` (`1.50%`, `ver=3`) | `not_suitable` (`0.04%` / `0.22 px`) | `v1` 的 3 个“新增背景 ROI”全为水印引发的伪影 |
| `LP-11` | `11.72%` | `uncertain` (`0.79%`, `ver=6`) | `not_suitable` (`0.04%` / `0.15 px`) | `v1` 的 6 个“新增背景 ROI”全为水印引发的伪影 |
| `LP-06` | `11.72%` | `not_suitable` (`dyn=37.6%`) | `candidate` (`15.56%`, `dyn=33.3%`) | 去水印后手持相机动态外点略降至 `33.3%`（擦线过 `35%`），但第三帧验证直接驳回 |
| `LP-09` | `11.72%` | `candidate` (`7.87%`, `dyn=31.2%`) | `candidate` (`9.85%`, `dyn=30.8%`) | 手持徕卡相机大幅移动，第三帧验证直接驳回 |
| `LP-13`..`LP-30` | `0.00%` | 全部无水印 | **逐字节完全一致** | 静态水印检测器对 18 张无水印样本实现 **0 误裁切** |

---

## 2. 全量 31 样本分组统计与指标分析（`v2_watermark_masked`）

完整逐样本指标表见：[AG02_RESULTS.csv](file:///G:/NRK-Spatial/ResearchLab/research/spatial/live-multiframe/antigravity/AG02/AG02_RESULTS.csv)，逐帧指标见 `outputs/per_frame/LP-01..31_per_frame.json`。

### 2.1 `debug6` vs `holdout25` 分开统计

| 数据子集 | 样本数 | 解码成功 | `candidate`（自动） | `uncertain` | `not_suitable` | 视觉审计后强静态候选（`>=1%`） | 第三帧验证微弱新背景（`0.35%–0.46%`） |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **`debug6`** (`LP-25,26,27,29,30,31`) | 6 | 6 | 0 | 0 | 6 | **0** | **0** |
| **`holdout25`** (`LP-01..24, 28`) | 25 | 25 | 2 (`LP-06, LP-09`) | 8 | 15 | **0** | **2** (`LP-15, LP-17`) |
| **合计 (`Total`)** | **31** | **31** | **2** | **8** | **21** | **0** | **2** |

### 2.2 关键样本指标详表（含自动候选、全部不确定样本及典型反例）

| 样本 | 分组 | 状态（自动） | 跟踪数 / 覆盖率 | 光流中位 (`px`) | `H` 残差 P90 (`px`) | `GRIC_diff` | 净视差 (`px` / `%轴`) | `depth_rho` | 跨帧一致 `dir_cons` | 动态外点 `dyn_out` | 缩放偏差 `zoom` | 独立遮挡验证 | 视觉复核定性 |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :--- |
| `LP-06` | holdout | `candidate` | `93 / 0.75` | `18.9` | `92.98` | `+96.0` | `89.2 / 15.56%` | `0.660` | `0.819` | **`33.3%`** | **`46.2%`** | `unverified (0)` | **伪正例：左手托徕卡相机大幅上移旋转** |
| `LP-09` | holdout | `candidate` | `253 / 0.94` | `11.9` | `51.28` | `+113.6` | `49.9 / 9.85%` | `0.677` | `0.963` | **`30.8%`** | `4.0%` | `unverified (0)` | **伪正例：手持徕卡相机向左上逼近镜头** |
| `LP-17` | holdout | `uncertain` | `387 / 1.00` | `44.9` | `2.55` | `-11.6` | `2.25 / 0.46%` | `0.511` | `0.849` | `0.3%` | `0.6%` | **`verified (11)`** | **最干净真实静态微视差（LOMO静置，原生~6px）** |
| `LP-15` | holdout | `uncertain` | `224 / 1.00` | `19.2` | `2.26` | `+45.2` | `1.95 / 0.35%` | `0.601` | `0.981` | `4.0%` | `0.6%` | **`verified (13)`** | **真实微弱静态视差（秋日树干前后层，原生~5px）** |
| `LP-01` | holdout | `uncertain` | `115 / 0.63` | `76.9` | `6.90` | `+16.7` | `5.87 / 1.03%` | `0.565` | `0.687` | `0.0%` | `4.2%` | `bg_align_failed` | 大幅运动模糊 + 4.2% 缩放，背景无法稳健配准 |
| `LP-18` | holdout | `uncertain` | `320 / 1.00` | `64.6` | `2.54` | `-62.7` | `2.21 / 0.33%` | `0.419` | `0.000` | `2.2%` | `0.3%` | `unverified (0)` | 大光流平移微弱，无跨帧一致方向 |
| `LP-21` | holdout | `uncertain` | `171 / 0.81` | `3.3` | `2.05` | `-24.6` | `1.03 / 0.21%` | `0.615` | `0.816` | `7.0%` | `1.2%` | `not_run` | 极微弱视差（`0.21%`） |
| `LP-05` | holdout | `not_suitable` | `202 / 0.75` | `68.0` | `0.63` | `-220.5` | `0.59 / 0.10%` | `0.471` | `0.000` | `1.0%` | **`21.3%`** | `unverified (0)` | **反例：大幅变焦/EIS 裁切 + 原水印陷阱** |
| `LP-25` | debug6 | `not_suitable` | `148 / 0.69` | `46.3` | `0.47` | `-179.3` | `0.10 / 0.02%` | `0.109` | `0.000` | `0.0%` | `8.0%` | `not_run` | **反例：大光流纯旋转，H 残差仅 `0.47 px`** |
| `LP-30` | debug6 | `not_suitable` | `82 / 0.25` | `56.2` | `2.21` | `+5.0` | `1.03 / 0.20%` | `0.442` | `0.000` | `1.2%` | `1.6%` | `unverified (0)` | **反例：低纹理天空场景，空间覆盖率仅 `25%`** |
| `LP-31` | debug6 | `not_suitable` | `0 / 0.00` | `0.0` | `0.00` | `-999` | `0.00 / 0.00%` | `0.000` | `0.000` | `100%` | `0.0%` | `not_run` | **反例：相册编辑导出变体，静态画面无有效追踪** |

> 其余 17 张 `not_suitable` 样本（`LP-02, 03, 04, 07, 10, 11, 12, 14, 16, 19, 20, 22, 24, 26, 27, 28, 29`）的 `best_nf_pct_axis` 全部落在 `0.00%–0.16%` 之间，表明在真实手持拍照的 1–3 秒缓冲窗口内，绝大多数照片的相机运动可被单应性矩阵以 `< 1.5 px` P90 误差完整吸收（纯旋转 / 极微基线 / 平面远景 / EIS 强稳像）。

---

## 3. 阈值敏感度扫描（10 组扰动）

完整记录见：[sensitivity_report.json](file:///G:/NRK-Spatial/ResearchLab/research/spatial/live-multiframe/antigravity/AG02/outputs/sensitivity/sensitivity_report.json)。

| 敏感度变体 | 调整参数 | `candidate` | `uncertain` | `not_suitable` | 变化样本 |
| :--- | :--- | :---: | :---: | :---: | :--- |
| `baseline_frozen` | 基准冻结阈值（`v2_watermark_masked`） | 2 | 8 | 21 | — |
| `nf_pct_minus25` / `plus25` | `candidate_min_nf_pct_axis`: `0.45%` / `0.75%` | 2 / 2 | 8 / 8 | 21 / 21 | **0 个变化** |
| `h_p90_minus25` / `plus25` | `candidate_min_h_p90_px`: `1.65` / `2.75 px` | 2 / 2 | 8 / 8 | 21 / 21 | **0 个变化** |
| `depth_rho_0.20` / `0.40` | `candidate_min_depth_rho`: `0.20` / `0.40` | 2 / 2 | 8 / 8 | 21 / 21 | **0 个变化** |
| `dir_cons_0.60` / `0.80` | `candidate_min_dir_consistency`: `0.60` / `0.80` | 2 / 2 | 8 / 8 | 21 / 21 | **0 个变化** |
| `dyn_max_0.45` | `candidate_max_dynamic_ratio`: `0.45` | 2 | 8 | 21 | **0 个变化** |
| **`dyn_max_0.25`** | **`candidate_max_dynamic_ratio`: `0.25`** | **0** | **10** | **21** | **`LP-06`, `LP-09` 全部降级** |

**关键结论**：分类结果在视差幅值、残差、深度相关性与方向一致性的 ±25% 宽幅扰动下**完全不变**（稳健性极高）；唯一触发变化的阈值是 `dyn_max` 从 `0.35` 收紧至 `0.25`，瞬间将仅有的 2 个自动候选全部剔除——这从统计学上独立印证了 **`LP-06` 与 `LP-09` 实质上是高动态外点样本，而非静态场景视差样本**。

---

## 4. 新增静态背景信息独立验证（与视差潜力严格分离）

详细 ROI 数据见：[disocclusion_details.json](file:///G:/NRK-Spatial/ResearchLab/research/spatial/live-multiframe/antigravity/AG02/outputs/full31/disocclusion_details.json)。

| 样本 | 原生分辨率 | `t_ref -> t_best \| t_verify` (s) | 通过 ROI 数 | Top-1 ROI 坐标 (`xyxy`) | 背景对齐 `bg_mad` | 前景揭露 `fg_mad` | 第三帧 `ver_zncc` | 第三帧 `ver_mad` | 验证结论 |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :--- |
| **`LP-17`** | `1296×1728` | `1.133 -> 0.000 \| 0.133` | **11** | `(350,1195)-(532,1377)` | **`2.11`** | `35.12` | **`0.982`** | **`6.06`** | **`verified_new_bg`（真实但仅 ~4–6 px 窄带）** |
| **`LP-15`** | `1296×1728` | `1.000 -> 1.999 \| 1.866` | **13** | `(805,1195)-(987,1377)` | `9.29` | `41.17` | **`0.954`** | **`7.66`** | **`verified_new_bg`（真实但仅 ~4–5 px，伴枝叶轻晃）** |
| `LP-06` | `1296×1944` | `0.500 -> 1.082 \| 0.882` | 0 | `(896,1194)-(1078,1376)` | `13.47` | `67.05` | `0.132` | `46.85` | `unverified_or_weak`（手持相机移位导致三帧不自洽） |
| `LP-09` | `1296×1944` | `0.566 -> 0.748 \| 0.948` | 0 | `(623,466)-(805,648)` | `13.74` | `78.77` | `0.108` | `20.09` | `unverified_or_weak`（手持相机在 `t_verify` 冲入 ROI） |
| `LP-18` | `1296×1728` | `1.485 -> 0.319 \| 0.485` | 0 | `(168,740)-(350,922)` | `11.05` | `71.77` | `0.126` | `55.13` | `unverified_or_weak`（无一致背景恢复） |
| `LP-05` | `1296×1944` | `1.251 -> 0.133 \| 0.000` | 0 | `(350,285)-(532,467)` | `4.08` | `33.43` | `N/A` | `N/A` | `unverified_or_weak`（`t_verify` 仅 1 个背景内点） |
| `LP-30` | `1296×1728` | `1.499 -> 0.000 \| 0.666` | 0 | `(987,194)-(1169,376)` | `15.63` | `48.27` | `0.215` | `46.70` | `unverified_or_weak`（低纹理天空对齐不稳定） |
| `LP-01` | `1296×1944` | `1.333 -> 0.333 \| 0.500` | 0 | — | — | — | — | — | `bg_align_failed`（运动模糊导致背景单应性失败） |

### 代表性对比图索引（均含时间戳、方向、单位、残差热图与原生 ROI 局部放大）
1. **最干净静态微视差 + 窄带新背景**：[LP-17_uncertain_verified_new_bg.png](file:///G:/NRK-Spatial/ResearchLab/research/spatial/live-multiframe/antigravity/AG02/figures/LP-17_uncertain_verified_new_bg.png) — 静置在石头/落叶上的 LOMO LC-A 相机。ROI 放大清晰可见镜头左侧边缘平移约 `4–6 px`（原生），背景石头对齐误差仅 `2.11` 灰度级，`t_best` 与 `t_verify` 像素相关性 `0.982`。
2. **自然树林前后层微视差**：[LP-15_uncertain_verified_new_bg.png](file:///G:/NRK-Spatial/ResearchLab/research/spatial/live-multiframe/antigravity/AG02/figures/LP-15_uncertain_verified_new_bg.png) — 前景树干与背景草地/白树干存在约 `4–5 px`（原生）一致水平视差，`GRIC_diff = +45.16`，`ver_zncc = 0.954`。
3. **动态前景伪正例 #1**：[LP-06_candidate_unverified_or_weak.png](file:///G:/NRK-Spatial/ResearchLab/research/spatial/live-multiframe/antigravity/AG02/figures/LP-06_candidate_unverified_or_weak.png) — 广场背景静止，左手托持的徕卡相机大幅向上移动旋转；残差几乎全集中在前景手部与相机，第三帧验证 `ver_zncc = 0.132` 拦截。
4. **动态前景伪正例 #2**：[LP-09_candidate_unverified_or_weak.png](file:///G:/NRK-Spatial/ResearchLab/research/spatial/live-multiframe/antigravity/AG02/figures/LP-09_candidate_unverified_or_weak.png) — 街头背景静止，手持徕卡相机向左上逼近镜头；第 7 格 `t_verify` 中相机顶盖已大幅闯入原背景 ROI，`ver_zncc = 0.108` 拦截。
5. **大光流弱视差反例**：[LP-18_uncertain_unverified_or_weak.png](file:///G:/NRK-Spatial/ResearchLab/research/spatial/live-multiframe/antigravity/AG02/figures/LP-18_uncertain_unverified_or_weak.png) — `64.6 px` 全局光流，但几乎无跨帧一致视差方向，`ver_zncc = 0.126`。
6. **大缩放 + 原水印陷阱反例**：[LP-05_not_suitable_unverified_or_weak.png](file:///G:/NRK-Spatial/ResearchLab/research/spatial/live-multiframe/antigravity/AG02/figures/LP-05_not_suitable_unverified_or_weak.png) — 未去水印前伪造了 `114 px` 视差，去水印后露出真实本质（`68 px` 光流 + `21.3%` 变焦缩放，`nf = 0.10%`）。
7. **低纹理天空反例**：[LP-30_not_suitable_unverified_or_weak.png](file:///G:/NRK-Spatial/ResearchLab/research/spatial/live-multiframe/antigravity/AG02/figures/LP-30_not_suitable_unverified_or_weak.png) — 16 宫格有效追踪覆盖率仅 `25%`，自动降级 `not_suitable`。

---

## 5. 对 AG-01 既有假设的独立复盘与修正

| AG-01 原假设 | AG-02 实测验证结果 | 修正后的工程认知 |
| :--- | :--- | :--- |
| 假设普通 Live Photo 中会有一定比例（如 10%–30%）具备可用静态平移视差 | **被推翻**（针对无引导随手拍）：31 张真实 OPPO 样本中 `>= 1%` 强静态平移视差为 **`0 / 31`**，仅 2 张达到 `0.35%–0.46%` | 普通用户在按下快门前后习惯“端稳手机 + 轻微转腕构图”，叠加现代旗舰机强 EIS，天然缺乏真实平移基线；**绝不能假设普通随手拍 Live Photo 默认适合多帧重建** |
| 未考虑 OEM 烘焙水印会进入 MP4 视频流 | **新增关键发现**：13/31 张 OPPO Live Photo 的 MP4 视频帧底部硬编码了静止白底水印栏（`11.7%` 高度） | 任何面向消费级手机 Live Photo 的光流/SfM/几何模块，**必须把静态 UI/相框/水印条带自动检测与屏蔽作为第一道前置步骤**，否则会系统性制造灾难级假阳性 |
| 认为 `GRIC + depth_rho + 跨帧一致性` 足以排除动态前景 | **被部分推翻**：对于占画面 `30%+`、单向刚性移动的手持近景物体（`LP-06`, `LP-09`），几何+深度相关仍会漏过 | 必须叠加**更严格的动态外点门槛（`dyn_max <= 0.25`）** 与 **独立第三帧背景验证（`t_verify`）**，才能彻底拦截刚体前景运动 |
| 提出“先做零开销退化门控，不合格自动降级单帧 SHARP” | **被强力证实** | 这不是可选项，而是整个 Live Spatial 系统的核心前提；本轮产出的退化门控（含水印屏蔽）单样本仅需 `~5 s`（纯跟踪+单应性可压缩至 `< 1 s`），已具备落地价值 |

---

## 6. 下一阶段建议：不盲目推进 AG-03，先做极小规模对照实验（AG-02B）

基于当前实证结果，我们**不伪造 Top-3 强候选名单**（当前样本库中仅有 `LP-17` 与 `LP-15` 两张 `0.35%–0.46%` 弱微视差样本，不值得直接拿去做“扩大 2–3× 移动范围”的多帧高斯融合）。建议向 Codex 提议以下决策路径：

### 推荐路径：先做 AG-02B（极小规模引导拍摄对照验证，5–8 张）
- **采样需求**（完全复用现有 AG-02 代码，0 新算法开发成本，10 分钟内即可出结论）：
  - 请用户用同一台手机在**完全静态、有明确前景-背景深度分层**的场景下（如桌面摆件/静物、建筑前景柱子+远处街道），按下快门前后刻意做一次**平稳横向平移约 10–20 cm**，拍摄 `5–8` 张 Live Photo（含 2–3 张关闭防抖或常规模式对照）。
- **明确判据**：
  - 若 `>= 50%` 引导样本通过 `v2_watermark_masked`（含 `dyn_max <= 0.25`）并达到 **`nf_pct_axis >= 1.0%`** 且在原生第三帧验证出 **`>= 15 px` 宽度的新增静态背景** → 证明手机 Live Photo 容器本身可行，瓶颈仅在拍摄行为，建议进入 **“引导拍摄模式下的 AG-03 局部背景补全原型”**（同时保留普通随手拍自动降级单帧 SHARP）。
  - 若引导样本仍无法稳定获得 `>= 1%` 静态视差或因 EIS/卷帘快门导致配准崩塌 → 正式终止 Live Photo 多帧背景补充路线，将研发精力聚焦于 **单帧 SHARP + 深度/扩散补全（Inpainting）或主动双拍/环绕多视角**。
