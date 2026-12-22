# AG-02B 交接报告（AG02B_HANDOFF.md）

- **任务编号**：AG-02B（Live 独立留帧复核与引导拍摄设计）
- **原工单**：`协作/工单/AG-02B.md`（并参考 `协作/审阅/AG-02.md`）
- **负责人**：前沿基米
- **完成时间**：2026-12-19 12:15（+08:00）
- **状态**：**待审阅**
- **工作目录**：`ResearchLab/research/spatial/live-multiframe/antigravity/AG02B/`（总占用 `65.79 MB`，远低于 `2 GiB` 上限；未改动 `AG02/`、原始样本或 `协作/` 共享文件）

---

## 1. 核心结论与局限

### 1.1 三层核心结论（31 份真实 OPPO Find X9 Ultra Live Photo）
1. **可测静态视差（Stage 1，仅选择帧，保留原 v2 `dyn_max=0.35` 基准）**：
   - `31 / 31` 解码并完成时间戳预划分（最小时间隔离带 `0.0664–0.0800 s >= 0.060 s`）。
   - 自动分类：`2 candidate`（`LP-06, LP-09`，均含 `30.8%` 手持近景动态外点）、`10 uncertain`、`19 not_suitable`。在 `dyn_max = 0.25` 对照下 `LP-06, LP-09` 均降为 `uncertain`（`0 candidate`）。
   - **可靠 `>= 1%` 静态平移视差候选为 `0 / 31`**。
2. **可复核新增静态背景（Stage 2，全部预留独立验证帧 + 沿深度边界法线实测连续露出带）**：
   - **实际复核 `8 / 31`**（固定 8 份 `LP-01, 05, 06, 09, 15, 17, 18, 30`，无新增 `candidate`；其余 `23 / 31` 未复核）。
   - **静态场景中通过严格留帧复核的新增背景为 `0 / 6`**：
     - `LP-17`：Stage 1 沿 LOMO 右缘法线测得连续露出带中位宽 `5.0 ± 1.18 px`（P25–P75：`3.0–10.0 px`，去重面积 `1141 px = 0.0658%`），但全部 6 个独立留出帧 **`0 / 6`** 通过（同侧 `0 / 3`，`med_zncc = 0.339`，因微弱偏移仅发生在视频最前端极短瞬间，留出帧中该区多仍被机身遮挡）。
     - `LP-15`：Stage 1 沿树干法线测得 `6.0 ± 1.13 px`（P25–P75：`4.0–8.0 px`，去重面积 `1191 px = 0.0687%`），全部 6 个独立留出帧 **`0 / 6`** 通过（同侧 `0 / 3`，最接近帧 `f#65` `ZNCC = 0.844` 但 `stripMAD = 15.52 > 15.0`，且存在枝叶微晃）。
     - `LP-01, LP-05`：Stage 1 背景单应性失败直接拒判（`0 / 6`）；`LP-18, LP-30` 同侧 `0 / 3` 拒判。
   - **动态前景反例**：`LP-06` 同侧 `1 / 3`（`med_zncc = 0.199`）拒判；`LP-09` 虽在 `1 / 2` 同侧留出帧（`f#24`, `ZNCC=0.766, MAD=6.93`）因手掌移开露出一小条真实静态地面（`9.0 ± 1.26 px`，面积 `0.0568%`），但经 `dyn_outlier = 30.8%` 与视觉核查确认为**前景自身移动揭露背景**，必须排除在静态多帧重建正例之外。
3. **是否足够进入 AG-03 多帧融合**：**否（`0 / 31`）**。已交付一页引导拍摄对照单（2 场景 × 4 动作 = 8 段），供下一阶段验证可控横向平移是否可行。

### 1.2 实测与模拟的区别及研究局限
- **实测 vs 模拟**：全部 31 份结果、留出帧通过/失败数与法线露出带宽度均来自真实实拍样本；`tests/test_ag02b.py` 中的 `test_04`、`test_05` 为解析式合成图像单测，仅验证代码几何逻辑，不作为真实场景结论依据。
- **帧级隔离边界**：因这 31 份样本在 AG-02 中已看过，本轮只能实现严格的**帧级隔离**（已由扰动留出帧零影响测试证实），不能宣称样本级零泄露。
- **阈值审慎边界**：因缺乏真实强静态正例，不宣称分类准确率，也不将 `dyn_max = 0.25` 固化为通用最优阈值；本批无引导随手拍结论不构成永久终止 Live Photo 路线的依据。

---

## 2. 改动清单（全部相对 `G:\NRK-Spatial`，仅限 `AG02B/`）

- `ResearchLab/research/spatial/live-multiframe/antigravity/AG02B/config_ag02b_frozen.json`（SHA-256: `3da7022ed4090a5195a144ba1d0aa596dac9286f90c5f11c807f22014331d0da`）
- `ResearchLab/research/spatial/live-multiframe/antigravity/AG02B/src/__init__.py`（只读挂载 `AG02/src` 底层模块）
- `ResearchLab/research/spatial/live-multiframe/antigravity/AG02B/src/split_protocol.py`（Stage 0 时间戳预划分与 31 样本哈希核验）
- `ResearchLab/research/spatial/live-multiframe/antigravity/AG02B/src/normal_strip.py`（沿深度边界法线有方向连续露出带测量与单帧留出评估）
- `ResearchLab/research/spatial/live-multiframe/antigravity/AG02B/src/stage1_selection.py`（Stage 1 物理隔离选择帧筛查与掩码冻结）
- `ResearchLab/research/spatial/live-multiframe/antigravity/AG02B/src/stage2_verify.py`（Stage 2 全留出帧独立复核，禁止择优）
- `ResearchLab/research/spatial/live-multiframe/antigravity/AG02B/src/visualize.py`（6 联图证据图）
- `ResearchLab/research/spatial/live-multiframe/antigravity/AG02B/src/cli.py`
- `ResearchLab/research/spatial/live-multiframe/antigravity/AG02B/tests/test_ag02b.py`
- `ResearchLab/research/spatial/live-multiframe/antigravity/AG02B/README.md`
- `ResearchLab/research/spatial/live-multiframe/antigravity/AG02B/AG02B_REPORT.md`
- `ResearchLab/research/spatial/live-multiframe/antigravity/AG02B/AG02B_TEST_RESULTS.md`
- `ResearchLab/research/spatial/live-multiframe/antigravity/AG02B/AG02B_CAPTURE_GUIDE.md`
- `ResearchLab/research/spatial/live-multiframe/antigravity/AG02B/AG02B_HANDOFF.md`

---

## 3. 证据相对路径

- **主报告**：`ResearchLab/research/spatial/live-multiframe/antigravity/AG02B/AG02B_REPORT.md`
- **一页引导拍摄单**：`ResearchLab/research/spatial/live-multiframe/antigravity/AG02B/AG02B_CAPTURE_GUIDE.md`
- **测试记录**：`ResearchLab/research/spatial/live-multiframe/antigravity/AG02B/AG02B_TEST_RESULTS.md`
- **31 样本全量表**：`ResearchLab/research/spatial/live-multiframe/antigravity/AG02B/AG02B_RESULTS.csv`
- **冻结划分清单（含配置与输入哈希）**：`ResearchLab/research/spatial/live-multiframe/antigravity/AG02B/outputs/frozen_split_manifest.json`
- **Stage 1 冻结结果与掩码**：`ResearchLab/research/spatial/live-multiframe/antigravity/AG02B/outputs/stage1_selection_frozen.json`、`outputs/stage1_masks/`
- **Stage 2 全部留出帧明细**：`ResearchLab/research/spatial/live-multiframe/antigravity/AG02B/outputs/stage2_holdout_results.json`
- **8 份证据图**：`ResearchLab/research/spatial/live-multiframe/antigravity/AG02B/figures/LP-{01,05,06,09,15,17,18,30}_*.png`

---

## 4. 测试结果与复跑命令

- **自动化测试**：`5 / 5 PASS`（`20.353s`，离线运行）：
  - `test_01` 31 份原片 SHA-256 完整性：PASS
  - `test_02` 划分严格无交集与 `>= 0.06s` 时间间隔：PASS
  - `test_03` **真实样本 `LP-17` 扰动留出帧对 Stage 1 零影响防泄露测试**：PASS
  - `test_04` [解析式单测] 已知 10 px 露出带宽度与留出验证：PASS
  - `test_05` [解析式单测] 纯旋转与前景回遮拒判：PASS
- **全量批处理耗时**：`224.64s`。

```powershell
Set-Location 'G:\NRK-Spatial\ResearchLab\research\spatial\live-multiframe\antigravity\AG02B'
$py = 'E:\NRK-Research-Lab\.venv\b01-depth\Scripts\python.exe'
& $py -B -m unittest tests/test_ag02b.py -v
& $py -B -m src.cli `
  --manifest 'G:\NRK-Spatial\ML-SHARP\test-library\live-raw\live_manifest.json' `
  --config 'G:\NRK-Spatial\ResearchLab\research\spatial\live-multiframe\antigravity\AG02B\config_ag02b_frozen.json' `
  --out-root 'G:\NRK-Spatial\ResearchLab\research\spatial\live-multiframe\antigravity\AG02B'
```

---

## 5. 待决问题

1. **是否按 `AG02B_CAPTURE_GUIDE.md` 安排用户实拍 8 段可控对照样本（2 场景 × 静止/纯转/横移 10 cm/横移 20 cm）**：用于检验在主动横向平移下手机 Live Photo 能否稳定通过本冻结管线，从而决定是否立项引导模式 AG-03 或终止 Live Photo 多帧路线。
2. **动态前景与背景露出联合门控**：`LP-09` 实证表明“前景自身移开”也会在独立留出帧中露出真实的静态背景；后续若有强静态正例，需在实拍阳性样本上共同标定动态外点上限与前景刚体运动门控。
