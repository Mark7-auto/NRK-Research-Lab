# NRK Spatial

## Android 1.4.1-preview

[Android 工程](ML-SHARP/workspace/vendor/ML-Sharp-QNN) 基于 [ML-Sharp-QNN](https://github.com/kjckangshifu/ML-Sharp-QNN)，保留[上游许可](ML-SHARP/workspace/vendor/ML-Sharp-QNN/LICENSE)。端侧预览可在轻量补偿、原始模型和增强补偿之间切换。自动运镜保留，触摸接管，设置页已移除两个外链按钮。

构建时使用 Gradle 参数 `-PspatialPreview=true`，包名 `com.sharp.qnn`，版本号 9。仓库不含私人照片、模型权重、设备签名密钥及完整原生运行库。需另行准备匹配的原生依赖与模型。自行签名的构建不能直接覆盖其他签名的安装包。

在仓库根目录运行 `node --test tools/spatial-tests/*.test.mjs` 检查相机控制。历史文档中的本地链接依赖原开发环境。

[开发交接与自检](DEEPSEEK_HANDOFF.md)

- [手机空间照片与 Windows 参考实现](ML-SHARP/workspace)
- [相机、深度与定格运镜实验](ResearchLab/prototypes)
- [观看 B-03A.1 对照](ResearchLab/prototypes/freeze-motion-b03a1/v2/index.html)
- [OPPO 1.2.2 留样](ML-SHARP/delivery/2026-12-17-OPPO-preview-1.2.2)

本目录为本地整合工作区。下级文档保留了原始研究时的路径，开发时请先读根目录交接报告。
