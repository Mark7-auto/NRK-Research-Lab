# AG-02 交接报告（AG02_HANDOFF.md）

- **任务编号**：AG-02（R1-A：真实 Live Photo 视差与新增静态背景验证）
- **原工单**：`ResearchLab/research/spatial/live-multiframe/AG02_WORK_ORDER.md`
- **负责人**：前沿基米
- **完成时间**：2026-12-18 20:00（+08:00）
- **当前状态**：**待审阅**
- **工作目录**：`ResearchLab/research/spatial/live-multiframe/antigravity/AG02/`（新增 76 个文件，总占用 `19.86 MB`，远低于 `2 GiB` 上限；未改动任何外部代码、样本或 `协作/` 共享目录）

---

## 1. 核心结论与局限

### 1.1 实测核心结论（31 张真实 OPPO Find X9 Ultra Live Photo，`LP-01`..`LP-31`）
1. **解码成功率**：`31 / 31` 全部正确提取内嵌 MP4、旋转元数据与真实 PTS（`decode_failed = 0`）。
2. **分组统计（`v2_watermark_masked`，与 `v1_frozen` 阈值完全一致，仅开启静态水印底栏屏蔽）**：
   - `debug6`（6 张：`LP-25, 26, 27, 29, 30, 31`）：`0 candidate / 0 uncertain / 6 not_suitable`。
   - `holdout25`（25 张：`LP-01..24, 28`）：自动几何门控输出 `2 candidate`（`LP-06`、`LP-09`）、`8 uncertain`、`15 not_suitable`。
3. **可靠静态平移视差（`>= 1%` 画幅）真实数量为 `0 / 31`**：
   - 自动门控筛出的 `LP-06`、`LP-09` 经视觉审计、敏感度分析与第三帧验证，均确认为**手持近景刚体物体大幅移动伪正例**（用户在静止背景前大幅移动左手托持的徕卡相机，`dyn_outlier = 33.3% / 30.8%`；敏感度扫描中 9 组 ±25% 参数扰动均 `0` 变化，唯独 `dyn_max` 从 `0.35` 收紧至 `0.25` 将两者全部降级，使自动候选归零）。
   - 其余 21 张 `not_suitable` 与多数 `uncertain` 样本在剥离全局单应性（纯旋转 / 变焦 / EIS）后净视差多在 `0.00%–0.21%`。
4. **新增静态背景信息独立验证（原生分辨率三帧 `t_ref / t_best / t_verify`，与视差潜力分开统计）**：
   - 8 张进入验证的样本中，`LP-06` 与 `LP-09` 均未通过（`ver_zncc = 0.132 / 0.108`，`verified_rois = 0`）。
   - 仅 **`2 / 31`** 处于 `uncertain` 区间的静态样本通过了第三帧像素一致性验证：**`LP-17`**（静置 LOMO 相机，`nf = 0.46% W`，`bg_mad = 2.11`，`ver_zncc = 0.982`，`11 ROIs`）与 **`LP-15`**（秋日树林前后层树干，`nf = 0.35% W`，`bg_mad = 9.29`，`ver_zncc = 0.954`，`13 ROIs`）。肉眼 ROI 放大核查确认两者确有真实新增静态背景露出，但宽度仅约 **原生 4–6 px**，远不足以支撑“扩大 2–3× 可用空间移动范围”的工程目标。
5. **重大实证工程发现（OEM 静态水印底栏陷阱）**：
   - `LP-01`..`LP-12` 与 `LP-31`（13/31 张）的内嵌 MP4 视频帧底部硬编码烘焙了约 `11.7%` 高度的静止白底哈苏水印栏（`temporal_std = 0.00`）。
   - 未屏蔽时（归档于 `outputs/full31_v1_unmasked/`），RANSAC 单应性会锁死在静止水印上，在 `LP-01, 03, 04, 05, 07, 08` 上制造了高达 `114 px` 的 **6 个虚假 `candidate`**；开启无监督静态底栏裁剪后（零阈值改动），6 个假阳性全部消除，且对 18 张无水印样本实现 **0 误裁**。

### 1.2 实测与模拟的区别声明
- **真实样本结论（唯一科学依据）**：以上所有统计、视差幅值（仅报告 `px` 与 `%` 轴向占比，无 cm）、敏感度与遮挡验证结论均来自 31 张真实手机拍摄样本 `LP-01`..`LP-31`，无任何合成数据混入。
- **解析式数值模拟（仅用于代码逻辑单测）**：`tests/test_ag02.py` 中的 `test_04`（纯旋转）、`test_05`（局部 20% 动态物体）与 `test_06`（真实横向平移）为解析式三维投影单测，仅用于验证几何求解器与分类规则在理想输入下无实现缺陷，不作为真实场景结论依据。

### 1.3 研究局限
- 样本池全部来自单一机型（OPPO Find X9 Ultra）且为普通无引导随手拍，尚未包含“用户刻意横向轻微平移 10–20 cm”的引导拍摄样本。
- 本地无 OpenCV（`cv2`），采用自研纯 PyTorch/NumPy GPU 5 层金字塔 KLT + DLT RANSAC；虽通过确定性与解析式几何单测，但相比工业级特征匹配在极端运动模糊（如 `LP-01`）下仍有提升空间。
- 无真实多视角真值（GT）相机位姿，因此不报告分类准确率，仅报告可复现几何量、敏感度稳定性与第三帧图像一致性。

---

## 2. 代码与文件改动清单（全部相对 `G:\NRK-Spatial`）

仅在授权隔离目录 `ResearchLab/research/spatial/live-multiframe/antigravity/AG02/` 内新增文件，未修改仓库其他任何文件：

- **算法原型源码**：
  - `ResearchLab/research/spatial/live-multiframe/antigravity/AG02/src/__init__.py`
  - `ResearchLab/research/spatial/live-multiframe/antigravity/AG02/src/container.py`（Motion Photo MP4 提取、旋转/PTS 解析、无监督静态水印底栏检测裁剪）
  - `ResearchLab/research/spatial/live-multiframe/antigravity/AG02/src/tracking.py`（4×4 网格分层 Shi-Tomasi + GPU 5 层金字塔前后向 KLT）
  - `ResearchLab/research/spatial/live-multiframe/antigravity/AG02/src/geometry.py`（DLT H/F RANSAC、Torr GRIC、净视差、深度相关、留一法与跨帧主轴一致性）
  - `ResearchLab/research/spatial/live-multiframe/antigravity/AG02/src/depth_cue.py`（离线加载本地缓存 `Depth-Anything-V2-Small-hf`）
  - `ResearchLab/research/spatial/live-multiframe/antigravity/AG02/src/disocclusion.py`（原生分辨率背景配准 + 排除 6% 边框 + 第三帧 `t_verify` 独立验证）
  - `ResearchLab/research/spatial/live-multiframe/antigravity/AG02/src/analyzer.py`（样本分析、冻结阈值分类与 10 组敏感度扫描）
  - `ResearchLab/research/spatial/live-multiframe/antigravity/AG02/src/visualize.py`（8 联图对比可视化：原图、关键帧、残差轨迹、热图、原生 ROI 三帧放大与差异图）
  - `ResearchLab/research/spatial/live-multiframe/antigravity/AG02/src/cli.py`（批处理与单样本 CLI 入口）
- **配置与文档**：
  - `ResearchLab/research/spatial/live-multiframe/antigravity/AG02/config_v1_frozen.json`（`debug6` 后冻结的原始阈值配置）
  - `ResearchLab/research/spatial/live-multiframe/antigravity/AG02/config_v2_watermark_masked.json`（同阈值 + `mask_static_watermark: true`）
  - `ResearchLab/research/spatial/live-multiframe/antigravity/AG02/README.md`
  - `ResearchLab/research/spatial/live-multiframe/antigravity/AG02/AG02_REPORT.md`
  - `ResearchLab/research/spatial/live-multiframe/antigravity/AG02/AG02_TEST_RESULTS.md`
  - `ResearchLab/research/spatial/live-multiframe/antigravity/AG02/AG02_HANDOFF.md`
- **自动化测试**：
  - `ResearchLab/research/spatial/live-multiframe/antigravity/AG02/tests/test_ag02.py`（9 项单元测试）

---

## 3. 关键证据相对路径

- **主报告**：`ResearchLab/research/spatial/live-multiframe/antigravity/AG02/AG02_REPORT.md`
- **测试记录**：`ResearchLab/research/spatial/live-multiframe/antigravity/AG02/AG02_TEST_RESULTS.md`
- **31 样本汇总表（无隐私/GPS 字段）**：`ResearchLab/research/spatial/live-multiframe/antigravity/AG02/AG02_RESULTS.csv`
- **逐帧指标（31 份 JSON）**：`ResearchLab/research/spatial/live-multiframe/antigravity/AG02/outputs/per_frame/LP-01_per_frame.json` .. `LP-31_per_frame.json`
- **原生遮挡验证详表**：`ResearchLab/research/spatial/live-multiframe/antigravity/AG02/outputs/full31/disocclusion_details.json`
- **10 组敏感度扫描**：`ResearchLab/research/spatial/live-multiframe/antigravity/AG02/outputs/sensitivity/sensitivity_report.json`
- **未去水印 `v1` 对照归档**：`ResearchLab/research/spatial/live-multiframe/antigravity/AG02/outputs/full31_v1_unmasked/`
- **7 组代表性对照图**：
  - `ResearchLab/research/spatial/live-multiframe/antigravity/AG02/figures/LP-17_uncertain_verified_new_bg.png`（最干净静态微视差 + 原生 ~6 px 新背景）
  - `ResearchLab/research/spatial/live-multiframe/antigravity/AG02/figures/LP-15_uncertain_verified_new_bg.png`（秋日树林前后层微视差 + 原生 ~5 px 新背景）
  - `ResearchLab/research/spatial/live-multiframe/antigravity/AG02/figures/LP-06_candidate_unverified_or_weak.png`（手持徕卡相机动态前景伪正例 #1）
  - `ResearchLab/research/spatial/live-multiframe/antigravity/AG02/figures/LP-09_candidate_unverified_or_weak.png`（手持徕卡相机动态前景伪正例 #2）
  - `ResearchLab/research/spatial/live-multiframe/antigravity/AG02/figures/LP-05_not_suitable_unverified_or_weak.png`（大缩放 21.3% + 原水印假阳性反例）
  - `ResearchLab/research/spatial/live-multiframe/antigravity/AG02/figures/LP-18_uncertain_unverified_or_weak.png`（64.6 px 大光流无一致视差反例）
  - `ResearchLab/research/spatial/live-multiframe/antigravity/AG02/figures/LP-30_not_suitable_unverified_or_weak.png`（低纹理天空 25% 覆盖率反例）

---

## 4. 测试结果汇总

- **运行环境**：Python `3.12.10`、`torch 2.8.0+cu128`（RTX 4060 Laptop 8 GB）、`numpy 2.5.5`、`Pillow 13.0.0`、`transformers 4.57.6`，全程离线无新装依赖。
- **自动化测试**：`9 / 9 PASS`（耗时 `15.329s`）：
  - `test_01` 非法/损坏容器优雅报错：PASS
  - `test_02` 真实样本旋转与 PTS 解析：PASS
  - `test_03` 低纹理自动降级：PASS
  - `test_04` [解析式单测] 3.5° 纯旋转不误判：PASS
  - `test_05` [解析式单测] 20% 局部动态物体不误判：PASS
  - `test_06` [解析式单测] 真实横向平移检出：PASS
  - `test_07` 真实样本重复运行确定性：PASS
  - `test_08` 全部 31 个原始样本 SHA-256 只读完整性：PASS
  - `test_09` 静态水印底栏检测（`LP-01` 裁切 `11.7%`，`LP-17` 裁切 `0%`）：PASS
- **全量批处理耗时**：31 样本 + 8 样本原生遮挡验证 + 10 组敏感度扫描 + 7 组图约 `3m 14s`。

---

## 5. 复跑命令

```powershell
Set-Location 'G:\NRK-Spatial\ResearchLab\research\spatial\live-multiframe\antigravity\AG02'
$py = 'E:\NRK-Research-Lab\.venv\b01-depth\Scripts\python.exe'

# 1. 运行全部 9 项自动化测试（含 31 样本 SHA-256 完整性核查）
& $py -B -m unittest tests/test_ag02.py -v

# 2. 复现 v2_watermark_masked 全量 31 样本分析 + 原生遮挡验证 + 敏感度扫描 + 可视化
& $py -B -m src.cli run-batch `
  --manifest 'G:\NRK-Spatial\ML-SHARP\test-library\live-raw\live_manifest.json' `
  --config 'G:\NRK-Spatial\ResearchLab\research\spatial\live-multiframe\antigravity\AG02\config_v2_watermark_masked.json' `
  --out-dir 'G:\NRK-Spatial\ResearchLab\research\spatial\live-multiframe\antigravity\AG02\outputs\full31' `
  --per-frame-dir 'G:\NRK-Spatial\ResearchLab\research\spatial\live-multiframe\antigravity\AG02\outputs\per_frame' `
  --csv-out 'G:\NRK-Spatial\ResearchLab\research\spatial\live-multiframe\antigravity\AG02\AG02_RESULTS.csv' `
  --figures-dir 'G:\NRK-Spatial\ResearchLab\research\spatial\live-multiframe\antigravity\AG02\figures' `
  --sensitivity-out 'G:\NRK-Spatial\ResearchLab\research\spatial\live-multiframe\antigravity\AG02\outputs\sensitivity\sensitivity_report.json'
```

---

## 6. 待决问题（供 Codex 审阅拍板）

1. **路线决策（是否暂缓 AG-03，先做 5–8 张 AG-02B 引导拍摄对照）**：当前 31 张普通无引导随手拍样本已触发 AG-01 Gate-1 止损条件（强静态候选 `0/31`，最干净弱样本 `LP-17`/`LP-15` 仅露出 `4–6 px` 窄带）。建议先用现有管线零改动测试 5–8 张“刻意横向平移 10–20 cm”的静态多层场景 Live Photo；仅当引导样本 `>= 50%` 达到 `>= 1%` 静态视差与 `>= 15 px` 原生新背景时再进入引导模式 AG-03，否则正式终止 Live Photo 多帧背景补充路线。
2. **前置防护固化**：是否将本轮发现的 **静态水印/底栏自动屏蔽** 与 **动态外点上限收紧（`dyn_max <= 0.25`）+ 第三帧背景验证** 纳入后续空间多帧管线必选门控规范。
