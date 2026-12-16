# Freeze Motion 定格运镜技术调研与三条路线对比

- 任务编号：NRK Research Lab / B-00
- 审计日期：2026-12-16
- 文档状态：调研完成（仅文档、公开资料与只读环境核验；本轮未安装依赖、未下载模型、未运行算法）
- 证据标签：`DOC-VERIFIED`（官方文档/许可证已查阅并记录链接）、`HYPOTHESIS`（合理推断，待 B-01 实测）、`UNKNOWN`（未能确认）
- 配套文档：
  - `FREEZE_MOTION_LICENSE_MATRIX.md`
  - `FREEZE_MOTION_ARCHITECTURE.md`
  - `FREEZE_MOTION_BENCHMARK_PLAN.md`
  - `FREEZE_MOTION_B01_PROPOSAL.md`

> 说明：vivo S70「闪光定格 Live」仅作为产品体验参考，本文不假设 vivo 使用了任何特定的 3DGS 或 2.5D 算法，也不对其实现做推断。

## 0. 结论摘要（对应 B-00 验收十问）

1. **目前最值得优先实现的单帧 2.5D 路线**：自研「深度 + 主体 matte 分层 + 深度网格/LDI 视差重投影 + 小角度虚拟摄影机 + 遮挡处理 + 视频编码」管线。深度估计使用 Depth Anything V2 Small；主体分割作为独立可选模块（人像优先 MODNet，通用前景备选 BiRefNet）；先做 ±1°、±2°、±4° 小角度水平环绕，不追求 360°、不强制输出可编辑 3D 资产。3D Photo Inpainting 可作为遮挡补全的研究参考，而非首期依赖。
2. **最适合 NRK 当前条件的深度模型**：`depth-anything/Depth-Anything-V2-Small-hf`（Apache-2.0，24,785,089 参数，HF 存储占用 99,173,660 B，官方 README 明确 Small 为 Apache-2.0）。备选：ZoeDepth（代码 MIT、HF 权重 MIT）与 MiDaS DPT-Hybrid（代码 MIT、HF 权重 Apache-2.0）。Base/Large/Giant 权重为 CC-BY-NC-4.0，不进入产品候选。
3. **是否需要独立人物分割**：需要。仅靠单目深度无法稳定分离头发、眼镜、手持物与背景；建议把主体 matte 作为独立模块，首期人像场景推荐 MODNet（代码与模型 README 明确 Apache-2.0），通用前景可用 BiRefNet（代码 MIT、HF 权重 MIT，README 声明 released weights 可商用并须遵守 MIT）。SAM/SAM2 适合作为交互式通用分割备选，但不是首期最小依赖。
4. **深度边缘与遮挡空洞如何处理**：深度边缘用 RGB 引导的联合双边/导向滤波和 matte-aware 边缘对齐；遮挡空洞采用分层遮挡感知重投影（前景层/背景层、必要时 LDI 多层）检测，在 B-01/B-02 先以 ±1°–2° 小角度控制新露出区域，后续再用 Live 多帧背景或轻量图像补全处理。空洞必须显式检测并记录，不允许静默拉伸边缘像素。
5. **哪些组件有明确的产品开发授权**：Depth Anything V2 Small（Apache-2.0）、MiDaS DPT-Hybrid（HF 权重 Apache-2.0、代码 MIT）、ZoeDepth（MIT）、MODNet（Apache-2.0，含模型/示例）、BiRefNet（MIT）、SAM/SAM2（代码与 HF 权重均 Apache-2.0）、ONNX Runtime（MIT）、OpenCV（Apache-2.0）、SuperSplat Viewer（MIT）、Spark（MIT）可在遵守各自许可的前提下进入产品技术评估。3D Photo Inpainting 代码声明 MIT，但权重与第三方依赖链需补证（B 类）。Marigold 权重为 OpenRAIL++（用途限制）且依赖 diffusion 基座（B 类，需核实）。3D Ken Burns 为 CC BY-NC-SA 4.0（C 类，仅研究）。DepthFlow 为 AGPL-3.0（D 类，不建议嵌入产品）。SHARP/ML-Sharp-QNN 为 AML-R 研究限制/GPL-3.0 移植代码（C 类，仅研究基线，不进入 Freeze Motion 产品候选）。完整逐项依据见许可证矩阵。
6. **是否存在可替代 SHARP 的单帧 Gaussian 模型**：目前找到的研究候选是 Flash3D（MIT 代码，单图前馈 3DGS，权重与依赖许可未完全核实）与 LGM（MIT 代码、HF `ashawkey/LGM` 权重 MIT；但 README 说明完整推理约需 10 GB GPU 显存，超过 RTX 4060 Laptop 8 GB，且依赖 MVDream/ImageDream 等需逐项核实）。没有找到同时满足「单图、明确产品授权、8 GB 显存可运行、输出格式可复用」的成熟 3DGS 方案。SHARP 权重受 AML-R 非商业研究限制，不进入产品候选。Brush、gsplat 是多视角训练/渲染引擎，不是单帧预测模型，不能直接替代。
7. **RTX 4060 Laptop 8GB 是否值得作为首个实验平台**：值得，但仅针对路线 A（及 B 的小规模探索性验证）。本机实测环境为 RTX 4060 Laptop 8 GB（8188 MiB，检查时空闲 7035 MiB）、CUDA 驱动支持、已有 torch 2.8.0+cu128；Depth Anything V2 Small 权重约 0.1 GB，推理显存预计远低于 8 GB（`HYPOTHESIS`，B-01 实测确认）。Flash3D/LGM 在 8 GB 上的可行性尚未验证，LGM 官方说明 10 GB 显存为明显不利证据。
8. **哪些技术未来可以迁移到 Android**：Depth Anything V2 Small 可经 ONNX/TFLite/QNN 等路径部署（具体后端需后续实测）；matte 模型可转 ONNX；深度网格/LDI 重投影与虚拟相机轨迹是纯数学/渲染逻辑，可用 Vulkan/OpenGL ES/WebGL2/WebGPU 实现；视频编码可用平台硬编或 FFmpeg。所有推理与渲染应本地离线完成。本轮不启动 Android 移植。
9. **哪些模块可复用于 NRK 其他修图功能**：深度图（人像背景虚化、景深、重新打光、3D 照片）；主体/头发 matte（抠图、背景替换、分层修图）；深度边缘与遮挡处理（图层合成、局部编辑）；虚拟相机轨迹（照片电影、回忆视频）；基准/指标模块（跨模型质量评估）；预览与编码模块（SuperSplat/Spark 用于 3DGS，通用帧序列→MP4）。
10. **B-01 最小原型如何实施**：在批准后建立独立虚拟环境，仅实现「单张 JPEG/PNG → Depth Anything V2 Small 深度估计 → 16-bit 深度 PNG/npy + 可视化 + JSON 指标」的最小命令行原型，输出目录独立、不得改既有 ML-SHARP 或正式项目；验收以 3–6 张图的可重复运行、输出形状/有限值/深度层次可解释性、耗时与峰值显存记录为准；通过后再进入分层渲染原型。详细方案见 `FREEZE_MOTION_B01_PROPOSAL.md`。

## 1. 目标、边界与产品要求

### 1.1 产品体验目标（用户输入）

- 输入：单张普通照片（JPEG/PNG）或 Live 图关键帧。
- 输出：3 秒、720p、30 FPS、90 帧的定格运镜短视频；人物姿态保持稳定，虚拟摄影机围绕主体做小幅水平环绕运动。
- 第一版参考目标：保留原始画幅；水平环绕 ±1°、±2°、±4° 三档实验；MP4 输出；本地离线处理。
- 不要求 360° 重建；不强制输出可编辑 3D 资产；优先本地计算与低运营成本。

### 1.2 B-00 边界（不得越界）

- 仅调研与文档交付；不编写算法原型、不安装依赖、不下载模型权重、不克隆大型第三方仓库、不启动公网服务。
- 不修改 NRK 正式 Android/Web 项目、FilmStage、现有 ML-SHARP 工程或模型/权重/实验产物。
- 不重新运行、量化、编译或转换 SHARP/QNN 权重。
- 不删除或覆盖历史实验数据；不执行 git reset/clean；不自动推送远端。
- 只读检查了开发环境（见第 7 节），并读取了公开官方资料。

### 1.3 关键约束

- 质量优先于「看起来能转」：脸部、头发、眼镜、饰品、手部、遮挡关系是硬指标。
- 所有模型和代码必须把「代码许可证」与「模型权重许可证」分开审计；授权无法确认时标 `UNKNOWN`，不能进入正式集成候选。
- 单帧 2.5D 是本轮首要方向；Live 多帧只做可行性分析；Android 移植不在本轮。

## 2. 三条路线总览

| 维度 | 路线 A：单帧 2.5D | 路线 B：单帧 3DGS | 路线 C：Live 多帧补强 |
|---|---|---|---|
| 输入 | 单张 RGB 图（可选 Live 关键帧） | 单张 RGB 图 | 普通 Live 视频/连拍帧 + 关键帧 |
| 核心产物 | 深度图/分层 matte/深度网格或 LDI/视差视频 | 高斯点云（PLY/splat）→ 渲染视频 | 更稳的深度/背景几何/遮挡区域 |
| 单帧可行性 | 高 | 取决于候选模型；SHARP 受许可限制 | 需关键帧+多帧，不可替代单帧 |
| 360° 支持 | 不适合（本任务不需要） | 理论上较强，但单图预测质量与训练域受限 | 不直接支持 |
| 8 GB VRAM | 友好（通常 1–4 GB 级别，需实测） | Flash3D/LGM 未证实；LGM 官方约 10 GB | 适合做辅助 |
| 遮挡/背景问题 | 分层重投影 + 补全/小角度策略可控 | 模型直接预测高斯，难以控制背景与空洞 | 用多帧提供真实背景样本 |
| 时序稳定 | 静态层 + 平滑相机轨迹，较易控制 | 单图静态模型输出稳定，但视角变化易暴露伪影 | 需要处理运动/曝光/防抖 |
| 可迁移 Android | 高（深度模型 + 2D/2.5D 渲染） | 高但受模型规模/算子限制 | 中（需要 Live 解码及对齐） |
| 产品许可风险 | 低（选 Apache-2.0/MIT 组件） | 中高（候选权重/依赖许可待核；SHARP AML-R） | 中低（依赖上述组件） |
| 本阶段建议 | **优先（B-01 起）** | 研究储备，等 A 路线基线稳定后再评估 Flash3D | 仅可行性研究，后续用于背景恢复/一致性校验 |

### 2.1 为什么路线 A 最值得先做

- 任务只要求 3 秒、±1°–±4° 的小幅水平环绕，不要求转到大角度或 360°；2.5D 视差在该角度范围内可以产生真实的空间层次感，同时把可控性保留在 NRK 手里。
- 不存在满足「单图 + 清晰产品授权 + 8 GB 可用 + 可直接复用高光/边缘处理」的成熟 3DGS 候选；SHARP 的权重许可限制使其只能作为研究基线。
- 2.5D 的深度、matte、边缘、空洞、相机轨迹、编码各环节可以分别测试、替换、记录指标；更容易定位人物变形、头发破碎、背景拉伸等问题。
- 同一套深度/matte 结果直接复用到 NRK 其他人像修图/抠图功能，投入复用率高。

### 2.2 路线 A 是否能够独立实现自然的小幅定格环绕运镜

结论：**可以，但必须把遮挡/新露出区域的语义与边缘处理作为一等公民，而不是只做「深度图 + 平面网格变形」。**

- 仅有深度图直接向后投影，会把前景边缘拉伸成「橡皮膜」，在头发、手臂、眼镜、前景物体边缘最明显；必须使用 RGB 引导深度边缘修正和主体 matte 把前景层独立出来。
- 仅做「背景平面平移 + 前景平面平移」可以形成视差，但画面容易像剪贴画；深度网格（depth mesh）或 LDI 用连续深度网格可减少分层感。
- 小幅水平环绕时，背景新露出区域主要出现在主体边缘（左右侧）与画面边缘；只要角度小、背景层有合理延展或来自 Live 的额外像素，空洞面积可控。
- 主要失败模式：深度估计错误导致前后关系反转；matte 漏掉半透明发丝/眼镜；前景与背景深度不连续产生拉伸或黑边；相机轨迹不平滑造成闪烁；补全区域在时间上闪动。
- 因为这些失败模式与「强虚化背景、人物特写、闪光照」强相关，B-01/B-02 必须把这类样本作为首要测试集。

## 3. 路线 A：单帧 2.5D 具体技术方案

### 3.1 推荐流水线

1. **输入规范化**：读取 JPEG/PNG；处理 EXIF 方向；尽量保留原始画幅；记录相机焦距/尺寸（若不可靠则估计或归一化）。
2. **单目深度估计**：输出相对逆深度（disparity-like）或深度；归一化到统一范围；记录模型版本与哈希。
3. **主体 matte / 分割**：生成二值/软 alpha matte；人像任务建议使用人像 matting 模型；对非人主体使用通用显著前景模型。
4. **深度后处理与边缘对齐**：深度上采样到原图；使用 guided filter / joint bilateral 等 RGB 引导滤波做边缘对齐；在 matte 边界做 trimap 约束，防止前景/背景互相污染。
5. **分层与几何构建**：生成 foreground layer、background layer 与（可选）中间层；把背景深度转为带纹理的深度网格（depth mesh）或 LDI；存储遮挡图/可见性信息。
6. **虚拟摄影机轨迹**：围绕主体中心做水平小角度绕行（±1°、±2°、±4° 三档），使用平滑缓入缓出；每帧输出内参（焦距、主点）与外参；避免俯仰/滚转漂移。
7. **重投影/渲染**：将背景层按深度网格向后投影，前景层按 matte 单独渲染；按深度排序合成；检测新露出区域（空洞）。
8. **遮挡处理**：小角度阶段允许有限拉伸/边缘延展，但必须显式检测空洞；后续可由 Live 多帧或轻量 inpainting 填充；禁止在未告知情况下使用低质量全图补全。
9. **时序稳定**：静态层一次生成、所有帧共享；相机轨迹连续；避免逐帧重新估计深度；对合成帧做闪烁检查。
10. **编码输出**：720p、30 FPS、3 秒、H.264 MP4；保留原始画幅（可按目标比例填充/裁切，但需记录策略）。

### 3.2 深度模型选择

**首选：Depth Anything V2 Small**

- 官方仓库 `DepthAnything/Depth-Anything-V2`（Apache-2.0，最新核实 commit `a561b849ebae`，2026-03-24）。
- README LICENSE 明确：Small 模型 Apache-2.0；Base/Large/Giant 为 CC-BY-NC-4.0。不能用 Base 的 NC 权重做产品开发的默认路径。
- HF `depth-anything/Depth-Anything-V2-Small-hf`：card license apache-2.0，24,785,089 个 F32 参数，HF 存储占用 99,173,660 B（读取于 2026-12-16，sha `5426e4f0f36572d16453bbda7a8389317b1bef99`）。
- 原始 Small 仓库 `depth-anything/Depth-Anything-V2-Small` 也为 apache-2.0（sha `03876f8651c73a60fe4c2c48294e09fcb6838fcf`，存储 588,345,080 B，可能含多种权重格式，下载前需核对文件清单）。
- 优点：单目零样本深度质量、相对深度输出、社区使用广、权重体积小（相对其他模型）。
- 风险：输出是相对深度，需做尺度/位移对齐；对强虚化/透明物体/反光表面可能产生错误层次；精确质量与速度必须由 B-01 用测试集验证。

**备选：ZoeDepth / MiDaS**

- ZoeDepth：仓库 `isl-org/ZoeDepth`（MIT，archived，commit `d87f17b2f5fd`）；HF `Intel/zoedepth-nyu-kitti` 权重元数据 license mit（sha `f364d4c7936e91f465abba182208dd68142bf0ca`，存储 2,760,746,824 B）。特点：度量深度、相对重；适合作为深度质量对照，但依赖和权重体积更大。
- MiDaS：仓库 `isl-org/MiDaS`（MIT，archived，commit `454597711a62`）；HF `Intel/dpt-hybrid-midas` 权重 apache-2.0（sha `11eaf7a1cf4bd70740697dbc216f98980c0aeb03`，存储 1,468,863,310 B）。较老但生态成熟，作为第三备选。
- Marigold：代码 Apache-2.0，但 `prs-eth/marigold-depth-v1-1` 权重为 openrail++（sha `9571e7123e258cf052b4e54241f17971c290e9a8`，HF 存储约 13.7 GB）；基于 diffusion 基座（Stable Diffusion 2 系），体积/速度/许可均不适合首期，仅作为研究对照。
- 深度估计的模型评估指标与测试方法见 `FREEZE_MOTION_BENCHMARK_PLAN.md`。

### 3.3 主体分割 / matte

**为什么必须独立于深度**

- 深度图在头发、胡须、眼镜框、手持物、透明/反光表面上的边界往往不准；只靠深度无法得到干净的遮挡关系。
- 前景层用软 matte 单独合成，可以避免背景深度穿过头发造成拉伸或黑边。

**候选与建议**

- **MODNet**（`ZHKKKe/MODNet`，Apache-2.0，commit `28165a451e46`）：人像 matting，适合「人物姿态保持」这类人像定格；README 明确 code、models、demos 均以 Apache-2.0 发布（排除 `doc/gif`）。优点：轻量、实时、人像专用；风险：非人主体/多人/复杂遮挡需验证，且项目未更新较久。
- **BiRefNet**（`ZhengPeng7/BiRefNet`，MIT，commit `0dcc78392cd6`；HF `ZhengPeng7/BiRefNet` license mit，HF `ZhengPeng7/BiRefNet-matting` license mit）：通用高分辨率二分图像分割/抠图；README 明确 released weights 可商用（须遵守 MIT），并含「Commercial use of the Released Weights」章节与免责声明；优点是通用前景、细节强；风险：模型较大（HF 存储前者 3,099,110,132 B、matting 884,878,856 B，含多种格式），推理更重，训练数据许可需复核。
- **SAM / SAM2**（代码 Apache-2.0、HF 权重 apache-2.0）：通用可提示分割质量高；但通常需要点/框提示，自动主体模式需额外策略，模型与运行成本更大；作为后续交互式编辑备选，不建议首期最小依赖。
- **MobileSAM**：代码 Apache-2.0，但权重通过 Google Drive 分发、README 未单独说明权重许可 → 标 `UNKNOWN/B`，补齐前不进入正式候选。

**B-01 最小范围不含分割**；分割原型建议放在紧接的 B-02，与分层/视差评估一起做，避免第一张原型同时承担过多不确定性。

### 3.4 深度边缘优化

- 深度上采样使用 RGB 引导的 joint bilateral / guided filter；边缘强度与半径需在测试集调参并记录。
- 使用 matte 的 trimap 区域约束：前景边缘仅在 matte 过渡带内允许 alpha 混合，防止深度边缘与颜色边缘错位。
- 对眼镜框、发丝等细结构，建议单独检测并记录误差案例；不依赖单一全局滤波器「糊过去」。
- 注意避免过度平滑造成前景/背景分离不真实（例如人物贴着背景的墙），需要由测试集覆盖。

### 3.5 深度网格 / Layered Depth Image

- **Depth mesh**：把背景深度图转为规则网格，每个像素/下采样顶点带深度与颜色；按相机内外参做前向投影；网格比单层平面更能保留连续视差。
- **LDI（Layered Depth Image）**：在当前视角存储多个深度层（背景、前景以及用于掩盖遮挡的补全层）；重投影时根据目标相机位置选择/合成层，对遮挡区域有更好的处理能力。
- **分层优先级**：首期先实现 foreground matte 层 + background depth mesh 两层的分层深度网格；若遮挡空洞在 ±2° 仍不可接受，再引入 LDI 多层或 Live 背景补全。
- 需要输出空洞掩膜（hole mask）和遮挡可见性图供 QA 评分。

### 3.6 遮挡与空洞处理

- 用 z-buffer/前向投影检测每个输出像素是否在源图无对应样本；统计空洞像素比例与空间分布（主体边缘、画面边缘）。
- 首期策略：
  - 限制实验角度为 ±1°、±2°、±4°，量化空洞与角度关系；
  - 采用背景边缘延展和合理后向映射，但明确标注其可能产生拉伸；
  - 后续用 Live 多帧中未被遮挡的背景像素填充（路线 C 的用途之一），或引入轻量 inpainting 模型（需另行授权审计，不在 B-00 推荐）。
- 不能简单用整幅图像镜像/拉伸填补而不做时序检查；这会在视频里产生明显「融化/拉伸」。
- 3D Photo Inpainting 的 context-aware 补全思路可作为研究参考；其项目较旧（2020，README 依赖 PyTorch 1.4/CUDA 10.1），代码虽声称 MIT，但权重与依赖链仍需 B-01 前补证。

### 3.7 虚拟摄影机轨迹

- 轨迹：以主体/画面中心为轴的水平小幅环绕；角度参数 ±1°、±2°、±4°；对 90 帧做平滑缓动（如 smoothstep）。
- 每帧相机位置根据原图视角的相机内参（焦距）与目标角度生成；不改变摄影机的朝向（保持看向主体）可减少几何扭曲。
- 若原图 EXIF 无可靠焦距，需记录估计方式；FOV 变化需在元数据中记录。
- 为防抖动，相机路径、场景层与光流均不随帧重新估计；同一场景只估计一次。

### 3.8 时序稳定性

- 所有帧共享同一深度/matte/层结果；相机轨迹为低阶平滑曲线。
- 检测：
  - 连续帧在静态区域的亮度/颜色闪烁；
  - 主体轮廓（脸部、头发外缘、手部）轮廓抖动；
  - 新露出区域的补全闪烁；
  - 镜头平移是否线性平滑、有无跳变。
- 防止「每帧独立处理」导致的深度 flicker。

### 3.9 视频编码

- 720p 输出、30 FPS、3 秒、90 帧、H.264/MP4；保留原始画幅时需定义必要时的 padding/scale 策略。
- FFmpeg 许可证取决于具体构建（LGPL/GPL 组件取舍）；`imageio-ffmpeg` 自带的 ffmpeg 二进制许可与版本需在 B-01/B-02 前核对，不能只以机器上有 ffmpeg 就视为合规。WebGPU/Vulkan 等渲染 API 仅作为 Android 未来路径。

## 4. 路线 B：单帧 3DGS 候选分析

### 4.1 SHARP / ML-Sharp-QNN（不作为产品候选）

- Apple SHARP 权重受 `LICENSE_MODEL`（AML-R）限制：仅用于非商业科学研究与学术开发，不得商业利用/产品开发，衍生/修改模型同受限；代码为 Apple 软件许可。A-01 已记录官方权重 SHA-256 与 QNN DLC 哈希，且 QNN 上游转换链未完全核实。
- ML-Sharp-QNN 本地工程包含 GPL-3.0 等依赖；本轮 B-00 不修改、不运行。结论：仅为研究基线，不进入 Freeze Motion 产品候选；且其历史任务是单图 3DGS，不适合作为授权安全的首选。

### 4.2 Flash3D

- 官方仓库：`eldar/flash3d`（MIT，commit `bc1a3fa0b02f`，2026-11-25 加入 LICENSE）。
- 论文/项目性质：从单张图像进行前馈式、泛化的 3D 场景重建（Feed-Forward Generalisable 3D Scene Reconstruction from a Single Image），有 RealEstate10K 预训练权重下载脚本（官方 README）。
- 环境证据：README 要求 CUDA 11.8、`nvcc` 在 PATH；提供 `misc.download_pretrained_models` 下载测试权重。
- 许可缺口：仓库 MIT 已验证；**模型权重是否单独声明许可、是否继承训练数据/第三方组件限制未核实**（`UNKNOWN`）。
- 显存/8GB 可行性：未验证；依赖 CUDA 定制编译，B-00 未安装/未运行。
- 结论：值得作为「单帧 3DGS 替代路线」的后续研究候选，但当前不满足「可直接进入产品评估」；不优先于路线 A。

### 4.3 LGM（Large Multi-View Gaussian Model）

- 官方仓库：`3DTopia/LGM`（MIT，commit `fe8d12cff8c8`，2024-04-03）；权重位置：README 指向 HF `ashawkey/LGM`（HF 元数据 license=mit，sha `bc0097d24ffc5efc2e6a216edd579128f85f53ab`，用于演示/测试的存储约 4,980,676,848 B）。
- 性质：官方 README 描述为高分辨率 3D 内容创作的多视图高斯模型；支持单个图像作为测试输入（`test_path` 可为单图或目录），但内部依赖 MVDream/ImageDream 等多视图扩散模块，不是纯粹的「单图直接预测 Gaussian」轻量前馈模型。
- 显存证据：README 明确「Inference takes about 10GB GPU memory (loading all imagedream, mvdream, and our LGM)」——超过 RTX 4060 Laptop 8 GB（`DOC-VERIFIED`，不是本地实测）。
- 许可缺口：LGM 代码 MIT、HF 权重元数据 MIT 已核实；MVDream/ImageDream/diff-gaussian-rasterization/xformers/nvdiffrast 等组成依赖的许可与模型权重条款需逐项核实。
- 结论：授权链条和显存都不适合首期；列入 B 类/后续研究，不建议在 8 GB 笔记本上直接推进。

### 4.4 其他项目（非单帧预测器或不适合作为替代）

- **gsplat**（`nerfstudio-project/gsplat`，Apache-2.0，commit `512d366b6707`）：CUDA 加速光栅化/训练库；需要多视角数据与优化，不是单帧预测模型。
- **Brush**（`ArthurBrussee/brush`，Apache-2.0，commit `d43bd1e6b232`）：3D 重建/高斯训练与查看工具，面向捕获数据，不是单帧预测器。
- **SuperSplat Viewer**（`playcanvas/supersplat-viewer`，MIT，commit `1f3e986b3278`）：浏览器端 3DGS 查看器，可复用为结果预览，不产生单帧模型。
- **Spark**（`sparkjsdev/spark`，MIT，commit `f2dc8acaeda0`）：Three.js 3DGS 渲染器，用于预览/渲染层，不产生单帧模型。
- **3D 生成式模型**（如 LGM 之外的 image-to-3D）通常依赖多视图生成 + 训练/优化，且质量偏物体级；本任务未审计其许可与显存，不纳入推荐。

### 4.5 路线 B 结论

- 现有可用的单帧 3DGS 方案中，SHARP 受许可限制，Flash3D 权重许可/显存待核，LGM 依赖多视图且显存超 8 GB；没有发现「明确产品授权 + 8 GB 可跑 + 无需逐场景训练 + 单帧输入」的成熟方案。
- 不建议在 B-01 投入路线 B；可保持 Flash3D 作为低优先级研究储备，等路线 A 的基线、评测和产品需求明确后再评估。

## 5. 路线 C：Live 多帧补强（仅可行性）

### 5.1 可辅助的环节

- **遮挡背景恢复**：Live 图的关键帧前后帧可能包含被前景遮住的背景像素；对静态背景区域做跨帧配准后可填充新露出区域。
- **局部深度修正**：多帧视差/光流可用于验证或修正单帧深度（前提是背景/相机有足够运动视差）。
- **人物轮廓分析**：多帧可验证人物轮廓/姿态变化，辅助避免把人物自身运动当作几何视差。
- **静态背景几何估计**：通过多帧对应估计背景稀疏几何/位移，辅助相机运动设计。
- **跨帧一致性验证**：检查生成帧是否与输入帧的静态区域一致，检测闪烁。

### 5.2 关键问题

- 普通 Live 图的相机平移基线很小，视差有限，深度收益不如真正多视角；无法保证有足够视角变化。
- 人物/主体运动、电子防抖、曝光变化、滚动快门、运动模糊都会破坏多帧对应；不能假定帧间像素可直接作为背景真值。
- 多帧配准、去运动、遮挡判定需要额外算法与性能；可能带来更大的工程复杂度。
- 因此路线 C 在本阶段只研究可行性，**不实施多帧重建**；其优先用途是后续为路线 A 的背景/空洞提供候选证据，而不是替代单帧主链路。

### 5.3 结论

- 单帧 2.5D 可以独立交付第一版「定格小角度运镜」；Live 多帧是增强项，不应阻塞 B-01/B-02。
- 若后续测试发现 ±4° 时遮挡空洞不可接受，再对 Live 背景补全做专项可行性验证（需用户提供 Live 样本）。

## 6. 评价体系（摘要）

- **画质**：人物脸部变形、头发边缘破碎、眼镜/饰品变形、身体轮廓稳定性、手部及手持物品遮挡关系、前景/背景视差、背景拉伸、新露出区域空洞、画面闪烁、人物姿态漂移、运镜平滑程度、主图纹理/颜色保留。
- **性能**：模型大小、加载、深度、分割、渲染、编码、总耗时、峰值 RAM、峰值 VRAM、输出文件大小。
- 评分方法、样本矩阵、实验步骤、阈值与记录格式见 `FREEZE_MOTION_BENCHMARK_PLAN.md`。
- 本轮未运行算法，**不填写任何虚构测试数据**；论文/上游数字必须注明来源与硬件条件，且不能与本项目实测混淆。

## 7. 现有实验平台只读评估

### 7.1 硬件与系统（只读检查，2026-12-16）

| 项 | 实际值 | 证据/备注 |
|---|---|---|
| CPU | Intel Core i9-14900HX，24 核 32 线程 | Win32_Processor |
| 内存 | 31.63 GB | 检查时可用约 17.49 GB |
| GPU | NVIDIA GeForce RTX 4060 Laptop GPU，8 GB（8188 MiB） | 检查时空闲 7035 MiB；驱动 580.97 |
| CUDA | nvidia-smi 显示 CUDA Version 13.0；现有 torch 2.8.0+cu128 报告 CUDA 可用 | 不可据此断言所有自定义 CUDA 扩展兼容 |
| 磁盘 | E 盘 94.87 GB、F 盘 117.92 GB 可用 | 其余盘也有空间；B-01 需预留并记录 |
| OS | Windows 11 Home China 10.0.26300 64-bit | 检查时间：2026-12-16 |

### 7.2 现有 Python 环境（只读）

`F:\ML-SHARP\workspace\.venv-cuda\Scripts\python.exe`（Python 3.13.17）已装：

- torch 2.8.0+cu128（`torch.cuda.is_available() == True`）
- onnxruntime 1.32.0、onnx 1.23.2、onnxsim 0.8.1
- numpy 2.3.3、pillow 11.3.0、safetensors 0.6.2、huggingface_hub 0.35.3、timm 1.0.20、scipy 1.16.2
- imageio 2.37.0、imageio-ffmpeg 0.6.0（内置 ffmpeg 二进制路径见下）
- **未安装**（本次检查）：opencv-python / opencv-python-headless / ffmpeg-python / transformers
- PATH 中没有 ffmpeg/ffprobe/cmake/nvcc；`.tools\python313` 是裸 Python 3.13.17，系统 `python` 为 WindowsApps 占位。

内置 ffmpeg 路径（B-01/B-02 编码前需核对其版本与许可）：
`F:\ML-SHARP\workspace\.venv-cuda\Lib\site-packages\imageio_ffmpeg\binaries\ffmpeg-win-x86_64-v7.1.exe`

### 7.3 RTX 4060 Laptop 8 GB 是否值得作为首个实验平台

**值得（针对路线 A）。**

- 已有可用 CUDA PyTorch 环境、8 GB 显存与足够磁盘；Depth Anything V2 Small 权重约 0.1 GB，推理显存需求未实测但预计远低于 8 GB（`HYPOTHESIS`）。
- 路线 A 的深度+matte+CPU/GPU 网格重投影与 FFmpeg 编码在 8 GB 级别硬件上可行，且本地离线符合要求。
- 风险：路线 B 的 Flash3D/LGM 在 8 GB 上的显存/编译可行性未验证；LGM 官方说明约 10 GB 显存。不能把「硬件存在」当作模型可运行的证据。

## 8. Android 迁移与跨功能复用

### 8.1 未来 Android 迁移路径（不在本轮实施）

- 深度模型：导出 ONNX / ORT Mobile / NNAPI / 厂商 NPU 等路径需逐项验证算子支持与精度（`HYPOTHESIS`）；小模型更适合移动端内存预算。
- matte 模型：ONNX/TFLite 化后评估移动端速度；可使用降分辨率输入与边缘引导上采样。
- 2.5D 渲染：深度网格/LDI 重投影为纯 CPU/GPU 矩阵运算，Android 上可用 Vulkan/OpenGL ES/WebGPU 实现；优先做与平台无关的数字核心。
- 视频编码：Android MediaCodec 硬编优先，FFmpeg 作为桌面/验证路径。
- 3DGS 结果预览：SuperSplat Viewer（WebView）或 Spark（浏览器/WebGL）可复用；本实验室的 ML-SHARP 已集成 SuperSplat Viewer，但具体代码与许可记录按原项目保留。
- 本轮不启动 Android 移植；不将移动端可行性当作论文/文档承诺。

### 8.2 可复用于 NRK 其他能力的模块

| 模块 | 直接用途 |
|---|---|
| 单目深度估计 | 人像背景虚化/景深、3D 照片、重新打光、景深合成 |
| 主体 matte | 抠图、背景替换、发丝级人像编辑、图层分离 |
| 深度边缘对齐 | 人像虚化边缘、局部对比/景深调整 |
| 分层/LDI | 空间照片、照片转视频、遮挡感知编辑 |
| 相机轨迹规划 | 照片电影、回忆视频、动态壁纸 |
| 视频编码/帧管理 | 所有视频导出功能 |
| 评测与 benchmark 工具 | 模型选型、回归测试、用户效果评估 |

## 9. 风险与未确认事项

- 没有运行任何模型：所有性能、显存、画质结论中标注 `HYPOTHESIS` 的均待 B-01/B-02 实测；不得当作已验证事实。
- Depth Anything V2 Small 的真实推理时间、峰值显存与强虚化/微距深度质量未在本地验证。
- BiRefNet/MODNet 在多人、遮挡、眼镜、手持物等场景的细节与失败模式未验证；ModNet 仅已验证许可证文字与权重可得性，未验证模型文件本体。
- BiRefNet 的商业使用声明是作者在 README 中的评估（非法律意见）；训练数据/第三方组件的条款未逐项审计。产品采用前需法务复核。
- 3D Photo Inpainting 仓库 LICENSE 文本为 MIT（含 MiDaS 的 MIT 段落），但权重文件覆盖范围、EdgeConnect 等来源依赖未逐项核实。
- LGM 的 MVDream/ImageDream 等依赖许可未核查；Flash3D 权重许可未确认。
- FFmpeg 的具体二进制构建许可、imageio-ffmpeg 附带二进制的合规性尚未审计。
- 任何涉及 Live 多帧的背景补全都未实现；本轮仅做可行性分析。
- 本报告不构成法律意见；所有商业/分发前需法务复核。

## 10. 建议的下一步（仅建议，不自动执行）

1. 先批准 **B-01 单帧深度估计原型**（见 `FREEZE_MOTION_B01_PROPOSAL.md`），只验证 Depth Anything V2 Small 在测试集上的深度质量/运行表现。
2. B-01 通过后，再启动 B-02（matte + 分层深度网格 + ±1°/±2°/±4° 小角度重投影 + 空洞检测）。
3. 路线 B（Flash3D/LGM）作为储备：先补齐权重/依赖许可与 8 GB 显存可行性，再决定是否做小规模探索。
4. 路线 C 需要用户提供 Live 样本后再评估背景补全收益。

## 11. 官方资料与证据链接（审计日期 2026-12-16）

- Depth Anything V2 仓库：https://github.com/DepthAnything/Depth-Anything-V2 （commit `a561b849ebae`）
- Depth Anything V2 Small（HF）：https://huggingface.co/depth-anything/Depth-Anything-V2-Small-hf （sha `5426e4f0f36572d16453bbda7a8389317b1bef99`，license apache-2.0）
- Depth Anything V2 Small 原始仓库：https://huggingface.co/depth-anything/Depth-Anything-V2-Small （sha `03876f8651c73a60fe4c2c48294e09fcb6838fcf`）
- MiDaS 仓库：https://github.com/isl-org/MiDaS （commit `454597711a62`，MIT）
- MiDaS DPT-Hybrid（HF）：https://huggingface.co/Intel/dpt-hybrid-midas （sha `11eaf7a1cf4bd70740697dbc216f98980c0aeb03`，apache-2.0）
- ZoeDepth 仓库：https://github.com/isl-org/ZoeDepth （commit `d87f17b2f5fd`，MIT）
- ZoeDepth NYU-KITTI（HF）：https://huggingface.co/Intel/zoedepth-nyu-kitti （sha `f364d4c7936e91f465abba182208dd68142bf0ca`，mit）
- Marigold 仓库：https://github.com/prs-eth/Marigold （commit `2bfbdeae5d10`，Apache-2.0）
- Marigold depth v1-1（HF）：https://huggingface.co/prs-eth/marigold-depth-v1-1 （sha `9571e7123e258cf052b4e54241f17971c290e9a8`，openrail++）
- MODNet：https://github.com/ZHKKKe/MODNet （commit `28165a451e46`，Apache-2.0，README 声明 code/models/demos）
- BiRefNet：https://github.com/ZhengPeng7/BiRefNet （commit `0dcc78392cd6`，MIT）
- BiRefNet HF：https://huggingface.co/ZhengPeng7/BiRefNet （sha `e2bf8e4460fc8fa32bba5ea4d94b3233d367b0e4`，mit）
- BiRefNet-matting HF：https://huggingface.co/ZhengPeng7/BiRefNet-matting （sha `eccde0a8cbdce7ac5fecfeb06340fe7b949e85d9`，mit）
- SAM：https://github.com/facebookresearch/segment-anything （commit `dca509fe793f`，Apache-2.0）；HF `facebook/sam-vit-base`（sha `70c1a07f894ebb5b307fd9eaaee97b9dfc16068f`，apache-2.0）
- SAM2：https://github.com/facebookresearch/sam2 （commit `2b90b9f5ceec`，Apache-2.0）；HF `facebook/sam2.1-hiera-small`（sha `ee5bba1d82bb8749febdf90f45e84b687142ba03`，apache-2.0）
- MobileSAM：https://github.com/ChaoningZhang/MobileSAM （commit `f706ad9c4eb7`，Apache-2.0；权重 Google Drive，权重许可未确认）
- 3D Photo Inpainting：https://github.com/vt-vl-lab/3d-photo-inpainting （commit `de0446740a37`，README/LICENSE 声明 MIT；权重条款待核）
- 3D Ken Burns：https://github.com/sniklaus/3d-ken-burns （CC BY-NC-SA 4.0；仅研究）
- DepthFlow：https://github.com/BrokenSource/DepthFlow （AGPL-3.0，commit `4d002b49f0ee`）
- Flash3D：https://github.com/eldar/flash3d （MIT，commit `bc1a3fa0b02f`；权重许可未确认）
- LGM：https://github.com/3DTopia/LGM （MIT，commit `fe8d12cff8c8`）；权重 https://huggingface.co/ashawkey/LGM （mit，sha `bc0097d24ffc5efc2e6a216edd579128f85f53ab`，存储约 4.98 GB；README 称推理约 10 GB 显存）
- Brush：https://github.com/ArthurBrussee/brush （Apache-2.0，commit `d43bd1e6b232`）
- gsplat：https://github.com/nerfstudio-project/gsplat （Apache-2.0，commit `512d366b6707`）
- SuperSplat Viewer：https://github.com/playcanvas/supersplat-viewer （MIT，commit `1f3e986b3278`）
- Spark：https://github.com/sparkjsdev/spark （MIT，commit `f2dc8acaeda0`）
- ONNX Runtime：https://github.com/microsoft/onnxruntime （MIT，commit `cb88c1a81163`）
- OpenCV：https://github.com/opencv/opencv （Apache-2.0，commit `d9986e31bc33`）
- PyTorch：https://github.com/pytorch/pytorch （公开 LICENSE 为 BSD-3-Clause 风格；API 返回 NOASSERTION，分发前需复核）
- FFmpeg：https://github.com/FFmpeg/FFmpeg （LGPL/GPL 取决于构建配置，当前未审计二进制合规）
