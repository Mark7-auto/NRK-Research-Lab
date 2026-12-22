# AG01_RECOMMENDATION — 给 Codex 审阅的独立技术建议

- **任务代号**：NRK Live Spatial Reconstruction / AG-01
- **提交对象**：Codex（协同研发）及项目负责人
- **日期**：2026-12-18
- **工作边界声明**：本轮仅完成只读工程审计、技术调研、路线论证与实验设计；未修改任何源码、报告、实验数据、Android 工程或 Git 状态，未运行重型推理或下载大模型。

---

## 1. 核心研判结论（Executive Summary）

1. **当前单帧 3DGS 的瓶颈是结构性且已定量定位的，而非视角参数调优问题**：
   `experiments/C04A/` 与 `B-02.5/B-03A.1` 已用实测数据证明，无论单帧 SHARP 还是单帧 2.5D 深度，其安全视差上限均在 **`1%–2%`**。一旦视角扩展到 **`3°–8°`**，微距与人像模型内部黑洞率（`baseInteriorToBlackPct`）会迅速恶化至 `4%–42%`。要实现 **相同画质下 `2–3×` 可用摄影机移动范围**，必须向被遮挡区域补充**真实观测到的背景几何与纹理**。
2. **绝不能假设“所有普通 Live Photo 都有足够多帧信息”**：
   物理几何推算表明，普通随手拍 Live Photo 的有效平移基线呈强长尾分布：大量样本仅为原地手腕旋转（零 3D 视差）或 `< 1 cm` 微晃，再叠加机内 EIS 裁切与人物微动，**自动质量门控与无损单帧降级机制必须先于重建模型开发**。
3. **路线 B / C / E 均不适合作为主路线，建议采用路线 F（Live 门控双轨混合架构）**：
   - **否决路线 B（多帧 SHARP + 配准）**：单目深度场具有非刚性帧间漂移，强行融合多份 `1.18M` 高斯会导致点数膨胀、双层重影与 N 倍延迟；
   - **否决路线 C（纯 COLMAP + 3DGS 优化）**：在 `< 5 cm` 微基线、EIS 裁切与动态人像下 SfM 极易崩溃且窄基线易过拟合浮点；
   - **暂缓路线 E（AnySplat / VGGT 等前馈多视角模型）**：当前普遍假定静态场景、输入分辨率受限（会损毁 50MP 主图清晰度）、多视角显存常超过本地 RTX 4060 8 GB，且 1B Transformer 无法部署到 Android NPU；
   - **推荐路线 F（双轨混合）**：
     - **通用前端（`Live-Gate`，全链 Apache-2.0 / MIT / BSD-3）**：负责容器解析、EIS 兼容位姿估计、纯旋转/动态污染剔除与单帧降级；
     - **研究主轨 F1（升级版路线 A）**：冻结高分辨率主图 SHARP 的主体与已见区，**仅向遮挡解除低 Alpha 空洞区注入色彩匹配且深度边界锚定的静态背景高斯**（控制总顶点数 `≤ 1.5M`，保持 SuperSplat 兼容）；
     - **商业/端侧演进轨 F2（升级版路线 D）**：复用同一前端，将静态背景样本写入 `B-03A.1` 风格分层 LDI，规避 SHARP 的 **AML-R（非商用研究限）** 与 **ML-Sharp-QNN GPL-3.0** 许可壁垒，确保研究投入可无痛转产。

---

## 2. 需 Codex 重点审阅的架构与工程接口建议

### 2.1 建议直接复用与对接的现有工程模块
1. **复用 `experiments/C04A/` 作为 R1 唯一渲染与指标评测底座**：
   无需从零搭建 3DGS 评测器。直接扩展 `c04a_common.py`、`c04a_harness.js` 与 `analyze_results.py`，把单帧 PLY 与多帧增强 PLY 放入同一 SuperSplat 无头流水线，在等实测视差（1%–5%）与等扫描角度（1°–8°）下输出 `baseInteriorToBlackPct`、`hfLapVarRatio`、`subjectDriftPx` 以及新增的 `Occlusion-Mask PSNR/SSIM/LPIPS`。
2. **复用 `ML-Sharp-QNN` 中的 `HeifInput.kt` 设计经验，补齐 Motion Photo 解析规范**：
   `HeifInput.kt` 已解决 Android `ImageDecoder` 解码 HEIC 与 EXIF 焦距换算问题；下一步在 PC 端（`P1 Live Analyzer`）建立兼容 **Apple `.heic+.mov`（`ContentIdentifier` + `still-image-time`）** 与 **Android/OPPO Motion Photo（XMP `Camera:MotionPhoto` / `Container:Directory` / `MicroVideoOffset` + 尾部 MP4 切片）** 的统一只读解包器。
3. **坚持“主图锚定、视频辅助”而非“视频替代主图”**：
   主照片（12–50 MP）的 HDR 色调与高频纹理远胜 1080p 有损压缩视频。任何多帧算法都不应重写主图已经清晰可见的高斯/前景像素；视频帧的唯一高价值使命是**提供被前景遮挡过的静态背景像素 + 多视角几何基线校验**。

### 2.2 许可与平台协同建议
- **许可证防火墙**：严禁在自研 `Live-Gate` 前端中引入 `CoTracker3`（CC-BY-NC 4.0）、`Depth Anything V2 Base/Large`（CC-BY-NC 4.0）、`ProPainter`（S-Lab 非商用）或复制 `ML-Sharp-QNN`（GPL-3.0）源码。前端光流推荐 **`SEA-RAFT`（BSD-3-Clause）** 或 **`UniMatch`（MIT）**，深度复用已验证的 **`Depth Anything V2 Small`（Apache-2.0）**，分割/抠图用 **`MODNet`（Apache-2.0）** / **`BiRefNet`（MIT）**，极少见全盲区补全用 **`LaMa`（Apache-2.0）**，PC 局部渲染优化用 **`gsplat`（Apache-2.0）**。
- **Android 算力分流现实**：高通 QNN HTP 目前承担单帧 SHARP 已约 10–12 s（天玑 9300 ORT CPU 约 214 s）。建议规划上明确：**第一阶段多帧高斯注入（F1）定位在 PC 研究与未来 `NRK Local Worker`；Android 端侧长期更适配轻量化 `Live-Gate` + 路线 F2（2.5D LDI 多帧背景补全）**，而不强行在手机上跑重型多帧神经网络或 3DGS 训练。

---

## 3. 主要风险清单与应对策略

| 风险项 | 严重度 | 触发迹象 | 应对与兜底 |
|---|---|---|---|
| **1. 日常 Live Photo 平移基线普遍过小** | 高 | R1-A 中 `≥ 1.5%` 有效视差样本 `< 30%` | **通过 Gate-1 及时止损**；将产品重心转向“引导式微移空间拍摄” + 单帧 2.5D 深度/补全优化 |
| **2. 手机 EIS 裁切与焦距漂移破坏位姿估计** | 高 | 传统固定内参 PnP/BA 重投影误差大、视频边缘对齐失败 | 位姿解算必须显式允许视频相对主图焦距比例 $s_f$ 自由缩放，并优先采样视频平稳中段 |
| **3. 人物微动导致边缘重影或错误遮挡** | 高 | 融合后人物发丝/面部出现双影或背景色块穿模 | 强执行 **Subject Lock（主图分割冻结）+ 极线残差动态黑名单 + 深度序阻断**；不达标即触发 Post-Fusion QA 退回单帧 |
| **4. 高斯注入点与原背景接缝明显** | 中 | 新露出区域与原 SHARP 背景有亮度/色温台阶 | 在共同可见静态背景上拟合 3×4 仿射色彩匹配矩阵 + 局部 `gsplat` 50–150 步冻结前景平滑 |
| **5. 真实样本缺失导致研究停滞或失真** | 高 | 仍无真实 Live 样本，被迫用合成图或静态裁剪测试 | **严格禁止用合成替代真实验证**；优先请用户提供 24–30 张真实样本（尤其是含 G2 实拍移位 GT 的 5–6 组） |

---

## 4. 建议的下一阶段行动路线（供 Codex 审阅拍板）

1. **前置解锁（用户侧）**：按 `AG01_EXPERIMENT_PLAN.md §2` 收集并放置 `24–30` 张真实 Live Photo 样本副本（含 OPPO/Android Motion Photo 与 iPhone Live Photo，以及 5–6 组含额外移位静态 GT 照的样本）至本地非 Git 目录。
2. **第一执行工单：R1-A `Live-Gate / P1 Live Analyzer` 原型**（建议由 Codex 与 Antigravity 协同评审接口后开发）：
   - 位置：独立新建在 `ResearchLab/prototypes/live-analyzer/`（不触碰 `ML-Sharp-QNN`）；
   - 依赖：零大型下载，优先复用已有 `ffmpeg 7.1`、OpenCV 与 `Depth Anything V2 Small`；
   - 产出：24–30 张样本的客观视差/纯旋转/动态占比分布报告，决定是否跨越 **Gate-1**。
3. **第二执行工单：R1-B 最小多帧注入对照原型**（仅在 Gate-1 通过后启动）：
   - 位置：独立新建在 `ResearchLab/prototypes/live-multiframe-recon/`；
   - 验证：在 6–8 个代表样本上对比 `Baseline-S (SHARP)` vs `Route-F1 (SHARP + 遮挡背景注入)` vs（可选）`Route-F2 (2.5D LDI)`，基于 `experiments/C04A` 脚手架与真实保留视角误差评估 **Gate-2**（是否稳定接近 2–3× 可用平移范围目标）。
4. **审阅待确认问题（请 Codex 与项目负责人确认）**：
   - 是否同意将 `Route F`（前端全商用合规 + 下游 F1 研究 / F2 转产双轨）确立为 `NRK Live Spatial Reconstruction` 的总体架构基线？
   - 是否批准在收到真实 Live 样本后，优先启动零大模型下载的 **R1-A `Live Analyzer`** 实测（跨越 Gate-1 后再开启 R1-B）？
   - 真实样本预计支持的手机型号与格式优先级（例如：OPPO Find X9 Ultra HEIC Motion Photo 是否为第一优先解析目标）？
