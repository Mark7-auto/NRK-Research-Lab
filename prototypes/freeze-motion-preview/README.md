# B-03A Freeze Motion First Viewable Prototype

独立原型（`b03a/`）：在 **B-02.6 固定方案 S2 = A1 + D3_LOG + P1** 之上，把单张照片变成 3 秒水平小弧线定格运镜视频，保留真实重投影空洞作为诊断基线。

- 输入：`F:\ML-SHARP\test-library\images\` 的 6 张私有样本（10、19、06、02、09、20）；只读 B-01 已有深度与 B-02/B-02.6 参数。
- 固定参数（逐张固定，不随帧变化）：深度映射 `D3_LOG`、锚点策略 `A1`、渲染 `P1`、预裁切画布短边 756、水平 FOV 50°，输出 720p（短边 720）居中的 1.05× 安全裁切。
- 变体：M1 0.5%、M2 1.0%、M3 1.5%、M4 2.0% 目标画面视差；核心样本（10/19/06）各 M1–M4，补充样本（02/09/20）仅 M2，共 15 条视频。
- 轨迹：`t = i/(N-1)`，`s = -cos(pi*t)`，`theta = s * theta_max`，相机绕锚点（世界原点平移）做绕 Y 轴微小旋转；90 帧 @30fps = 3.0s。由于 90 帧没有精确 θ=0 的整数帧（frame 45 为 +0.001° 量级），另渲染精确 0° 参考帧。
- 空洞处理：只用已有 P1 足迹覆盖 + Z-buffer，保留真实空洞；不补全、不分割、不 inpainting。诊断关键帧用洋红标出未覆盖像素；普通观看视频不叠加任何文字或水印。
- 编码：现有 imageio-ffmpeg 自带 FFmpeg 7.1，libx264、yuv420p、CRF 17、preset medium、30fps、无音轨；RGB→limited-range BT.709 YUV 转换与 `tv/bt709` 元数据同时记录。

## 文件布局

```
E:\NRK-Research-Lab\
  prototypes\freeze-motion-preview\
    b03a\config.py          参数与命名
    b03a\core.py            采样、渲染、裁切、FFmpeg 命令、探测、历史校验
    b03a\viewer.py          本地离线对照查看器生成
    b03a\run_b03a.py        完整流水线与 CSV/JSON/接触表/诊断图输出
    tests\run_checks.py     17 项自动化检查
    README.md
  outputs\b03a-freeze-motion\   私有视频/关键帧/诊断图/接触表/查看器/CSV/JSON（不提交 Git、不上传）
  outputs\b03a-freeze-motion_run1\   第一轮产物存档（内存字段为 0 的旧轮次，未覆盖）
  research\spatial\freeze-motion\
    B03A_FREEZE_MOTION_REPORT.md
    B03A_VIDEO_BENCHMARK.csv
    B03A_FRAME_METRICS.csv
    B03A_CAMERA_PARAMETERS.json
    B03A_TEST_RESULTS.json
    B03A_VISUAL_REVIEW_CHECKLIST.md
    B03A_GIT_STATUS.md
```

## 复现命令

```powershell
$env:PYTHONUTF8 = '1'
$env:PYTHONIOENCODING = 'utf-8'
& 'E:\NRK-Research-Lab\.venv\b01-depth\Scripts\python.exe' `
  'E:\NRK-Research-Lab\prototypes\freeze-motion-preview\b03a\run_b03a.py'
# 输出目录已存在时会拒绝覆盖（FileExistsError）；如需重跑请显式给新的 --out-root

& 'E:\NRK-Research-Lab\.venv\b01-depth\Scripts\python.exe' `
  'E:\NRK-Research-Lab\prototypes\freeze-motion-preview\tests\run_checks.py'
```

只跑某个子集可加 `--samples 10,19 --variants M2 --out-root <新目录>`（冒号/逗号按字符串传入，例如 `--samples "10,19"`）。

## 输出（`outputs\b03a-freeze-motion\`）

| 目录/文件 | 内容 |
|---|---|
| `videos\{sample}_{M1..M4}_{code}.mp4` | 15 条 3s H.264 视频（488–840×720） |
| `keyframes\{video}_f{00,22,45,67,89}.png` | 裁切后关键帧 |
| `uncropped_keyframes\...` | 未裁切诊断关键帧（保留全画布） |
| `diagnostics\{video}_f*_magenta.png`、`{video}_holes_strip.png` | 洋红空洞诊断 |
| `contact_sheets\{video}_contact_sheet.png`、`sample_{sample}_all_variants_contact_sheet.png` | 每视频接触表 + 每样本跨档位接触表 |
| `center_reference\{sample}_center_exact*.png`、`reference_images\{sample}.jpg` | 精确 0° 参考与原始参考图 |
| `viewer.html`、`viewer_manifest.json` | 纯本地离线对照查看器（无 CDN、无网络请求） |
| `B03A_VIDEO_BENCHMARK.csv`、`B03A_FRAME_METRICS.csv`、`B03A_CAMERA_PARAMETERS.json` | 逐视频/逐帧指标与参数快照 |
| `tests\B03A_TEST_RESULTS.{json,txt}` | 自动化测试结果 |

## 已知限制（如实记录，不在 B-03A 内修复）

- B-02.5 固定 **P1 前向 splat** 渲染器在 θ 过零（frame 44→45）存在离散实现不连续：约 2–5× 邻帧的帧间差异尖峰，在原始渲染序列中即可复现（不是编码或轨迹公式错误）。后续若升级渲染器（如真 Z-buffer splat 排序或子像素采样）需另立工单并重跑本套基准。
- 空洞/撕裂是当前单帧深度重投影的真实结果；1.05× 固定裁切仅消除边界空洞，内部空洞仍保留，未做 AI 补全或人物 matte。
- 视觉质量只能作为人工验收材料，`B03A_TEST_RESULTS.json` 的通过不等于最终画质通过。
- 首次运行（`b03a-freeze-motion_run1`）因进程峰值内存测量实现缺失导致 `process_peak_ram_mb=0.0`；该目录原样保留不覆盖，本轮 `b03a-freeze-motion` 已用 `kernel32.K32GetProcessMemoryInfo` 正确测量。
- GPU 未参与渲染（用 NumPy/Python CPU 渲染），GPU 显存字段记为 N/A 而非 0；如 `gpu_name` 记录的是本机 RTX 4060 Laptop 8GB 但 `compute_backend=cpu`。

## 与既有实验的边界

- 不修改 B-01/B-02/B-02.5/B-02.6 原始数据与输出；运行前后对 `B026_ADAPTIVE_CAMERA_REPORT.md`、`B026_PARAMETERS.json`、`B025_DEPTH_REFINEMENT_REPORT.md`、`B026_TEST_RESULTS.json`、`prototypes/adaptive-camera/b026/core.py` 做 SHA-256 守卫并写入参数 JSON。
- 所有含私人照片/视频的产物仅在 `outputs/`；研究目录只放 CSV/JSON/文档/图表，不含原始照片、视频帧序列或完整视频。
