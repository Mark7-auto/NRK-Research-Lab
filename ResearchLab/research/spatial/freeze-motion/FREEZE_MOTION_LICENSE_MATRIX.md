# Freeze Motion 候选项目与模型许可证矩阵

- 任务编号：NRK Research Lab / B-00
- 审计日期：2026-12-16
- 性质：技术选型所需的开源/模型许可调研记录；**不是法律意见**。代码许可证与模型权重许可证必须分别核对，不能因 GitHub 仓库许可证而推定权重、数据集、第三方组件也采用相同许可。
- 状态标签：`DOC-VERIFIED`（已查阅官方仓库/许可证/模型卡并记录链接与 commit）、`HYPOTHESIS`、`UNKNOWN`（尚无法确认）
- 分级定义（来自 B-00 任务书）：
  - **A**：可优先进入产品技术评估
  - **B**：需要进一步核实授权
  - **C**：限研究用途且需满足具体条件
  - **D**：不建议采用

> 重要范围说明：SHARP / ML-Sharp-QNN 已按 2026-12-16 许可边界补充暂停新的运行/量化/编译，且其权重为 AML-R 非商业研究限制；Freeze Motion 不采用、不重跑、不修改。本矩阵只做许可记录，不构成使用授权。

## 1. 快速汇总矩阵

| 项目 | 类型 | 审计版本/commit | 代码许可 | 模型/权重许可 | 产品开发/商用（文档层面） | 分级 | 关键未核实项 |
|---|---|---|---|---|---|---|---|
| Depth Anything V2 Small | 单目深度 | repo `a561b849ebae`；HF Small-hf `5426e4f0…` | Apache-2.0 | Apache-2.0（HF 模型卡/README 明确 Small 为 Apache-2.0） | 允许（遵守 Apache-2.0 条款） | **A** | 训练数据/第三方组件条款；质量与实际速度待测 |
| Depth Anything V2 Base/Large/Giant | 单目深度 | 同上 | Apache-2.0 | **CC-BY-NC-4.0** | 非商业；产品开发不可 | **C**（不采用） | — |
| MiDaS DPT-Hybrid | 单目深度 | repo `454597711a62`；HF `11eaf7a1cf4b…` | MIT | Apache-2.0（HF `Intel/dpt-hybrid-midas`） | 允许（遵守 MIT/Apache-2.0；具体权重文件核对） | **A** | 训练数据条款；旧模型质量/速度 |
| ZoeDepth (NYU-KITTI) | 单目深度 | repo `d87f17b2f5fd`；HF `f364d4c7936e…` | MIT | MIT（HF 模型卡） | 允许 | **A** | 模型依赖与权重文件条款；较旧/较大 |
| Marigold depth v1-1 | 单目深度（diffusion） | repo `2bfbdeae5d10`；HF `9571e7123e25…` | Apache-2.0 | **openrail++**（HF 模型卡） | 受 OpenRAIL++ 使用限制约束，商用须核对条款 | **B/C**（不作首期） | 基座 Stable Diffusion 2 权重条款未核实；显存/速度差 |
| MODNet | 人像 matting | repo `28165a451e46` | Apache-2.0 | Apache-2.0（README 明确 code/models/demos，排除 doc/gif） | 允许（README 明确） | **A** | 旧项目；模型文件具体 hash/下载源待记录 |
| BiRefNet | 通用分割/抠图 | repo `0dcc78392cd6`；HF `e2bf8e4460fc…` / matting `eccde0a8cbdc…` | MIT | MIT（HF 模型卡）；README 声明 weights 可商用（须遵守 MIT，作者评估） | 作者明确说明可商用；训练数据/法务复核待做 | **A**（B 条件复核） | 训练数据条款、商业声明非法律意见；模型较大 |
| SAM (ViT-B) | 可提示分割 | repo `dca509fe793f`；HF `70c1a07f894e…` | Apache-2.0 | Apache-2.0（HF 模型卡） | 允许 | **A**（非首期最小依赖） | 提示/自动策略需另做；权重/模型卡细节复核 |
| SAM2 / SAM2.1 Hiera small | 可提示视频/图像分割 | repo `2b90b9f5ceec`；HF `ee5bba1d82bb…` | Apache-2.0 | Apache-2.0（HF 模型卡） | 允许 | **A**（非首期最小依赖） | 运行成本；自动 mask 策略 |
| MobileSAM | 轻量分割 | repo `f706ad9c4eb7` | Apache-2.0 | **UNKNOWN**（权重经 Google Drive，README 未单独声明权重许可） | 需核实 | **B** | 权重独立许可 |
| 3D Photo Inpainting | 2.5D/补全参考 | repo `de0446740a37` | MIT（README+LICENSE，LICENSE 同时包含 MiDaS MIT 段落） | 仓库权重覆盖/分发条款未单独确认 | 需核实 | **B**（不作首期依赖） | 权重是否受 MIT 覆盖；旧依赖 PyTorch 1.4/CUDA 10.1；EdgeConnect 等第三方 |
| 3D Ken Burns Effect | 2.5D 运镜参考 | repo `sniklaus/3d-ken-burns`（master） | **CC BY-NC-SA 4.0**（README/LICENSE） | 未单独声明（按项目 CC BY-NC-SA 处理） | 非商业；产品不可 | **C**（仅研究） | 官方权重范围；非商业+相同方式共享 |
| DepthFlow | 深度视差工具 | repo `4d002b49f0ee` | **AGPL-3.0** | 不适用/未核实 | AGPL 强 copyleft，不建议嵌入产品 | **D** | README/LICENSE 路径未取到；AGPL 产品合规风险高 |
| Flash3D | 单图前馈 3DGS | repo `bc1a3fa0b02f` | MIT | **UNKNOWN**（权重经 README 脚本下载，未见独立许可声明） | 需核实 | **B** | 权重许可；CUDA 11.8 自定义扩展；8 GB 可行性未测 |
| LGM | 单图→多视图→3DGS | repo `fe8d12cff8c8`；HF `bc0097d24ffc…` | MIT | MIT（HF `ashawkey/LGM` 模型卡） | 代码/权重 MIT，但依赖链未清 | **B**（非首期） | MVDream/ImageDream/diff-gaussian-rasterization 等许可；README 称推理约 10 GB 显存（超 8 GB） |
| Brush | 3DGS 训练/渲染 | repo `d43bd1e6b232` | Apache-2.0 | 不适用（工具） | 非单帧预测器 | B（不适用于本路线） | 只能作为引擎/训练参考 |
| gsplat | 3DGS 光栅化库 | repo `512d366b6707` | Apache-2.0 | 不适用（库） | 非单帧预测器 | B（不适用于本路线） | 依赖 CUDA；需多视角数据 |
| SuperSplat Viewer | 3DGS 查看器 | repo `1f3e986b3278` | MIT | 不适用（查看器） | 允许（遵守 MIT；第三方依赖核对） | **A**（预览） | PlayCanvas Engine/meshoptimizer 等嵌套依赖许可见 README/打包文件 |
| Spark | Three.js 3DGS 渲染器 | repo `f2dc8acaeda0` | MIT | 不适用（渲染器） | 允许 | **A**（预览） | 具体依赖许可 |
| SHARP / ML-Sharp-QNN | 单图 3DGS 基线 | 本地 A-01 记录：源码 `aed65274…`；QNN `e4bdde3e…` | SHARP 代码：Apple 软件许可；QNN 移植：GPL-3.0 等 | **AML-R：仅非商业科学研究/学术开发，禁止商业利用/产品开发；衍生受限** | **禁止进入产品** | **C**（仅研究基线，不用于 Freeze Motion） | 上游 QNN DLC 转换链未核实（A-01 已记）；QNN SDK 许可全文未审 |

## 2. 重点项目独立审计记录（按 14 字段）

> 所有 commit、HF sha 均为 2026-12-16 通过公开 API/网页只读核验得到的值；未下载权重，也未对权重文件本体做哈希。commit 与分支可能更新，后续使用前需重新锁定版本。

### 2.1 Depth Anything V2（重点：Small）

1. 官方仓库链接：https://github.com/DepthAnything/Depth-Anything-V2 （License: Apache-2.0，api.github.com 返回 spdx Apache-2.0；默认分支 main；最新核实 commit `a561b849ebae`，2026-03-24）
2. 官方项目主页：https://github.com/DepthAnything/Depth-Anything-V2 （HF 模型卡：https://huggingface.co/depth-anything/Depth-Anything-V2-Small-hf ）
3. 审计日期：2026-12-16
4. 最新可核实版本：仓库 commit `a561b849ebae`；HF Small-hf sha `5426e4f0f36572d16453bbda7a8389317b1bef99`，lastModified 2024-07-05；原始 Small sha `03876f8651c73a60fe4c2c48294e09fcb6838fcf`，lastModified 2024-07-08
5. 代码许可证：Apache-2.0（GitHub API 与仓库 LICENSE）
6. 模型权重许可证：Small 为 Apache-2.0（HF 模型卡 license=apache-2.0；README LICENSE 明确：“Depth-Anything-V2-Small model is under the Apache-2.0 license. Depth-Anything-V2-Base/Large/Giant models are under the CC-BY-NC-4.0 license.”）
7. 预训练模型来源：官方仓库/HF；README 说明训练使用约 595K 合成标注图像与 62M+ 真实无标注图像（依据 HF 模型卡与 README 的公开描述；未独立复现）
8. 主要第三方依赖许可证：PyTorch、torchvision、transformers/safetensors 等由使用环境决定（PyTorch BSD-3-Clause 风格、Hugging Face transformers Apache-2.0 等，分发前按实际依赖复核）；DINOv2 主干权重来源与条款需进一步核对（`UNKNOWN` 项）
9. 是否明确允许产品开发：允许（Apache-2.0 通常允许；须遵守 NOTICE/许可证条款）
10. 是否允许商业使用：允许（Apache-2.0；但不得使用 Base/Large/Giant 的 CC-BY-NC-4.0 权重）
11. 是否允许修改和模型转换：允许（Apache-2.0）
12. 是否允许随应用再分发：允许（保留版权/许可声明等；如含第三方组件需满足相应条款）
13. 是否存在额外使用条款：Small 权重/仓库未见额外使用限制；但训练数据来源/模型卡限制声明、DINOv2 主干许可以及再分发时的第三方组件需核对
14. 尚未核实的问题：模型文件具体哈希（B-01 下载后记录）；训练数据权利链；第三方依赖清单与许可；实际运行性能/显存（本机未测）

**分级：A（Small） / C（Base/Large/Giant）**

### 2.2 MiDaS / Intel DPT-Hybrid

1. 官方仓库：https://github.com/isl-org/MiDaS （MIT；archived=true；默认分支 master；commit `454597711a62`，2024-08-23）
2. 项目主页/模型卡：https://github.com/isl-org/MiDaS ；https://huggingface.co/Intel/dpt-hybrid-midas
3. 审计日期：2026-12-16
4. 版本：repo commit `454597711a62`；HF `Intel/dpt-hybrid-midas` sha `11eaf7a1cf4bd70740697dbc216f98980c0aeb03`（lastModified 2024-02-09）
5. 代码许可证：MIT（repo API 与 README）
6. 模型权重许可证：Apache-2.0（HF 模型卡 license=apache-2.0；权重由官方 Intel 组织发布）
7. 预训练模型来源：官方 MiDaS release / Intel HF
8. 主要第三方依赖：PyTorch/timm 等环境依赖；具体以实际安装为准（`UNKNOWN` 完整清单）
9. 允许产品开发：是（按 MIT/Apache-2.0 遵守）
10. 允许商业使用：是（按 MIT/Apache-2.0）
11. 允许修改/转换：是
12. 允许随应用再分发：是（保留声明）
13. 额外条款：仓库归档、较旧；训练数据来源未核
14. 未核实：权重文件哈希；训练数据条款；具体性能

**分级：A（备选）**

### 2.3 ZoeDepth

1. 官方仓库：https://github.com/isl-org/ZoeDepth （MIT；archived=true；commit `d87f17b2f5fd`，2025-05-05）
2. 项目主页/模型卡：https://github.com/isl-org/ZoeDepth ；https://huggingface.co/Intel/zoedepth-nyu-kitti
3. 审计日期：2026-12-16
4. 版本：repo commit `d87f17b2f5fd`；HF `Intel/zoedepth-nyu-kitti` sha `f364d4c7936e91f465abba182208dd68142bf0ca`（lastModified 2024-05-20；存储约 2.76 GB）
5. 代码许可证：MIT（repo API 与 README）
6. 模型权重许可证：MIT（HF 模型卡）
7. 预训练模型来源：官方 HF `Intel/zoedepth-nyu-kitti` 等
8. 主要第三方依赖：PyTorch/timm 等；需以实际环境核对（`UNKNOWN` 完整清单）
9. 允许产品开发：是（MIT）
10. 允许商业使用：是（MIT）
11. 允许修改/转换：是（MIT）
12. 允许随应用再分发：是（保留许可声明）
13. 额外条款：仓库归档；模型较大；训练数据集（NYU/KITTI 等）本身许可需核对
14. 未核实：权重哈希；训练数据权利；推理性能

**分级：A（备选）**

### 2.4 Marigold

1. 官方仓库：https://github.com/prs-eth/Marigold （Apache-2.0；commit `2bfbdeae5d10`，2026-09-06）
2. 模型卡：https://huggingface.co/prs-eth/marigold-depth-v1-1
3. 审计日期：2026-12-16
4. 版本：repo commit `2bfbdeae5d10`；HF depth v1-1 sha `9571e7123e258cf052b4e54241f17971c290e9a8`（lastModified 2025-05-20）；README 另载 LCM 版本 `prs-eth/marigold-depth-lcm-v1-0`（HF 读取 license apache-2.0，sha `04a73502f7fd8fc5e59947b9df3b2266d71d6849`）
5. 代码许可证：Apache-2.0（repo；README 记录 2023-12-19 更新为 Apache 2.0）
6. 模型权重许可证：`prs-eth/marigold-depth-v1-1` 模型卡为 **openrail++**（HF API）；`marigold-depth-lcm-v1-0` 模型卡显示 apache-2.0，但需按实际所用权重版本区分
7. 预训练模型来源：基于 Stable Diffusion 2 系生成模型微调（README/模型卡；基座模型许可需另行核实）
8. 主要第三方依赖：diffusers/transformers/PyTorch 等；Stable Diffusion 2 基座权重与相关组件条款需核对
9. 允许产品开发：openrail++ 含使用限制；需核对具体条款与基座许可，当前不能确定可直接产品化
10. 允许商业使用：需遵守 OpenRAIL++ 用途限制；不确定
11. 允许修改/转换：按 openrail++/Apache 条款分别核对
12. 允许随应用再分发：需附许可证与使用限制文件；不确定
13. 额外条款：OpenRAIL++ 使用限制；大型 diffusion 模型（HF 存储约 13.7 GB）
14. 未核实：基座权重（Stable Diffusion 2）具体许可、所用权重变体、显存/速度

**分级：B/C（不作首期；技术选型不推荐）**

### 2.5 MODNet

1. 官方仓库：https://github.com/ZHKKKe/MODNet （Apache-2.0；默认分支 master；commit `28165a451e46`，2022-07-29）
2. 项目主页：官方仓库（无单独官网记录）
3. 审计日期：2026-12-16
4. 版本：commit `28165a451e46`
5. 代码许可证：Apache-2.0
6. 模型权重许可证：README 明确 “The code, models, and demos in this repository (excluding GIF files under the folder `doc/gif`) are released under the Apache License 2.0 license.” → Apache-2.0（含仓库内 models/demos；需确认实际权重下载位置/文件）
7. 预训练模型来源：官方提供的 MODNet checkpoint（README 说明）
8. 主要第三方依赖：PyTorch 等；具体依赖清单/许可证以实际安装为准
9. 允许产品开发：是（README 明示）
10. 允许商业使用：是（Apache-2.0，README 明示）
11. 允许修改/转换：是
12. 允许随应用再分发：是（保留许可声明等）
13. 额外条款：较旧项目；仅人像 matting，非人主体未覆盖；GIF 目录例外
14. 未核实：具体权重文件名/哈希；训练数据集来源；多人/遮挡效果

**分级：A（人像首期候选）**

### 2.6 BiRefNet

1. 官方仓库：https://github.com/ZhengPeng7/BiRefNet （MIT；commit `0dcc78392cd6`，2026-12-15）
2. 模型卡：https://huggingface.co/ZhengPeng7/BiRefNet （sha `e2bf8e4460fc8fa32bba5ea4d94b3233d367b0e4`，license mit）；https://huggingface.co/ZhengPeng7/BiRefNet-matting （sha `eccde0a8cbdce7ac5fecfeb06340fe7b949e85d9`，license mit）
3. 审计日期：2026-12-16
4. 版本：repo commit `0dcc78392cd6`；HF 权重如上，lastModified 2026-02-04 / 2026-08-29
5. 代码许可证：MIT
6. 模型权重许可证：HF 模型卡 MIT；README 徽章与正文声明 released weights 可商用（须遵守 MIT，作者评估，非法律意见）
7. 预训练模型来源：官方作者发布的 HF 权重/GitHub release
8. 主要第三方依赖：PyTorch/transformers 等（具体版本与许可需随 B-02 环境记录）
9. 允许产品开发：README 明确可商用（须遵守 MIT）；产品评估前仍需法务/数据条款复核
10. 允许商业使用：README 明确 yes, see conditions（MIT）
11. 允许修改/转换：是（MIT）
12. 允许随应用再分发：是（MIT 要求保留版权与许可声明）
13. 额外条款：README「Commercial use of the Released Weights」章节有解释与免责声明；训练数据条款未审；模型体积较大（HF 存储 3.1 GB / matting 0.88 GB，含多种文件）
14. 未核实：训练数据许可；权重文件哈希；实际显存/速度

**分级：A（通用前景首选候选；条件复核）**

### 2.7 SAM / SAM2 / MobileSAM

**SAM**
1. 官方仓库：https://github.com/facebookresearch/segment-anything （Apache-2.0；commit `dca509fe793f`，2024-09-18）
2. 模型卡：https://huggingface.co/facebook/sam-vit-base （sha `70c1a07f894ebb5b307fd9eaaee97b9dfc16068f`，apache-2.0）
3. 审计日期：2026-12-16
4. 版本：repo commit `dca509fe793f`；HF 权重 sha 如上
5. 代码许可证：Apache-2.0
6. 模型权重许可证：Apache-2.0（HF 模型卡）
7. 预训练模型来源：Meta 官方发布
8. 主要第三方依赖：PyTorch 等
9. 是否允许产品开发：是（Apache-2.0）
10. 是否允许商业使用：是
11. 是否允许修改/转换：是
12. 是否允许随应用再分发：是（保留声明）
13. 额外条款：SAM 数据集（SA-1B）使用需另查；模型较重
14. 未核实：数据集/训练条款；提示策略与自动分割

**SAM2**
1. 官方仓库：https://github.com/facebookresearch/sam2 （Apache-2.0；commit `2b90b9f5ceec`，2024-12-16）
2. 模型卡：https://huggingface.co/facebook/sam2.1-hiera-small （sha `ee5bba1d82bb8749febdf90f45e84b687142ba03`，apache-2.0）
3. 审计日期：2026-12-16
4. 版本：repo commit `2b90b9f5ceec`；HF 权重 sha 如上
5. 代码许可证：Apache-2.0
6. 模型权重许可证：Apache-2.0（HF 模型卡）
7. 预训练模型来源：Meta 官方发布
8. 主要第三方依赖：PyTorch 等
9. 允许产品开发：是（Apache-2.0）
10. 允许商业使用：是
11. 允许修改/转换：是
12. 允许随应用再分发：是
13. 额外条款：模型/依赖较大；视频分割需额外工程
14. 未核实：训练数据条款；性能

**MobileSAM**
1. 官方仓库：https://github.com/ChaoningZhang/MobileSAM （Apache-2.0；commit `f706ad9c4eb7`，2026-05-05）
2. 权重来源：README 指向 Google Drive 链接
3. 审计日期：2026-12-16
4. 版本：commit `f706ad9c4eb7`
5. 代码许可证：Apache-2.0
6. 模型权重许可证：**UNKNOWN**（README 未单独明确权重许可）
7. 预训练来源：基于 SAM 蒸馏（README 描述）
8. 主要第三方依赖：PyTorch 等
9. 允许产品开发：需核实（代码满足；权重未知）
10. 允许商业使用：需核实
11. 允许修改/转换：代码是；权重需核实
12. 允许随应用再分发：需核实
13. 额外条款：权重经 Google Drive
14. 未核实：权重许可、哈希、数据条款

**分级：SAM/SAM2 = A（备选）；MobileSAM = B**

### 2.8 3D Photo Inpainting

1. 官方仓库：https://github.com/vt-vl-lab/3d-photo-inpainting （默认分支 master；commit `de0446740a37`，2021-06-21；GitHub API license=NOASSERTION/Other）
2. 项目主页：官方仓库（论文/项目链接见 README）
3. 审计日期：2026-12-16
4. 版本：commit `de0446740a37`
5. 代码许可证：仓库 README 明确 “This work is licensed under MIT License. See LICENSE for details.”；已读取 LICENSE 开头为 MIT License（Copyright 2020 Virginia Tech Vision and Learning Lab），并附 MiDaS 的 MIT 许可段落
6. 模型权重许可证：README 提供模型权重下载命令，但权重文件/检查点是否单独受 MIT 覆盖未明确 → `UNKNOWN`（按仓库声明暂视为项目 MIT 范围，但需补证）
7. 预训练模型来源：作者发布；README 提及 MiDaS、EdgeConnect 等组件
8. 主要第三方依赖：MiDaS（MIT）、EdgeConnect、pytorch-inpainting-with-partial-conv 等；部分依赖许可需逐一核对
9. 允许产品开发：代码 MIT 允许；**权重与依赖未核实前不能确认**
10. 允许商业使用：同上（需核实）
11. 允许修改/转换：代码 MIT 允许；权重待核
12. 允许随应用再分发：需包含许可与版权声明；权重条件待核
13. 额外条款：2020 年项目，README 环境要求 PyTorch 1.4 / CUDA 10.1（与现代 torch 2.8+cu128 不兼容，需迁移评估）；`require_midas` 等选项
14. 未核实：权重文件具体来源/hash/覆盖；所有第三方依赖许可；维护状态/安全风险

**分级：B（研究参考；不作首期依赖）**

### 2.9 3D Ken Burns Effect

1. 官方仓库：https://github.com/sniklaus/3d-ken-burns （默认分支 master；GitHub API license=NOASSERTION/Other；README/LICENSE 为 CC BY-NC-SA 4.0）
2. 项目主页：官方仓库/论文项目（由 Adobe Research 发布；README 声明）
3. 审计日期：2026-12-16
4. 版本：本次核实默认分支 HEAD（未记录 commit hash；可在 B-00 补充查询）
5. 代码许可证：**CC BY-NC-SA 4.0**（NonCommercial-ShareAlike）
6. 模型权重许可证：README/LICENSE 未单独区分；项目整体按 CC BY-NC-SA 4.0，权重亦不得假定可商用
7. 预训练模型来源：作者发布（README 提及深度估计等）；权重/数据许可未单独说明
8. 主要第三方依赖：PyTorch/CuPy/moviepy 等；数据集与依赖条款需另核
9. 允许产品开发：**否**（非商业）
10. 允许商业使用：**否**（CC BY-NC-SA）
11. 允许修改/转换：仅非商业且需署名、相同方式共享（BY-NC-SA）
12. 允许随应用再分发：仅非商业、需遵守 BY-NC-SA
13. 额外条款：数据集亦为 CC BY-NC-SA 4.0；仅可作为研究/方法参考，不能复制代码/权重进入产品
14. 未核实：确切 commit；权重是否另有条款（无论如何不得商用）

**分级：C（限研究用途，产品不可用）**

### 2.10 DepthFlow

1. 官方仓库：https://github.com/BrokenSource/DepthFlow （AGPL-3.0；默认分支 main；commit `4d002b49f0ee`，2026-11-13）
2. 项目主页：官方仓库
3. 审计日期：2026-12-16
4. 版本：commit `4d002b49f0ee`
5. 代码许可证：**AGPL-3.0**（GitHub API）
6. 模型权重许可证：项目自身不含生成模型权重（视使用深度模型而定）；依赖/预设模型条款需核对
7. 预训练模型来源：使用外部深度模型/API（需按实际配置核实）
8. 主要第三方依赖：Python 包及其依赖（具体以仓库清单为准）
9. 允许产品开发：AGPL-3.0 允许但要求衍生作品同样 AGPL、网络服务需提供源码；嵌入式产品集成不建议
10. 允许商业使用：AGPL 下可商用但强 copyleft 义务；不建议用于闭源/商业产品
11. 允许修改/转换：允许但衍生需 AGPL
12. 允许随应用再分发：需遵守 AGPL（提供源码等）
13. 额外条款：AGPL 网络服务条款；README/LICENSE 在本次镜像路径未取到（以 GitHub 元数据为准）
14. 未核实：README、具体依赖、模型配置；本报告建议不采用其代码

**分级：D（不建议采用）**

### 2.11 Flash3D

1. 官方仓库：https://github.com/eldar/flash3d （MIT；commit `bc1a3fa0b02f`，2026-11-25）
2. 项目主页：https://www.robots.ox.ac.uk/~vgg/research/flash3d/ （README 提供）
3. 审计日期：2026-12-16
4. 版本：commit `bc1a3fa0b02f`；LICENSE 加入于 2026-11-25（仓库元数据）
5. 代码许可证：MIT（GitHub API）
6. 模型权重许可证：**UNKNOWN**（README 提供 `misc.download_pretrained_models` 下载，未见权重独立许可声明；某些权重可能基于 RealEstate10K 训练数据）
7. 预训练模型来源：官方提供的 RealEstate10K 测试权重
8. 主要第三方依赖：CUDA 11.8、`nvcc`、PyTorch 等；README 要求定制 CUDA 扩展
9. 允许产品开发：需核实权重/依赖/训练数据
10. 允许商业使用：需核实
11. 允许修改/转换：代码 MIT；权重待核
12. 允许随应用再分发：需核实
13. 额外条款：单图前馈 3DGS，但 README 面向 RealEstate10K 评估；权重许可与 8 GB 可行性未验证
14. 未核实：权重许可、显存需求、输出格式、训练数据条款

**分级：B（研究储备；非首期）**

### 2.12 LGM

1. 官方仓库：https://github.com/3DTopia/LGM （MIT；commit `fe8d12cff8c8`，2024-04-03）
2. 权重：https://huggingface.co/ashawkey/LGM （HF 模型卡 license=mit，sha `bc0097d24ffc5efc2e6a216edd579128f85f53ab`，usedStorage 4,980,676,848 B）
3. 审计日期：2026-12-16
4. 版本：repo commit `fe8d12cff8c8`；HF sha 如上
5. 代码许可证：MIT（GitHub API 与 LICENSE 全文）
6. 模型权重许可证：MIT（HF 模型卡）
7. 预训练模型来源：`ashawkey/LGM` HF 权重（fp16 model）；README 说明依赖 MVDream/ImageDream 自动下载
8. 主要第三方依赖：MVDream、ImageDream、mvdream_diffusers、diff-gaussian-rasterization、xformers、nvdiffrast、PyTorch 2.1+cu118 等；这些依赖的代码/权重许可未核实
9. 允许产品开发：LGM 代码/权重 MIT，但依赖链与多视图扩散模型许可尚未核实 → 需核实
10. 允许商业使用：同上
11. 允许修改/转换：LGM 代码/权重 MIT；依赖待核
12. 允许随应用再分发：需遵守 MIT 与依赖许可
13. 额外条款：README 明确 “Inference takes about 10GB GPU memory (loading all imagedream, mvdream, and our LGM)” → 8 GB Laptop 不满足；需多视图扩散生成，属于 image-to-3D 管线而非纯单帧 3DGS
14. 未核实：依赖权重许可、单图质量、实际显存

**分级：B（许可链待核；显存与方案不匹配首期）**

### 2.13 引擎/查看器（非单帧生成器）

- **Brush**：https://github.com/ArthurBrussee/brush ，Apache-2.0，commit `d43bd1e6b232`；Spark/3DGS 训练/查看工具，面向多视图捕获，不是单帧预测器。可作为路线 B 后续训练/调试参考，不列入 B-00 推荐路线。
- **gsplat**：https://github.com/nerfstudio-project/gsplat ，Apache-2.0，commit `512d366b6707`；CUDA 高斯光栅化/训练库，不是单帧预测器。
- **SuperSplat Viewer**：https://github.com/playcanvas/supersplat-viewer ，MIT，commit `1f3e986b3278`；浏览器 3DGS 查看器。ML-SHARP 已集成，Freeze Motion 路线 B 若成立可复用为预览（MIT 允许，需保留许可声明；PlayCanvas Engine、meshoptimizer 等打包依赖许可见项目 README/许可证文件）。
- **Spark**：https://github.com/sparkjsdev/spark ，MIT，commit `f2dc8acaeda0`；Three.js 3DGS 渲染器，预览候选。
- 结论：这四项不能替代单帧 Gaussian 模型；只作为渲染/预览/训练基础设施记录。

### 2.14 基础设施依赖

| 依赖 | 本机现状 | 许可（需在分发前最终审计） | 备注 |
|---|---|---|---|
| ONNX Runtime | 1.32.0 已装于 ML-SHARP `.venv-cuda`（B-00 只读；B-01 不直接依赖它） | MIT（GitHub API，commit `cb88c1a81163`） | 跨平台推理候选；但 B-01 首选 PyTorch 路径需另装依赖（待批） |
| PyTorch | 2.8.0+cu128 已装 | 公开 LICENSE 为 BSD-3-Clause 风格（API 返回 NOASSERTION；分发前复核） | CUDA 轮子本身还包含 NVIDIA 组件许可；不得将其视为「全 MIT」 |
| OpenCV | 未安装 | Apache-2.0（GitHub API，commit `d9986e31bc33`） | 不是 B-01 必需；图像读写可用 Pillow/NumPy |
| FFmpeg | PATH 无 ffmpeg；已有 imageio-ffmpeg 内置 ffmpeg-win-x86_64-v7.1 | 取决于构建（LGPL/GPL 配置）；imageio-ffmpeg 附带二进制的许可需单独核对（`UNKNOWN`） | 视频编码阶段（B-02 以后）再审计具体二进制与配置 |
| WebGPU / Vulkan | 未检查/未安装 | 规范/驱动与 SDK 条款分别核对；不属本轮 | 未来 Android 渲染可选项 |

## 3. 需要禁止/暂缓进入正式候选的项目（按补充与 B-00 边界）

- **SHARP 官方权重 / ML-Sharp-QNN DLC**：AML-R 仅非商业科学研究/学术开发；A-01 已注明转换链未核实；**不进入 Freeze Motion 产品候选**；B-00 期间不重跑、不量化、不编译。
- **Depth Anything V2 Base/Large/Giant**：CC-BY-NC-4.0，仅研究；不要混用进产品。
- **3D Ken Burns**：CC BY-NC-SA 4.0；仅可研究参考，不能复制代码/权重进入产品。
- **DepthFlow**：AGPL-3.0；不建议嵌入产品（若仅学习算法思想，也应避免复制其代码）。
- **Marigold**：OpenRAIL++ 及 diffusion 基座条款未完全确认，且体量大；非首期。
- **MobileSAM**、**Flash3D**、**3D Photo Inpainting weights**、**LGM 依赖链**、**QNN SDK**：授权/依赖链存在 UNKNOWN，正式集成前必须补证。

## 4. 后续动作（仅建议）

1. 若批准 B-01：下载 Depth Anything V2 Small 后记录实际文件 SHA-256/大小，落盘到受控 cache；再核对其依赖包许可与 NOTICE；不改动 `.venv-cuda`。
2. 若要进入 B-02：先补齐 MODNet 权重文件来源/哈希；或按 BiRefNet 路线先做法务/数据条款复核；再记录实际依赖（PyTorch/transformers 等）的完整许可清单。
3. 若未来考虑路线 B：先解决 Flash3D 权重许可/显存验证，或 LGM 依赖链许可；SHARP 始终仅作研究基线，不作为产品候选。
4. 任何分发前（桌面/Android/服务器）对实际二进制依赖（FFmpeg、CUDA、PyTorch 轮子、ONNX Runtime、模型文件）做一次随构建清单的许可扫描；本矩阵不是法律意见。
