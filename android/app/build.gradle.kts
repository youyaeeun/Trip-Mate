plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
    id("org.jetbrains.kotlin.plugin.compose")
}

val debugUrl = providers.gradleProperty("tripMateApiUrl").orElse("http://127.0.0.1:8000").get()
val releaseUrl = providers.gradleProperty("tripMateReleaseUrl").orElse("https://tripmate.invalid").get()
require(Regex("""https?://[A-Za-z0-9.\-]+(?::[0-9]+)?/?""").matches(debugUrl)) {
    "tripMateApiUrl must be an HTTP(S) origin, for example http://127.0.0.1:8000"
}
require(Regex("""https://[A-Za-z0-9.\-]+(?::[0-9]+)?/?""").matches(releaseUrl)) {
    "tripMateReleaseUrl must be an HTTPS origin."
}

android {
    namespace = "com.tripmate.app"
    compileSdk = 35

    defaultConfig {
        applicationId = "com.tripmate.app"
        minSdk = 26
        targetSdk = 35
        versionCode = 1
        versionName = "0.1.0"
    }
    buildTypes {
        debug { buildConfigField("String", "API_URL", "\"$debugUrl\"") }
        release { buildConfigField("String", "API_URL", "\"$releaseUrl\"") }
    }
    buildFeatures {
        compose = true
        buildConfig = true
    }
    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
}

kotlin {
    compilerOptions {
        jvmTarget.set(org.jetbrains.kotlin.gradle.dsl.JvmTarget.JVM_17)
    }
}

dependencies {
    implementation(platform("androidx.compose:compose-bom:2025.05.01"))
    implementation("androidx.activity:activity-compose:1.10.1")
    implementation("androidx.lifecycle:lifecycle-viewmodel-ktx:2.9.0")
    implementation("androidx.lifecycle:lifecycle-viewmodel-compose:2.9.0")
    implementation("androidx.compose.foundation:foundation")
    implementation("androidx.compose.ui:ui")
    implementation("androidx.compose.material3:material3")
    implementation("androidx.compose.material:material-icons-core")
    implementation("com.squareup.okhttp3:okhttp:4.12.0")
}
