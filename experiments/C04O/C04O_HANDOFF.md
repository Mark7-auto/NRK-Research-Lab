# C-04O 交接报告｜真实纹理恢复与几何结构联合补全

- **任务编号**：`C-04O`
- **执行角色**：构建基米（第二开发工程师）
- **提交时间**：2026-12-21T19:18+08:00
- **状态**：`待审阅`
- **唯一写目录**：`G:\NRK-Spatial\experiments\C04O\`（`56` 份清单输出，共 `25.1 MiB < 3.0 GiB`；无 `__pycache__`；未改动 `C04N`、生产工程、其他实验目录、`ResearchLab/` 或共享 `协作/` 入口，未执行 Git 写操作或手机/APK 操作）
- **定位说明**：仅桌面离线原型与三组对照评估（`N`、`只增加实拍 R`、`实拍加结构延续 O`），**未替换默认方案**。

---

## 1. 核心诊断与实现摘要

### 1.1 第 16 / 48 帧缺失拆查（固定基线与投影器，`step1_diagnose_n.py`）
以隔离 `C04N`（`4_N.npz`）为起点，将主轨迹第 `16` 帧（`+6°`）和第 `48` 帧（`-4°`）的 L0（`5.75m`）遮挡暴露像素反投影回中心图集空间拆查（`logs/step1_diagnosis_4.json`、`figures/step1_diag_adaptive_{16,48}.png`、`figures/step1_lintel_shoulder_zoom.png`）：

| 帧 | 露出区总量 | N 已覆盖 | A 供体全遮挡 | B 供体可见但配准抖动 | C 三元组稳定但被阻断/孤立 | D 图集有效但投影深度守卫/暗部遮挡 | `atlas wt<=0.25` 杂项 |
|---|---:|---:|---:|---:|---:|---:|---:|
| `adaptive_16 (+6°)` | `27,710` | `7,024` (25.3%) | `6,489` | `2,265` | **`11,300`** (54.6% 缺失) | `444` | `188` |
| `adaptive_48 (-4°)` | `17,898` | `1,821` (10.2%) | `6,208` | `1,467` | **`7,241`** (45.0% 缺失) | `951` | `210` |

- **四大核心卡点定位**：
  1. **强遮挡硬物理上限**：`adaptive_16` 肩下袖旁（`atlas y=210..375, x=405..422`）及 `adaptive_48` 头左侧大片背景，在全部 `TRAIN` 帧中仍被前景黑毛衣袖或黑发遮挡（实测 `adaptive_48` 左侧未稳定区均值为 `[45.4, 47.0, 47.7]`，仍属黑发；人像拍摄仅向单侧大幅偏移），属真实不可见（`A`）。
  2. **局部配准与全局均值筛选**：`N` 只用单组三元组与单一全局相似变换；`R/O` 改为 `TRAIN` 步长-2 采样 + `local_refine_warp`（只取静态同层背景点平滑微平移 `<= 6 px`，且采用**背景稳健中位数门控**，4 样本背景 MAE 下降 `0.7–2.6` 级，避免如 `[72..80]` 被前景移入拖高的全局均值误杀）。
  3. **N 残留的前景斜线与种子孤立**：`N` 图集中残留了沿移动人物轮廓形成的斜线屏障（`C04N` 图集人脸颊旁斜青线），会堵死后续测地扩展。本轮重建纯静态背景直方/直线屏障并从同层 `center_bg` 锚点连通，额外找回门楣角/右上白墙/门框下缘实拍（`R`）。
  4. **短缺口双端结构延续与双侧分别取色**：对 `R` 后仍缺失的短缺口（`3–85 px`），仅当两端直线方向一致（`<=7°`）、共线（横向偏差 `<=4.5 px`）、条带宽度与**双侧各自实拍材质颜色一致**（`ΔLab <= 17.5`，含受控有限宽 `4–14 px` 结构条带双端续接）时，沿直线切向延续并按两侧分别取色（`types = 2`）；低置信度（`< 0.25`）与无两端支撑区域显式回退 baseline（`types = 3` / `wt=0`）。

### 1.2 从 N 拒填区转化的实拍/推断/回退账本（`logs/build_ro_log.json`）

| 样本 / 深度层 | `N_t1` 实拍 | `R_t1` 实拍 | `O` (`t1` / `t2` / `t3`拒填) | N 原拒填去向：`R` 实拍恢复 / `O` 推断接管 / 仍回退 |
|---|---:|---:|---|---:|
| `4 L0 (5.75m)` | `16,782` | **`22,201`** | `22,201` / `6,016` / `124,155` | **`1,411` / `550` / `24,954`** |
| `4 L1 (3.78m)` | `910` | `6,304` | `6,304` / `1,586` / `86,796` | `257` / `1` / `30` |
| `4 L2 (2.56m)` | `2,634` | `8,460` | `8,460` / `3,415` / `86,527` | `35` / `25` / `107` |
| `14 L0 (0.95m)` | `172` | `6,886` | `6,886` / `2,424` / `102,144` | `89` / `8` / `9` |
| `17 L0 (0.73m)` | `79` | `2,571` | `2,571` / `1,020` / `94,724` | `3` / `0` / `63` |
| `10 L0 (37.84m)` | `0` | `7,331` | `7,331` / `4,980` / `101,043` | `0` / `0` / `0` |

> 在 `4 L0` 中，`O` 在肩侧门框内沿自动检出并桥接了 `[415.8, 191.9] -> [419.8, 244.0]`（`gap_len=52.3 px, 83 px`）及 `[326.3, 118.1] -> [328.4, 143.1]`（`24.9 px, 10 px`），严格按两侧各自木色/白墙色填充，未跨越结构线或覆盖黑毛衣。

---

## 2. 数据隔离与清单核验（严禁读取 HOLD / GAP）

- 严格沿用工单共享帧划分，先过滤再读取、零钳位：
  - 核验既有 `C04N/data/{4,14,17,10}_N.npz` 及读取日志（`test_02_c04n_and_c04o_donor_manifest_strict_train`）：**全部索引位于 `TRAIN` 区间，0 违规**（未改动 `C04N`）。
  - `C04O/data/donor_manifest.json` 顶层四样本键均严格包含 `train_indices_used`、`donor_frames_used`、`atlas_sha256`，与 `{4,14,17,10}_O.npz` 哈希及内嵌索引完全一致，与 `HOLD`/`GAP` 交集全空。
  - **重新隔离复测声明**：历史 `C04M` 曾看过部分帧，本轮 `C04O` 构建与评估属于重新隔离复测，并非全新盲测数据；真正的 `HOLD` 帧盲评留待前沿基米 / Codex 运行冻结评分。

---

## 3. 三张对照评估分表（严格 `TRAIN` 评估，无有效像素填 `NA`）

### 3.1 分表 1 · 自然露出（`TRAIN` 端极值未入库验证帧，非 `HOLD`！`logs/table1_natural_train.csv`）
> 使用严格未进入 `build_ro` `train_indices_used` 的奇数偏移 `TRAIN` 帧（如 `4: [9,11,13,15,73,75,77,79]`、`17: [9,11,61,63,65]`），按 `AG02E/frozen_eval_config.json` 完整主门槛（含 `max_roi_nearest_inlier_px=120.0`、`max_static_bg_mad=14.0`）对齐评估：

| 样本 / ROI | 候选帧 | 可评帧 / 拒评率 | `N/R/O` 前景区有效像素 | `N/R/O` 全图 MAE | `O_only` vs `N回退` MAE | 说明 |
|---|---:|---|---:|---|---|---|
| `4 / wall_behind_shoulder` | `8` | `0` / `100%` | `0 / 0 / 0` | `NA / NA / NA` | `NA / NA` | `weak_spatial_support` / `low_inliers` / `mad>14`（与 `AG02E` 现象一致） |
| `4 / wall_right_of_neck` | `8` | `0` / `100%` | `1332 / 1499 / 1612` | `NA / NA / NA` | `NA / NA` | 支持扩大至 `1612 px`，主门槛下无合格对齐帧故记 `NA` |
| `4 / wood_frame` | `8` | `0` / `100%` | `34 / 66 / 149` | `NA / NA / NA` | `NA / NA` | `R` 实拍翻倍 (`66`)、`O` 结构延续扩大至 `149 px` |
| `4 / door_panel` | `8` | `0` / `100%` | `1837 / 2065 / 2142` | `NA / NA / NA` | `NA / NA` | 同左 |
| `14 / headset_edge_ctrl` | `0` | `0` / `0%` | `0 / 122 / 136` | `NA / NA / NA` | `NA / NA` | 无独立偶数外剩余验证帧，记 `NA` |
| `17 / lamp_edge_ctrl` | `5` | `2` / `60%` | `0 / 89 / 89` | `37.89 / 43.95 / 43.95` | `94.66 / 51.89` | 台灯底座边缘单层微位移致小块实拍 `MAE` 略升（诚实保留） |
| `10 / bldg_edge_ctrl` | `0` | `0` / `0%` | `0 / 78 / 121` | `NA / NA / NA` | `NA / NA` | 奇数 `71/73/75` 与建库序列重叠，不重复作盲评 |

### 3.2 分表 2 · 人工遮挡已知背景（中心帧 ROI 端到端置黑零泄漏输入，`logs/table2_masked_known_bg.csv`）

| 样本 / ROI | 分母 `px` | `N / R / O` 支持 `px` | `O` 拒填率 | `N` 支持 MAE | `R` 支持 MAE | `O` 支持 MAE | `O` PSNR | 串色 % | `O` `lap_var` | `O` 含回退全图 MAE |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `4 / mask_wall_upper` | `2,904` | `9 / 0 / 0` | `100.0%` | `2.78` | `NA` | `NA` | `NA` | `NA` | `NA` | `192.57` |
| `4 / mask_wood_frame_vis` | `566` | `110 / 58 / 58` | `89.75%` | `78.93` | **`13.71`** | **`13.71`** | `23.79 dB` | **`0.0%`** | `195891.14` | `78.44` |
| `4 / mask_door_panel_vis` | `1,936` | `0 / 0 / 0` | `100.0%` | `NA` | `NA` | `NA` | `NA` | `NA` | `NA` | `86.11` |
| `14 / mask_headset_back_wall` | `3,360` | `0 / 0 / 0` | `100.0%` | `NA` | `NA` | `NA` | `NA` | `NA` | `NA` | `72.31` |
| `17 / mask_lamp_wall_bg` | `5,932` | `0 / 5,761 / 5,761` | `2.88%` | `NA` | **`0.81`** | **`0.81`** | **`46.48 dB`** | **`0.0%`** | `1174.71` | **`5.99`** |
| `10 / mask_bldg_facade_bg` | `3,712` | `0 / 0 / 231` | `93.78%` | `NA` | `NA` | **`2.27`** | **`38.13 dB`** | **`0.0%`** | `70889.30` | `128.32` |

> 上表体现端到端硬约束：`mask_wood_frame_vis` 被置黑切断周围锚点后，`N` 的局部推断把错位白墙涂入框内（MAE `78.93`），`R`/`O` 诚实拒填不可达中心木框、仅恢复紧邻左侧有实拍证据的边缘（MAE 降至 `13.71`，串色 `0.0%`）；`17` 与 `10` 在静态遮挡下精准恢复高保真实拍纹理（`MAE 0.81 / 2.27`，`0.0%` 串色）。

### 3.3 分表 3 · 虚拟渲染与时序/安全核查（`logs/table3_virtual_render.csv` & `logs/eval_o_summary.json`）

#### (a) `4` 号人像主轨迹第 16 帧（`+6°`）门框与肩旁综合区域（`21,150 px`，含完整回退区，对照离线参考 `C04L adaptive_16`）：
| 子集与指标 | `N` | `R`（仅增实拍） | `O`（实拍+结构延续） |
|---|---:|---:|---:|
| 完整含回退 `MAE` / `RMSE` | `7.79` / `21.28` | `7.19` / `19.84` | **`7.17` / `19.78`** |
| 完整含回退 `PSNR` | `21.57 dB` | `22.18 dB` | **`22.21 dB`** |
| **新增 `O_only` 区 (`978 px`) vs `N` 回退** `MAE` / `PSNR` | `20.40` / `16.30 dB` (N回退) | — | **`10.36` / `22.21 dB`** (-49.2% MAE) |
| **新增 `O_only` 区 (`978 px`) vs `N` 回退** `bleed%` / 前景错补 `%` | `2.45%` / `16.87%` | — | **`0.61%` / `6.24%`** |
| **新增 `O_only` 区局部清晰度** (`lap_var` / `tenengrad`) | `6979.99` / `55.78` | — | **`9835.83` / `77.00`** (+40.9% 清晰度) |
| 完整 ROI 清晰度 `lap_var` / `tenengrad` | `2938.86` / `45.39` | **`3316.61` / `45.45`** | **`3200.72` / `45.36`** |
| 共同覆盖清晰度 `lap_var` / `tenengrad` | `2417.74` / `26.42` | — | `1480.79` / `17.95`（见注1） |
| 门框断线（200 行参考）/ 中位及 P90 偏移（px） | `62` / `1.0` / `3.0` | **`60` / `1.0` / `2.0`** | **`60` / `1.0` / `2.0`** |
| 墙色侵木 / 木色侵墙（`px`，完整 ROI） | `42` / `364` | `49` / **`340`** | `49` / **`340`** |

> **注 1**：在 `O_only` 与完整含回退门框 ROI 上，`O` 与 `R` 局部清晰度（`3200.72 / 9835.83`）显著高于 `N`（`2938.86 / 6979.99`），**并非靠缩小补区或糊化画面获益**；`common_sup` 上的 `lap_var` 略降（`2417 -> 1480`）源于部分 `O` 边界引入轻量同材质接缝柔化与边缘平滑过渡。

#### (b) `4` 号人像关键前景部位抽查、固定点闪烁与滑动
- **`adaptive_16`（`+6°`）**：`face`, `black_sweater`, `hair_right`, `hair_left`, `white_collar` 在 `N / R / O` 三组均严格 **`changed_gt5_px = 0`**, `mean_diff = 0.000`；改善集中于 `shoulder_door_gap`（`N=1024 -> R=1369 -> O=1401`）与 `door_upper_lintel`（`N=876 -> R=1142 -> O=1149`）。
- **`adaptive_48`（`-4°`）**：`black_sweater`, `hair_right`, `hair_left` 为 `0`；**但 `face`（`43 -> 102 -> 119 px`, `mean_diff=0.319`）与 `white_collar`（`0 -> 78 -> 110 px`, `mean_diff=0.471`）存在轻微边界渗透，作为代价如实记录。**
- **4–16 帧 3D 固定点闪烁与滑动**（共同覆盖 `>=6` 帧的 `3,171` 点；`O_only` `401` 点）：
  - 共同覆盖 RGB std（N / R / O）：`16.0255 / 16.1034 / 16.1028`（P90：`56.55 / 57.04 / 57.04`）；`O_only` 区 RGB std 为 `10.9127`。
  - 10→16 帧 LK 相对 3D 重投影理论位置滑动误差（中位 / P90）：`N = 0.194 / 4.337 px`，`O = 0.256 / 4.509 px`（亚像素稳定，无整体滑移）。

#### (c) 四样本渲染面积、回中与不变量验证
- `4 adaptive`（65f）：单帧最大有效补入 `8,445 (N) -> 13,773 (R) -> 14,426 (O)` px；其中从 N 缺失区实拍恢复最高 `4,795 px`，结构推断接管最高 `1,391 px`；回中差 `0.0000 / 0.01403 / 0.0000`（帧 32 的 `0.014` 来自源pose位姿数值差且 `wt==0` 与基线逐像素相等）。
- `4 6° / 8°`（65f）：最大补入 `8,460->14,441`（±6°）、`8,445->14,977`（±8° 压力）；回中全 `0.0000`。
- `14`（49f）/ `17`（9f）/ `10`（9f）：最大补入 `216->1,723` / `125->631` / `0->843`；回中全 `0.0000`。
- 全渲染帧通过暗部（`max RGB < 0.20`）与零权重（`wt == 0`）逐像素恒等断言。

---

## 4. 失败图、诚实局限与待决问题

1. **肩侧下段深遮挡仍回退**（见 `figures/limitations_4_shoulder_lower_gap.png`）：虽然 `O` 通过 `[415.8, 191.9]->[419.8, 244.0]` 自动恢复了中段门框内侧实木边与部分过渡带，但 `y=245..310` 左侧外缘在全部 `TRAIN` 帧中均未露出下段真实木框端点，按双端一致原则保留回退，未凭空臆造。
2. **自然露出 `TRAIN` 验证帧在主门槛下全拒评**：按冻结 `AG02E` 主门槛（`max_roi_nearest_inlier_px=120.0`），样本 `4` 纯白墙肩后角点不足，所有 8 帧未入库极值帧均拒评（`NA`），真实预留帧 `HOLD` 的客观盲评需待前沿基米 / `AG-02F` 使用冻结脚本执行。
3. **`10`（建筑）与 `17`（台灯 `edge_ctrl`）微增补入风险**：`O` 在建筑 `10` 的树冠-楼面跃迁边界产生了 `219–843 px` 新补入，且 `17` 仅有的 2 帧对齐评估中 `MAE` 由 `37.89` 升至 `43.95`（虽无串色 `0.0%`）；因此 **切勿将 `O` 直接替代默认生产基线**。
4. **`adaptive_48`（`-4°`）白领/人脸边缘轻微渗入**：从 `43 px` 升至 `119 px`（均值漂移 `<0.5`），说明 `fg_diff_ok` 与邻域兼容性在反向微视差下仍需更严的前景轮廓防护。

---

## 5. 改动与交付清单（均位于 `G:\NRK-Spatial\experiments\C04O\`）

- **脚本与测试**：
  - `isolation_o.py`、`step1_diagnose_n.py`、`probe_local_align.py`、`build_ro.py`、`quick_check_o.py`、`eval_metrics_o.py`、`eval_o.py`、`make_manifest.py`
  - `tests/test_c04o.py`（5/5 通过）
- **图集与供体清单**：
  - `data/{4,14,17,10}_R.npz`、`data/{4,14,17,10}_O.npz`、`data/donor_manifest.json`
- **同步视频（均已 `ffmpeg -v error -xerror` 全解码校验）**：
  - `videos/4_adaptive_N_vs_O.mp4`（64f）、`videos/4_adaptive_base_N_R_O.mp4`（64f 四联）、`videos/4_8_N_vs_O.mp4`（64f ±8°）、`videos/14_14_N_vs_O.mp4`（48f）
- **关键图件**：
  - `figures/step1_diag_adaptive_16.png`、`figures/step1_diag_adaptive_48.png`、`figures/step1_lintel_shoulder_zoom.png`
  - `figures/zoom3x_lintel_shoulder_16.png`、`figures/4_adaptive_16_nro.png`、`figures/4_adaptive_16_door_zoom.png`、`figures/4_adaptive_48_nro.png`、`figures/4_8_16_nro.png`、`figures/4_8_16_door_zoom.png`
  - `figures/table2_4_mask_wood_frame_vis.png`、`figures/table2_4_mask_wall_upper.png`、`figures/limitations_4_shoulder_lower_gap.png`
  - `figures/14_12_nro.png`、`figures/17_2_nro.png`、`figures/10_2_nro.png`、`figures/quick_ctrl_14_17_10.png`
- **数据表与清单日志**：
  - `logs/table1_natural_train.csv`、`logs/table2_masked_known_bg.csv`、`logs/table3_virtual_render.csv`
  - `logs/{4,14,17,10}_per_frame_stats.csv`、`logs/step1_diagnosis_4.json`、`logs/build_ro_log.json`、`logs/eval_o_summary.json`、`logs/unittest_results.txt`
  - `manifest.json`、`SHA256SUMS.txt`（覆盖全部 56 份输出，不含 `SHA256SUMS.txt`、`manifest.json` 与本报告）

---

## 6. 复跑命令（零字节码 `-B`）

```powershell
$env:PYTHONDONTWRITEBYTECODE='1'
$env:PYTHONUTF8='1'
$env:PYTHONPATH='G:\NRK-Spatial\experiments\C04K\deps'
$py='E:\NRK-Research-Lab\.venv\b01-depth\Scripts\python.exe'
Set-Location G:\NRK-Spatial\experiments\C04O

& $py -B step1_diagnose_n.py
& $py -B build_ro.py
& $py -B eval_o.py
& $py -B -m unittest discover -s tests -v
& $py -B make_manifest.py
```

---

## 7. 自动化测试结果（`logs/unittest_results.txt`，5 / 5 OK）

- `test_01_zero_clamp_and_hold_rejection`：4 样本零钳位及 `HOLD`/`GAP` 拒读通过。
- `test_02_c04n_and_c04o_donor_manifest_strict_train`：`C04N` NPZ/日志及 `C04O` `donor_manifest.json` 全量位于 `TRAIN`，哈希与实拍索引吻合。
- `test_03_npz_schema_and_real_vs_infer_never_mixed`：`O` 中 `types==2` 推断像素 `source_frame` 全为负且严格不计为实拍；`R` 严格不自创任何 N 之外的新 `types==2` 像素。
- `test_04_dark_zero_weight_roundtrip_and_occlusion_guard`：4 样本首/四分位/中/尾帧暗部（`max RGB < 0.20`）与零权重逐像素一致，回中误差 `< 0.05`。
- `test_05_eval_artifacts_and_no_pyc_cache`：3 张分表 CSV、4 段视频解码、评估帧隔离及目录零 `__pycache__` 通过。

---

## 8. 下一阶段建议

1. 交由 Codex 审阅 `zoom3x_lintel_shoulder_16.png`、`4_adaptive_base_N_R_O.mp4` 与三组量化分表；建议由前沿基米使用冻结配置对 `experiments/C04O/data/{4,14,17,10}_O.npz` 及 `donor_manifest.json` 在真正 `HOLD` 预留帧上做一次最终盲评交叉验收。
2. 如后续继续打磨该原型，应优先加强对 `adaptive_48`（`-4°`）白领/面部近轮廓的 `fg_diff_ok` 排斥与 `10`/`17` 局部跃迁误补抑制，且继续保持“不替换默认方案、维持 `−4°..+6°`”。
