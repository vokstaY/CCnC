import java.security.KeyStore

plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
}

// Версия одна на оба приложения и хранится в pc/ccnc/__init__.py.
val appVersion: String = rootProject.file("../pc/ccnc/__init__.py").readText()
    .let { Regex("""__version__ = "(\d+\.\d+\.\d+)"""").find(it) }
    ?.groupValues?.get(1)
    ?: error("Не найдена __version__ в pc/ccnc/__init__.py")
val (major, minor, patch) = appVersion.split(".").map { it.toInt() }

// Постоянный ключ подписи. Без него (PR, локальная сборка) подписываем debug-ключом:
// такой APK ставится, но не обновляет версию из релиза.
val keystorePath: String? = System.getenv("CCNC_KEYSTORE")?.takeIf { it.isNotBlank() }
val keystorePassword: String = System.getenv("CCNC_KEYSTORE_PASSWORD").orEmpty()

android {
    namespace = "com.ccnc.mirror"
    compileSdk = 36

    defaultConfig {
        applicationId = "com.ccnc.mirror"
        // Android 10+: нужен для захвата системного звука (AudioPlaybackCapture)
        minSdk = 29
        targetSdk = 36
        versionCode = major * 10000 + minor * 100 + patch
        versionName = appVersion
    }

    signingConfigs {
        if (keystorePath != null) {
            create("release") {
                storeFile = file(keystorePath)
                storeType = "PKCS12"
                storePassword = keystorePassword
                keyPassword = keystorePassword
                // Windows сам придумывает имя ключа в .pfx, поэтому берём единственный ключ файла
                keyAlias = KeyStore.getInstance("PKCS12").run {
                    file(keystorePath).inputStream().use { load(it, keystorePassword.toCharArray()) }
                    aliases().toList().first { isKeyEntry(it) }
                }
            }
        }
    }

    buildTypes {
        release {
            isMinifyEnabled = false
            signingConfig = signingConfigs.getByName(if (keystorePath != null) "release" else "debug")
        }
    }

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
    kotlinOptions {
        jvmTarget = "17"
    }
}
