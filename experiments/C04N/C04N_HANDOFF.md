# C-04N 交接报告｜自动分层后的门框连续性与材质保护

- **任务编号**：`C-04N`
- **执行角色**：构建基米（第二开发工程师）
- **提交时间**：2026-12-21T18:22+08:00
- **状态**：`待审阅`
- **唯一写目录**：`G:\NRK-Spatial\experiments\C04N\`（未修改生产 Android/Web、`协作/` 共享入口、`C04M`/`C04L`/`C04J`/`C04I`/`C04C`/`C04B_1`/`C04A`、`ResearchLab/` 或 `AG-02*`；无 `__pycache__`；未执行任何 Git 写操作或设备操作）
- **空间占用**：`34.29 MiB`（`82` 份输出文件，远低于 `3.0 GiB` 上限）

---

## 1. 核心诊断结论（C04M 缺陷归因）

基于只读检查 `experiments/C04M/figures/adaptive_16_vs.png`、`adaptive_48_vs.png` 与阶段拆分脚本 `diagnose_c04m.py`（见 `figures/diag_c04m_stages_4.png`、`logs/diag_c04m_stages_4.json`、`figures/inspect_donors_4.png`）：

1. **墙色盖住门框（主因在图集延伸阶段 `refine.py`，放大了 `auto_layer.py` 的局部缺口）**
   - 历史 `C04M` 中 `layer 0 (d=5.746)` 经 `auto_layer.py` 后仅 `wt>0.25 = 11,625 px`，经 `refine.py` 后膨胀至 `41,264 px`（`type=2` 外推 `44,496 px` vs `type=1` 实测 `11,209 px`，外推约 4 倍）。
   - `refine.py` 的欧氏距离外扩（`distanceTransform` 最高 `50 px`）、`MORPH_CLOSE(11)+binary_fill_holes` 以及第 89–99 行的无屏障 `solid` 覆盖（`dist<43` 直接复制最近实心像素）**无视垂直门框直线与墙木色差**，把白墙向右盖过左竖门框与上横梁角点，同时把棕木向左拖到肩侧区域。
   - 且 `refine.py` 末尾的 `medianBlur(9)` 会进一步吞掉细长门框边缘。
   - 实证表明，在严格 `TRAIN` 隔离帧 `[72, 76, 80]` 中（见 `figures/inspect_donors_4.png`），外侧竖门框（`x≈406–407, y≈98–189`）、上横梁（`y≈95–98, x≈408–482`）与内侧横档均为**清晰可测的真实像素**。
2. **肩侧白边（主因在 `refine.py` 外推边界，次因在投影暗部保护阈值）**
   - `refine.py` 将白墙外推像素一直铺到黑毛衣领口与右肩外侧，形成锐利的白-黑/白-棕外推边界；投影阶段 `dark = base.amax(2) < 0.20` 严格冻结了纯黑衣物，但未揭开区过渡带（`0.20 <= max RGB`）会暴露外推边缘与 `base` 渲染自带的淡化涂抹。
3. **发丝旁色块（主因在 `auto_layer.py` 局部碎块与 `refine.py` 单三元组外扩）**
   - `adaptive_48`（`-4°`）与 `adaptive_16`（`+6°`）下，盲目外扩会在发丝与墙/窗交界处留下灰白色云块或孤立棕点（如 `adaptive_48` 隔离 `M` 在 `face` 评估窗误改 `1,655 px`）。

---

## 2. 数据隔离与历史泄漏审计

严格执行工单 `C-04N.md` 与 `AG-02E` 共享的 `TRAIN / HOLD / GAP` 隔离协议（零起始索引，闭区间）：

| 编号 | 场景 | 中心帧 | TRAIN（唯一允许） | 历史 C04M 违规帧（`HOLD`/`GAP`） | 本轮 C04N 实际读取/丢弃（零钳位） |
|---:|---|---:|---|---|---|
| `4` | 黑衣人像 | `45` | `9–80` | `HOLD: 0, 4, 84, 88` / `GAP: 8` | 读取 `17` 帧（`12–80` + `45`），丢弃 `[0, 4, 8, 84, 88]` |
| `14` | 耳机 | `38` | `9–67` | 无（均在 `TRAIN` 内） | 读取 `14` 帧候选（仅中心帧建核），丢弃 `[-7, -3, 1, 5, 69, 73, 77, 81]` |
| `17` | 台灯 | `37` | `9–65` | `HOLD: 0, 4, 68, 72, 74` / `GAP: 8` | 丢弃 `[-8, -4, 0, 4, 8, 68, 72, 76, 80]` |
| `10` | 建筑 | `42` | `9–75` | `HOLD: 0, 1, 5, 81, 84` / `GAP: 77` | 丢弃 `[-3, 1, 5, 77, 81, 85]` |

- **关键漏洞修复**：原 `C04M/auto_layer.py:85` 使用 `max(0, min(len(seq)-1, m+j))` 把越界候选帧**钳位**到了 `0` 和末帧，直接触碰 `HOLD`。本轮 `isolation.py` 的 `filter_train_candidates` 在读取前直接丢弃越界索引，**零钳位**；所有读取通过 `IsolatedSequenceReader` 自动断言并记录日志（`logs/isolation_audit.json`、`logs/auto_layer_isolation.json`、`logs/refine_m_isolation.json`、`logs/*_n_lines.json`）。
- **旧外缘补偿缓存审计**：已逐一核查 `C04I/data/{4,14,17,10}_bank.npz` 的 `indices`（`m ± {5,8,12,18}`），**4 组全部位于 `TRAIN` 区间内**，与 `HOLD`/`GAP` 交集为空（`clean: true`）。`C04I/models/I{k}.ply` 仅由中心帧 `m` 构建。
- **诚实说明**：由于历史 `C04M` 在 `4/17/10` 曾看过部分 `HOLD`/`GAP` 帧，本次属于**严格重隔离重测（re-isolated re-test）**，而非全新盲测集。

---

## 3. N 候选算法设计（`refine_n.py`）

全程**无逐帧画线、无写死样本坐标、未使用 `C04L` 手工掩码生成图集、未扩大默认摆幅**；每层输出一张固定背景图集，并由完全相同的 `project_n.py` 深度重遮挡投影器渲染 `M` 与 `N`。

1. **多帧一致直线与交点检测**：在同层实拍供体三元组（`≥3` 分离 `TRAIN` 帧）的中值图上运行 LSD，同时校验每条线段在三元组各单帧上的法向梯度对齐（`≥2/3` 帧支持）与稳定性（`stable_frac >= 0.72`），覆盖竖直、水平及斜向结构线，并计算近正交交点（`65°–115°`），在交点处加固 `r=3` 像素屏障防止斜向渗漏。样本 `4` 的 `L0` 自动检出 `118` 条一致线段（`115` 条材质屏障、`63` 个交点）。
2. **双侧材质颜色统计与硬屏障**：在每条一致直线两侧法向（`±4/7/10 px`）采样稳定像素的 Lab 中值，`ΔLab >= 8.5` 标记为材质分隔屏障，与双侧 Lab 边（`dL>18` 或 `dAB>7.5`）共同组成不可跨越的 `hard_barrier`。
3. **测地屏障延伸 + 实拍优先 + 缩小/拒填**：
   - 将欧氏 `distanceTransform` 改为 4-连通 `geodesic_dilate`（严格不跨越 `hard_barrier`），实拍供体像素（`type=1`）最大测地延伸 `160 px` 并逐像素检查与起点种子的 Lab/RGB 材质一致性（`Lab < 26, RGB_max < 34`）。
   - **彻底移除** `C04M` 无屏障 `solid` 覆盖（`dist<43`）与 `binary_fill_holes`；仅在同材质无屏障区允许 `<= 8 px` 微小缝隙填补（`type=2`）。
   - 证据不足或受屏障阻挡处显式置 `wt=0` 标记为**拒填**（`type=3`，`refused_mask`）。
4. **保细线去噪**：取消 `medianBlur(9)`，仅对 `type=2` 且非结构线保护区（`~line_protect_all`）的孤立离群点做 `medianBlur(5)` 抑制；`type=1` 实拍像素与结构线附近严格原样保留。

---

## 4. 关键定量结果（相同 `TRAIN` 隔离基线 `M` vs 候选 `N`）

### 4.1 样本 `4`（黑衣人像）门框连续性与材质保护

> 注：`adaptive_16`（`+6°`）的门框评估仅在事后离线使用 `C04L/data/adaptive_16.npz` 自动提取参考竖边（`x=457–460`，共 `155` 行），**从未**输入图集构建或渲染。`8_16`（`±8°` 压力测试）使用无参考垂直木边连续性指标。

| 指标 | 隔离 `M` 基线 | 候选 `N` | 变化 |
|---|---:|---:|---|
| `adaptive_16` 参考有效行数 | `155` | `155` | 同口径 |
| `adaptive_16` 门框断线行数（`broken_line_px`） | `61`（39.4%） | **`25`（16.1%）** | **-59.0%** |
| `adaptive_16` 平均边界偏移（px） | `3.211` | **`1.192`** | **-62.9%** |
| `adaptive_16` P90 / 最大边界偏移（px） | `7.0 / 13` | **`2.0 / 3`** | **-71.4% / -76.9%** |
| `adaptive_16` 墙色侵木框像素（`wall_on_wood_bleed_px`） | `173` | **`3`** | **-98.3%** |
| `adaptive_16` 木色侵墙像素（`wood_on_wall_bleed_px`） | `315` | **`211`** | **-33.0%** |
| `adaptive_16` 悬衣深色区串色（木/白） | `0 / 0` | `0 / 0` | 无侵染 |
| `8_16`（`±8°` 压力）无参考门框边缘抖动 `std_x` | `7.67 px` | **`0.91 px`** | **-88.1%** |
| `8_16`（`±8°` 压力）无参考断线行数 | `24` | **`20`** | **-16.7%** |
| `L0` 图集实拍供体像素（`type=1`） | `10,413` | **`16,782`** | **+61.2%** |
| `L0` 图集外推像素（`type=2`） | `39,976` | **`4,895`** | **-87.8%** |
| `L0` 显式拒填像素（`type=3`） | — | `26,915` | — |
| `adaptive` 4–16 帧 3D 固定点 RGB std（`C04M` 可靠 4359 点） | `17.0820` | **`16.0587`** | **-6.0%** |
| `adaptive` 4–16 帧 3D 固定点 RGB std（共同覆盖 2713 点） | `15.6332` | **`15.3849`** | **-1.6%** |
| `adaptive` 4–16 帧 P90 RGB std（共同覆盖 2713 点） | `56.2691` | **`55.1677`** | **-2.0%** |
| `adaptive_48`（`-4°`）`face` 窗口改动像素（>5） | `1,655` | **`43`** | **-97.4%** |
| `adaptive_16` `door_upper_lintel` 改动像素（>5） | `910` | **`388`** | **-57.4%** |

> 关于时序波动绝对值的说明：本表 `4359` 点口径受 `adaptive` 动态边缘与 `C04L` 掩码差异影响，绝对值不可直接与历史 `C04M` 报告（`0.991 / 2.343`，`3384` 点且含越界供体帧）横向相等对比；在同一 `TRAIN` 隔离基线下，`N` 在全部三个子集口径（`c04m_reliable`、`unmasked`、`both_covered`）上均低于 `M`。

### 4.2 四样本总览与回中/暗部检查

| 样本 | 轨迹帧数 | 图集 `M` → `N` (`wt>0.25`) | 单帧最大 `wt>0.25` (`M` → `N`) | 最大拒填 (`px`) | 回中差 (`0/mid/end`) | 暗部/零权重逐像素一致 |
|---|---:|---|---|---:|---|---|
| `4` 黑衣人像 | `adaptive 65 / 6:65 / 8:65` | `39,645 → 26,253`（三层合计） | `16,160 → 8,445`（`adaptive`）<br>`20,643 → 8,445`（`±8°`） | `7,589`（`adaptive`）<br>`12,612`（`±8°`） | `0.0000 / 0.01403 / 0.0000`（`adaptive`）<br>`0.0 / 0.0 / 0.0`（`6`, `8`） | 通过 |
| `14` 耳机 | `49` | `515 → 404` | `212 → 216` | `2` | `0.0 / 0.0 / 0.0` | 通过 |
| `17` 台灯 | `9` | `220 → 171` | `164 → 125` | `46` | `0.0 / 0.0 / 0.0` | 通过 |
| `10` 建筑 | `9` | `0 → 0` | `0 → 0` | `0` | `0.0 / 0.0 / 0.0` | 通过 |

> `adaptive` 帧 `32` 的 `0.01403` 来自原始 `C04J/data/adaptive.json` 中点姿态本身与第 `0` 帧存在极微小数值差，且 `M` 与 `N` 完全一致（`0.01403 == 0.01403`，两者在该帧均 `wt==0`、与 `base` 逐像素一致）。

---

## 5. 失败图、拒填证据与已知局限

1. **肩侧中下部窄带（`y≈200–255`）仍未补齐**：在 `figures/4_adaptive_16_door_zoom.png`、`figures/4_8_16_door_zoom.png` 与 `figures/limitations_4_shoulder_gap.png` 中可见，即使在 `TRAIN` 最远帧 `frame 80`，黑毛衣袖子仍部分遮挡门框中下部。`N` 在该区域选择**诚实拒填（红色区域）**并回退到 `base` 的模糊边缘，而不是伪造木框。
2. **`wood_on_wall_bleed_px = 211` 与残余断线 `25` 行**：主要来自上述未揭开区回退 `base` 的暖棕晕染，以及上横梁转角处阴影在简单 RGB 暖色阈值下的误计；若未来允许更可靠的局部线结构延续（或 `AG-02E` 多帧/生成先验补全），可进一步压缩残余断线。
3. **非人像样本收益有限**：`14`（耳机）和 `17`（台灯）中 `auto_layer` 仅能提取少量背景核（`172 / 79 px`），且无 `>=3` 帧高一致平面供体通过；`10`（建筑）因远景与高频树叶无平坦背景核，`M` 与 `N` 均为 `0` 补入，如实保留。
4. **未测试 `HOLD` 帧表现**：按照隔离纪律，本轮未读取任何 `HOLD` 或 `GAP` 帧；`HOLD` 独立盲测留待 `AG-02E` 或 Codex 统一验收。
5. **非实时端侧实现**：当前为 Python/PyTorch/OpenCV 桌面研究原型，尚未评估手机端耗时与内存，不建议直接合入生产 Android。

---

## 6. 交付清单与主要路径（相对 `experiments/C04N/`）

- **代码与测试**：
  - `isolation.py`（隔离区间、零钳位过滤、读取审计器、`C04I/C04M` 审计）
  - `diagnose_c04m.py`、`inspect_donors.py`（阶段诊断与实拍供体核查）
  - `prepare_n.py`、`auto_layer_n.py`、`refine_m.py`、`refine_n.py`、`project_n.py`
  - `eval_n.py`、`render_media.py`、`run_tests.py`、`make_manifest.py`
- **图集数据**（兼容 `C04M` 的 `depth/color/wt/types` 键 + `donor_frames/coord_convention/source_notes`；`N` 另含 `source_frame/refused_mask/struct_lines_mask`）：
  - `data/{4,14,17,10}_M.npz`
  - `data/{4,14,17,10}_N.npz`
  - `data/{4,14,17,10}_raw.npz`、`data/{4,14,17,10}_fits.json`、`data/z{4,14,17,10}.npy`
- **同步视频（均已 `ffmpeg -v error -xerror` 全解码校验）**：
  - `videos/4_adaptive_M_vs_N.mp4`（64 帧，`-4°..+6°` 主轨迹）
  - `videos/4_adaptive_base_M_N.mp4`（64 帧，基线/M/N 三联）
  - `videos/4_8_M_vs_N.mp4`（64 帧，`±8°` 压力对比）
  - `videos/14_14_M_vs_N.mp4`（48 帧，耳机样本）
- **关键图件**：
  - `figures/diag_c04m_stages_4.png`（C04M 缺陷阶段定位）
  - `figures/inspect_donors_4.png`（`TRAIN` `[72,76,80]` 供体实拍与 LSD 线检测）
  - `figures/4_adaptive_16_mn.png`、`figures/4_adaptive_48_mn.png`、`figures/4_8_16_mn.png`
  - `figures/4_adaptive_16_door_zoom.png`、`figures/4_8_16_door_zoom.png`、`figures/limitations_4_shoulder_gap.png`
  - `figures/14_12_mn.png`、`figures/17_2_mn.png`、`figures/10_2_mn.png`、`figures/all_samples_atlas_sources.png`
- **日志与校验**：
  - `logs/eval_summary.json`、`logs/test_results.json`（4/4 项通过）、`logs/video_decode.json`、`logs/isolation_audit.json`、`logs/auto_layer_isolation.json`、`logs/refine_m_isolation.json`、`logs/*_n_lines.json`、`logs/*_per_frame_stats.csv`
  - `manifest.json`、`SHA256SUMS.txt`（覆盖本目录除 `SHA256SUMS.txt`、`manifest.json`、`C04N_HANDOFF.md` 外全部 82 份输出）

---

## 7. 复现命令

```powershell
$env:PYTHONDONTWRITEBYTECODE='1'
$env:PYTHONUTF8='1'
$env:PYTHONPATH='G:\NRK-Spatial\experiments\C04K\deps'
$py='E:\NRK-Research-Lab\.venv\b01-depth\Scripts\python.exe'
Set-Location G:\NRK-Spatial\experiments\C04N
& $py -B isolation.py
& $py -B prepare_n.py
& $py -B auto_layer_n.py
& $py -B refine_m.py
& $py -B refine_n.py
& $py -B eval_n.py
& $py -B render_media.py
& $py -B run_tests.py
& $py -B make_manifest.py
```

---

## 8. 自动化测试结果（`logs/test_results.json`）

- `[PASS] zero_clamp_isolation`：4 样本越界/间隔/预留帧全量拒读，`C04I` 边缘补偿缓存 100% 干净。
- `[PASS] npz_schemas_and_donor_isolation`：`M/N` NPZ 键名、维度、有限性与所有供体/日志读取帧 100% 位于 `TRAIN`。
- `[PASS] dark_zero_weight_roundtrip`：30 个抽检位姿（涵盖 4 样本全部首/1/4/中/3/4/尾帧）暗部与零权重逐像素一致，回中误差 `< 0.05`。
- `[PASS] eval_artifacts_and_door_protection`：4 段视频零错误解码，`4` 号样本一致直线与交点非空，且 `N` 墙色侵木框像素严格小于 `M`（`3 < 173`）。

---

## 9. 下一阶段建议

1. 交由 Codex 审阅 `4_adaptive_M_vs_N.mp4`、`4_8_M_vs_N.mp4` 与 `figures/4_adaptive_16_door_zoom.png`，确认“实拍优先 + 一致直线屏障 + 证据不足拒填”策略是否作为后续自动分层默认基线。
2. 如需解决 `y≈200–255` 肩侧未揭开区残余模糊，建议在下一工单结合 `AG-02E` 预留帧盲测结果或受控的局部共线外延先验独立验证，避免在本轮混入未经实拍证实的填补。
