import java.util.Properties

plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
}

android {
    namespace = "com.karalia.analizlia"
    compileSdk = 35

    defaultConfig {
        applicationId = "com.karalia.analizlia"
        minSdk = 26
        targetSdk = 35
        versionCode = 4
        versionName = "1.3"
    }

    // İmza bilgileri depoda tutulmaz: imza/imza.properties (gitignore'da)
    val imzaDosyasi = rootProject.file("imza/imza.properties")
    val imza = Properties().apply { if (imzaDosyasi.exists()) imzaDosyasi.inputStream().use { load(it) } }
    signingConfigs {
        create("kisisel") {
            if (imzaDosyasi.exists()) {
                storeFile = rootProject.file("imza/" + imza.getProperty("dosya"))
                storePassword = imza.getProperty("sifre")
                keyAlias = imza.getProperty("takma_ad")
                keyPassword = imza.getProperty("sifre")
            }
        }
    }

    buildTypes {
        release {
            isMinifyEnabled = false
            if (imzaDosyasi.exists()) signingConfig = signingConfigs.getByName("kisisel")
        }
    }
    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
    kotlinOptions { jvmTarget = "17" }
}

dependencies {
    implementation("androidx.core:core-ktx:1.13.1")
    implementation("androidx.appcompat:appcompat:1.7.0")
    implementation("androidx.webkit:webkit:1.12.1")
    implementation("androidx.work:work-runtime-ktx:2.9.1")
    implementation("androidx.activity:activity-ktx:1.9.3")
    implementation("com.google.mlkit:text-recognition:16.0.1")
}
