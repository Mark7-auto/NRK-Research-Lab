# C-04C 开发交接报告（供 Codex 验收）

- **任务编号**：C-04C · 移动视角后的颜色断层修补
- **负责人**：构建基米
- **完成时间**：2026-12-20 08:42 +08:00
- **状态**：待审阅
- **实验目录**：`experiments/C04C/`（完整路径 `G:\NRK-Spatial\experiments\C04C\`）
- **实测与模拟边界**：本轮为 **PC 可运行原型实验**（Windows 桌面 headless Chrome WebGL2 + PyTorch `2.8.0+cu128` CUDA RTX 4060 Laptop，5 份授权原始 PLY），**未在 Android 真机运行、未编译/安装 APK、未操作手机**。真实缺失区域无像素真值，仅报告代理指标与来源图统计；真值误差仅来自“先遮再补、零参考泄漏”的已知真值基准。

## 1. 核心结论与局限

1. **色彩空间审计（重要发现）**：四背景（黑/品红/绿/白）差分验证覆盖 `portrait L5`（40,692 半透明像素）、`macro R3`（44,431）和 `kayak 800×360 R3`（7,199），确认 PlayCanvas SuperSplat 在 **`sRGB` 输出空间直接混合**（`antialias=false`，三样本 **`meanErrSrgb = 0.000000`**，按线性反推误差达 `0.019–0.063`）。据此使用 `blend_space='srgb'` 精确提取 `α`，避免亮度判洞并保护暗发/纯黑像素。
2. **已知真值遮挡基准（先遮再补，暗发及高可信区改动数 = 0）**：
   - `synth_seam_3px` / `10px`：`P1` 因无深度门控发生严重前景串色（MAE `59.83–61.05`，`FGbleed = 48.2%–53.6%`）；深度背景门控 **`P2_ext`** 将 MAE 降至 **`4.82–4.93`（PSNR `32.35–32.53 dB`，`FGbleed = 0.0%`）**。
   - `synth_seam_24px`（诚实局限）：缝宽等于 2-pass `max_pool2d` 门控半径（24px）时，前景背侧漏过门控（`P2_ext MAE=49.15, FGbleed=36.3%`），提示门控半径必须严格大于 `缝宽 + 采样半径`。
   - `synth_border_40px`：`P2_wide (≤48px 低频羽化)` 将 MAE 从 `P0=122.34` 降至 **`26.23`（`PSNR 13.52 dB`）**，超出距离的 `15.0%` 诚实保持 `UNREPAIRED`，无镜像复制。
   - `real_masked_gt`（人为切 `10px` 竖缝 + `20px` 右边条）：`P2_ext` 在 `macro`（`16.37 vs 28.10`）、`arch`（`26.28 vs 32.71`）、`heic_landscape`（`25.55 vs 27.35`）优于 `P1`；在 `test_10_portrait`（`38.18 vs 28.36`）与 `heic_portrait`（`29.32 vs 24.75`）因右边界切掉区域含前景像素，严格背景门控保留了更多 `UNREPAIRED`（`~25.5% vs 16.0%`）导致 MAE 偏高。
3. **真实画面局限与待改进项**：
   - **已覆盖拉伸判别过保守**：本轮阈值（`aniso > 28, proj_rad > 10, grad_aniso > 2.4`）在全部真实测试帧输出 `covered_stretch_pct = 0.0%`，虽保证零误改可靠像素，但漏标了针叶/发缘弱拉伸拖尾。
   - **PlayCanvas 异步排序往返差**：3 段 48 帧序列的 `frame 47` 与 `frame 0` 位姿差为 `0.000° / 0.000m`，但连未修补的 `P0` 自身也有 `8.83–12.97` 帧差（异步 WebWorker 排序滞后），`P3` 往返差（`8.13 / 9.25 / 12.68`）略低于 `P0`，说明修补本身未放大误差。
   - **移动端可行性与建议**：**暂不建议将 CPU/PyTorch/readPixels 版 `P3` 直接移植至 Android**（CUDA 1.18M 深度光栅 `6.0–6.2 ms`，但单帧修复 `66.8 ms` @ `800×360`、`136.6–139.5 ms` @ `1264×805`，峰值 CUDA VRAM `519.4 MB`）。**建议后续仅将轻量 `P2_ext`（深度偏置背景定向延展 + 半透明去暗边合成）改写为 WebGL2 片元着色器（GPU 后处理，零像素回读）做隔离真机验证。**

## 2. 改动清单（严格隔离于 `experiments/C04C/`）

未修改 `C04A`、`C04B`、`C04B_1`、`ResearchLab`、生产 Android/Web 工程或 5 份原始 PLY。核心文件：
- `experiments/C04C/scripts/c04c_common.py`（PLY 哈希核验、sRGB/线性转换、CUDA 1.18M 高斯深度与各向异性代理）
- `experiments/C04C/scripts/c04c_repair.py`（4 类缺陷分类、缝宽分级、`P0/P1/P2_ext/P2_tex/P2_wide/P3`、`P3HistoryCache` 纯原始观测重投影、无损旁路、来源图着色）
- `experiments/C04C/scripts/c04c_server.mjs`、`c04c_cdp.mjs`、`c04c_harness.js`（独立 `127.0.0.1` 端口与四背景色彩审计抓帧）
- `experiments/C04C/scripts/step1_capture_frames.mjs`、`step2_gt_occlusion_bench.py`、`step3_eval_real_and_videos.py`、`step4_build_report.py`、`step5_sha256sums.py`
- `experiments/C04C/tests/test_c04c.py`

## 3. 证据相对路径（相对 `G:\NRK-Spatial\`）

- 主报告与汇总表：`experiments/C04C/C04C_REPORT.md`、`experiments/C04C/C04C_RESULTS.csv`（201 行）、`experiments/C04C/README.md`
- 审计与性能 JSON：`experiments/C04C/data/c04c_capture_manifest.json`、`experiments/C04C/data/c04c_seq_and_perf.json`、`experiments/C04C/data/c04c_gt_occlusion_results.csv`、`experiments/C04C/data/c04c_real_results.csv`
- 对照图与 1:1 放大：`experiments/C04C/figures/c04c_gt_synthetic_occlusion_10px.png`、`c04c_1to1_portrait_L5_hair_shoulder.png`、`c04c_1to1_portrait_dark_hair_protection.png`、`c04c_1to1_macro_R3_needles.png`、`c04c_1to1_kayak_800x360_wide_border.png`、`c04c_360x792_5models_manual_R5.png`、`c04c_worst_cases_gallery.png`
- 并排短录像：`experiments/C04C/videos/seq1_portrait_L5_1264x805__P0_vs_P3.mp4`（3794 KB）、`seq2_macro_R3_1264x805__P0_vs_P3.mp4`（3659 KB）、`seq3_kayak_800x360__P0_vs_P3.mp4`（3121 KB）
- 回归日志与校验清单：`experiments/C04C/logs/run_01_regression.txt`、`experiments/C04C/SHA256SUMS.txt`（569 项，排除自身及本交接报告）

## 4. 复跑命令

```powershell
$py = 'E:\NRK-Research-Lab\.venv\b01-depth\Scripts\python.exe'
& $py G:\NRK-Spatial\experiments\C04C\tests\test_c04c.py
node G:\NRK-Spatial\experiments\C04C\scripts\step1_capture_frames.mjs
& $py G:\NRK-Spatial\experiments\C04C\scripts\step2_gt_occlusion_bench.py
& $py G:\NRK-Spatial\experiments\C04C\scripts\step3_eval_real_and_videos.py
& $py G:\NRK-Spatial\experiments\C04C\scripts\step4_build_report.py
& $py G:\NRK-Spatial\experiments\C04C\scripts\step5_sha256sums.py --verify
```

## 5. 测试结果（`logs/run_01_regression.txt`）

- `test_lossless_bypass`: **PASS** (`repair_enabled=False` 与 P0 逐像素 `max_abs_diff == 0`)
- `test_dark_hair_protection_and_no_fg_bleed`: **PASS** (`P1 MAE=59.57 -> P2_ext MAE=4.87`，暗发区 0 改动)
- `test_p3_no_history_propagation_and_jump_invalidation`: **PASS**（估色/重投像素不入缓存，大跳转清缓存）
- `test_ply_hashes_intact`: **PASS** (5/5 原始 PLY SHA-256 不变)
- `DISK_BUDGET`: **PASS** (`719,828,700 B / 0.670 GiB < 5.0 GiB`)
- `SHA256SUMS.txt`: **569/569 PASS**

## 6. 待决问题

1. 因本轮主对话上下文超限未在主会话内加载 PNG 做像素目视复核，请 Codex 在验收时直接打开 `figures/` 7 张 1:1/总览图与 3 段并排 MP4 目视复看；
2. 拉伸误色判据阈值及 >24px 极宽遮挡缝的多尺度门控半径需后续专题优化；
3. 按工单要求已停止，等待 Codex 验收决定是否进入 WebGL2 片元着色器版 `P2_ext` 原型。
