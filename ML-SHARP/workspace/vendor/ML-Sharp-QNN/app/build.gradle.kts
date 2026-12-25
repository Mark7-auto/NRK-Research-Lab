plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
    id("org.jetbrains.kotlin.plugin.compose")
    id("com.google.devtools.ksp")
}

// 本地重建说明 / Local rebuild note
// 本机没有 QNN SDK 与 NDK, 因此不再编译 C++ 部分: 预编译的 libsharp_qnn.so 与 QNN HTP 库
// 放在 src/main/jniLibs/arm64-v8a, Hexagon skel 放在 src/main/assets/qnn_skel。
// This machine has neither the QNN SDK nor the NDK, so the native layer is not compiled
// here: the prebuilt libsharp_qnn.so and QNN HTP libraries live in src/main/jniLibs and
// the Hexagon skel libraries in src/main/assets/qnn_skel.
//
// 调试签名库优先取 ANDROID_USER_HOME 下的 debug.keystore
// The debug keystore is taken from ANDROID_USER_HOME when that is set.
val debugKeystoreDir: String = System.getenv("ANDROID_USER_HOME")
    ?: (System.getProperty("user.home") + "/.android")

android {
    namespace = "com.sharp.qnn"
    compileSdk = 36
    ndkVersion = "28.2.13676358"

    defaultConfig {
        applicationId = "com.sharp.qnn"
        minSdk = 31
        targetSdk = 35
        versionCode = 4
        versionName = "1.3.0-preview"
        manifestPlaceholders["sharpLabel"] = "@string/app_name"
        val lab = providers.gradleProperty("spatialLab").orNull == "true"
        val preview = providers.gradleProperty("spatialPreview").orNull == "true"
        buildConfigField("boolean", "DEVICE_FILL", (lab || preview).toString())
        if (preview && !lab) {
            versionCode = 11
            versionName = "1.4.3-preview"
        }
        if (lab) {
            applicationId = "com.sharp.qnn.lab"
            manifestPlaceholders["sharpLabel"] = "Spatial Lab 1.4.3"
            versionCode = 9
            versionName = "1.4.3-lab"
        }

        ndk {
            abiFilters += "arm64-v8a"
        }
    }

    // 签名配置: Release 使用调试密钥库 (开发测试用)
    // Signing config: Release uses the debug keystore (for development testing)
    signingConfigs {
        create("release") {
            storeFile = file("$debugKeystoreDir/debug.keystore")
            storePassword = "android"
            keyAlias = "androiddebugkey"
            keyPassword = "android"
        }
    }

    buildTypes {
        release {
            isMinifyEnabled = true
            isShrinkResources = true
            signingConfig = signingConfigs.getByName("release")
            proguardFiles(
                getDefaultProguardFile("proguard-android-optimize.txt"),
                "proguard-rules.pro"
            )
        }
    }

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
    kotlin {
        compilerOptions {
            jvmTarget.set(org.jetbrains.kotlin.gradle.dsl.JvmTarget.JVM_17)
        }
    }

    buildFeatures {
        compose = true
        buildConfig = true
    }

    // 避免 .so 打包冲突
    packaging {
        jniLibs {
            useLegacyPackaging = true
            // QNN 的 .so 不参与 link, 仅打包
        }
        resources {
            excludes += "/META-INF/{AL2.0,LGPL2.1}"
        }
    }

    sourceSets {
        getByName("main") {
            jniLibs.srcDirs("src/main/jniLibs")
        }
    }

    externalNativeBuild {
        cmake {
            path = file("src/main/cpp/ort_bridge/CMakeLists.txt")
            version = "3.22.1"
        }
    }
}

dependencies {
    testImplementation("junit:junit:4.13.2")

    // Compose BOM
    val composeBom = platform("androidx.compose:compose-bom:2025.06.01")
    implementation(composeBom)
    androidTestImplementation(composeBom)

    // Core
    implementation("androidx.core:core-ktx:1.15.0")
    implementation("androidx.lifecycle:lifecycle-runtime-ktx:2.8.7")
    implementation("androidx.lifecycle:lifecycle-viewmodel-compose:2.8.7")
    implementation("androidx.activity:activity-compose:1.9.3")

    // Compose
    implementation("androidx.compose.ui:ui")
    implementation("androidx.compose.ui:ui-graphics")
    implementation("androidx.compose.ui:ui-tooling-preview")
    implementation("androidx.compose.material3:material3")
    implementation("androidx.compose.material:material-icons-extended")
    implementation("androidx.navigation:navigation-compose:2.8.5")

    // DataStore (模型元数据持久化)
    implementation("androidx.datastore:datastore-preferences:1.1.1")

    // 文档/文件选择
    implementation("androidx.documentfile:documentfile:1.0.1")

    // EXIF 读取 (焦距等信息)
    implementation("androidx.exifinterface:exifinterface:1.3.7")

    debugImplementation("androidx.compose.ui:ui-tooling")
}

