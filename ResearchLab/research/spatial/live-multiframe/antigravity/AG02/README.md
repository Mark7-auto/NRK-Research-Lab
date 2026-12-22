# AG-02 · 真实 Live Photo 视差与新增背景分析器

本目录为 `NRK Live Spatial Reconstruction / AG-02`（R1-A）独立实验工作区，仅使用本地已有依赖（Python 3.12 + PyTorch CUDA + NumPy + PIL + 本地缓存的 Apache-2.0 Depth Anything V2 Small + `tools/ffmpeg-win-x86_64-v7.1.exe`），不修改任何原始照片、前序报告或生产工程。

## 目录结构

- `config_v1_frozen.json`：基于 6 张调试样本（`LP-25/26/27/29/30/31`）与解析几何单测冻结的 v1 参数配置
- `src/`：
  - `container.py`：只读 Motion Photo XMP/MP4 解析、实际 `pts_time` 解码、旋转验证与参考帧选择
  - `tracking.py`：纯 PyTorch/NumPy 网格分层 Shi-Tomasi 特征检测与 5 层金字塔双向 KLT + ZNCC 一致性过滤
  - `geometry.py`：归一化 4 点 DLT 单应 RANSAC、8 点基础矩阵 RANSAC、Torr GRIC 模型选择、深度分层近远视差、留一象限稳定性（LOO）与非径向校验
  - `depth_cue.py`：本地离线 Depth Anything V2 Small（Apache-2.0，复用 `ResearchLab/.cache/b01-depth`）
  - `disocclusion.py`：原生分辨率背景单应对齐、遮挡解除静态背景纹理检测与独立验证帧（`t_verify`）交叉复核
  - `analyzer.py` / `visualize.py` / `cli.py`：全流程分析、分类、阈值敏感性与对比图生成
- `tests/test_ag02.py`：8 项自动化测试（解码异常、旋转与时间戳、低纹理降级、纯旋转/局部运动/真平移解析几何、重复运行确定性、31 份输入 SHA-256 未变）
- `AG02_RESULTS.csv`：31 份真实样本汇总结果（每样本一行，仅报 `LP-xx` 编号，不含隐私路径与 GPS）
- `outputs/per_frame/`：每样本逐帧指标 JSON
- `outputs/sensitivity/`：阈值敏感性分析报告
- `figures/`：代表性对照可视化图（原帧、特征残差轨迹、背景对齐差异、ROI 局部放大与独立验证帧）
- `AG02_REPORT.md` / `AG02_TEST_RESULTS.md` / `AG02_HANDOFF.md`：主研究报告、测试记录与 Codex 交接文档

## 复跑命令（Windows PowerShell）

```powershell
$env:PYTHONPATH = "G:\NRK-Spatial\ResearchLab\research\spatial\live-multiframe\antigravity\AG02"
$py = "E:\NRK-Research-Lab\.venv\b01-depth\Scripts\python.exe"

# 1. 运行自动化单元测试与 31 份输入哈希完整性检验
& $py -B -m unittest discover -s "G:\NRK-Spatial\ResearchLab\research\spatial\live-multiframe\antigravity\AG02\tests" -v

# 2. 仅运行 6 张调试样本（冻结配置）
& $py -B -m src.cli --mode debug6 --config "G:\NRK-Spatial\ResearchLab\research\spatial\live-multiframe\antigravity\AG02\config_v1_frozen.json"

# 3. 运行全量 31 张真实样本 + 遮挡解除验证 + 对照图生成
& $py -B -m src.cli --mode full31 --config "G:\NRK-Spatial\ResearchLab\research\spatial\live-multiframe\antigravity\AG02\config_v1_frozen.json"

# 4. 运行阈值敏感性分析
& $py -B -m src.cli --mode sensitivity --config "G:\NRK-Spatial\ResearchLab\research\spatial\live-multiframe\antigravity\AG02\config_v1_frozen.json"
```
