# NRK Spatial

## Android 1.4.2-preview

[下载 APK 和校验文件](https://github.com/Mark7-auto/NRK-Research-Lab/releases/tag/spatial-v1.4.2-preview) · [真机测试与已知限制](ML-SHARP/workspace/vendor/ML-Sharp-QNN/docs/NRK-1.4.2-preview.md) · [Android 工程](ML-SHARP/workspace/vendor/ML-Sharp-QNN)

打开空间预览后点左上角的「轻量补偿」切换到「精细补偿」。它在手机上按场景调整局部补点，符合条件时修正平面几何。点同一位置可依次查看原始模型、增强补偿并回到轻量。切换时保持机位方便对照，触摸画面即可继续移动。右侧箭头可收起工具栏，底部中央的透明摇杆仍可使用。

预览包为 `com.sharp.qnn`，版本码 10，Android 12 及以上、arm64-v8a，使用调试签名。模型权重需单独准备。仅测试一台高通手机，其他硬件的兼容性和速度尚待验证。签名不匹配时请保留原安装和用户数据。

本工程基于 [ML-Sharp-QNN](https://github.com/kjckangshifu/ML-Sharp-QNN)，保留[上游许可](ML-SHARP/workspace/vendor/ML-Sharp-QNN/LICENSE)。源码分支不含用户原片、模型权重、设备签名私钥和完整原生运行库。准备匹配的原生依赖后，在 Android 工程目录使用 `gradle -PspatialPreview=true -PspatialLab=false :app:assembleDebug` 构建。仓库根目录可运行 `node --test tools/spatial-tests/*.test.mjs` 检查相机控制。

[开发交接与自检](DEEPSEEK_HANDOFF.md)

- [手机空间照片与 Windows 参考实现](ML-SHARP/workspace)
- [相机、深度与定格运镜实验](ResearchLab/prototypes)
- [观看 B-03A.1 对照](ResearchLab/prototypes/freeze-motion-b03a1/v2/index.html)
- [OPPO 1.2.2 留样](ML-SHARP/delivery/2026-12-17-OPPO-preview-1.2.2)

本目录为本地整合工作区。下级文档保留了原始研究时的路径，开发时请先读根目录交接报告。
