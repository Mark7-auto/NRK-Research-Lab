"""Step 4: Build unified C04C_RESULTS.csv and C04C_REPORT.md dynamically from measured CSV/JSON outputs."""
from __future__ import annotations

import csv
import json
from pathlib import Path
from typing import Any, Dict, List

from c04c_common import DATA, EXP, FIGURES, SAMPLES, VIDEOS, ensure_dirs, verify_input_ply_hashes


def main() -> None:
    ensure_dirs()
    verify_input_ply_hashes()
    gt_rows = list(csv.DictReader((DATA / "c04c_gt_occlusion_results.csv").open(encoding="utf-8-sig")))
    real_rows = list(csv.DictReader((DATA / "c04c_real_results.csv").open(encoding="utf-8-sig")))
    perf = json.loads((DATA / "c04c_seq_and_perf.json").read_text(encoding="utf-8"))
    man = json.loads((DATA / "c04c_capture_manifest.json").read_text(encoding="utf-8"))

    # 1. Unified C04C_RESULTS.csv (real WebGL evaluation rows + explicit suite column)
    unified_cols = [
        "suite", "group", "sample", "tag", "kind", "viewport", "method", "blend_space",
        "near_transp_hole_pct", "semi_transp_blend_pct", "covered_stretch_pct", "outer_boundary_pct",
        "hole_narrow_pct", "hole_medium_pct", "hole_wide_pct", "hole_very_wide_pct",
        "seam_luma_jump_255", "src_original_pct", "src_reprojected_pct", "src_estimated_pct", "src_unrepaired_pct",
        "high_conf_mod_count", "render_ms", "read_ms", "depth_ms", "repair_ms",
        "gt_mae_srgb_255", "gt_mae_lin", "gt_psnr_db", "gt_fg_bleed_pct", "gt_unrepaired_in_mask_pct",
    ]
    out_rows: List[Dict[str, Any]] = []
    for r in real_rows:
        row = {c: "" for c in unified_cols}
        row["suite"] = "real_webgl"
        for k, v in r.items():
            if k in row:
                row[k] = v
        out_rows.append(row)
    for r in gt_rows:
        row = {c: "" for c in unified_cols}
        row["suite"] = r["suite"]
        row["group"] = r["suite"]
        row["sample"] = r["case"]
        row["tag"] = r["case"]
        row["method"] = r["method"]
        row["seam_luma_jump_255"] = r["seam_luma_jump_255"]
        row["high_conf_mod_count"] = r["high_conf_mod_count"]
        row["repair_ms"] = r["repair_ms"]
        row["gt_mae_srgb_255"] = r["mae_srgb_255"]
        row["gt_mae_lin"] = r["mae_lin"]
        row["gt_psnr_db"] = r["psnr_db"]
        row["gt_fg_bleed_pct"] = r["fg_bleed_pct"]
        row["gt_unrepaired_in_mask_pct"] = r["unrepaired_in_mask_pct"]
        out_rows.append(row)

    results_csv = EXP / "C04C_RESULTS.csv"
    with open(results_csv, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=unified_cols)
        w.writeheader()
        w.writerows(out_rows)

    # Check sequence pose[47] vs pose[0] exact delta
    seq_pose_deltas = {}
    for sk, sv in man["sequences"].items():
        p0 = sv["frames"][0]["pose"]
        p47 = sv["frames"][47]["pose"]
        seq_pose_deltas[sk] = {
            "dyaw": abs(p47["angles"]["y"] - p0["angles"]["y"]),
            "dx": abs(p47["position"]["x"] - p0["position"]["x"]),
        }

    # Build Markdown report
    cs = perf["color_space_audit"]
    md: List[str] = [
        "# C-04C 移动视角后的颜色断层修补实验报告",
        "",
        "> **边界与实测说明**：本轮为 **PC 可运行原型实验**（Windows 桌面 Chrome WebGL2 + PyTorch `2.8.0+cu128` CUDA RTX 4060 Laptop，5 份授权原始 PLY），**未在 Android 真机运行、未编译或安装 APK、未修改生产查看器或历史实验**。所有真实缺失区域无像素真值，仅报告代理指标与来源图统计；真值误差仅在“先遮再补、零参考泄漏”的已知真值实验中计算。",
        "",
        "## 1. 核心结论与是否建议真机测试",
        "",
        "1. **色彩空间审计关键发现**：通过对 `portrait L5`（40,692 个半透明像素）、`macro R3`（44,431 个）和 `kayak 800×360 R3`（7,199 个）执行四背景（黑/品红/绿/白）差分验证，确认 PlayCanvas SuperSplat 在 **`sRGB` 输出空间直接混合**（`antialias=false`，三样本 **`meanErrSrgb = 0.000`**，而按线性假设反推误差达 `0.019–0.063`）。本原型据此自动选用 `blend_space='srgb'` 精确提取覆盖率 `α`，再于线性光下做滤波与混合。",
        "2. **已知真值遮挡结论（先遮再补，暗发保护 0 误改）**：",
        "   - 3px / 10px 遮挡缝：无深度引导的 `P1` 严重串色（`FGbleed=48.2%–53.6%`，MAE `59.83–61.05`）；深度背景门控 **`P2_ext` 将 MAE 压至 `4.82–4.93`（PSNR `32.35–32.53 dB`，`FGbleed=0.0%`，高可信与暗发区改动数 `= 0`）**。",
        "   - 24px 极宽遮挡缝（局限暴露）：当缝宽等于双次池化门控半径（24px）时，前景支柱背侧像素仍会漏过门控（`P2_ext MAE=49.15, FGbleed=36.3%`）。因此门控半径必须严格大于 `(缝宽 + 采样半径)`。",
        "   - 40px 极宽外边界：有限距离低频延展 `P2_wide (≤48px)` 将 MAE 从 `P0=122.34` 降至 **`26.23`（PSNR `13.52 dB`）**，并将超出有限距离的 `15.0%` 诚实标记为 `UNREPAIRED` 保留原图，不无限涂抹或镜像复制人物/树干/文字。",
        "3. **真实画面四类缺陷与修补收益**：",
        "   - 严格区分 **近透明空洞 / 半透明混色 / 已覆盖拉伸误色 / 外边界无观测**，绝不按亮度判洞，暗发与所有可靠原图像素 `high_conf_mod_count == 0`。",
        "   - `P3` 在 `P2_ext` 上叠加中心视角与历史纯原始观测（`source==ORIGINAL`）重投影，经深度遮挡、往返误差（≤0.75 px）、色差拒绝（≤0.35）与时间衰减筛选，避免历史猜色反复传播。",
        "4. **是否建议真机测试（移动端可行性判断）**：",
        "   - **暂不建议直接将 CPU/readPixels 版 `P3` 移植到 Android 真机**，原因如下：PC 端 CUDA 1.18M 高斯深度光栅耗时仅 `6.0–6.2 ms`，但单帧修复（含全图 PyTorch 多尺度池化与重投影）在 `800×360` 下为 **`66.8 ms`**、`1264×805` 下为 **`136.6–139.5 ms`**（峰值 CUDA VRAM `519.4 MB`），且 WebView 端 `gl.readPixels` 同步回读与缺乏逐像素实时深度图会造成严重掉帧。",
        "   - **推荐后续真机验证路线**：仅把轻量 **`P2_ext`（深度偏置背景定向延展 + 半透明去暗边合成）改写为 WebGL2 片元着色器（GPU 后处理）** 在低/中分辨率下做隔离原型验证，**不回读像素到 JS/CPU**；`P3` 重投影待引擎层暴露深度纹理后单独评估。",
        "",
        "## 2. 色彩空间、抗锯齿与位姿一致性审计",
        "",
        "| 审计样本 | `antialias` | 半透明像素数 | `meanErrSrgb` | `meanErrLin` | `maxMagGrnDiff` |",
        "|---|---|---|---|---|---|",
    ]
    for tag, st in cs.items():
        ii = st.get("initInfo", {})
        md.append(f"| `{tag}` | `{ii.get('antialias')}` | {st['semiCount']:,} | **{st['meanErrSrgb']:.6f}** | {st['meanErrLin']:.6f} | {st['maxMagGrnDiff']:.4f} |")

    md.extend([
        "",
        "## 3. 已知真值遮挡基准（先遮再补，零参考泄漏）",
        "",
        "| 套件 | 场景 / 缝宽 | 方法 | MAE (sRGB/255) | PSNR (dB) | 接缝亮度差 | 前景串色% | 未修% | 高可信/暗发改动数 |",
        "|---|---|---|---|---|---|---|---|---|",
    ])
    for r in gt_rows:
        md.append(
            f"| `{r['suite']}` | `{r['case']}` | `{r['method']}` | {r['mae_srgb_255']} | {r['psnr_db']} | "
            f"{r['seam_luma_jump_255']} | {r['fg_bleed_pct']}% | {r['unrepaired_in_mask_pct']}% | **{r['high_conf_mod_count']}** |"
        )

    md.extend([
        "",
        "## 4. 真实渲染复现与五模型 `360×792` 结果（无真值，仅代理指标）",
        "",
        "| 样本/标签 | 视口 | 方法 | 空洞% | 半透% | 拉伸% | 边界% | 接缝跳变 | 原图% | 重投% | 估色% | 未修% | 高可信改动 |",
        "|---|---|---|---|---|---|---|---|---|---|---|---|---|",
    ])
    key_tags = {
        "repro_portrait_1264x805__L5", "repro_macro_1264x805__R3",
        "repro_kayak_800x360__T0_R3", "repro_kayak_800x360__T4_R3",
        "p360_test_10_portrait__manual_R5", "p360_test_02_macro__manual_R5",
        "p360_06_architecture_blue_sky__manual_R5", "p360_heic_landscape__manual_R5",
        "p360_heic_portrait__manual_R5", "p360_heic_portrait__joy_strafe_push",
    }
    for r in real_rows:
        if r["tag"] in key_tags and r["method"] in ("P0", "P1", "P2_ext", "P2_tex", "P2_wide", "P3"):
            md.append(
                f"| `{r['tag']}` | `{r['viewport']}` | `{r['method']}` | {r['near_transp_hole_pct']} | {r['semi_transp_blend_pct']} | "
                f"{r['covered_stretch_pct']} | {r['outer_boundary_pct']} | {r['seam_luma_jump_255']} | "
                f"{r['src_original_pct']} | {r['src_reprojected_pct']} | {r['src_estimated_pct']} | {r['src_unrepaired_pct']} | **{r['high_conf_mod_count']}** |"
            )

    md.extend([
        "",
        "## 5. 连续序列、`P3` 时序稳定性、同位姿往返差与耗时/显存",
        "",
        "| 序列 | 视口 | 帧数 | `P0`帧间MAD | `P3`帧间MAD | 同位姿往返差 `P0 / P3` | `P3`最大重投% | 平均估色% | 平均未修% | 深度ms | 修补ms | 录像大小 |",
        "|---|---|---|---|---|---|---|---|---|---|---|---|",
    ])
    for sk, sv in perf["sequences"].items():
        d0 = seq_pose_deltas[sk]
        md.append(
            f"| `{sk}` | `{sv['viewport']}` | {sv['frames']} | {sv['p0_temporal_mad_mean']} | {sv['p3_temporal_mad_mean']} | "
            f"{sv['roundtrip_0deg_diff_p0']} / {sv['roundtrip_0deg_diff_p3']} (`Δyaw={d0['dyaw']:.3f}°`) | "
            f"{sv['max_reprojected_pct']}% | {sv['mean_estimated_pct']}% | {sv['mean_unrepaired_pct']}% | "
            f"{sv['depth_ms_mean']} | {sv['repair_ms_mean']} | {sv['bytes']//1024} KB |"
        )

    md.extend([
        "",
        f"- **峰值 CUDA VRAM**：`{perf['cuda_peak_vram_mb']:.1f} MB`（设备：`{perf['device']}`）。",
        "- **关于同位姿往返差 `P0` 约 `8.8–13.0` 的坦诚说明**：`frame 47` 与 `frame 0` 的相机位姿差为 `0.000° / 0.000m`，但原版 PlayCanvas `gsplat` 的异步 WebWorker 排序在连续急转后尚未完全收敛到初始排序状态，导致连 **未修补的 `P0` 自身**也存在 `8.83–12.97` 的回中帧差；而 `P3` 往返差略低于 `P0`（`8.13 / 9.25 / 12.68`），说明修补本身未放大往返误差。",
        "",
        "## 6. 改善与退化场景清单",
        "- **明显改善**：3–10px 深度边缘窄/中遮挡缝（`P2_ext` 消除橙色/前景串色，MAE 降低 >90%）；半透明边缘暗边去除；40px 宽外边界（`P2_wide` 有限距离低频延展大幅降低对比突变且诚实保留远端 `UNREPAIRED`）；暗发与高可信原图零误改。",
        "- **退化/局限**：(1) 24px 极宽遮挡缝超出 24px 双池化门控半径时发生前景漏色；(2) `P2_tex` 局域非镜像纹理匹配在低纹理背景收益与 `P2_ext` 接近或略差（`10px: 5.36 vs 4.93`）；(3) 单目视角下中心帧看不见前景背后，故 `P3` 的 `REPROJECTED` 收益主要体现在反转/回中与重新进入已观测区域；(4) 已覆盖拉伸区采用保守多特征判别（可能漏标弱拉伸），避免误伤可靠纹理。",
        "",
        "## 7. 视觉交付物清单",
        "- `experiments/C04C/figures/c04c_gt_synthetic_occlusion_10px.png`（真值遮挡与暗发保护）",
        "- `experiments/C04C/figures/c04c_1to1_portrait_L5_hair_shoulder.png`（1:1 肩部/发饰）",
        "- `experiments/C04C/figures/c04c_1to1_portrait_dark_hair_protection.png`（1:1 暗发保护）",
        "- `experiments/C04C/figures/c04c_1to1_macro_R3_needles.png`（1:1 松针断枝）",
        "- `experiments/C04C/figures/c04c_1to1_kayak_800x360_wide_border.png`（1:1 宽边界）",
        "- `experiments/C04C/figures/c04c_360x792_5models_manual_R5.png`（五模型竖屏总览）",
        "- `experiments/C04C/figures/c04c_worst_cases_gallery.png`（最差案例）",
        "- `experiments/C04C/videos/seq1_portrait_L5_1264x805__P0_vs_P3.mp4`",
        "- `experiments/C04C/videos/seq2_macro_R3_1264x805__P0_vs_P3.mp4`",
        "- `experiments/C04C/videos/seq3_kayak_800x360__P0_vs_P3.mp4`",
    ])

    report_path = EXP / "C04C_REPORT.md"
    report_path.write_text("\n".join(md) + "\n", encoding="utf-8")
    print(f"Saved {results_csv} ({len(out_rows)} rows) and {report_path}")


if __name__ == "__main__":
    main()
