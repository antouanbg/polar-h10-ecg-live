plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
    id("com.chaquo.python")
}

android {
    namespace = "bg.novacom.polarh10"
    compileSdk = 34

    defaultConfig {
        applicationId = "bg.novacom.polarh10"
        minSdk = 26
        targetSdk = 34
        versionCode = 28
        versionName = "0.12.0"
        ndk { abiFilters += listOf("arm64-v8a") }
    }
    buildTypes {
        release { isMinifyEnabled = false }
    }
    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
    kotlinOptions { jvmTarget = "17" }
}

chaquopy {
    defaultConfig {
        version = "3.10"
        pip { install("numpy") }
    }
}

dependencies {
    implementation("com.github.polarofficial:polar-ble-sdk:5.1.0")
    implementation("io.reactivex.rxjava3:rxjava:3.1.6")
    implementation("io.reactivex.rxjava3:rxandroid:3.0.2")
    implementation("androidx.core:core-ktx:1.12.0")
}
