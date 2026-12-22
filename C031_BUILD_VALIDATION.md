# C-03.1 Android Debug APK 构建验证

- 日期：2026-12-17
- 范围：整合 C-01～C-03.1 查看器改动后的首次 Android Debug APK 编译验证。
- 结论：构建成功；APK 已校验包名、版本、签名证书、ABI/原生库与查看器资源，`virtual-camera.js` 已实际打包且与源码逐字节哈希一致。
- 边界：**未安装 APK、未卸载应用、未操作手机、未清数据；未进行 Android 真机运行验证。**

## 1. 构建方式

- 工具：`G:\NRK-Spatial\ML-SHARP\workspace\sharp-android-build.ps1`（未带 `-Install`）。
- 最终成功命令（本机工具 shell 实为 Windows PowerShell 5.1；直接 `&` 调用被 ExecutionPolicy 拦截，`pwsh` 命令不存在，因此使用系统 `powershell.exe` 以 Bypass 仅执行该脚本）：

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File 'G:\NRK-Spatial\ML-SHARP\workspace\sharp-android-build.ps1'
```

- 工作目录：`G:\NRK-Spatial\ML-SHARP\workspace`
- 脚本内固定工具链：
  - Gradle：`E:\NRKDev\toolchain\gradle-8.14.3\bin\gradle.bat`
  - JDK：`E:\NRKDev\toolchain\jdk21`
  - Gradle 缓存：`E:\NRKDev\cache\gradle`
  - Android 用户目录：`E:\NRKDev\android-user`
  - Android SDK：`E:\NRKDev\Sdk`
- Gradle 任务：`:app:assembleDebug`（`--no-daemon -q`）。
- 两次前置失败仅因 shell 执行策略/命令名，非代码或工程错误：
  1. `& : 无法加载文件 ...sharp-android-build.ps1，因为在此系统上禁止运行脚本`（`PSSecurityException`）；
  2. `pwsh : 无法将“pwsh”项识别为...`（`CommandNotFoundException`）。
- 最终构建退出码 0；构建过程只有 SDK XML version 4 warning 等非错误告警；apksigner 运行时的 Java `System::loadLibrary` restricted-method 警告非验签失败。
- 脚本未覆盖任何历史 APK：输出目录 `ML-SHARP\outputs\local-builds` 原先不存在，本次以时间戳生成新文件。

## 2. APK 基本信息

| 项目 | 值 |
|---|---|
| 输出路径 | `G:\NRK-Spatial\ML-SHARP\outputs\local-builds\sharp-20261217-125428072.apk` |
| 文件大小 | **147,881,684 bytes**（约 141.0 MiB） |
| SHA-256 | `20A016EB71A51CBA4F59CD8E6110E96136CA9BF9455D3A362B30614697D36A08` |
| 包名 | `com.sharp.qnn` |
| versionCode / versionName | `3` / `1.2.2`（保留原包名与版本） |
| minSdk / targetSdk / compileSdk | 31 / 35 / 36 |
| 应用名 | SHARP QNN |
| debuggable | 是（Debug 构建） |
| 原生 ABI | `arm64-v8a` |
| 启动 Activity | `com.sharp.qnn.MainActivity` |

包名、版本与权限信息由 `aapt2 dump badging` 读取；完整输出见 `G:\NRK-Spatial\tools\spatial-tests\apk-validation.txt`。

## 3. 签名证书

`apksigner verify --verbose --print-certs`（Android SDK build-tools 36.0.0）结果：**Verifies**。

| 项目 | 值 |
|---|---|
| 签名方案 | v2 = true；v1/v3/v3.1/v4 = false |
| Signer 数量 | 1 |
| 证书 DN | `C=US, O=Android, CN=Android Debug` |
| 证书 SHA-256 | `c8f64545e563a60fa19d1e210eb42613107dcea14eb651f138a3dd54af68987d` |
| 证书 SHA-1 | `31a89bb237a359b7bfbee4433f15627df5c7802c` |
| 证书 MD5 | `d5c202dc16ddd85d339180f4ff7e5ab4` |
| 密钥算法 / 长度 | RSA / 2048 bits |
| 公钥 SHA-256 | `b5415cd380310c152b9ff7b6b1eebfbef3b91b3d392bec067b2a9635ab239366` |

为 Android Debug 签名（调试证书），后续如需发布版签名应另行配置，不与本 Debug 验证混淆。

## 4. 原生库

APK 中 `lib/arm64-v8a/` 共 24 个条目：

- QNN：`libQnnHtp.so`、`libQnnHtpNetRunExtensions.so`、`libQnnHtpPrepare.so`、`libQnnHtpV68CalculatorStub.so`、`libQnnHtpV68Stub.so`、`libQnnHtpV69CalculatorStub.so`、`libQnnHtpV69Stub.so`、`libQnnHtpV73CalculatorStub.so`、`libQnnHtpV73Stub.so`、`libQnnHtpV75CalculatorStub.so`、`libQnnHtpV75Stub.so`、`libQnnHtpV79CalculatorStub.so`、`libQnnHtpV79Stub.so`、`libQnnHtpV81CalculatorStub.so`、`libQnnHtpV81Stub.so`、`libQnnModelDlc.so`、`libQnnSystem.so`、`libsharp_qnn.so`
- 运行时/推理：`libonnxruntime.so`、`libort_bridge.so`、`libomp.so`、`libc++_shared.so`
- AndroidX/DataStore：`libandroidx.graphics.path.so`、`libdatastore_shared_counter.so`

原生库清单与 C-01 前工程保持一致，未改动模型推理流程或原生源码。

## 5. 查看器资源与 `virtual-camera.js` 打包确认

APK 内 `assets/viewer/`：

| APK 内文件 | 字节数 |
|---|---:|
| `assets/viewer/LICENSES.txt` | 2,742 |
| `assets/viewer/controls.css` | 4,225 |
| `assets/viewer/controls.js` | 39,230 |
| `assets/viewer/index.css` | 8,328 |
| `assets/viewer/index.html` | 32,327 |
| `assets/viewer/index.js` | 3,406,309 |
| `assets/viewer/splat.js` | 25,280 |
| `assets/viewer/virtual-camera.js` | 42,600 |

从 APK 解出到 `G:\NRK-Spatial\tools\spatial-tests\apk-extract\` 后逐文件 SHA-256 对照源目录 `ML-SHARP/workspace/vendor/ML-Sharp-QNN/app/src/main/assets/viewer/`：

| 文件 | 源码 / APK SHA-256（两者一致） | 字节数 | 一致 |
|---|---|---|---:|---|
| `virtual-camera.js` | `7F646832516692F3E7A3E6668315D2A737C052EAFC1D6224126C165191504888` | 42,600 | 是 |
| `controls.js` | `51D3F538B9311B7ACBCDDB7C1C5F1A8E766481A45F27E29FC5F54D24379E778E` | 39,230 | 是 |
| `controls.css` | `CFD3BF8F3A563DA6257A6CCE029DB7C31CD77065C950465C407E1E7FC47A6FBB` | 4,225 | 是 |
| `index.js` | `9D32426C21AEC97CC30D8CB3991852D3BC92E5EA72CF2263130C5802814AD0CD` | 3,406,309 | 是 |
| `index.html` | `5351C3F58CFE8DE4B31674155CCBC1F28A4DE19114534AB84616E17A019D864F` | 32,327 | 是 |

**结论：`virtual-camera.js` 已实际打包进 APK，且 C-03.1 的 `controls.js`、`controls.css`、`virtual-camera.js` 与通过 21 项单元测试的源文件完全一致。** `index.js` 未修改，哈希与源文件一致（仍为大型打包文件原样）。

## 6. 验证命令与证据

- `Get-FileHash -Algorithm SHA256`：APK 大小与哈希（见上表）。
- `aapt2 dump badging`：包名、版本、SDK、ABI、权限。
- `apksigner.bat verify --verbose --print-certs`：签名与证书。
- `tar -tf` / 解压 + `Get-FileHash`：`assets/viewer` 列表、哈希对照、`lib/arm64-v8a` 条目。
- 原始日志：`tools/spatial-tests/apk-validation.txt`
- 解压目录：`tools/spatial-tests/apk-extract/`
- 构建脚本：`ML-SHARP/workspace/sharp-android-build.ps1`

## 7. 未验证 / 限制

- 未执行 `adb install`，未启动 APK；运行期权限、WebView 资源加载（虽然静态资源哈希确认在包内）、真机 GPU/QNN 推理与传感器行为均未验证。
- `PlyPreviewServer.kt` 的 `/virtual-camera.js` 路由已通过 Gradle 编译；运行期仍待真机确认。
- Debug 签名仅用于本地验证，不用于发布。
