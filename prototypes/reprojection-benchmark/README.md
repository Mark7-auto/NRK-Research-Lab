# B-02.5 Reprojection Benchmark Prototype

独立的诊断型最小重投影原型：用 B-01 深度（R0）与 B-02 细化深度（R3/R4）验证有限视角变化下的重投影表现。不是渲染器、不用于正式产品、不生成式补全。

## 目录

- `b025/camera.py`：相机几何、相对逆深度→Z 映射、轨道/平移位姿、视差统计、锚点。
- `b025/algorithms.py`：P0–P4 重投影方法（点采样 / 双线性 splat / 高斯 splat / 网格三角形 / 置信度加权）。
- `b025/metrics.py`：合成 GT 指标、真实样本指标、空洞分类（边界外露/小孔/大孔）。
- `b025/synthetic.py`：S0–S7 合成场景与真值渲染。
- `b025/real_data.py`：读取 B-01 深度元数据、B-02 R0/R3/R4 浮点深度与真实 RGB。
- `tools/audit_camera.py`：只读相机审计，生成 `B025_CAMERA_PARAMETERS.json`。
- `tools/run_b025.py`：主实验命令入口。
- `tools/summarize_b025.py`：把现有结果汇总为 `B025_ALGORITHM_COMPARISON.csv`。
- `tools/dev_smoke.py`：开发期冒烟脚本。
- `tests/run_tests.py`：13 项自动化验收测试。

## 环境

复用 B-01 虚拟环境，不安装新依赖：

- Python：`E:\NRK-Research-Lab\.venv\b01-depth\Scripts\python.exe`（3.12.10）
- 实际用于本原型的包：numpy 2.5.5、pillow 13.0.0、torch（B-01 环境内的 2.8.0+cu128；本次只用 CPU 张量）
- 未安装 scipy / psutil / opencv / scikit-image
- 运行环境隔离：`$env:PYTHONPATH` 指向本原型根目录；不要修改全局 Python/CUDA 环境。

## 输入（只读）

- B-01 原始深度与元数据：`E:\NRK-Research-Lab\outputs\b01-depth\b01_main_fp32_20261216\`
- B-02 细化深度：`E:\NRK-Research-Lab\outputs\b02-depth-refinement\b02_refine_20261216b\`
- 样本原件：`F:\ML-SHARP\test-library\images\`
- 六张样本：10、02、06、19、20、09

## 运行

```powershell
$py = 'E:\NRK-Research-Lab\.venv\b01-depth\Scripts\python.exe'
$root = 'E:\NRK-Research-Lab\prototypes\reprojection-benchmark'
$env:PYTHONPATH = $root
$env:PYTHONWARNINGS = 'ignore'

# 相机与运动参数审计（只读）
& $py "$root\tools\audit_camera.py"

# 合成 S0–S7（432 行 CSV + B025_SYNTHETIC_COMPARISON.png）
& $py "$root\tools\run_b025.py" synth

# 真实样本 360p 预诊断（写 real360 CSV 与汇总）
& $py "$root\tools\run_b025.py" real360

# 运动带 p=0.5/1/2/4/6%
& $py "$root\tools\run_b025.py" motion

# 最终 720p R0 + R3/R4 对照
& $py "$root\tools\run_b025.py" final720

# 全部分步执行（注意：会更新/新增输出目录，已有结果会拒绝覆盖或跳过）
& $py "$root\tools\run_b025.py" all

# 汇总 CSV（若需重建）
& $py "$root\tools\summarize_b025.py"

# 自动化测试（不覆盖已有输出）
& $py "$root\tests\run_tests.py"
```

## 输出

- 输出根目录：`E:\NRK-Research-Lab\outputs\b025-reprojection\`
  - `synthetic/`、`real360/`、`motion/`、`final720/`、`tests/`
  - `final720/` 下含 `P0/`、`P1/`、`P2/`、`P3/`、`P3_nocull/`、`P4/` 与 `refine/`（R0/R3/R4）
- 研究文档与图件：`E:\NRK-Research-Lab\research\spatial\freeze-motion\`
  - `B025_CAMERA_GEOMETRY_AUDIT.md`、`B025_CAMERA_PARAMETERS.json`
  - `B025_REPROJECTION_BENCHMARK.md`
  - `B025_ALGORITHM_COMPARISON.csv`（106 行）
  - `B025_SYNTHETIC_COMPARISON.png`、`B025_REPROJECTION_COMPARISON.png`、`B025_REPROJECTION_COMPARISON_minus4.png`、`B025_HOLE_COMPARISON.png`、`B025_PORTRAIT_EDGE_COMPARISON.png`
  - `B025_TEST_RESULTS.json`
  - `B025_GIT_STATUS.md`
  - `B01_EVIDENCE_SUPPLEMENT.md`（B-01 证据补充）
- 本轮磁盘：`outputs/b025-reprojection/` 约 132.7 MB（预算 3 GiB 内）。

## 测试

`tests/run_tests.py` 覆盖 13 项：输入未变、深度维度、无 NaN/Inf、方向未颠倒、常量深度、平面与阶跃、无溢出、中心视角重投影、近景视差大于远景、遮挡关系、空洞掩码、重复可复现、不覆盖历史目录。当前结果 13/13 PASS。

## 重要限制

- 深度为相对逆深度；`p1..p99 → [1/10, 1/1]` 是假设映射，不是米制深度。
- FOV 固定 50°；未用真实相机内参标定。
- 06 建筑的中央锚点在 720p 下达到 Z_far 饱和（10.0），±4° 的运动半径/平移偏大，边界外露主导无覆盖比例；详见相机审计文档。
- 所有结果仅为诊断：保留原始无覆盖区域，不补全、不裁切、不把无覆盖等同于深度误差。
- 本原型不进入正式项目，不生成视频，不开发 Local Worker，不上传私人照片。
- 本阶段完成后停止：不自动进入 B-03 / B-04 / 人物 matte / Live 多帧开发。
