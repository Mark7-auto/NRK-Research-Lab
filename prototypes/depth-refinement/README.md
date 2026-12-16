# B-02 Depth Refinement & Reprojection Validation（独立原型）

本原型只读取 B-01 已保存的深度结果与原始 RGB，用于评估传统深度细化算法，并做最小范围的诊断性重投影验证。它不运行 SHARP/QNN、不下载模型、不修改 B-01 原始数据、不修改 NRK 正式工程。

## 环境

- 复用 B-01 隔离环境：`E:\NRK-Research-Lab\.venv\b01-depth\Scripts\python.exe`（Python 3.12.10，torch 2.8.0+cu128、numpy、Pillow）
- 本原型没有安装 scipy / OpenCV / scikit-image / 其他大型依赖；R3–R5 均使用现有 PyTorch/NumPy 实现
- 输入样本：`F:\ML-SHARP\test-library\images\`（10、02、06、19、20、09）
- B-01 只读输入：`E:\NRK-Research-Lab\outputs\b01-depth\b01_main_fp32_20261216\`
- 输出根目录：`E:\NRK-Research-Lab\outputs\b02-depth-refinement\`
- 磁盘预算：新增 3 GiB；原始 B-01 数据只读

## 算法

| ID | 名称 | 实现要点 |
|---|---|---|
| R0 | B-01 aligned depth（参考） | 直接读取/复制 `depth_aligned.npy` |
| R1 | Bilinear 上采样 | `torch.nn.functional.interpolate(mode="bilinear", align_corners=False)`，从 `depth_raw.npy` 到 aligned 尺寸 |
| R2 | Bicubic 上采样 | `torch.nn.functional.interpolate(mode="bicubic", align_corners=False)`，从 `depth_raw.npy` 到 aligned 尺寸 |
| R3 | Self-guided filter（luma guide） | 深度按该样本 aligned min/max 线性归一化到 [0,1]，7×7 box（radius=3）引导滤波，`radius=4, eps=1e-4`，再精确反归一化 |
| R4 | Joint bilateral filter（RGB guide） | 归一化深度上的联合双边滤波；RGB 归一化到 [0,1]，`sigma_rgb=0.08`（3 通道 L2）、`sigma_space=1.5`、radius=2（5×5） |
| R5 | Median filter | 3×3 中值，reflect padding |

参数对所有六张样本固定；没有按 ROI 或按样本单独调参。R3–R5 共用每张样本的 `filter_lo/filter_hi`（aligned 深度精确 min/max），避免各算法得到不同尺度。R2 的数值应与 B-01 aligned 结果几乎一致（B-01 对齐本身就是 bicubic 上采样）；R2 的主要价值是作为对照验证。

## 目录结构

```
prototypes/depth-refinement/
├── run_b02.py                  # CLI：run / reproject / params
├── b02_refine/
│   ├── config.py               # 样本、算法参数、ROI、重投影参数、预算
│   ├── io_utils.py             # 输入/输出、run 目录保护、峰值内存、ROI 框
│   ├── algorithms.py           # R0–R5
│   ├── metrics.py              # 定量指标（全图 + ROI）
│   ├── visualize.py            # ROI PNG、边缘拼图、重投影拼图、空洞图
│   ├── worker.py               # 单样本单算法子进程
│   └── reprojection.py         # 最小重投影验证
├── tests/run_checks.py         # 自动化验收测试
└── requirements.txt            # 只引用 B-01 锁定版本，无新增第三方依赖
```

## 使用

所有命令在 `E:\NRK-Research-Lab` 下执行，使用 B-01 venv：

```powershell
$py = 'E:\NRK-Research-Lab\.venv\b01-depth\Scripts\python.exe'
cd E:\NRK-Research-Lab\prototypes\depth-refinement

# 查看参数
& $py run_b02.py params --out E:\NRK-Research-Lab\outputs\b02-depth-refinement\params_preview.json

# 六样本 × 六个算法（R3/R4/R5 保存全分辨率 float）
& $py run_b02.py run --run-id b02_refine_20261216b --save-float R3 R4 R5

# 最小重投影验证（R0 基准 + R3 + R4；每样本 7 个视角）
& $py run_b02.py reproject --refine-run b02_refine_20261216b --methods R0 R3 R4 --repro-id b02_reprojection_20261216

# 自动化测试
& $py tests/run_checks.py
```

`run` 与 `reproject` 的 run 目录非空时会拒绝覆盖（`prepare_run_dir`）；历史目录不会被自动删除或改写。

## 输出

`outputs/b02-depth-refinement/<run-id>/` 下：

- `params.json`（参数、算法定义、指标定义、样本 ROI、重投影假设）
- `results/<sample>__<algo>.json`、`results.json`
- `B02_ALGORITHM_COMPARISON.csv`、`B02_ROI_METRICS.csv`
- `roi_png/<sample>/{rgb,R0..R5}/`（每样本 2 个固定 640×640 ROI）
- `refined/<sample>__R3.npy`、`R4`、`R5`（全分辨率 float32；仅 run 指定保存的算法）
- `input_hashes_before.json` / `input_hashes_after.json`（B-01 输入只读证明）

`outputs/b02-depth-refinement/<repro-id>/` 下：

- `repro/<sample>/<algo>/view_*.png`（720p 级诊断图）、`valid_*.png`、`holes_*.png`（按代码实际命名保存）
- 重投影统计 JSON/CSV、空洞统计、中心视角一致性等

`research/spatial/freeze-motion/` 下由脚本复制/生成的交付文件：

- `B02_PARAMETERS.json`
- `B02_ALGORITHM_COMPARISON.csv`
- `B02_EDGE_COMPARISON.png`
- `B02_REPROJECTION_CONTACT_SHEET.png`
- `B02_HOLE_ANALYSIS.png`

报告与测试报告见同目录的 `B02_DEPTH_REFINEMENT_REPORT.md`、`B02_REPROJECTION_REPORT.md` 和 `outputs/b02-depth-refinement/test_results.*`。

## 重投影假设（仅诊断，不是完整渲染器）

- 工作分辨率高度 720；假设垂直 FOV = 50°；虚拟相机内参由该假设生成
- 相对逆深度方向：大 = 近；按每样本 R0 work 深度 p1..p99 线性映射到反深度 `1/Z_far..1/Z_near`（`Z_near=1.0`、`Z_far=10.0` 场景单位，**不是米制**），超出范围裁剪
- 锚点：R0 工作深度中心 30%×30% 区域的中位深度；圆弧轨道半径 = 锚点深度，相机始终对准锚点
- 视角：中心 0° 及左右 ±1°、±2°、±4°（共 7 个）
- 相机轨迹包含真实平移（C=(R·sinθ, 0, Z_anchor·(1-cosθ))），不是原地旋转
- 对每个目标像素做反向映射 + z-buffer 最近点；冲突阈值 `0.05 * anchor`
- 空洞保留，不使用 AI 补全、颜色填充或裁切隐藏；空洞分类：边界连通空洞 / 内部面积 ≤4px（采样小孔）/ 内部面积 >4px（遮挡解除或撕裂可能）
- 不同尺寸（518/770）比较前需注意相对尺度/偏移；本轮用同一 B-01 aligned 数据做方法对比，不改变几何参数

## 限制

- 没有真实深度真值，因此不计算“几何准确率”；所有指标都是诊断代理（代理指标定义见 `params.json` 的 `metrics_definitions`），RGB 边缘与深度边缘一致也不能直接证明深度正确。
- 本轮不引入人物 Matte 模型、不引入新深度模型、不开发完整 3DGS/视频渲染器。
- 所有含私人照片的中间图像只保存在本地 `outputs/`，不得提交 Git 或上传。
