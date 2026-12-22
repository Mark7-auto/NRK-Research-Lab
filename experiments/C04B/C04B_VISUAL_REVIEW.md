# C-04B 视觉验收与连续交互审阅报告

- 实验日期：2026-12-18
- 实验目录：`G:\NRK-Spatial\experiments\C04B`
- 证据类型：240 张真实 WebGL2 双背景覆盖掩码渲染（`renders/`）、局部放大块（`crops/`）、17 张总览与局部对照拼图（`figures/`）、5 段 T0 vs T4 并排对照视频（`videos/`）以及实跑 JS 连续交互日志（`data/c04b_live_interaction_and_videos.json`）。

## 1. 缺失区域判定方法升级

相比 C-04A 的固定黑像素阈值（`max(RGB)<=18`，容易把黑车/暗发/深色水影误判为破洞），C-04B 在 `scripts/c04b_harness.js` 中对每个待测位姿执行**双背景 WebGL2 实时差分**（`clearColor = (0,0,0)` 与 `(1,0,1)` 品红），直接测得每像素真实累积不透明度 `alpha_cov`，并以图像四边 BFS 连通域严格区分：
- **边界外露面积 (`boundaryExposedPct`)**：与画布四边连通的 `alpha_cov < 0.05` 区域；
- **内部破洞面积 (`internalHolePct`)**：不与外边界连通的内部 `alpha_cov < 0.05` 空洞；
- **半透明透底区域 (`semiTransparentPct`)**：`0.05 ≤ alpha_cov < 0.50`。

**局限声明**：双背景差分能精确捕获几何未覆盖与透底，但无法单独区分“连续覆盖但颜色涂抹/局部拉伸”，因此同时辅以 4× 降采样颜色变化率 `changedPct`、中央高频比 `hfLapVarRatio` 与人工目视局部放大图。

## 2. 五样本基线与 T4 改进版视觉对照（1264×805 及 360×792）

1. **`test_10_portrait`（人物面部/发饰/肩部）**：
   - `2%–3%` 视差下，T4 与 T0 内部破洞均为 `0.000%`、`hf = 0.986–0.989`；五官与发饰轮廓在水平/垂直 3% 下均清晰无溶形（基线自带 10.59% 边缘来自 F0 横屏轴向错配，`F1_cover_exact` 可降至 0.00%）。
2. **`test_02_macro`（松针/水滴/枝干）**：
   - 风险分级器主动封顶 1.0° / 3.0%；在 2%–3%（`0.18°–0.28°`）下松针链与水滴保持完整（`internalHole = 0.001%`, `hf = 0.967–0.990`），成功避开 C-04A 已证实的 `≥2°` 大面积撕裂区。若强行在 `geo_unrestricted` 下推至 6%，`boundaryExposedPct` 升至 `5.41%`、`hf` 跌至 `0.905`，因此坚持 3% 封顶。
3. **`06_architecture_blue_sky`（塔尖/立柱入口/天际线）**：
   - 对照图 [06_architecture_blue_sky__t0_vs_t4_overview.png](file:///g:/NRK-Spatial/experiments/C04B/figures/06_architecture_blue_sky__t0_vs_t4_overview.png) 直观显示：T0 在右 3%/6%（因 6° 卡死）左边缘切出 `13.25%` 巨大黑边，上 3% 将塔尖挤出画外；**T4 在 3% 与 6% 下建筑与塔尖均居中稳固**，边界外露仅 `4.19%–4.29%`、`hf = 0.959–0.987`；360×792 OPPO 竖屏下 T0 在 3% 达到 6° 上限仍不足，T4 稳定达标。
4. **`heic_landscape`（黑天鹅/树林/水面反光）**：
   - 全程 `0.00%` 边界外露与 `0.000%–0.004%` 内部孔洞；但因 T4 转角由 `2.65°` 降至 `0.23°`（3%）与 `0.46°`（6%），树林倒影锐度更好（6% 时 `hf = 0.900` vs T0 `0.830`），黑天鹅主体位置更稳定。
5. **`heic_portrait`（河道皮划艇/树冠/水面）**：
   - 对照局部图 [heic_portrait__crops_kayaks_water.png](file:///g:/NRK-Spatial/experiments/C04B/figures/heic_portrait__crops_kayaks_water.png) 显示：T0 在右 3%/4%/6% 产生 `11.90%–16.00%` 边界黑条，且上 3% 把前景红皮划艇裁断一半；**T4 在 3%–6% 下边界外露压低至 `1.67%–2.97%`**，红皮划艇与远景小船均完整保留在河道中，锐度 `hf = 0.932–0.990`。

## 3. 并排对照录像与连续交互验证

五份样本均生成了 24 fps / 4.0 s / 96 帧并排对照 MP4（左：原版 `T0` 固定 `z=5`，右：改进 `T4` 自适应；含水平 3% 与垂直 3% 往返运镜），并直接从 MP4 解码像素计算帧间变化（`scripts/step5d_video_temporal_metrics.py`）：

| 样本 | 视频路径 | 字节数 | T0 帧间平均 / P95 / 最大跳变 | T4 帧间平均 / P95 / 最大跳变 | 首次标定耗时 | 松手恢复最大单步 | 回中漂移 |
|---|---|---|---|---|---|---|---|
| `test_10_portrait` | `videos/test_10_portrait__T0_vs_T4_compare.mp4` | 824,019 | 1.84 / 3.39 / 3.55 | **1.60 / 2.87 / 3.02** | 50.14 ms | 0.0054° | 0.0 |
| `test_02_macro` | `videos/test_02_macro__T0_vs_T4_compare.mp4` | 1,021,354 | 2.13 / 3.79 / 3.98 | **1.69 / 3.27 / 3.38** | 26.68 ms | 0.0029° | 0.0 |
| `06_architecture_blue_sky` | `videos/06_architecture_blue_sky__T0_vs_T4_compare.mp4` | 2,406,832 | 12.42 / 18.20 / 18.92 | **4.03 / 6.44 / 6.66** | 48.56 ms | 0.0124° | 0.0 |
| `heic_landscape` | `videos/heic_landscape__T0_vs_T4_compare.mp4` | 6,018,855 | 25.45 / 32.76 / 32.94 | **7.71 / 11.86 / 12.08** | 31.25 ms | 0.0069° | 0.0 |
| `heic_portrait` | `videos/heic_portrait__T0_vs_T4_compare.mp4` | 3,784,985 | 12.57 / 16.12 / 16.47 | **4.63 / 6.59 / 6.85** | 34.30 ms | 0.0039° | 0.0 |

- **连续交互闭环**：在真实 SuperSplat + `src/controls.js` 下执行“3s 自动运镜 → 手动拖拽接管（`autoIntensity` 归 0）→ 松手 1.5s 延后平滑恢复 → 点击回中”，5 个样本松手恢复单帧最大角度步进仅 `0.0029°–0.0124°`，回中后 `basePosition` / `baseAngles` / `anchorPosition` 漂移全为 `0`。
- **OPPO 竖屏补充图**：[c04b_oppo_360x792_overview.png](file:///g:/NRK-Spatial/experiments/C04B/figures/c04b_oppo_360x792_overview.png) 汇总了 5 个样本在 360×792 竖屏下 `base / T0 / T4` 的实测画面与边缘外露比例。
