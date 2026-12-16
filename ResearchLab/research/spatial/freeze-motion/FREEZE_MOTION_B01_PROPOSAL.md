# B-01 单帧深度估计原型实施建议

- 任务编号：NRK Research Lab / B-00 → 建议中的 B-01（未获批准前不执行）
- 日期：2026-12-16
- 性质：实施提案；本文件不触发安装、下载、编码或运行
- 前置：B-00 五份文档审阅通过 + 用户明确批准 B-01 的资源（依赖安装/模型下载/新目录）
- 关联：`FREEZE_MOTION_TECHNICAL_RESEARCH.md`、`FREEZE_MOTION_LICENSE_MATRIX.md`、`FREEZE_MOTION_ARCHITECTURE.md`、`FREEZE_MOTION_BENCHMARK_PLAN.md`

## 1. 推荐方案摘要

| 项 | 内容 |
|---|---|
| 推荐模型（主） | `depth-anything/Depth-Anything-V2-Small-hf`（Depth Anything V2 Small，DPT + DINOv2 主干） |
| 推荐模型（备选 1） | ZoeDepth（`Intel/zoedepth-nyu-kitti`，MIT） |
| 推荐模型（备选 2） | MiDaS DPT-Hybrid（`Intel/dpt-hybrid-midas`，权重 Apache-2.0、代码 MIT） |
| 明确不采用 | Depth Anything V2 Base/Large/Giant（CC-BY-NC-4.0）；SHARP/AML-R 权重；Marigold（不作首期） |
| 原型范围 | 单张 JPEG/PNG → 深度估计 → 深度文件/可视化/指标 JSON；不含分割、渲染、视频编码 |
| 先决条件 | 用户批准安装依赖与下载约 0.1 GB 模型权重；建立隔离环境；记录哈希/许可 |
| 状态 | `PROPOSED`（待审阅与授权） |

## 2. 推荐模型及备选模型

### 2.1 主推荐：Depth Anything V2 Small（HF `depth-anything/Depth-Anything-V2-Small-hf`）

- 官方仓库：https://github.com/DepthAnything/Depth-Anything-V2 （Apache-2.0；commit `a561b849ebae`，2026-03-24 核实）
- 模型卡：https://huggingface.co/depth-anything/Depth-Anything-V2-Small-hf （license apache-2.0；sha `5426e4f0f36572d16453bbda7a8389317b1bef99`；lastModified 2024-07-05）
- 模型规模：24,785,089 个 F32 参数（HF API `safetensors.total`）；HF 存储占用 99,173,660 B（约 94.6 MiB，读取于 2026-12-16；以下载时实际文件为准）
- 任务适配：单目深度估计；相对深度输出；无需逐场景训练、无需先验相机位姿、单图前向；可用于后续 2.5D 分层/视差。
- 选择理由：
  1. 许可证明确：仓库 README 明确 Depth-Anything-V2-Small 为 Apache-2.0；Base/Large/Giant 为 CC-BY-NC-4.0，不会误用。
  2. 相对其他候选更轻：权重约 0.1 GB，本机 RTX 4060 Laptop 8 GB 预计可运行（`HYPOTHESIS`，B-01 实测）；ZoeDepth HF 存储约 2.76 GB、MiDaS DPT-Hybrid 约 1.47 GB、Marigold 约 13.7 GB。
  3. 在 NRK 现有 Windows + CUDA 环境上可用 PyTorch 路线实现，无需 CUDA 自定义扩展（预计无 `nvcc` 依赖；但 `torch` CUDA 轮子与驱动兼容需实际验证）。
  4. 模块化后的单个深度模型即可先验证质量，不影响后续替换备选。
- 风险与验证点：深度是相对值（需要做范围/尺度归一化，不直接当公制深度）；强虚化、透明、反光、极近景可能出错；真实 GPU 显存/速度、输入分辨率、transformers 版本兼容需实测；训练数据/第三方组件条款需记录。以上均会在 B-01 如实测试并记录，不用其他权重替代以制造成功结果。

### 2.2 备选模型（仅在主推荐不满足验收或需对照时，经用户批准后使用）

- **ZoeDepth**：`isl-org/ZoeDepth`（MIT，commit `d87f17b2f5fd`，archived）；HF `Intel/zoedepth-nyu-kitti`（mit，sha `f364d4c7936e91f465abba182208dd68142bf0ca`，HF 存储约 2.76 GB）。特点：度量深度；但更重、依赖可能更复杂。
- **MiDaS DPT-Hybrid**：`isl-org/MiDaS`（MIT，commit `454597711a62`，archived）；HF `Intel/dpt-hybrid-midas`（apache-2.0，sha `11eaf7a1cf4bd70740697dbc216f98980c0aeb03`，存储约 1.47 GB）。成熟但较旧，作为质量/兼容对照。
- 不推荐作为首期：Marigold（diffusion 基座、openrail++、体量/速度大）；Depth Anything V2 Base 及以上（CC-BY-NC-4.0）；SHARP（AML-R 非商业研究限制）。

## 3. 许可证依据

- Depth Anything V2 Small：官方仓库 README/LICENSE 与 HF 模型卡均确认 Apache-2.0（代码 + 该权重）；详见 `FREEZE_MOTION_LICENSE_MATRIX.md` §2.1。
- 需随原型记录的内容：模型 ID、HF revision/sha、下载文件 SHA-256、实际依赖包版本与许可证、Apache-2.0 许可文本与 NOTICE（如有）；DINOv2 主干/训练数据/第三方依赖条款后续复核项。
- 不得将 Base/Large/Giant 的 CC-BY-NC-4.0 权重混入原型或产品；不得使用已暂停的 SHARP/QNN 权重进行 B-01。
- 本提案不构成法律意见；正式产品化前需法务复核。

## 4. 模型下载大小与文件计划

- 预计下载：`depth-anything/Depth-Anything-V2-Small-hf` 模型文件，HF API 记录 usedStorage = **99,173,660 B**（约 94.6 MiB）；实际下载可能包含 safetensors+config+preprocessor 文件，以 B-01 记录清单为准。
- 不下载模型列表中的其他大文件/其他权重；不下载 Base/Large/Giant；不下载未批准的备选模型。
- 建议下载方式：仅在获批后通过官方/镜像（如 hf-mirror，需用户确认网络访问）拉取到受控缓存；设置 `HF_HOME` 指向新目录（见 §5），记录最终文件列表与 SHA-256。B-00 期间不下载任何文件。
- 若实际文件大小、SHA-256 或许可与官方模型卡不一致，停止并报告，不继续使用。

## 5. 依赖清单与环境隔离方案

### 5.1 原则

- 不修改现有 `F:\ML-SHARP\workspace\.venv-cuda`、不修改系统 Python、不全局安装；**新建独立虚拟环境**。
- 所有 pip 缓存、HF 缓存、临时输出都指向新目录；避免污染用户已有 pip/HF 全局缓存。
- 安装前将精确命令/版本/dry-run 结果提交用户批准；不在 B-00 执行。

### 5.2 建议的目录布局（需在 B-01 获批后创建；当前均未创建）

| 用途 | 建议路径 | Git 状态 |
|---|---|---|
| 隔离 venv | `E:\NRK-Research-Lab\.venv\freeze-motion-b01` | 被 `.gitignore` 的 `.venv/` 忽略 |
| pip 缓存 | `E:\NRK-Research-Lab\.cache\pip` | 被 `.cache/` 忽略 |
| HF/Torch 缓存 | `E:\NRK-Research-Lab\.cache\huggingface`、`E:\NRK-Research-Lab\.cache\torch` | 被 `.cache/` 忽略 |
| 原型代码 | `E:\NRK-Research-Lab\research\spatial\freeze-motion\b01_depth_probe\` | 新目录（需批准后才建并跟踪） |
| 实验输出 | `E:\NRK-Research-Lab\outputs\freeze-motion\b01\` | 被 `outputs/` 忽略 |
| 审批/运行记录 | 原型目录内 `RUNLOG.md` 或实验输出 `run.json` | 记录命令、版本、哈希、日志 |

（以上只是提案；B-00 不创建这些目录，不安装任何东西。若用户偏好其他路径，以用户确认为准。）

### 5.3 环境与依赖（建议版本；以 B-01 获批时锁定）

- Python：3.13（本机已验证存在 3.13.17；若 transformers/torch 兼容性问题则报请改用其他已装 Python 版本，不擅自安装新 Python）。
- 建议安装（仅用于 B-01 深度原型；不含 onnxruntime/opencv/ffmpeg/transformers 之外的额外重依赖）：
  - `torch`（CUDA 12.8 轮子，建议版本与现有环境接近的 2.8.0+cu128；也可评估能否用 CPU 版本先做冒烟，但性能口径需标明）
  - `torchvision`（若所用 transformers 版本需要；以实际 dry-run 为准）
  - `transformers`（支持 `DepthAnythingForDepthEstimation` 的稳定版本；安装时锁定并记录）
  - `safetensors`、`huggingface-hub`、`numpy`、`pillow`、`tokenizers`、`regex`、`requests` 等由 pip 自动解析的传递依赖
- 不安装：onnxruntime、opencv、ffmpeg、timm、scipy 等（本阶段不需要；现有 `.venv-cuda` 中已有也不使用，以保持隔离）。
- 安装方式（获批后）：在新 venv 内用 pip 安装并锁定版本；`--dry-run` 先记录解析结果；设置 `PIP_CACHE_DIR`、`HF_HOME`、`TORCH_HOME` 指向 §5.2 目录。不得使用 `--system-site-packages` 或复用 ML-SHARP 虚拟环境。
- 安装风险：CUDA 轮子体积大、网络可能受限（已有镜像访问经验，但 B-01 前需确认）；如安装失败或需要系统级变更 → 停止并报告。

### 5.4 预计磁盘占用（`HYPOTHESIS`，非实测）

- 新 venv + torch CUDA 轮子：约 5–7 GB（不同版本/缓存可能浮动）。
- 模型权重 + HF 缓存：约 0.1–0.3 GB。
- 原型代码与 6 张图的深度输出/可视化/日志：约 0.1–1 GB（取决于是否保存中间 PNG/npy 与调试图）。
- 建议预留：≥15 GB 可用空间；当前 E 盘可用 94.87 GB（2026-12-16 只读检查）。
- 实际占用将在 B-01 记录，不据此做承诺。

## 6. 显存需求依据

- 已验证：本机 GPU 为 RTX 4060 Laptop 8 GB（8188 MiB，检查时 7035 MiB 空闲），现有 `.venv-cuda` 的 torch 2.8.0+cu128 报告 CUDA 可用。
- 模型参数 24,785,089（F32 权重约 99 MB）；推理主要显存来自激活与输入尺寸（具体取决于 processor 默认尺寸/实际实现）。
- **预计**峰值显存 <2 GB（`HYPOTHESIS`，没有本地实测）；8 GB 应足够，但 B-01 必须用 `torch.cuda.max_memory_allocated()` 与 nvidia-smi 交叉记录。如 OOM：先按批准的低风险方式（如减小输入/批量=1）复测；仍失败则停止并报告，不擅自换用不同许可模型或修改系统。
- 不引用未知来源的论文显存数字作为本机结论。

## 7. 允许的修改目录建议（B-01 获批后）

- 允许新增/修改：
  - `E:\NRK-Research-Lab\research\spatial\freeze-motion\b01_depth_probe\`（新代码、README、RUNLOG）
  - `E:\NRK-Research-Lab\outputs\freeze-motion\b01\`（输出/日志，git 忽略）
  - `E:\NRK-Research-Lab\.venv\freeze-motion-b01`、`E:\NRK-Research-Lab\.cache\pip`、`E:\NRK-Research-Lab\.cache\huggingface`、`E:\NRK-Research-Lab\.cache\torch`（env/缓存，git 忽略）
  - `E:\NRK-Research-Lab\STATUS.md`、`ROADMAP.md`（仅追加 B-01 执行记录）
- 禁止修改：NRK 正式 Android/Web/FilmStage、`F:\ML-SHARP\`（源码/模型/权重/实验产物）、既有 `.venv-cuda`、系统环境、其他研究文档；不删除任何历史实验数据。
- 所有新文件路径先在运行日志中列出；git 变更后记录 `git status`/diff 摘要（不自动提交/推送）。

## 8. 最小实现范围

1. **CLI**：`python -m b01_depth_probe --input <image> --out <dir> [--model-id depth-anything/Depth-Anything-V2-Small-hf] [--device cuda|cpu]`（具体参数实现时确定）。
2. **输入**：读 JPEG/PNG；EXIF 方向处理；记录原图尺寸；不做论文式裁剪/缩放之外的隐式修改；记录实际输入处理尺寸。
3. **推理**：加载 DA V2 Small（本地缓存，获批后首次下载）；`eval()` + `torch.no_grad()`；输出原始相对深度。
4. **输出**：
   - `depth_raw.npy`（float32 原始模型输出）
   - `depth_16bit.png`（按样本/全局极值归一化，记录归一化方式）
   - `depth_preview.png`（8-bit 灰度/伪彩；可用 Pillow/NumPy 生成，不引入 matplotlib）
   - `run.json`（输入元数据、模型 ID/revision/sha、依赖版本、设备、输入尺寸、耗时、峰值显存/内存、输出文件列表、许可记录）
5. **批量/重复**：对 6 张核心图运行（见 benchmark 文档）；预热后重复至少 3 次计时；记录每次结果与中位数；失败样本保留日志。
6. **质量冒烟**：人工查看深度可视化：10（人像强虚化）、02（微距）、06（建筑）；检查是否出现全黑/全白/反转/NaN；记录 1–3 个问题（不做自动分割/视差）。
7. **明确不做**：分割、matte、深度网格、重投影、视频编码、ONNX 导出、Android 移植、性能优化、模型微调、量化、任何上传/网络服务。

## 9. 验收标准

B-01 成功必须同时满足：

1. **环境/合规**：独立 venv 创建并使用；无 ML-SHARP/正式项目/既有 venv 修改；模型与依赖下载经用户批准；所有模型/依赖/许可记录在 run.json；`git status` 显示只新增 B-01 目录（及 STATUS/ROADMAP 追加）。
2. **可运行**：至少 3 张核心样本（目标 6 张）端到端成功；命令可复现（记录完整命令与环境）。
3. **输出完整**：每样本产出 `depth_raw.npy`、`depth_16bit.png`、`depth_preview.png`、`run.json`；无 NaN/Inf；尺寸与输入一致（或明确记录缩放关系）；对 10/02/06 的可视化人工检查不出现整体反转/全黑（允许局部误估并记录）。
4. **性能记录**：给出加载/推理耗时（至少 3 次重复，含中位数）与峰值 VRAM/RAM（工具口径明确），确认不超 8 GB 显存；不以冒烟单次作为最终值。
5. **质量记录**：按 `FREEZE_MOTION_BENCHMARK_PLAN.md` 表格记录；任何失败/异常如实列出；不伪造/不选择性删除失败样本。
6. **文档**：新增 `B01_RESULTS.md`（或等价报告）包含运行环境、模型哈希、命令、输出路径、结果表、问题与建议；不修改既有研究结论（除非追加新证据并注明）。

## 10. 停止条件

出现以下任一情况，停止并报告（不绕过、不降级掩盖）：

- 用户尚未批准依赖安装或模型下载；或批准范围不包含所需包/目录。
- 模型许可/来源记录与已审计不一致，或需使用未审计权重/基座模型。
- 需要修改 ML-SHARP、正式项目、系统环境或已有虚拟环境；需要管理员权限/驱动变更。
- GPU 显存不足/OOM，经批准的低风险参数调整仍无法解决；或 CUDA 环境不兼容且无法在隔离环境内修复。
- 发生任何上传/公网服务请求（除经批准下载模型所需的官方源/镜像）。
- 需要安装大规模依赖/下载大型模型（超出 §4/§5 范围）或延长范围。
- 被要求自动进入 B-02（分割/渲染/编码）——B-01 完成即停，等待审阅。
- 任何依赖安装失败并怀疑环境损坏；保留日志并停止。

## 11. 回滚方式

因 B-01 全部写入新目录且不修改既有项目/环境，回滚步骤如下（需先保存结果/日志供审阅）：

1. 记录并保留 `b01_depth_probe\RUNLOG.md`、`outputs\freeze-motion\b01\` 下的结果/日志（或复制到用户指定位置）。
2. 删除新建的隔离 venv 目录 `E:\NRK-Research-Lab\.venv\freeze-motion-b01`。
3. 删除 B-01 新建的缓存目录 `E:\NRK-Research-Lab\.cache\pip`、`.cache\huggingface`、`.cache\torch`（仅当它们由 B-01 创建且确认无其他项目共享时）。
4. 删除 B-01 代码与输出目录 `research\spatial\freeze-motion\b01_depth_probe\`、`outputs\freeze-motion\b01\`（按用户确认保留或清理）。
5. 若修改过 STATUS.md/ROADMAP.md 的 B-01 追加段落，仅精确还原这些追加行（不重置整个文件，不覆盖其他未提交更改）。
6. 不执行 `git reset --hard`/`git clean -fd`；不删除 ML-SHARP 或用户数据；回滚后检查 `git status` 并报告差异。

## 12. 资源需求与后续决策点

- 需要用户批准：
  1. 新建隔离 venv 并安装依赖（联网，预计下载数 GB CUDA 轮子）；
  2. 从官方 HF 或批准的镜像下载 Depth Anything V2 Small 权重（约 0.1 GB）；
  3. 允许在 `research\spatial\freeze-motion\`、`outputs\`、`.venv\`、`.cache\` 下创建 B-01 目录；
  4. 确认测试样本范围（默认 6 张核心图，均来自本地 test-library）。
- 预计资源：磁盘约 5–10 GB（待实测）；GPU 8 GB 显存预计足够（待实测）；工作量约 0.5–1 人日量级（仅粗估，不是承诺）。
- 未获批准前保持 B-01 `PROPOSED`，不进入编码/安装/下载；B-01 结束后等待审阅，不自动启动 B-02。
