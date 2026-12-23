import java.io.FileInputStream
import java.util.Properties

plugins {
    id("com.android.application")
    // The Flutter Gradle Plugin must be applied after the Android and Kotlin Gradle plugins.
    id("dev.flutter.flutter-gradle-plugin")
}

val keystoreProperties = Properties().apply {
    val kpFile = rootProject.file("key.properties")
    if (kpFile.exists()) {
        FileInputStream(kpFile).use { load(it) }
    }
}

val envKeystorePath = System.getenv("ANDROID_KEYSTORE_PATH")?.trim().orEmpty()
val envStorePassword = System.getenv("ANDROID_KEYSTORE_PASSWORD")?.trim().orEmpty()
val envKeyAlias = System.getenv("ANDROID_KEY_ALIAS")?.trim().orEmpty()
val envKeyPassword = System.getenv("ANDROID_KEY_PASSWORD")?.trim().orEmpty()

val releaseStoreFilePath = keystoreProperties.getProperty("storeFile")?.trim()?.takeIf { it.isNotEmpty() }
    ?: envKeystorePath.takeIf { it.isNotEmpty() }
val hasReleaseSigning = releaseStoreFilePath != null &&
    file(releaseStoreFilePath).exists() &&
    ((keystoreProperties.getProperty("storePassword")?.isNotEmpty() == true) || envStorePassword.isNotEmpty()) &&
    ((keystoreProperties.getProperty("keyAlias")?.isNotEmpty() == true) || envKeyAlias.isNotEmpty())

android {
    namespace = "com.naqaatilawah.naqaa_tilawah"
    compileSdk = maxOf(flutter.compileSdkVersion, 35)
    ndkVersion = flutter.ndkVersion

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }

    defaultConfig {
        applicationId = "com.naqaatilawah.naqaa_tilawah"
        minSdk = maxOf(flutter.minSdkVersion, 24)
        targetSdk = maxOf(flutter.targetSdkVersion, 35)
        versionCode = flutter.versionCode
        versionName = flutter.versionName
    }

    signingConfigs {
        if (hasReleaseSigning) {
            create("release") {
                storeFile = file(releaseStoreFilePath!!)
                storePassword = keystoreProperties.getProperty("storePassword") ?: envStorePassword
                keyAlias = keystoreProperties.getProperty("keyAlias") ?: envKeyAlias
                keyPassword = keystoreProperties.getProperty("keyPassword")?.takeIf { it.isNotEmpty() }
                    ?: envKeyPassword.ifEmpty { storePassword }
            }
        }
    }

    packaging {
        resources {
            excludes += "/META-INF/{AL2.0,LGPL2.1}"
        }
        jniLibs {
            useLegacyPackaging = true
            keepDebugSymbols.add("**/libpython.zip.so")
        }
    }

    buildTypes {
        release {
            proguardFiles(
                getDefaultProguardFile("proguard-android-optimize.txt"),
                "proguard-rules.pro"
            )
            signingConfig = if (hasReleaseSigning) {
                signingConfigs.getByName("release")
            } else {
                signingConfigs.getByName("debug")
            }
        }
    }
}

kotlin {
    compilerOptions {
        jvmTarget = org.jetbrains.kotlin.gradle.dsl.JvmTarget.JVM_17
    }
}

dependencies {
    implementation("io.github.junkfood02.youtubedl-android:library:0.18.1")
}

flutter {
    source = "../.."
}
