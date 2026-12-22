# AG-02F 测试与核验记录

## 1. 环境与边界隔离

- **操作系统**：Windows；**Python**：`E:\NRK-Research-Lab\.venv\b01-depth\Scripts\python.exe`（`3.12.10`）
- **OpenCV 依赖**：只读 `PYTHONPATH=G:\NRK-Spatial\experiments\C04K\deps`（`cv2 4.12.0`），无安装下载
- **字节码禁用**：全部运行加 `-B` 且 `PYTHONDONTWRITEBYTECODE=1`，最终核验 `pyc_count=0`
- **历史导入隔离**：零导入 `experiments/C04M`、`experiments/C04J`、`experiments/C04I` 或历史导出脚本；严格只写 `AG02F/`

## 2. 冻结配置与输入哈希（`outputs/frozen_manifest.json`）

| 项目 | SHA-256 |
| :--- | :--- |
| `frozen_eval_config.json` | `264d46040c230aed351a7ef6c45720cb060b825b5fcaa8f5d6f57b6051c34089` |
| `AG02E/frozen_eval_config.json` | `2e2c14c2fdbd2c8150d832263bf51189cc2de1b7f6920e5c0d97a08313bc23f8` |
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
- **结果**：`Ran 7 tests in 2.332s — OK`（`7 / 7 PASS`）

| 测试用例 | 性质 | 验证内容 | 状态 |
| :--- | :--- | :--- | :--- |
| `test_01_split_invariants_and_no_clamping` | 协议核验 | 四组共用划分完整性与不相交；越界候选索引仅丢弃不截断 | PASS |
| `test_02_manifest_verifier_fail_closed_on_all_violations` | 拒错安全 | 模拟缺 `donor_manifest.json`、空 `{}`、缺样本 `10`、越界 `donor_frames`、越界内嵌索引、`atlas_sha256` 篡改共 6 类违规，全部拒绝正式评分 | PASS |
| `test_03_real_c04n_audit_passes_fail_closed` | 真实交付审计 | 核验 `experiments/C04N/data/` 四组 M/N NPZ、`donor_frames`/`source_frame`、`SHA256SUMS.txt` 与 `auto_layer_isolation.json` 全部通过 | PASS |
| `test_04_e2e_raw_input_perturbation_zero_leak_local_align_and_masked_solve` | 真实样本端到端防泄漏 | 对 `4:#45` 被遮区覆写随机白噪声（`seed=2026`）：验证被遮补色求解与 `align_holdout_local_planar_clahe` 的内点数、仿射矩阵及曝光增益/偏置均零变化 | PASS |
| `test_05_repeat_run_determinism_local_align` | 真实样本确定性 | 对 `4:#45 -> #0` 连续两次运行 `align_holdout_local_planar_clahe`，输出逐像素一致 | PASS |
| `test_06_moving_fg_exclusion_real_bg_zero_fp_and_synthetic_fg_catch` | 真实误判+解析检出 | `4:#45` 真实棕色门板误标前景 `0 px`；合成移入皮肤与黑衣均高召回检出 | PASS |
| `test_07_score_no_pending_and_reject_vs_accept` | 接口边界 | 验证 `score_no` 对未交付 `O` 返回 `pending`、对无效 `donor_manifest.json` 拒绝正式评分 | PASS |

> 注：`test_06` 中合成皮肤/黑衣块属于**解析单元注入**，仅用于校验前景颜色/轮廓规则代码正确；真实误判率为 `4:#45` 可见门板实测 `0 px`。

## 4. 运行耗时与磁盘空间

- **`python -B -m src.run_all`**：`75.09 s`，退出码 `0`
- **磁盘占用**：写入 4 份文档前 `65` 个文件、`30.47 MB`，`pyc_count=0`（远低于 `2 GiB` 上限）
