# NRK Spatial · C-04C 实验目录说明

独立验证工单 `C-04C · 移动视角后的颜色断层修补` 的 PC 可运行原型、测试、真值遮挡基准、真实 WebGL 渲染、来源图/缺陷图与并排短录像。
完全隔离于 `experiments/C04C/`，未修改历史成果、生产 Android/Web 工程或任何原始 PLY。

## 复跑命令

```powershell
$py = 'E:\NRK-Research-Lab\.venv\b01-depth\Scripts\python.exe'
# 1. 单元测试（无损旁路 / 暗发保护 / P3 防污染与跳转失效 / 5份PLY哈希）
& $py G:\NRK-Spatial\experiments\C04C\tests\test_c04c.py
# 2. 抓帧与色彩空间审计（独立 127.0.0.1 端口 + headless Chrome）
node G:\NRK-Spatial\experiments\C04C\scripts\step1_capture_frames.mjs
# 3. 已知真值遮挡基准 + 真实画面评估与 3 条并排录像
& $py G:\NRK-Spatial\experiments\C04C\scripts\step2_gt_occlusion_bench.py
& $py G:\NRK-Spatial\experiments\C04C\scripts\step3_eval_real_and_videos.py
# 4. 汇总报告与校验清单
& $py G:\NRK-Spatial\experiments\C04C\scripts\step4_build_report.py
& $py G:\NRK-Spatial\experiments\C04C\scripts\step5_sha256sums.py --verify
```
