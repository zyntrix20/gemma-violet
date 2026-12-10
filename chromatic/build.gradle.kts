import org.jetbrains.kotlin.gradle.dsl.JvmTarget

plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
}

android {
    namespace = "com.fnf.chromatic"
    compileSdk = 36

    defaultConfig {
        applicationId = "com.fnf.chromatic"
        minSdk = 26
        targetSdk = 36
        versionCode = (System.getenv("GITHUB_RUN_NUMBER") ?: "1").toInt()
        versionName = "1.0.${System.getenv("GITHUB_RUN_NUMBER") ?: "0"}"
    }

    // Постоянный ключ, чтобы новые версии ставились поверх старых.
    signingConfigs {
        create("release") {
            storeFile = file("chromatic.jks")
            storePassword = "chromatic-store"
            keyAlias = "chromatic"
            keyPassword = "chromatic-store"
        }
    }

    buildTypes {
        release {
            isMinifyEnabled = false
            signingConfig = signingConfigs.getByName("release")
        }
    }

    // Страница генератора берётся прямо из tools/fnf-chromatic: один исходник для сайта и приложения.
    sourceSets["main"].assets.srcDir(rootProject.file("tools/fnf-chromatic"))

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
