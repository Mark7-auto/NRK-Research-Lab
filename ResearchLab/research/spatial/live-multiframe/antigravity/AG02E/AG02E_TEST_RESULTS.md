# AG-02E 测试与核验记录

## 1. 运行环境与隔离约束

- **操作系统**：Windows
- **Python 解释器**：`E:\NRK-Research-Lab\.venv\b01-depth\Scripts\python.exe`（Python `3.12.10`）
- **OpenCV 依赖**：通过只读 `PYTHONPATH=G:\NRK-Spatial\experiments\C04K\deps` 调用 `cv2 4.12.0`（无安装下载、无联网）
- **字节码禁用**：全部命令使用 `PYTHONDONTWRITEBYTECODE=1` + `python -B`，无 `__pycache__` / `.pyc` 写入
- **历史导入检查**：`AG02E/src/` 零导入 `experiments/C04M`、`experiments/C04J`、`experiments/C04I` 或任何历史导出脚本

## 2. 冻结配置与输入哈希

来自 `outputs/frozen_manifest.json`：

| 项目 | SHA-256 |
| :--- | :--- |
| `frozen_eval_config.json` | `2e2c14c2fdbd2c8150d832263bf51189cc2de1b7f6920e5c0d97a08313bc23f8` |
| `C04I/4.npy` | `4df27a282326af90a37ae7c246e05079dfc0517cbc684b9d5f48e0248d6872ba` |
| `C04M/z4.npy` | `df5ea3524ce20e1387de4f2a81d7f44bfc0bf5551f8599d36e6adf05754ad52f` |
| `C04I/14.npy` | `eab90accb80be0231c5b879d20b1f3f3389293348dd707379cc51e832e3fb43e` |
| `C04M/z14.npy` | `90dbc8053d1bfd4e2930a9db627f79f3b006ae94740c2729fd8143f94d86144f` |
| `C04I/17.npy` | `b9875354b1006460d8e74fd82e1cedfc1e7bb5401fde821ff2a0d73aeadf841e` |
| `C04M/z17.npy` | `4c0203105d1abc2661e159eb8a8e9c445d643c4392498dbd2ca7f0bef942196d` |
| `C04I/10.npy` | `506ff51d13d7ba72be4202034b617729b5ec40ac810896c7b7a277324675190a` |
| `C04M/z10.npy` | `6b02d4d49a7dee0c11d5e6eb551fcb5006e890cceff76bf5bbf98960046111cb` |

## 3. 自动化测试结果

- **执行命令**：`python -B -m unittest discover -s tests -v`
- **结果**：`Ran 7 tests in 12.153s — OK`（`7 / 7 PASS`）

| 测试用例 | 性质 | 验证内容 | 状态 |
| :--- | :--- | :--- | :--- |
| `test_01_split_invariants_and_no_clamping` | 协议核验 | 四组 `train/holdout/buffer` 严格划分完整 `0..N-1` 且两两不相交；越界候选索引被丢弃而非截断 | PASS |
| `test_02_manifests_disjoint_if_generated` | 隔离审计 | 校验 `io_manifest.json` 与 `donor_manifest.json` 中实际读取、拟合与三帧延伸所用索引全部位于 `train_set`，留出帧仅用于评分 | PASS |
| `test_03_e2e_raw_input_perturbation_zero_leak_masked_bg` | 真实样本端到端防泄漏 | 在特征提取、LK 金字塔光流跟踪、配准、校色、邻域扩散与供体融合**之前**对原始中心帧 `4:#45` 被遮区覆写随机白噪声（`seed=909`），供体帧、覆盖率、邻域与实时预测像素零变化 | PASS |
| `test_04_e2e_raw_input_perturbation_zero_leak_iso_c04m` | 真实样本端到端防泄漏 | 在构建完整隔离版 C04M 图集**之前**对原始中心帧 `4:#45` 被遮区覆写随机白噪声（`seed=1234`），拟合供体帧、`wt`、`types` 与全部填充像素位级一致 | PASS |
| `test_05_repeat_run_determinism` | 真实样本确定性 | `4:#45` 重复运行供体列表与预测像素完全一致 | PASS |
| `test_06_analytical_metrics_catch_bleed_seam_and_in_gap_fg` | **[解析单测]** | 合成墙木边界与暗色前景块，校验双方向接缝、墙到木串色（`320 px`）、缺口内暗色前景误补（`196 px`）、竖线断线（`20 px`）与 `p90` 偏移检测 | PASS |
| `test_07_c04n_scorer_pending_graceful` | 接口核验 | `C04N/data/` 缺失时优雅输出 `c04n_pending` JSON 且不轮询 | PASS |

### 关键排障记录（首次失败 → 修复通过）

- 首次运行 `test_03` / `test_04` 时，端到端原始输入扰动真实捕获到 **`calcOpticalFlowPyrLK(maxLevel=4)` 高斯金字塔**会将被遮区域噪声向周围扩散至粗层，仅屏蔽特征点种子不够。已在 `src/isolated_c04m.py` 入口处加入硬屏蔽隔离屏障（在任何金字塔、滤波、特征、校色前清零被遮区域 `excl`），修复后 `test_03` / `test_04` 达到位级零变化通过。
- `test_06` 中合成用例 46 行里 25 行未断线（偏移 `0`）、21 行断线（偏移 `16`），故中位数为 `0.0`、`p90` 为 `16.0`，断言改为核验 `line_break_max_px == 20` 与 `line_offset_p90_px > 0`。
- 初次 `src.run_all` 中 `_select_best_layer` 因 `target_min_z * 0.85` 误将样本 `4` 选到了 `3.775m` 中景层；修正为严格 `depths >= target_min_z` 后正确命中 `5.746m` 背景层（`37,298 px`）。同时修复 `isolated_c04m.py` 中 `All-NaN slice` 警告。

## 4. 耗时与磁盘占用

- **`python -B -m src.run_all`**：`48.27 s`，退出码 `0`。
- **磁盘占用**：写入本次 4 份文档前共 `39` 个文件、`9.51 MB`（远低于 `2 GiB` 上限）。
