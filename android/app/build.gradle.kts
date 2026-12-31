import java.security.KeyStore

plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
}

// Both apps share one version, stored in pc/ccnc/__init__.py.
val appVersion: String = rootProject.file("../pc/ccnc/__init__.py").readText()
    .let { Regex("""__version__ = "(\d+\.\d+\.\d+)"""").find(it) }
    ?.groupValues?.get(1)
    ?: error("__version__ not found in pc/ccnc/__init__.py")
val (major, minor, patch) = appVersion.split(".").map { it.toInt() }

// Permanent signing key. Without it (PRs, local builds) we sign with the debug key:
// such an APK installs but cannot update a release version.
val keystorePath: String? = System.getenv("CCNC_KEYSTORE")?.takeIf { it.isNotBlank() }
val keystorePassword: String = System.getenv("CCNC_KEYSTORE_PASSWORD").orEmpty()

android {
    namespace = "com.ccnc.mirror"
    compileSdk = 36

    defaultConfig {
        applicationId = "com.ccnc.mirror"
        // Android 10+: required to capture system audio (AudioPlaybackCapture)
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
                // Windows picks the key name in the .pfx itself, so take the only key in the file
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
