# C-04B 测试与回归核验结果

- 实验日期：2026-12-18
- 实验目录：`G:\NRK-Spatial\experiments\C04B`
- 回归入口：`E:\NRK-Research-Lab\.venv\b01-depth\Scripts\python.exe G:\NRK-Spatial\experiments\C04B\tests\run_all_checks.py` 与 `node --test G:\NRK-Spatial\experiments\C04B\tests\c04b-camera.test.mjs`

## 1. 自动化回归矩阵

| 编号 | 测试项 | 验证内容与证据 | 结果 |
|---|---|---|---|
| T01 | 五样本 SHA-256 完整性 | 实验前后核对全部 5 份原始 PLY（含 OPPO HEIC `landscape.ply` / `portrait.ply`）哈希完全一致 | **PASS** |
| T02 | C04B-01 摄影机几何审计 | 5 样本 × 4 视口 × 4 模式 = 80 行几何表（`c04b01_geometry_audit.json`）+ 真实 WebGL 掩码校验 | **PASS** |
| T03 | C04B-02 自适应锚点评测 | 5 样本 × 3 视口模式 × A0–A5 对比与 1024 点自助法稳定性（`c04b02_anchor_benchmark.json`） | **PASS** |
| T04 | C04B-03/04 轨迹与范围网格 | 1860 行完整几何筛选（T0–T4 × 6 方向 × 8 视差目标 × 3 种限制模式，`C04B_TRAJECTORY_GRID.csv`） | **PASS** |
| T05 | 真实 WebGL 双背景渲染掩码 | 240 张（1264×805 215 张 + OPPO 360×792 25 张）真渲染及逐像素边界/孔洞统计（`C04B_RENDER_BENCHMARK.csv`） | **PASS** |
| T06 | 实时 JS 交互与并排 MP4 校验 | 5 样本端到端首次标定（26.7–50.1 ms）、触摸接管/恢复、回中零漂移及 5 段非零运动 MP4 像素差分校验 | **PASS** |
| T07 | Node.js 纯逻辑单元测试 | `tests/c04b-camera.test.mjs` 11/11 全部通过（零位姿、四画幅 pan 精度、微距锚点解耦、连续低角度与非单调保护、正负对称钳位、FOV/视口切换、10 分钟零漂移、异常 NaN/Inf 降级、30/60/120Hz 一致性、工作区 PLY 哈希） | **PASS (11/11)** |
| T08 | 磁盘预算与边界检查 | `experiments/C04B` 递归总计 **561,879,855 bytes（0.523 GiB，409 个文件）**，远低于 5 GiB 预算；零修改生产工程/C04A/AG-01/原始 PLY | **PASS** |

## 2. Node 单元测试逐项清单（11/11 PASS）

1. `1. Zero-pose consistency at init and t=0`
2. `2. Landscape/portrait FOV geometry and panByPixels axis consistency`
3. `3. Adaptive anchor & interaction distance decoupling (sparse macro FG over bokeh BG)`
4. `4. Continuous low-angle branch & non-monotonic / visibility guard`
5. `5. Asymmetric positive/negative direction bounds & symmetric auto clamp`
6. `6. FOV & viewport updates trigger clean recalibration without jump`
7. `7. Recenter & 10-minute zero-drift guarantee`
8. `8. Abnormal / corrupt input graceful degradation`
9. `9. 30 / 60 / 120 Hz time-step consistency`
10. `10. Touch interruption & smooth resume without jump`
11. `11. Workspace PLY SHA-256 unchanged`

原始回归日志见 `logs/c04b_regression_output.txt`。
