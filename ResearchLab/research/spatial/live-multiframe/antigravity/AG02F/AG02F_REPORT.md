# AG-02F 实验报告 · 局部配准与移动前景排除

- **任务编号**：`AG-02F`
- **执行人**：前沿基米
- **实验目录**：`G:\NRK-Spatial\ResearchLab\research\spatial\live-multiframe\antigravity\AG02F\`
- **数据声明**：本轮与 `C-04N`/`C-04O` 共用严格帧划分（`4, 14, 17, 10`）。历史 `C04M` 曾看过部分帧，本轮属于**重新隔离复测**，非全新盲样。所有实拍水平移动帧仅作**源图集重投影评分**，不直接当作虚拟环绕角度真值。
- **C-04O 快照状态**：运行时对 `experiments/C04O/data/` 执行了一次只读拒错检查（不轮询），当前检测到缺失 `donor_manifest.json`、`17_O.npz`、`10_O.npz`，评分器按设计拒绝正式评分（记录于 `outputs/blind_n_vs_o/`）。待 `C-04O` 完整交付后可用 `README.md` 单条命令独立补跑 `N/O` 盲评。

---

## 1. 核心发现：为什么 `AG-02E` 无正式评分帧？

把原 `ag02e_global`（全局稀疏角点，无移动前景排除）与新冻结的 `ag02f_local_fgexcl`（SIFT 粗对齐 + 局部 padded ROI CLAHE 角点 + 移动前景/动态反光排除）在**完全相同的冻结主门槛**（`max_roi_nearest_inlier_px=120.0`, `inliers>=18`, `reproj<=1.8px`, `fb<=1.0px`, `static_bg_mad<=14.0`）下直接对比，彻底查清了全部原因：

1. **为什么之前可对齐帧数为 `0–3/14`？—— 全局角点预算被左侧纹理独占，门框附近缺角点**
   - `ag02e_global` 全图只取 `2500` 个普通 Shi-Tomasi 角点，平滑白墙与棕色木门边缘几乎分不到角点，导致 `wall_right_of_neck` 仅 `3/14` 帧、`wood_frame` 仅 `2/14` 帧、`door_panel` **`0/14` 帧**满足 `nearest_inlier <= 120 px`。
   - 改用 **`local_planar_clahe`**（未降任何门槛！）：在 `4` 上 `wall_behind_shoulder`、`wall_right_of_neck`、`wood_frame` 首端 **`7/14`（`h=0..6`）全部在主门槛内以 `44.2–73.1 px <= 120 px` 高精度通过对齐**（`inliers=86–256, reproj=0.59–0.88px, fb=0.056–0.095px`）；`17` 对齐合格从 `1/14` 升至 `4/14`；`masked_known_bg` 的预留帧真值验证更从 `AG-02E` 的 `0/14` 大幅提升到 **`4` 墙面 `7/14`、木框 `6/14`、门板 `2/14`、建筑 `14/14`**！
2. **为什么对齐通过了（`7/14`），`4` 的自然露出正式可评分帧依然是 `0`？—— 两端物理视角不对称**
   - **首端 `h=0..6`（对齐全过，但真实前景仍遮挡目标框）**：叠图 [4_wood_frame_MvsN_fg_excl_overlay.png](file:///G:/NRK-Spatial/ResearchLab/research/spatial/live-multiframe/antigravity/AG02F/outputs/mn_eval/figures/4_wood_frame_MvsN_fg_excl_overlay.png) 肉眼铁证：**`h=0..6` 上人物脸颊、领口与黑衣肩部依然盖住了几乎整个 `wall_right_of_neck` 和 `wood_frame`**（`true_bg_px` 仅 `0–6 px`）！原 `ag02e_global` 在 `wall_right_of_neck`/`wood_frame` 报告的 `3` 帧和 `2` 帧“可评分”结果（`M=65.0, N=95.7`）**全是将移动人脸和白领误当背景真值的假阳性**。接入移动前景排除后，这 7 帧全部准确改记为 **`truly_occluded_by_moving_fg`**！
   - **尾端 `h=83..89`（真正露出颈后与门框背景，但背景对齐因挂衣视差与平移出界被拒绝）**：在 `h=86`（诊断图 [4_tail86_diag_failure_fg_excl_overlay.png](file:///G:/NRK-Spatial/ResearchLab/research/spatial/live-multiframe/antigravity/AG02F/figures/4_tail86_diag_failure_fg_excl_overlay.png)），人物明显左移（`fg_shift=(-33.4, -2.85) px`），真正露出了 **`981 px`** 颈后白墙与门框边！此时 `wall_right_of_neck` 几何内点（`24`、`reproj=0.546 px`、`near=39.4 px`）其实完全达标，**却因右侧悬挂黑衣（中景深度 `~2.55m`）随相机右移左滑遮挡并穿透局部 `5.75m` 静态参照区，导致 `static_bg_mad=32.37 > 14.0` 被严格门控拒评**；而 `wood_frame` 与 `door_panel` 更因左侧前景移入、右侧参照面平移出画幅边界导致局部内点跌至 `8–10 < 18` 而失败。
3. **门框区支持从 `1974` 缩到 `34` 的核查**：
   - 核查 `experiments/C04N/data/4_M.npz` 与 `4_N.npz`：`depth` 数组完全一致（`[5.746, 3.775, 2.556]`）、坐标约定一致（`576×768` 左上原点），两者对 `wood_frame` 均命中同一 `layer 0 (5.746m)`。**并非选层或坐标错误**。
   - 真实差异在于：`4_M.npz` 的 `1974 px` 绝大多数为无约束 `T2` 推断延伸（`81 T1 + 1893 T2`）；`4_N.npz` 通过双边 Lab 阻断与拒绝规则砍掉了墙面蔓延，收缩至 **`34 px`（`26 T1 + 8 T2`）**。

---

## 2. 同门槛双方法 `M vs N` 自然露出逐帧对比与记账

来自 `outputs/mn_eval/partition_summary_MvsN.csv` 与 `per_frame_accounting_MvsN.csv`（主门槛严格未降）。注意：**无有效样本时误差严格填 `NA`，不填 `0.0`**。

| 方法 | 样本 / 区域 | `sup(M/N/both)` `px` | 对齐通过 `eval/14` | 正式可评分 `scorable` | 状态分解（合计 14 帧） | `M / N / nb` 最终回退综合 MAE (`NA` 表无效) |
| :--- | :--- | :---: | :---: | :---: | :--- | :---: |
| **`ag02e_global`** (旧) | `4 wall_behind_shoulder` | `0 / 0 / 0` | `7` | `0` | `no_atlas_pred=7, high_mad=6, weak_sup=1` | `75.1 / 75.1 / 58.44` *(含人脸误评)* |
| **`ag02e_global`** (旧) | `4 wall_right_of_neck` | `2647 / 1332 / 1332` | `3` | **`3` (假阳性)** | `scorable_pass=3, weak_sup=11` | `71.82 / 72.01 / 59.14` *(实为人脸/领口)* |
| **`ag02e_global`** (旧) | `4 wood_frame` | `1974 / 34 / 34` | `2` | **`2` (假阳性)** | `scorable_pass=2, weak_sup=12` | `65.03 / 95.71 / 56.68` *(实为人脸/领口)* |
| **`ag02f_local_fgexcl`** (新) | `4 wall_behind_shoulder` | `0 / 0 / 0` | **`7`** | `0` | `truly_occluded_by_fg=7, high_mad=7` | `NA / NA / NA` |
| **`ag02f_local_fgexcl`** (新) | `4 wall_right_of_neck` | `2647 / 1332 / 1332` | **`7`** | **`0` (已排假阳性)** | `truly_occluded_by_fg=7, high_mad=7` | `NA / NA / NA` |
| **`ag02f_local_fgexcl`** (新) | `4 wood_frame` | `1974 / 34 / 34` | **`7`** | **`0` (已排假阳性)** | `truly_occluded_by_fg=7, low_inliers=7` | `NA / NA / NA` |
| **`ag02f_local_fgexcl`** (新) | `4 door_panel` | `3923 / 1837 / 1837` | **`2`** | `0` | `truly_occluded_by_fg=2, weak_sup=5, too_few_fb=7` | `NA / NA / NA` |
| **`ag02f_local_fgexcl`** (新) | `14 headset_edge_ctrl` | `0 / 0 / 0` | `0` | `0` | `too_few_fb_tracks=9, low_inliers=5` | `NA / NA / NA` |
| **`ag02f_local_fgexcl`** (新) | `17 lamp_edge_ctrl` | `0 / 0 / 0` | **`4`** | `0` | `no_atlas_pred=4, weak_sup=10` | `12.5 / 12.5 / 92.87` (`bleed=0%`) |
| **`ag02f_local_fgexcl`** (新) | `10 bldg_edge_ctrl` | `0 / 0 / 0` | `0` | `0` | `weak_spatial_support=14` | `NA / NA / NA` |

---

## 3. 人为遮去已知背景基准（AG-02F 局部对齐 + 预留帧前景排除真值验证）

来自 `outputs/masked_known_bg_summary.csv`（均经过入口硬清零屏障与 `test_04` 扰动零泄漏校验）：

| 样本 / 区域 | 缺口 `px` | 供体覆盖 / 拒填 | 对中心 GT `live` vs `nb` MAE | 中心串色 / 接缝2D (`live`) | **预留实拍真值验证 (`eval/14`, `scored`)** | **对预留帧 GT `live` vs `nb` MAE** |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| `4 mask_wall_upper` | `2904` | `100.0% / 0.0%` | **`0.92` vs `4.69`** | `0.0% / 0.459` | **`7 / 7`** | **`3.03` vs `5.46`** |
| **`4 mask_wood_frame_vis`** | `566` | `100.0% / 0.0%` | **`3.48` vs `33.68`** | `0.71% / 1.884` | **`6 / 6`** | **`17.42` vs `20.76`** |
| `4 mask_door_panel_vis` | `1936` | `100.0% / 0.0%` | **`1.16` vs `7.26`** | `0.0% / 0.972` | **`2 / 2`** | **`23.38` vs `29.17`** |
| `14 mask_headset_back_wall` | `3360` | `2.65% / 97.35%` | `4.90` vs `3.37` | `0.0% / 19.439` | `0 / 0` | `NA` |
| `17 mask_lamp_wall_bg` | `5932` | `0.34% / 99.66%` | `0.43` vs `0.95` | `0.0% / 38.566` | `0 / 0` | `NA` |
| `10 mask_bldg_facade_bg` | `3712` | `100.0% / 0.0%` | **`12.84` vs `25.46`** | `0.0% / 8.330` | **`14 / 14`** | **`11.20` vs `24.49`** |

> 关键对比：在 `4 mask_wood_frame_vis` 上，[4_mask_wood_frame_vis_masked_zoom.png](file:///G:/NRK-Spatial/ResearchLab/research/spatial/live-multiframe/antigravity/AG02F/figures/4_mask_wood_frame_vis_masked_zoom.png) 的 Panel 3 清晰展示 `AG-02F` 的移动前景排除干净避开了 `#4` 帧移入的下巴和白领，在真实留出视角下实拍供体仍稳定优于同层邻域（`17.42` vs `20.76`）。同时在 `14 mask_headset_back_wall` 与 `17 mask_lamp_wall_bg` 上由于中心硬清零去除了隐含辅助角点，弱纹理区域诚实拒填 `97.35%` 与 `99.66%`（仅边缘微量覆盖引起接缝数字偏高）。

---

## 4. 严格清单校验器修复与 N/O 盲评接口

`src/manifest_verifier.py` 已修复 `AG-02E` 缺失/空清单误通过缺陷：
1. 对 `C04N` (`M` 与 `N`) 核验四组全部齐全、内嵌 `donor_frames`/`source_frame` 全在各自训练段、`SHA256SUMS.txt` 与 `logs/auto_layer_isolation.json` 完全干净。
2. 对 `test_02` 六类篡改/缺失测试全部拒绝正式评分。
3. 运行时 `experiments/C04O/data/` 尚缺 `donor_manifest.json`、`17_O.npz`、`10_O.npz`，评分器直接拒绝正式评分。待 `O` 完整交付后可直接运行 `README.md` 中的 `src.score_no` 命令。

---

## 5. 仍无可评分自然露出样本时的缺失视角与补拍建议

本次水平实拍 Live 样本之所以无法在冻结主门槛下产生有效“肩后门框/墙面自然露出”评分帧，根本原因不是门槛苛刻，而是**视角与前景运动的物理缺失**：
1. **具体缺失的背景视角**：
   - 缺失“**人物向左侧移动（或相机从略右侧往中心平移）且右侧前景挂衣不遮挡门框参照面**”的有效背景视角。当前左半段（`0..6`）人物仍遮住门框；右半段（`83..89`）人物让开了 `981 px` 颈后墙面，但悬挂大衣遮挡与曝光/视差跃变破坏了同层背景对齐。
   - `14`（耳机）端点帧存在大跨度偏转模糊；`10`（建筑）树冠区距离边缘过大。
2. **建议补拍与后续验证协议**：
   - **锁曝光/锁白平衡静态空场或背景补拍视角**：在同一相机高度水平小步平移（`±15°` 慢速平移而非大甩动），在人物左右微移让出肩后门框/木纹的同时，确保画幅右侧至少保留 `150 px` 清晰静态墙/门对照纹理；最好加拍一张**同机位无人物/移开遮挡物的高清参考视角**作为无争议背景真值。
   - **区分两种验证目标**：源图集静态重投影仅验证图集静态平面颜色与接缝；最终虚拟运镜质量（`M/N/O`）必须在后续专门针对自适应虚拟轨迹的渲染评测中比较（不能拿水平平移帧当环绕角真值）。
