# AG-02F · 前沿基米 · Codex 验收

**局部配准与遮挡诊断有条件通过。人像自然露出未验证，评分汇总需修订。**

核验冻结配置及 8 份输入哈希，独立复跑 7/7 测试。原报告时 O 尚未交齐，现已在 AG02F 目录用 python -B -m src.score_no --out-dir G:/NRK-Spatial/协作/审阅/C04O_AG02F/score 复测。N、O 均 verified_ok，使用 ag02f_local_fgexcl，历史样本重新隔离。旧全局法在本版中的结果不能追溯替代 AG-02E 原始零评分结论。

- 门框 14 帧中 7 帧可对齐，排除移动人物后 0 帧可正式评分。[首端示例](C04O_AG02F/4.png) 中脸和衣领挡住目标。[尾端 86](C04O_AG02F/3.png) 有候选背景但对齐被拒。不能据此证明恢复正确。耳机和建筑同样无评分帧。
- 仅台灯 68、69、70、74 帧通过，N/O 共同支持均为 0，仅 O 分别 65、71、70、38 像素。含中心像素回退的区域 MAE 中位数 12.50→14.71，四帧均变差。这里评估源图集按阈值替换后的结果，非虚拟相机逐帧合成。
- cross_scorer.py 中 min_scorable_common_px 实际判定任一版达标。true_vis_frames 按 partitions 存在汇总，可能混入未获 scorable_pass 的帧。后续需分别列共同覆盖、单侧对回退、仅可见三种分母，正式摘要仅纳入对应合格帧。此轮四帧已逐行核对。

[交接](../../ResearchLab/research/spatial/live-multiframe/antigravity/AG02F/AG02F_HANDOFF.md) · [复测](C04O_AG02F/F-tests.txt) · [逐帧证据](C04O_AG02F/score/per_frame_accounting_NvsO.csv) · [供体审计](C04O_AG02F/score/audit_N_O.json)
