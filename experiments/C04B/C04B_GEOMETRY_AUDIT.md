# C-04B-01 摄影机几何审计报告

- 实验日期：2026-12-18
- 实验目录：`G:\NRK-Spatial\experiments\C04B`
- 验证平台：Windows 桌面 Chrome（ANGLE Intel UHD D3D11，1264×805 / 360×792 / 412×915 / 800×360，DPR=1）+ 5 份真实本地 PLY + 原生查看器资源；未修改正式 Android 工程。

## 1. 五份样本内嵌内参与投影字段核验

五份 PLY 均为 1,179,648 顶点、66,061,086 字节，`extrinsic` 均为单位阵，内嵌 `intrinsic`（row-major 3×3）与 `image_size` 实测如下：

| 样本 | 来源后端 | 原始尺寸 (W×H) | fx / fy | cx / cy | 原始水平 FOV | 原始垂直 FOV | disparity 范围 |
|---|---|---|---|---|---|---|---|
| `test_10_portrait` | Android QNN full | 3072 × 4536 | 12661.88 / 12661.88 | 1536 / 2268 | 13.83° | 20.31° | 0.0257 – 0.3636 |
| `test_02_macro` | Android QNN full | 3072 × 4096 | 27217.29 / 27217.29 | 1536 / 2048 | 6.46° | 8.61° | 0.0514 – 0.3051 |
| `06_architecture_blue_sky` | Windows FP32 CUDA | 2944 × 3924 | 3174.66 / 3174.66 | 1472 / 1962 | 49.75° | 63.43° | 0.0018 – 0.0376 |
| `heic_landscape` | OPPO HEIC QNN full | 8192 × 6144 | 16567.04 / 16567.04 | 4096 / 3072 | 27.77° | 21.01° | 0.0135 – 0.0980 |
| `heic_portrait` | OPPO HEIC QNN full | 6144 × 8192 | 16567.04 / 16567.04 | 3072 / 4096 | 21.01° | 27.77° | 0.0025 – 0.0548 |

## 2. 生产实现链路核对

1. **Android `PlyPreviewServer.kt`**：按行主序读取 `values[4]`（`fy`）与 `imageHeight`，通过 `2 * atan(imageHeight / (2 * fy))` 下发**垂直 FOV** 至 `/settings.json`。
2. **SuperSplat `index.js`**：在 `resizecanvas` 回调中强制执行 `camera.camera.horizontalFov = graphicsDevice.width > graphicsDevice.height`。当画布为横屏（`W > H`，如 `1264×805` 或 `800×360`）时，`horizontalFov` 自动变为 `true`，PlayCanvas 直接把下发的垂直 FOV 数值当成**水平 FOV**使用，未做长宽比换算；在竖屏（`360×792`、`412×915`）时 `horizontalFov = false`，与服务端垂直 FOV 口径一致。
3. **PC 与 Android 一致性**：`experiments/C04B/scripts/c04b_server.mjs` 与 C-04A 的 `experiment_server.mjs` 均已按行主序 `fy` 规则与 `PlyPreviewServer.kt` 对齐（已纠正早期 C-03/C-03.1 桌面服务器 `fy` 偏移误读导致回退 50° FOV 的历史问题）。
4. **`virtual-camera.js` 中的 `panByPixels` 轴向误差**：生产版 `panByPixels` 使用 `2 * dist * tan(fov/2) / height`，忽略了 `horizontalFov`。在竖屏 `360×792` / `412×915` 下无误差（1.000×）；在横屏 `1264×805` 下实测 `100 px` 拖动产生 **`157.0 px`** 位移（`1.570×` 过快），在 `800×360` 下产生 **`222.2 px`** 位移（`2.222×` 过快）。已在 C-04B 实验版中修正为 `viewTans(...).tanV`（单元测试验证 4 种画幅误差均 `< 0.5 px`，实际精度达 `1e-13 px`）。

## 3. F0 / F1 / F2 四画幅对比（真实 WebGL 双背景掩码实测）

| 样本 | 视口 | 方案 | horizontalFov | pose.fov | 实际水平×垂直 FOV | 相对原片视锥裁切 | 实测 WebGL 初始边界缺失 | 100px 拖动实际像素 |
|---|---|---|---|---|---|---|---|---|
| `test_10_portrait` | 1264×805 | F0 | true | 20.31° | 20.3° × 13.0° | 34.9% | **10.59%** | 157.0 px |
| `test_10_portrait` | 1264×805 | F1_cover_fy | true | 31.42° | 31.4° × 20.3° | 0.0% | **42.75%** | 100.0 px |
| `test_10_portrait` | 1264×805 | F1_cover_exact | true | 13.83° | 13.8° × 8.8° | 56.5% | **0.00%** | 100.0 px |
| `test_10_portrait` | 1264×805 | F2 | true | 20.31° | 20.3° × 13.0° | 34.9% | 10.59% | **100.0 px** |
| `test_10_portrait` | 360×792 | F0 / F2 | false | 20.31° | 9.3° × 20.3° | 24.6% | 0.00% | 100.0 px |
| `heic_landscape` | 1264×805 | F0 | true | 21.01° | 21.0° × 13.5° | 50.8% | 0.00% | 157.0 px |
| `heic_landscape` | 1264×805 | F1_cover_exact | true | 27.77° | 27.8° × 17.9° | 14.8% | **0.00%** | 100.0 px |
| `heic_landscape` | 800×360 | F1_cover_fy | true | 44.79° | 44.8° × 21.0° | 0.0% | **18.85%** | 100.0 px |
| `heic_landscape` | 360×792 | F0 / F1_exact | false | 21.01° | 9.6° × 21.0° | 75.0% | 0.00% | 100.0 px |
| `heic_portrait` | 1264×805 | F0 | true | 27.77° | 27.8° × 17.9° | 33.6% | 0.87% | 157.0 px |
| `heic_portrait` | 1264×805 | F1_cover_fy | true | 42.43° | 42.4° × 27.8° | 0.0% | **36.10%** | 100.0 px |
| `heic_portrait` | 1264×805 | F1_cover_exact | true | 21.01° | 21.0° × 13.5° | 51.4% | **0.00%** | 100.0 px |
| `heic_portrait` | 800×360 | F1_cover_fy | true | 57.57° | 57.6° × 27.8° | 0.0% | **54.83%** | 100.0 px |

完整 80 行几何表见 `data/c04b01_geometry_audit.json` 与 `logs/c04b01_geometry_table.md`，真实 WebGL 掩码核验见 `data/c04b01_browser_fov_verify.json` 与 `data/c04b01_all5_base_masks.json`。

## 4. 关键结论（不预设 F1 更优的实验验证）

1. **`F1_cover_fy`（跨横竖屏硬保垂直 FOV）不可作为通用默认**：虽然不裁剪原图纵向视场，但在桌面横屏 `1264×805` 会把竖拍人像/风景的初始边界黑边从 `10.59% / 0.87%` 恶化到 **`42.75% / 36.10%`**，在 `800×360` 甚至达到 **`59.54% / 54.83%`**。
2. **`F1_cover_exact`（按视口与原片内参 `min(tanVy, tanHx/aspect)` 铺满）可消除全部初始黑边**：在 4 种视口与 5 个样本上初始边界外露均为 **`0.00%`**，且对横拍 `heic_landscape` 在 `1264×805` 上恢复了完整 `27.77°` 水平构图（比 `F0` 的 `21.01°` 少裁 36pp）；但代价是竖拍照片在横屏窗口会放大裁切上下缘（`hf` 比降至 `0.57–0.86`）。
3. **推荐结论**：
   - 在手机端竖屏（OPPO `360×792`、`412×915`）上，`F0`、`F1_cover_fy` 与 `F1_cover_exact` 对竖拍照片数值一致，主要矛盾是超长屏（`20:9`）对横拍照片的 75% 水平裁切。
   - **C-04B 推荐采用 `F2` 作为向后兼容基线**（保持现有构图不变以便与 C-04A/生产对照，同时修正 `panByPixels` 的 `tanV` 轴向一致性），并将 `F1_cover_exact` 作为可选铺满模式供横屏桌面或横拍照片复用。
