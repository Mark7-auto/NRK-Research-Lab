# NRK Research Lab 状态快照

- 更新日期：2026-12-15
- 当前阶段：P0（项目建立与资料审计）——进行中
- 项目边界：研究实验室独立仓库；不修改 NRK 正式 Android / Web 项目

## 已完成（`VERIFIED`）

| 项 | 位置/结果 |
|---|---|
| 独立仓库与工作区 | `E:\NRK-Research-Lab`（用户确认建于 E 盘） |
| 章程存档 | `docs/charter/NRK_Research_Lab_项目章程与技术预研路线_V1.0.md` |
| 详细计划表 | `ROADMAP.md`（P0–P6 任务、交付、验收、依赖、粗估；S1 储备待办；里程碑） |
| 技术规划 | `docs/architecture/2026-12-15-technical-plan.md` |
| 边界与工作区决策 | `decisions/ADR-0001-project-boundary.md`（Accepted） |
| 基础导航与忽略规则 | `README.md`、`.gitignore` |

## 进行中（P0）

| 任务 | 状态 |
|---|---|
| RL-P0-03 SHARP / ML-Sharp-QNN 专项审计 | `PROPOSED`（未开始） |
| RL-P0-04a/b/c 其余候选开源项目审计 | `PROPOSED`（未开始） |
| RL-P0-05 许可证矩阵 | `PROPOSED`（未开始） |
| RL-P0-06 架构选项 | `PROPOSED`（未开始） |
| RL-P0-07 项目状态基线 | `PROPOSED`（未开始） |

## 关键阻塞

- Live Analyzer（P1）：`BLOCKED` —— 等待用户提供 20–30 张真实 Live Photo 样本副本（含失败案例）及存放位置/保留策略。
- ML-SHARP 真机任务（RL-S1-07/08/09/10）：`BLOCKED` —— 当前 `adb devices` 无设备连接。
- ML-SHARP release 签名（RL-S1-06）：`BLOCKED` —— `E:\NRKDev\android-user\debug.keystore` 存在性未确认（检查被环境文件安全规则拦截，未绕过）。
- 依赖安装与模型下载：需逐项用户批准；当前未安装、未下载。

## 已实测基线（来自 ML-SHARP，`VERIFIED`）

- Android QNN 离线单帧推理（OPPO Find X9 Ultra / PMA110）：5 轮端到端 12.898–17.264 s，中位 14.042 s。
- 输出：每轮固定 589,824 顶点、33,030,941 B PLY。
- 大图短板：46.2 MB 图 Decode 4502 ms。
- App 内 WebGL2 预览：60–90 fps（589k splat）。
- Windows CUDA 参考：`p0-a.ply` 1,179,648 顶点、66,061,086 B。

## 下一步

1. 用户审阅并批准 `ROADMAP.md` 与技术规划。
2. 启动 P0 审计（仅文档/上游调研，无大型下载、无安装），优先 RL-P0-03。
3. 用户提供 Live 样本，解锁 P1。
4. 在获批前提下，优先处理 ML-SHARP S1 中无需真机的待办（RL-S1-01 大图解码前降采样、RL-S1-03 计时与 `run.json`）。

## 待用户确认

- Live 样本是否可提供、存放位置与保留期限。
- 是否立即开始 P0 审计。
- 是否先做 ML-SHARP S1 无设备待办（如 RL-S1-01）。
- 依赖安装与模型下载的审批方式。
- 手机何时连接。
