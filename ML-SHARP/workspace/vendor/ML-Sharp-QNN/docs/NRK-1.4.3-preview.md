# NRK Spatial 1.4.3-preview

2026-12-25 · [打开 GitHub 发布页](https://github.com/Mark7-auto/NRK-Research-Lab/releases/tag/spatial-v1.4.3-preview) · [直接下载 APK](https://github.com/Mark7-auto/NRK-Research-Lab/releases/download/spatial-v1.4.3-preview/NRK-Spatial-1.4.3-preview-11-e75e482064.apk)

**Android 12 及以上 · arm64-v8a · 需要支持 QNN HTP 的骁龙设备 · 调试签名研究预览版**

APK 约 148 MB。首次准备时，应用会从上游下载约 659 MB 的核心模型，建议连接 Wi-Fi 并预留 3 GB。权重不包含在 APK 或本次 GitHub 发布附件中。无需电脑、手动转换模型或单独下载 AnyCalib。

> [Apple SHARP 模型许可](https://github.com/apple/ml-sharp/blob/main/LICENSE_MODEL)限定非商业科学研究和学术开发，明确排除产品开发及商业使用。请在下载前确认用途符合许可。应用内「查看模型许可」可离线阅读原文。

## 第一次使用

1. 在[发布页](https://github.com/Mark7-auto/NRK-Research-Lab/releases/tag/spatial-v1.4.3-preview)的 **Assets** 中选择 `NRK-Spatial-1.4.3-preview-11-e75e482064.apk`。下载后在手机上打开安装。已安装同签名旧版的用户可以直接更新，保留原数据。签名冲突时请先保留原应用并备份数据。
2. 打开 **NRK Spatial**。首页会检查本机 HTP、对应运行库和可用空间。已准备好模型的用户可以直接选图。
3. 点击 **准备空间模型**。应用会下载、逐文件校验 SHA-256，并在手机上依次编译 5 个模型。保持应用在前台。测试机首次编译约 4 分 50 秒，网络用时另计。单个文件可能超过两分钟，界面会显示已用时间。
4. 看到 **空间模型已就绪** 后，点「选择图片」，按系统提示授权所需的照片，选一张前后景清晰的 JPEG。点「运行推理」，完成后点「预览 3D」。准备完成后可以离线处理。
5. 在预览中拖动或使用底部摇杆移动。点击右侧箭头可收起工具栏，底部中央的透明摇杆仍可操作。左上角「轻量补偿」可切到「精细补偿」。画面露边时点「回中」。

## 下载或编译中断

- 中国大陆系统地区默认优先 HF-Mirror，其他地区优先 Hugging Face。可以在「设置 → 模型下载源」指定首选源。连接失败会尝试另一源。
- 暂停或重启后点「继续准备」。支持断点的服务器会从已保存位置继续。若服务器忽略断点，应用会重新下载当个文件。错误后点「重试」，已完成的文件会复用。
- 如果显示未检测到可用 HTP，应用会在下载前停止。天玑等非高通平台暂不支持这条准备流程。存储空间不足时先腾出空间，再点「重新检测」。
- 校验不通过的下载不会进入编译。若本地已有同名但不同版本的模型，应用会保留它。请到「模型」核对并备份，再按需处理冲突文件。

## 与旧版本的关系

- 包名 `com.sharp.qnn`，版本码 11。沿用 1.4.2-preview 的签名证书。旧版桌面名为 SHARP QNN，新版改用 NRK Spatial 和橙色图层图标。安装时不需要卸载旧版或清空数据。
- 已经安装 1.4.2 且暂不升级时，可在「设置 → 模型下载源」选好源，再进入「模型 → 下载 W8A16」。下载完点击「一键编译」，完成后返回主页选图。
- 本版保持 [1.4.2 的相机与空间补偿](NRK-1.4.2-preview.md)。单图无法还原所有遮挡区域，大幅位移仍可能出现露边、孔洞或拉伸。Live 多帧补全未启用。

## 实测记录

| 项目 | 结果 |
|---|---|
| 从空目录准备 | OPPO PMA110，Android 17，HTP V81。首选 HF-Mirror，5 个下载文件的 SHA-256 全部与固定清单相符 |
| 首次编译 | PE 25.736 秒，IE 24.814 秒，REST A 25.263 秒，REST B 73.888 秒，REST C 140.180 秒，合计 289.881 秒 |
| 重启与续传 | 完成前两个文件后重启，只需再传约 47 MB。另一次测试用 8 MiB 前缀验证 HTTP 206，再在真实传输中暂停。更新测试包后，服务器从第 16,931,994 字节继续 |
| 文件复用 | 续传的 REST A 重新通过校验，只重编这一个文件，用时 23.862 秒。再覆盖同签名测试包，5 份 DLC 和 5 份编译文件的哈希均未改变 |
| 推理和预览 | 工程内同一张建筑 JPEG 三次 QNN 推理为 10.040、10.178、10.211 秒。点云每次均为 1,179,648 点、66,061,086 字节，SHA-256 完全一致。已用查看器加载生成的点云 |
| 发布包 | 在 Android 17 模拟器上从 1.4.2 覆盖安装，中文与镜像偏好保留，无 HTP 时未下载模型。检查了窄屏深色模式 |
| 自动化 | 25 项模型准备测试和 33 项查看器回归通过。Android Lint 0 个错误、48 个警告，涉及未用资源、依赖版本及平台兼容性等 |

真机使用独立包名和工程样片，避免改变已有应用和读取相册。首次准备和重启续传分别在本轮不同构建中验证。最终测试包复核了本地模型复用、离线许可和推理。公开包保留原包名，24 个原生库与 8 个查看器文件均同 1.4.2。未进行多机型、长时功耗、可选 AnyCalib 下载实测。双源故障切换和损坏输入使用本地 HTTP 测试覆盖。

## 校验与复现

安装包共 148,194,753 字节，APK v2 验签通过。SHA-256 为

`e75e4820644f424ebc8d0ff52f7df7374104659327a586dc77296a2d76b104a1`

应用从 [kjcpc/ML-Sharp-QNN 的固定修订版](https://huggingface.co/kjcpc/ML-Sharp-QNN/tree/cc712e2be0ee925beda4d8a83e2fcac0e8a4d161/dlc/w8a16) 获取基于 Apple SHARP 的 W8A16 量化衍生模型。本机把 5 个 DLC 编译为设备专用 QNN 图。下载清单共 658,635,400 字节，详见 [ModelCatalog.kt](../app/src/main/java/com/sharp/qnn/data/ModelCatalog.kt)。校验通过后才将临时文件转为模型文件。可选 AnyCalib 焦距建议约 639 MB，单独下载。

本地具备匹配原生依赖、JDK 21、Android SDK 和 Gradle 8.14.3 时，在 Android 工程目录执行

```powershell
gradle -PspatialPreview=true -PspatialLab=false :app:assembleDebug :app:testDebugUnitTest :app:lintDebug
```

完整传输测试读取环境变量 `NRK_W8A16_TEST_DIR` 指定的本地五文件目录，未提供时仅跳过这一项。查看器测试从仓库根目录执行 `node --test tools/spatial-tests/*.test.mjs`。

## 依赖与许可

Apple Machine Learning Research Model is licensed under the Apple Machine Learning Research Model License Agreement.

请阅读[模型许可原文](../app/src/main/assets/licenses/Apple-SHARP-LICENSE_MODEL.txt)、[上游说明](../README_zh.md)、[应用 GPLv3 许可](../LICENSE)和[查看器许可](../app/src/main/assets/viewer/LICENSES.txt)。APK 包含单独许可的 QNN 运行库。仓库不附带完整 QNN SDK 或模型权重。
