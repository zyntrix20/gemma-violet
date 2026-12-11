import org.jetbrains.kotlin.gradle.dsl.JvmTarget

plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
}

android {
    namespace = "com.dwpstudio.app"
    compileSdk = 36

    defaultConfig {
        applicationId = "com.dwpstudio.app"
        minSdk = 26
        targetSdk = 36
        versionCode = (System.getenv("GITHUB_RUN_NUMBER") ?: "1").toInt()
        versionName = "1.0.${System.getenv("GITHUB_RUN_NUMBER") ?: "0"}"
    }

    // Постоянный ключ, чтобы новые версии ставились поверх старых.
    signingConfigs {
        create("release") {
            storeFile = file("dwpstudio.jks")
            storePassword = "dwpstudio-store"
            keyAlias = "dwpstudio"
            keyPassword = "dwpstudio-store"
        }
    }

    buildTypes {
        release {
            isMinifyEnabled = false
            signingConfig = signingConfigs.getByName("release")
        }
    }

    // Страница редактора берётся из tools/dwp-studio: один исходник для браузера и приложения.
    sourceSets["main"].assets.srcDir(rootProject.file("tools/dwp-studio"))

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
}

kotlin {
    compilerOptions {
        jvmTarget.set(JvmTarget.JVM_17)
    }
}

dependencies {
    implementation("androidx.core:core-ktx:1.16.0")
    implementation("androidx.activity:activity-ktx:1.10.1")
    implementation("androidx.webkit:webkit:1.12.1")
}
