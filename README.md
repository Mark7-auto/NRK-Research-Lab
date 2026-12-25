# NRK Research Lab

## NRK Spatial 1.4.3-preview

[直接下载 Android APK](https://github.com/Mark7-auto/NRK-Research-Lab/releases/download/spatial-v1.4.3-preview/NRK-Spatial-1.4.3-preview-11-e75e482064.apk) · [发布页与校验文件](https://github.com/Mark7-auto/NRK-Research-Lab/releases/tag/spatial-v1.4.3-preview) · [首次使用教程与测试](https://github.com/Mark7-auto/NRK-Research-Lab/blob/spatial/1.4.3-preview/ML-SHARP/workspace/vendor/ML-Sharp-QNN/docs/NRK-1.4.3-preview.md) · [源码](https://github.com/Mark7-auto/NRK-Research-Lab/tree/spatial/1.4.3-preview)

需要 Android 12 及以上、arm64-v8a 和支持 QNN HTP 的骁龙设备。安装后打开 NRK Spatial，在首页点「准备空间模型」。应用会下载约 659 MB 的核心模型，校验后在手机上编译。建议连接 Wi-Fi，预留 3 GB。完成后即可离线选图、推理和预览。

这是使用调试签名的研究预览版，APK 不含权重。[Apple SHARP 模型许可](https://github.com/apple/ml-sharp/blob/main/LICENSE_MODEL)限定非商业科学研究和学术开发，排除产品开发和商业使用。

### 历史版本

[NRK Spatial 1.4.2-preview 发布页](https://github.com/Mark7-auto/NRK-Research-Lab/releases/tag/spatial-v1.4.2-preview) · [源码与真机测试](https://github.com/Mark7-auto/NRK-Research-Lab/tree/spatial/1.4.2-preview)

[NRK Spatial Android 1.4.1-preview 源码与说明](https://github.com/Mark7-auto/NRK-Research-Lab/tree/spatial/1.4.1-preview)

以下为早期研究记录。

独立技术研究、技术储备与原型验证项目。本仓库只保存研究文档、经批准的原型和可复现的实验记录；NRK 正式 Android / Web 代码不在本仓库内，也不会被本仓库直接修改。

## 当前状态（2026-12-15）

- 阶段：P0 项目建立与资料审计（进行中）
- 仓库位置：`E:\NRK-Research-Lab`（用户确认建于 E 盘）
- 首个对接原型：ML-SHARP（位于 `F:\ML-SHARP`，作为 Spatial S1 单帧基线候选；大文件不入库，仅登记清单与证据引用）
- 下一步：P0 开源项目审计（含 SHARP / ML-Sharp-QNN 专项）、Live Analyzer 设计与样本准备

## 文档导航

| 文档 | 路径 | 说明 |
|---|---|---|
| 项目章程 | `docs/charter/NRK_Research_Lab_项目章程与技术预研路线_V1.0.md` | 治理依据与原始路线 V1.0 |
| 详细计划表 | `ROADMAP.md` | P0–P6 分阶段任务、交付、验收、依赖与粗估 |
| 技术规划 | `docs/architecture/2026-12-15-technical-plan.md` | 总体架构、模块拆分、接口契约、安全与评价体系 |
| 状态快照 | `STATUS.md` | 当前进展、阻塞与下一步 |
| 决策记录 | `decisions/ADR-0001-project-boundary.md` | 项目边界与工作区决策 |

## 原则（依据章程）

- 独立仓库、独立环境、独立端口，不与 NRK 正式项目共享未验证代码
- 先审计、再验证、后集成；未经批准不下载大型模型、不安装大规模依赖
- 默认本地处理；Local Worker 默认只监听 `127.0.0.1`；局域网访问必须显式开启并认证
- 不提交大型模型、原始照片、缓存和构建产物；模型用 manifest 记录来源、版本、哈希和许可证
- 所有研究内容标注状态：`CONFIRMED` / `VERIFIED` / `DOC-VERIFIED` / `HYPOTHESIS` / `PROPOSED` / `BLOCKED` / `REJECTED` / `DEFERRED` / `UNKNOWN`

## 与 ML-SHARP 的关系

ML-SHARP 项目已完成 Android QNN 离线单帧 3DGS 推理的 P0 验证（OPPO Find X9 Ultra，5 轮中位 14.042 s）与 App 内 WebGL2 预览。在本实验室中它定位为：

- Spatial 方向 S1 单帧基线（对照实验 A 组）
- Local Worker 的 Spatial 引擎候选（Windows CUDA 版）
- 跨平台预览器来源（WebGL2 3D 预览）

它的许可是研究基线级别的（Android 移植 GPL-3.0；Apple 模型及衍生权重限非商业科学研究与学术开发），不能未经授权进入 NRK 正式项目。它也不包含 Live Analyzer、多帧重建和深度先验能力，这些是实验室需要新做的方向。
