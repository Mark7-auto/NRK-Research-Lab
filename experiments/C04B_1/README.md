# NRK Spatial · C-04B.1 实验目录说明

独立验证工单 `C-04B.1 · 斜向运镜、限幅与竖屏验证` 的源码、测试、渲染、录像与报告。
本目录完全隔离，不修改 `experiments/C04B/`、`experiments/C04A/`、生产 Android/Web 工程或任何原始 PLY。

## 目录结构

- `src/`：C-04B.1 修正版 `virtual-camera.js`、`controls.js`、`controls.css`
- `scripts/`：独立 HTTP 服务、Chrome CDP、斜向拆解、JS-Python 对齐检验、WebGL2 渲染、四通路交互/录像及报告构建脚本
- `tests/`：Node.js 12 项核心单元测试与 T01–T08 全套回归检查（按 `logs/run_XX_regression.txt` 增量写日志）
- `data/`、`renders/`、`figures/`、`videos/`、`logs/`：实验中间数据、渲染掩码、对照拼图与 MP4 短录像

## 复跑命令

```powershell
# 1. Node 单元测试（12 项，无外部数据依赖）
node --test G:\NRK-Spatial\experiments\C04B_1\tests\c04b1-camera.test.mjs

# 2. 完整回归验证（生成独立编号日志 logs/run_XX_regression.txt）
& 'E:\NRK-Research-Lab\.venv\b01-depth\Scripts\python.exe' G:\NRK-Spatial\experiments\C04B_1\tests\run_all_checks.py

# 3. 验证 SHA256SUMS.txt 清单（排除 SHA256SUMS.txt 与 C04B_1_HANDOFF.md）
& 'E:\NRK-Research-Lab\.venv\b01-depth\Scripts\python.exe' G:\NRK-Spatial\experiments\C04B_1\scripts\step6_generate_sha256sums.py --verify
```
