# AG01_TECHNOLOGY_SURVEY — Live Photo 多帧空间重建前沿技术与核心问题调研

- **任务代号**：NRK Live Spatial Reconstruction / AG-01
- **调研日期**：2026-12-18
- **调研原则**：优先查阅原始论文、官方仓库与模型卡（已通过公开检索核验）；严格区分 **已验证事实（`VERIFIED` / `DOC-VERIFIED`）** 与 **物理推断/研究假设（`HYPOTHESIS`）**。

---

## 1. 手机 Live Photo 物理特性与容器规范（回答问题 1、2、5）

### 1.1 主流容器结构差异（`DOC-VERIFIED`）

| 平台/格式 | 文件组织 | 主图与视频关联元数据 | 典型视频流规格（`HYPOTHESIS` / 常见范围） |
|---|---|---|---|
| **Apple Live Photo** | 分离双文件：`.heic`/`.jpg` + `.mov` | EXIF MakerNote `ContentIdentifier` 与 QuickTime `com.apple.quicktime.content.identifier`（UUID 配对）；MOV 含定时元数据轨 `com.apple.quicktime.still-image-time` 精确标定主图时刻 | 1080p 或 ~1440p（约 1.4–2.1 MP），15–30 fps，时长 ~1.5–3.0 s（主图多位于中段）；内置 AVFoundation 实时 EIS 防抖 |
| **Android Motion Photo（现代标准 / Android 11+，Google/OPPO/vivo 等）** | 单文件拼接：`[JPEG/HEIC 主图]` + `[尾部附加 MP4]` | XMP `Camera:MotionPhoto=1`、`Camera:MotionPhotoVersion`、`Camera:MotionPhotoPresentationTimestampUs`（微秒级主图时间戳），以及 `Container:Directory` 中 `Item:Mime="video/mp4"`, `Item:Semantic="MotionPhoto"`, `Item:Length`（视频字节长度，从文件尾回推偏移 `TotalSize - Item:Length`） | 常见 1080p / 1440p / 720p H.264/HEVC，24–30 fps，时长 ~1.5–3.0 s；部分厂商对视频流施加独立 EIS 裁切与曝光策略 |
| **Android Motion Photo（旧版 MicroVideo）** | 单文件拼接：`[JPEG 主图]` + `[尾部附加 MP4]` | XMP `GCamera:MicroVideo=1`、`GCamera:MicroVideoVersion`、`GCamera:MicroVideoOffset`（尾部视频字节数）、`GCamera:MicroVideoPresentationTimestampUs` | 同上（无 `Container:Directory` 时需兼容此字段或回退 `ftyp` 签名扫描） |

> 资料来源：[Android Motion Photo Format](https://developer.android.com/media/platform/motion-photo-format)（via 检索摘要 [android.com]）、Apple Live Photo 元数据规范（`AVMetadataKey.quickTimeMetadataKeyContentIdentifier`、`com.apple.quicktime.still-image-time`）。

### 1.2 问题 1：普通手机 Live Photo 是否包含足够的真实空间视差？

**结论概要**：**不能一概而论。普通随机拍摄的 Live Photo 空间视差呈极强的长尾分布；其中相当比例仅包含纯旋转或亚像素微抖（不足以多帧重建），但手持有意/无意横移的近中景样本可提供 `1%–8%+` 的真实额外视差，足以支撑部分遮挡解除。（`HYPOTHESIS`，需 P1 20–30 张真实样本实测定标）**

一阶几何定量分析（小孔成像模型，非实测数据）：
- 设垂直于光轴的相机有效平移基线为 $B_\perp$，物体深度为 $Z$，视频水平焦距为 $f_{\text{vid}}$（1080p 广角主摄典型等效 $24\text{–}28\text{ mm}$ 下 $f_{\text{vid}} \approx 800\text{–}1000\text{ px}$），图像宽 $W = 1080\text{–}1920\text{ px}$。
- 物理平移在前景 $Z_{\text{near}}$ 与远景 $Z_{\text{far}}$ 之间产生的**真实相对视差**（占画幅宽度比例）为：
  $$p_{\text{trans}} = \frac{f_{\text{vid}}}{W} \cdot B_\perp \cdot \left(\frac{1}{Z_{\text{near}}} - \frac{1}{Z_{\text{far}}}\right)$$
- **典型情景推算**：
  1. **人像/静物近景**（$Z_{\text{near}} = 1.2\text{ m},\ Z_{\text{far}} = 6\text{ m}$，$\Delta(1/Z) \approx 0.67\text{ m}^{-1}$，$f_{\text{vid}}/W \approx 0.8$）：
     - 若手持静止/屏息微晃（$B_\perp = 0.5\text{ cm}$）：$p_{\text{trans}} \approx 0.27\%$（约 3–5 px），**低于**单帧 SHARP 已有的 1%–2% 安全空间视差，多帧几乎无几何增益且信噪比极低。
     - 若存在自然手腕平移（$B_\perp = 3\text{ cm}$）：$p_{\text{trans}} \approx 1.6\%$（约 17–30 px），已能补齐人体轮廓边缘 10–30 px 宽的遮挡解除带，有望将可信平移范围推至当前 ~2×。
     - 若拍摄前后存在随手平移/起身（$B_\perp = 8\text{–}15\text{ cm}$）：$p_{\text{trans}} \approx 4.3\%\text{–}8.0\%$（约 50–150 px），包含极丰富的真实被遮挡背景。
  2. **远景建筑/风景**（$Z_{\text{near}} = 15\text{ m},\ Z_{\text{far}} = \infty$）：即使 $B_\perp = 5\text{ cm}$，$p_{\text{trans}} \approx 0.27\%$，空间视差微弱；若出现大视差往往意味着摄影师在快步移动（伴随强烈运动模糊）。
  3. **纯原地手腕旋转**（手机绕手腕转动 $2^\circ$，相机光心平移 $B_\perp \approx 0$）：全图产生几十像素的全局光流，但 $\Delta(1/Z)$ 项贡献为 0——**所有像素的位移完全服从单一单应矩阵 $H = K R K^{-1}$，没有任何三维视差信息！**

### 1.3 问题 2：如何区分纯旋转、真实平移、EIS 防抖、主体运动与动态背景？

这是 Live 多帧重建成败的**第一道门控（Live-Gate）**，五类信号在几何与残差空间中具有可分离特征：

| 运动/扰动来源 | 几何模型特征 | 判别方法与防误判机制 |
|---|---|---|
| **1. 纯旋转（Pure Rotation）** | 任意深度 $Z$ 的静态点投影满足单应变换 $x_2 \sim K R K^{-1} x_1$，无极线视差 | **双模型竞争（GRIC / H-vs-F 比值）+ 单应残差检验**：拟合全局 RANSAC Homography 后，若高内点比例区域的双向对称传输误差与视差残差均处于噪声级（如 `< 1.0–1.5 px`），且前景/背景层残差无深度相关性，直接判为纯旋转。 |
| **2. 真实平移（Real Translation）** | 非共面静态点在去旋转对齐后，残差光流指向极点（epipole）且幅度与逆深度 $1/Z$ 呈正相关 | **去旋转极线视差 + 单目深度相关性校验**：先用单目深度（如 Depth Anything V2 Small）将像素分为近 25% 与远 25% 静态锚点；计算去单应后前景与背景沿极线方向的位移差 $\Delta d_{\text{near-far}}$。只有既服从极线约束、又具有统计显著的近远深度分层差异时，才认定存在真实三维基线。 |
| **3. 电子防抖（EIS）与果冻效应（Rolling Shutter）** | EIS 在机内对传感器裁剪并用时变单应/网格变形抵消高频抖动，导致视频相对主图产生 **5%–15% 裁切、动态焦距缩放及局部非刚性剪切** | **宽松内参位姿估计 + 非固定焦距匹配**：不能把静态主图的固定 $K_{\text{still}}$ 直接硬套给视频帧。必须在帧间匹配中允许视频与主图之间存在独立比例/裁切缩放 $s_f$（甚至薄板样条局部残差校准）；优先选择视频平稳段帧，避免高速甩动导致的果冻畸变帧。 |
| **4. 主体运动（Moving Subject）** | 人物眨眼、转头、挥手、宠物走动不服从刚体相机极线几何 | **语义分割 + 极线 Sampson 误差联合掩码**：结合前景分割（如 MODNet / BiRefNet / SAM2）与稠密光流/点轨迹的极线距离残差（参考 MegaSaM 的运动概率图思想）。即使前景本身静止，若其与背景存在相对运动，也将其视为潜在动态保护区。 |
| **5. 动态背景（Dynamic Background）** | 树叶摇曳、水面波纹、远景行人/车流，违反局部刚体与光度一致性 | **局部光流不一致性 + 多帧时间方差检验**：剔除高极线残差区域及无法被刚体位姿解释的高频闪烁区；对动态背景区域**禁止注入新高斯**，回退使用主图静态表示。 |

### 1.4 问题 5：如何解决高清主照片（12–50 MP）与低分辨率视频帧之间的差异？

主图与视频帧之间存在**五大系统性差异**（分辨率差 6–25×、视角裁切、镜头畸变/OIS 光心偏移、曝光与多帧 HDR 色调差异、时间戳偏移）：
1. **分辨率与裁切/焦距差异**：先解析主图 EXIF `f_still` 与视频分辨率，在 `t_still`（由 `still-image-time` 或 `MotionPhotoPresentationTimestampUs` 指定）邻近帧与降采样主图之间估计相似变换/单应矩阵与有效视场比 $s_f = f_{\text{vid}} / f_{\text{still}}$，再结合径向畸变估计或无畸变重标定（视频流通常已做机内畸变/EIS 矫正，主图可能保留微弱差异）。
2. **时间差与果冻**：若 `t_still` 与最近清晰视频帧存在 15–100 ms 偏差，直接将其作为主图对齐锚帧并检验二者局部光流残差；若连主图时刻都存在剧烈动态位移，降低该样本置信度。
3. **曝光、白平衡与画质鸿沟**：
   - 视频帧（YUV 4:2:0 压缩，动态范围较窄，存在块效应与轻微锐度不足）**绝不能直接覆盖替换**主图已覆盖区域的清晰像素或高斯颜色！
   - 当必须从视频帧提取被遮挡背景像素补充到 3D 空间时，必须在**重叠已见静态背景区域**上拟合每帧到主图的 **3×4 仿射色彩矩阵（Gain + Bias，或 Lab/线性 RGB 亮度色度直方图匹配）**，同时对高分辨率主图与视频帧之间的锐度差施加高频衰减/边界羽化，避免新露出区域与原背景交界处出现“色块接缝”或“贴片感”。

---

## 2. 前沿技术与开源生态调研（含论文、仓库与许可核查）

### 2.1 单帧 3DGS 与近重复/多帧视图合成基础工作

| 项目/论文 | 来源/官方链接 | 核心能力与技术路线 | 对本项目的意义与限制 | 代码 / 权重许可（`DOC-VERIFIED`） |
|---|---|---|---|---|
| **Apple SHARP** (*Sharp Monocular View Synthesis in Less Than a Second*) | [arXiv:2512.10685](https://arxiv.org/abs/2512.10685) / [apple/ml-sharp](https://github.com/apple/ml-sharp) | 单图输入 `<1s` 前馈生成度量尺度 3DGS；内部采用**双层深度解码**（主表面 + 遮挡补偿层）在 `768×768×2` 上生成 `1.18M` 高斯 | 现有手机端与桌面基线；明确工程定位为小范围“Headbox”移动，对浅景深/透明反射/大角度遮挡链会失效 | 代码：Apple Software License；权重：**AML-R（仅限非商业研究/学术）** |
| **3D Moments from Near-Duplicate Photos** (CVPR 2022) | [arXiv:2205.06255](https://arxiv.org/abs/2205.06255) / [3d-moments.github.io](https://3d-moments.github.io/) | 从一对轻微位移的近重复照片构建带场景流（Scene Flow）的特征化**分层深度图像（LDI）**，同时实现时间插帧与相机视差运镜，并对遮挡区域做上下文修复 | **与 Live Photo 高度同构的经典范式**：证明 LDI（前景层 + 遮挡背景层）是处理小基线遮挡解除最稳定、无 3DGS 浮点的表示之一 | 学术论文参考（需单独核实具体开源组件许可） |
| **3D Photo Inpainting** (CVPR 2020) | [vt-vl-lab/3d-photo-inpainting](https://github.com/vt-vl-lab/3d-photo-inpainting) | 基于上下文感知的颜色+深度 LDI 补全与网格重投影 | 揭示了单图 LDI 补洞思路，但代码与依赖非常老旧（PyTorch 1.4/CUDA 10.1） | 代码 MIT；权重/第三方依赖链复杂（`B-00` 归类 B 类，不直接引入） |

### 2.2 动态/随手视频位姿估计与 SfM（回答问题 4）

| 项目/论文 | 来源/官方链接 | 核心能力 | 实测/部署约束评估 | 代码 / 权重许可（`DOC-VERIFIED`） |
|---|---|---|---|---|
| **MegaSaM** (CVPR 2025) | [mega-sam/mega-sam](https://github.com/mega-sam/mega-sam) | 面向**日常动态单目视频**的高鲁棒相机位姿与稠密深度估计；改造 DROID-SLAM 可微 BA，融入动态运动概率掩码与单目深度先验，能处理**小基线、动态物体和未知焦距** | **技术上最贴合 Live Photo 视频前端的论文框架**；但官方管线依赖 DROID-SLAM 自定义 CUDA 扩展、UniDepth、Depth Anything ViT-L 及 RAFT，依赖链重且部分上游权重非商用 | 代码：**Apache-2.0**（DROID-SLAM 部分 BSD-3）；上游组件权重（如 Depth Anything ViT-L、UniDepth）受各自研究/NC 条款限制 |
| **VGGT** (CVPR 2025 Best Paper) | [facebookresearch/vggt](https://github.com/facebookresearch/vggt) | 1B 参数前馈 Transformer，数秒内联合预测多帧相机内外参、深度图、点云与 3D 点轨迹 | 在小基线、少纹理下几何先验远强于传统特征匹配 SfM；但 1B 模型显存大，且**假定静态世界**，对动态主体易把运动当成视差 | 代码与 `VGGT-1B-Commercial`：**VGGT License v1（允许商用但禁止军事用途，需申请权限）**；原版 `VGGT-1B` 为非商用 |
| **MapAnything** | [facebookresearch/map-anything](https://github.com/facebookresearch/map-anything) | Meta & CMU 通用前馈 3D 几何重建框架（支持标定/非标定多图联合推演） | 作为通用静态多视角几何初始化有潜力，但 Hugging Face 部分权重变体存在 `CC-BY-NC-4.0` 差异，需按具体权重卡复核 | 代码：**Apache-2.0**；权重需按具体模型卡分别核验 |
| **StreamVGGT / Pi3** | [wzzheng/StreamVGGT](https://github.com/wzzheng/StreamVGGT) / [yyfz/Pi3](https://github.com/yyfz/Pi3) | 流式/置换不变前馈 3D 重建 | 学术参考价值高，但权重均受 NC 限制 | StreamVGGT：**CC-BY-NC-SA 4.0**；Pi3：代码 BSD-3，权重 **CC-BY-NC-4.0** |
| **COLMAP / GLOMAP** | [colmap/colmap](https://github.com/colmap/colmap) / [colmap/glomap](https://github.com/colmap/glomap) | 经典增量 SfM（COLMAP）与全局 SfM（GLOMAP，已合入 COLMAP 主仓） | **痛点显著**：极小基线（`<2°` 视差）、运动模糊、动态物体和视频压缩下极易发生特征退化、焦距发散或建图失败 | **BSD-3-Clause**（代码商用完全友好） |

### 2.3 前馈式多视角 3DGS 模型（评估路线 E）

| 项目/论文 | 来源/官方链接 | 核心能力 | 实测/部署关键制约 | 代码 / 权重许可（`DOC-VERIFIED`） |
|---|---|---|---|---|
| **AnySplat** (SIGGRAPH Asia / ACM TOG) | [arXiv:2505.23716](https://arxiv.org/abs/2505.23716) / [OpenRobotLab/AnySplat](https://github.com/OpenRobotLab/AnySplat) / HF `lhjiang/anysplat` | 基于 VGGT 骨架构筑的**无位姿（Pose-free）前馈多视角 3DGS**，单次前向同时输出相机位姿、深度与经体素化合并的 3D 高斯（数秒内完成） | 1) **高显存与低分辨率限制**：全局跨视角注意力在多视图下通常需 `~11–25+ GB` VRAM（超 RTX 4060 8GB 安全线），常见评估分辨率仅 `252×448` 量级，无法保住 50MP 主图锐度；2) **假定静态场景**；3) **无法在当前手机 NPU 部署** | 代码与 HF 权重均为 **MIT**（基于商业授权 VGGT 组件，商用需核对上游传递条款） |
| **NoPoSplat** (ICLR 2025 Oral) | [cvg/NoPoSplat](https://github.com/cvg/NoPoSplat) / HF `botaoye/NoPoSplat` | **无位姿**稀疏视角前馈 3DGS，将首帧设为规范坐标系避免全局对齐误差 | 专为少量静态视角（如 2–3 帧宽基线场景）训练，对强动态主体与 50MP 超高分辨率保真能力不足；基于 MASt3R 组件 | 代码与 HF 权重：**MIT**（MASt3R 上游依赖许可需单独复核） |
| **DepthSplat** (CVPR 2025) | [cvg/depthsplat](https://github.com/cvg/depthsplat) / HF `haofeixu/depthsplat` | 将多视角深度代价体与 3DGS 连接的前馈模型（12 视角约 0.6 s） | **强依赖已知相机位姿（Posed inputs）**，在小基线 Live 图上位姿本身就是未知难题；假定静态场景 | 代码与 HF 权重（如 Small RealEstate10K）：**MIT**（依赖 UniMatch / Depth Anything V2） |
| **InstantSplat** | NVIDIA/CVPR 相关工作 | 基于 MASt3R 稠密点云 + Gaussian Bundle Adjustment（GauBA）的少视角优化重建 | 推理阶段需反向传播联合优化，显存峰值高（超过 8 GB 风险大），且同样受 MASt3R 商业许可与静态假设约束 | 需逐一核实仓库与 MASt3R 权重条款 |

### 2.4 光流、点追踪、分割、补全与可微 3DGS 基础设施

| 模块类别 | 候选项目 | 许可（`DOC-VERIFIED`） | 商用合规性与工程价值评估 |
|---|---|---|---|
| **光流估计** | **SEA-RAFT**（`princeton-vl/SEA-RAFT`） | **BSD-3-Clause**（核心代码与权重；demo 数据集除外） | 商用友好、高精度、含不确定性估计（可用于识别遮挡与低置信匹配），RTX 4060 8GB 轻量可跑 |
| **光流 / 立体匹配** | **UniMatch**（`autonomousvision/unimatch`） | **MIT** | 商用友好，统一光流与深度匹配框架 |
| **稠密点追踪** | **CoTracker3**（`facebookresearch/co-tracker`） | **CC-BY-NC 4.0** | **非商用限制**，仅可作研究参考，不进入商业链路 |
| **图像/视频深度** | **Depth Anything V2 Small** / **Video-Depth-Anything Small** | **Apache-2.0**（仅 Small；Base/Large 为 CC-BY-NC-4.0） | 已有 B-01 实测证据（31–50ms，260MB VRAM），商业安全且可作为端侧/PC 基础深度引擎 |
| **主体抠图与分割** | **MODNet** / **BiRefNet** / **SAM2** | MODNet：**Apache-2.0**；BiRefNet：**MIT**（README 声明可商用）；SAM2：**Apache-2.0** | 用于保护人物主体不被多帧错误重影覆盖；人像首选 MODNet，通用高质量选 BiRefNet |
| **图像 / 视频补全** | **LaMa** / **ProPainter** | LaMa：**Apache-2.0**；ProPainter：**S-Lab License 1.0（非商用）** | 若某遮挡区域在整段 Live 视频中**依然完全不可见**（例如拍摄者完全原地未动），只能由 `LaMa` 等单帧补全兜底或保持安全视差边界；`ProPainter` 因非商用许可不采用 |
| **3DGS 训练与跨平台引擎** | **gsplat**（`nerfstudio-project/gsplat`）/ **Brush**（`ArthurBrussee/brush`） | **Apache-2.0**（避开了 Inria 原版 3DGS 的非商用研究许可！） | `gsplat` 用于 PC 端局部轻量高斯微调；`Brush` 证明 WebGPU 跨平台（含 Android）渲染与优化在技术上可行，但端侧训练耗电/耗时仍高 |
| **动态 3DGS** | **Shape of Motion**（`vye16/shape-of-motion`）/ **MonST3R** | Shape of Motion：**MIT**（外部先验需另审）；MonST3R：基于 DUSt3R（**非商用研究限**） | 对 1.5s Live Photo 进行完整 4D 动态高斯优化（耗时数分钟且需大量视角变化）与本项目“高质量交互式空间照片”目标不匹配，性价比过低 |

---

## 3. 核心算法问题（问题 3、4、6、7、8）的技术解法综合

### 3.1 问题 3：如何从 Live 视频中选择具有空间重建价值的关键帧？
不应把全部 45–90 帧视频喂给重建器，应通过四级漏斗筛选 **3–5 个关键帧**：
1. **主图锚帧锁定**：定位 `t_still` 对应视频帧 $I_{\text{vid},0}$ 作为几何桥梁。
2. **清晰度过滤**：计算拉普拉斯方差（`Laplacian Variance`）或梯度能量（`Tenengrad`）与曝光一致性，剔除运动模糊帧和剧烈过/欠曝帧（阈值相对 $I_{\text{vid},0}$ 自适应设定，如锐度不低于锚帧的 70%）。
3. **有效三维视差评分（去旋转后）**：对候选帧 $I_t$ 与 $I_{\text{vid},0}$ 拟合鲁棒单应 $H$，统计去旋转后的**静态背景极线视差分数**（参考 `C04A` 指标思想：仅基于静态区域近远层分离度），淘汰与 $I_{\text{vid},0}$ 几乎重合的冗余帧及纯旋转帧。
4. **遮挡解除增益最大化（贪心覆盖选择）**：优先选取位于主图左右两侧（或最大有效正交基线方向）且**动态主体异常残差最低**、能共同最大化覆盖主图前景边缘潜在遮挡区的 `3–5` 帧（例如：左极限清晰帧、右极限清晰帧、1–2 个中间过渡帧）。

### 3.2 问题 4：如何估计帧间摄影机位姿和相对尺度？
面对小基线、EIS 裁切与动态物体，单一 COLMAP 必然脆断，应采用**混合几何定位管线**：
1. **粗动态掩码 + 特征/光流跟踪**：先对关键帧计算 `Depth Anything V2 Small` 相对深度及可选前景掩码；利用 `OpenCV` / `SEA-RAFT`（BSD-3）提取跨帧稠密对应，并通过单应 + 极线 RANSAC 剔除动态点。
2. **旋转/平移解耦与双分支位姿求解**：
   - **轻量商业可行路径**：使用双向 Essential/Fundamental 矩阵初始化 + 带动态权重剔除的局部光度/几何 Bundle Adjustment（允许视频帧内参缩放比例 $s_f$ 独立优化，类似 MegaSaM 的可微 BA 思路，但仅用 Apache-2.0/BSD 组件实现）。
   - **高精度研究对照路径**：在 PC 上可选 `VGGT-1B-Commercial` / `MapAnything` 对静态屏蔽后的关键帧进行前馈位姿初始化，再用静态特征点做 BA 精化。
3. **与 SHARP 度量坐标系的相对尺度对齐（关键！）**：
   - 单目视频 SfM/BA 的平移向量只有**未知尺度 $\lambda$**，而 SHARP 输出的 PLY 具有绝对度量尺度（尽管其自身有估算误差）。
   - **对齐方法**：将 SHARP 主图高斯渲染出中心视角深度图 $D_{\text{sharp}}$；将视频关键帧三角化出的静态稀疏三维点（或对齐后的相对深度）反投影并与 $D_{\text{sharp}}$ 在**共同可见的静态背景区域**做鲁棒 **Sim(3) / 1D 尺度+偏移 RANSAC 回归**，直接求得视频相机位姿在 SHARP 世界坐标系下的精确外参 $\{R_k, \mathbf{t}_k\}$ 与视频内参 $K_{\text{vid}}$。

### 3.3 问题 6：如何向已有 SHARP 高斯空间模型补充原始视角不可见的背景信息？
相比重新优化整个 118 万高斯点云，**“冻结主图前景 + 局部新露出背景注入 + 轻量边界微调”** 是保留主图画质并扩展视角的最稳妥方式：
1. **可见性与遮挡解除区检测**：在估计出的视频关键帧位姿 $\{R_k, \mathbf{t}_k\}$ 下，使用 `gsplat`（Apache-2.0）将现有 SHARP PLY 光栅化渲染为颜色图 $\hat{I}_k$、累计不透明度（alpha）图 $\hat{A}_k$ 与期望深度图 $\hat{D}_k$。
2. **定位真实被遮挡的新背景像素**：视频关键帧 $I_k$ 中满足以下全部条件的像素集 $\Omega_{\text{new},k}$，即为原始主视角不可见、但真实存在于视频中的背景：
   - **高斯空洞/低覆盖条件**：$\hat{A}_k(p) < \tau_\alpha$（如 `0.6`，说明主图高斯在该新视角下出现了空洞或严重稀疏拉伸）；
   - **非前景边界撕裂条件**：排除主图前景的高斯扩张拖尾；
   - **静态几何一致条件**：在相邻关键帧间满足极线约束且不在动态主体掩码内。
3. **背景像素反投影与颜色对齐**：
   - 将 $I_k$ 经由在静态共同可见背景上拟合好的仿射色彩矩阵映射到主图色调空间；
   - 其深度 $Z_{\text{new}}(p)$ 不直接信任未经对齐的独立深度，而是**将视频帧深度锚定到 $\Omega_{\text{new},k}$ 周围已存在的 SHARP 静态背景深度边界上**（Poisson / 置信度加权融合），防止背景漂浮在前景之前；
   - 将 $\Omega_{\text{new},k}$ 反投影生成适量各向异性小尺度背景高斯（如控制总新增点数 $\le 15\%\text{–}25\%$，使总量保持在 `~1.3M–1.45M` 以内，确保 SuperSplat 查看器流畅渲染）。
4. **（可选）局部约束微调**：在 `gsplat` 中以主图 + 3–5 个关键帧为监督，**冻结主图前景高斯的全部参数**，仅允许新增背景高斯及主图高空洞边界附近极少部分背景高斯做 50–150 步极轻量优化，消除硬拼接缝并抑制浮点。

### 3.4 问题 7：如何避免多帧融合产生人物重影、重复几何和错误遮挡？
建立四重物理防线（缺一不可）：
1. **主图主体绝对锁定（Subject Lock）**：用 `MODNet`/`BiRefNet` 提取主图前景 matte 並膨胀 3–5 px 保护边界；凡投影落入主图前景语义区域的主图高斯在多帧融合阶段**只读不改**，彻底杜绝人物眨眼、头发飘动导致的面部重影与边缘模糊。
2. **动态像素黑名单（Dynamic Blacklist）**：任何视频帧像素若满足“语义前景掩码”或“去旋转极线残差 $> \tau_{\text{epi}}$”或“与主图静态渲染在已见区颜色偏差过大”，即刻屏蔽，绝不参与高斯生成或光度损失。
3. **深度序阻断（Depth Ordering Guard）**：任何新注入的背景高斯，其世界深度必须严格位于最近邻前景高斯之后（$Z_{\text{new}} > Z_{\text{fg}} + \delta_{\text{margin}}$）；禁止在前景与相机之间生成低置信漂浮高斯（彻底防“错误遮挡”）。
4. **共面体素去重（Voxel/Alpha Deduplication）**：多张视频关键帧可能共同看到同一块被遮挡背景。必须只保留**视角最正、清晰度最高**的那一帧像素来生成高斯（或按体素网格合并，参考 `AnySplat` 体素化思想与 `C04A` 点数约束），避免同一面墙生成 5 层重复高斯导致渲染闪烁和体积膨胀。

### 3.5 问题 8：如何判断某张 Live Photo 不适合多帧重建，并自动降级至单帧方案？
设计确定性的四级降级门控输出状态 `recommended_mode ∈ {single_frame, live_enhanced, uncertain}`：
- **条件 G1（容器/帧数不达标）**：无视频流、时间戳损坏、或清晰可用帧 $< 3$ 帧 → **`single_frame`**。
- **条件 G2（零有效基线 / 纯旋转）**：去除动态前景后，全局单应内点率 $> 90\%$ 且远近层真实极线视差中位数 $< 0.8\%$（阈值待 P1 实测标定） → **`single_frame`**（无新遮挡信息可挖，强制多帧只会引入视频噪点与EIS变形）。
- **条件 G3（动态污染或定位不可信）**：有效静态区域占比 $< 45\%$、或重投影误差不收敛、或 Sim(3) 尺度拟合内点率过低 → **`single_frame`**（或标注 `uncertain` 提示风险）。
- **条件 G4（融合后客观回退检查 / Post-Fusion QA）**：即使通过前三级，融合后在主视角及微偏视角渲染若出现主体边缘梯度下降、色差超标或新增黑洞/浮点，**自动丢弃多帧增量，静默回退到原始单帧 SHARP 模型**，保证“最坏情况下不比单帧差”。
