# B-02.6 Adaptive Camera & Depth Calibration

独立原型：在 B-01 深度 / B-02.5 重投影实现之上，比较锚点策略与深度映射，测试固定角度 vs 自适应目标视差、深度分辨率、固定安全裁切和连续视角诊断。主方案 **S2 = A1 + D3_LOG + P1**。

## 目录

- `b026/core.py`：锚点（A0–A4）、映射（D0–D4）、视差求解、orbit 位姿、孔洞分类、渲染调用、CSV 辅助。
- `b026/run_b026.py`：阶段入口（stage1_anchor / stage1_mapping / stage2 / stage2b / stage3 / stage4 / stage5 / sequence；另有 metrics / aggregate）。
- `tests/run_checks.py`：14 项自动化测试。
- `tools/summarize_b026.py`：生成研究用 CSV/JSON 汇总与参数记录。
- `tools/make_figures.py`：生成图件到 `outputs/b026-adaptive-camera/figures/`（含私人缩略图，不写入 research）。

## 环境与只读输入

```powershell
$py = 'E:\NRK-Research-Lab\.venv\b01-depth\Scripts\python.exe'
$root = 'E:\NRK-Research-Lab'
```

- 只读：`outputs\b01-depth\b01_main_fp32_20261216\*\depth_aligned.npy`、`b01-depth\b01_res518_*\`、`b01_res770_*` 的 06/10 深度；
- 只读：`F:\ML-SHARP\test-library\images\` 六张 JPEG（10/02/06/19/20/09）；
- 只读：`prototypes\reprojection-benchmark\b025\` 的相机/重投影实现（`render_for`、`camera.py`）；
- 输出根：`outputs\b026-adaptive-camera\`；每次运行新建 run_id，非空目录拒绝覆盖。
- 依赖仅使用 B-01 的隔离 venv（NumPy、Pillow、PyTorch），不安装新依赖、不下载模型、不访问网络。

## 复现

```powershell
cd E:\NRK-Research-Lab
& $py prototypes/adaptive-camera/b026/run_b026.py stage1_anchor  --samples '06,10,09'
& $py prototypes/adaptive-camera/b026/run_b026.py stage1_mapping --samples '06,10,09'
& $py prototypes/adaptive-camera/b026/run_b026.py stage2 --samples '10,02,06,19,20,09'
& $py prototypes/adaptive-camera/b026/run_b026.py stage2b --samples '10,02,06,19,20,09'
& $py prototypes/adaptive-camera/b026/run_b026.py stage3 --samples '10,02,06,19,20,09'
& $py prototypes/adaptive-camera/b026/run_b026.py stage4 --samples '06,10,19'
& $py prototypes/adaptive-camera/b026/run_b026.py stage5 --samples '06,10'
& $py prototypes/adaptive-camera/b026/run_b026.py sequence --samples '06,10,19'
& $py prototypes/adaptive-camera/tests/run_checks.py
```

- `--samples` 必须加引号（尤其 `06`），避免 PowerShell 把 `06` 解析成整数导致前导零丢失。
- 默认 720p 工作网格、50° 垂直 FOV；`--run-id` 可指定新目录；`--out-root` 默认 `outputs\b026-adaptive-camera`。
- 测试结果：`outputs\b026-adaptive-camera\tests\B026_TEST_RESULTS.{json,txt}`；研究副本：`research\spatial\freeze-motion\B026_TEST_RESULTS.*`。
- 汇总：`& $py prototypes/adaptive-camera/tools/summarize_b026.py`（生成 `B026_CAMERA_BENCHMARK.csv` 等）；图件：`& $py prototypes/adaptive-camera/tools/make_figures.py`（默认读取 `b026_main_20261216` 并输出到 `outputs\b026-adaptive-camera\figures\`）。

## 方案与参数

| 方案 | 锚点 | 映射 |
|---|---|---|
| B025 | A0：中心 30% 深度中位数 | D0：p1/p99，近远 1..10 |
| S1 | A1：中心 50% 深度中位数 | D1_P2P98：P2/P98，近远 1..10 |
| **S2** | **A1** | **D3_LOG：P2/P98 对数压缩** |
| S3 | A3：主深度层（饱和 bin） | D2_R4：P2/P98，近远 1..4 |

- 自适应：在 [0, 15°] 内二分 `theta`，使 `p_frac = |median(du_far) − median(du_near)| / W` 等于目标（0.25%–3%）；P10/P90 深度层；`R = Ry(theta)`，`C = (I−R)·W_anchor`。
- 渲染：B-02.5 **P1 Bilinear Splatting**（主）、**P3 Depth Mesh**（对照）；R0 原始深度。
- 指标：总无覆盖 / 边界外露 / 内部小孔（≤4 px）/ 内部大孔 / 内部合计 / 合成错误覆盖、anchor drift、实际相对视差、sharpness_luma_grad_mean（代理）、render_ms。真实样本无深度真值：`wrong_coverage_fraction` 为空；`edge_tear` / `color_pollution` 只作定性且不量化。P1 内存字段 UNKNOWN；stage CSV 的 `process_peak_working_set_mb` 为进程级采样近似。

## 结论速览

详见 `research\spatial\freeze-motion\B026_ADAPTIVE_CAMERA_REPORT.md` 与 `B026_DEPTH_MAPPING_REPORT.md`。要点：S2/A1/D3_LOG 为主方案；自适应目标视差比固定角度稳定；1% 目标六样本总无覆盖最大 0.238%；1.05× 固定居中裁切把边界外露 0.281%→0.018% 但不修内部洞（0.129%→0.119%）；默认 518，770 仅实验；13 帧序列平均无覆盖 0.09%–0.18%；不进入 B-04，不宣称完整渲染质量。

## 隐私与清理

输出/图件包含私人照片或渲染结果，仅保存在 `outputs\`，不得提交 Git、不得上传任何第三方平台；research 目录仅放参数、CSV、JSON、报告与 MD，不放私人图。`outputs\`、`.venv\`、`.cache\` 均在 `.gitignore` 中。
