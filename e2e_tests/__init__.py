"""
Opaque-box, requirement-driven E2E verification suite for kids_games_vi.

Implements Tiers 1-4 verification across:
- Feed The Monster (FeedTheMonster_v1.8.0_vi.apk)
- Tux Paint (TuxPaint_v0.9.35_vi.apk)
- Candy Memory (CandyMemory_v1.7.0_vi.apk)

R5 hardware compliance: strictly sequential execution, single-slot APK handling
with gc.collect(), 1 MB streaming SHA-256, and capped JVM verification flags.
"""

from __future__ import annotations

import os

DEFAULT_KIDS_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

DEFAULT_SDK_TOOLS = (
    r"C:\Users\ADMIN\.gemini\antigravity\brain\24ecc44c-f12f-403e-95ea-2278658556b1"
    r"\scratch\android-sdk-mini\android-14"
)
DEFAULT_ANDROID_JAR = (
    r"C:\Users\ADMIN\.gemini\antigravity\brain\24ecc44c-f12f-403e-95ea-2278658556b1"
    r"\scratch\android-sdk-mini\android-13\android.jar"
)
DEFAULT_JDK_BIN = (
    r"C:\Users\ADMIN\.gemini\antigravity\brain\24ecc44c-f12f-403e-95ea-2278658556b1"
    r"\scratch\android-sdk-mini\jdk-17.0.21.0.2+1\bin"
)
DEFAULT_PLATFORM_TOOLS = (
    r"C:\Users\ADMIN\.gemini\antigravity\brain\24ecc44c-f12f-403e-95ea-2278658556b1"
    r"\scratch\platform-tools"
)
DEFAULT_KEYSTORE = (
    r"C:\Users\ADMIN\.gemini\antigravity\scratch\GCompris-qt-vi\dist\gcompris-vi.keystore"
)
KEYSTORE_ALIAS = "gcompris_vi"
KEYSTORE_PASS = "gcompris123"
EXPECTED_CERT_SHA256 = "5d008cf7aec583d7d477023b7ac4ddb41b4719fd05b4d6feb9313c031a145ec9"
PREFERRED_ADB_SERIAL = "d233b37a"

R5_APKSIGNER_VERIFY_JVM_ARGS = ["-Xmx64m", "-XX:+UseSerialGC"]
R5_APKSIGNER_SIGN_JVM_ARGS = ["-Xmx48m", "-XX:+UseSerialGC"]
R5_JAVA_TEST_JVM_ARGS = ["-Xmx128m", "-XX:+UseSerialGC"]
R5_GRADLE_ARGS = [
    "--no-daemon",
    "--max-workers=1",
    "-Dorg.gradle.jvmargs=-Xmx1024m -XX:+UseSerialGC",
]

APK_FILENAMES = {
    "ftm": "FeedTheMonster_v1.8.0_vi.apk",
    "tux": "TuxPaint_v0.9.35_vi.apk",
    "candy": "CandyMemory_v1.7.0_vi.apk",
}

APK_EXPECTED_PACKAGES = {
    "tux": "org.tuxpaint",
    "candy": "se.tube42.kidsmem.android",
}

REQUIRED_DOCS = (
    os.path.join("docs", "TUX_PAINT_INSPECTION.md"),
    os.path.join("docs", "VOICE_INVESTIGATION_REPORT.md"),
)

EXCLUDED_GAME_NAMES = (
    "lalumo",
    "sugarizer",
    "babbypaint",
    "colorbook",
    "letterbox",
)

EXCLUDED_PACKAGE_IDS = (
    "com.lalumo.app",
    "org.olpc_france.sugarizer",
    "dev.alexjyong.babbypaint",
    "com.sidhant.colorbook",
    "ch.cryptobit.letterbox",
)

VI_LOWER_73 = (
    "aàáảãạ"
    "ăằắẳẵặ"
    "âầấẩẫậ"
    "eèéẻẽẹ"
    "êềếểễệ"
    "iìíỉĩị"
    "oòóỏõọ"
    "ôồốổỗộ"
    "ơờớởỡợ"
    "uùúủũụ"
    "ưừứửữự"
    "yỳýỷỹỵ"
    "đ"
)
VI_UPPER_73 = VI_LOWER_73.upper()
VI_CHARSET_146 = VI_LOWER_73 + VI_UPPER_73

FTM_REQUIRED_OTHER_AUDIOS = (
    "Select-your-player.mp3",
    "are-you-sure.mp3",
    "watch-me-grow.mp3",
)

FTM_FORBIDDEN_DOMAINS = (
    "connect.facebook.net",
    "fbevents.js",
    "facebook.com/tr",
    "storage.googleapis.com/workbox-cdn",
    "workbox-cdn",
    "feedthemonster.curiouscontent.org",
    "googletagmanager.com",
    "google-analytics.com",
)

CANDY_BASELINE_SOUNDS = (
    "end.ogg",
    "hit0.ogg",
    "hit1.ogg",
    "no0.ogg",
    "no1.ogg",
    "no2.ogg",
    "start.ogg",
    "talk_hardness0.ogg",
    "talk_hardness1.ogg",
    "talk_hardness2.ogg",
    "talk_off.ogg",
    "talk_on.ogg",
    "yes0.ogg",
    "yes1.ogg",
    "yes2.ogg",
)
