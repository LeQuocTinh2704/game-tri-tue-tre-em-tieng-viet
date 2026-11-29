"""
Opaque-box, requirement-driven E2E verification suite for kids_games_vi.

Implements Tiers 1-4 verification across:
- Feed The Monster (FeedTheMonster_v1.8.0_vi.apk)
- Tux Paint (TuxPaint_v0.9.35_vi.apk)
- Candy Memory (CandyMemory_v1.7.0_vi.apk)
- GCompris (GCompris-TiengViet-FullVoice.apk)

R5 hardware compliance: strictly sequential execution, single-slot APK handling
with gc.collect(), 1 MB streaming SHA-256, and capped JVM verification flags.
"""

from __future__ import annotations

import os

DEFAULT_KIDS_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_GCOMPRIS_CANDIDATES = (
    os.path.join(DEFAULT_KIDS_DIR, "gcompris-qt-vi"),
    os.path.join(DEFAULT_KIDS_DIR, "GCompris-qt-vi"),
    os.path.join(os.path.dirname(DEFAULT_KIDS_DIR), "GCompris-qt-vi"),
)
DEFAULT_GCOMPRIS_DIR = os.environ.get("GCOMPRIS_DIR") or next(
    (p for p in _GCOMPRIS_CANDIDATES if os.path.isdir(p)), _GCOMPRIS_CANDIDATES[0]
)
DEFAULT_GCOMPRIS_APK = os.environ.get(
    "GCOMPRIS_APK",
    os.path.join(DEFAULT_GCOMPRIS_DIR, "dist", "GCompris-TiengViet-FullVoice.apk"),
)
DEFAULT_BASELINE_SNAPSHOT = os.path.join(
    os.path.dirname(os.path.abspath(__file__)),
    "baselines",
    "edge_tts_baseline_sha256.json",
)

ANDROID_SDK_MINI = os.environ.get("ANDROID_SDK_MINI", "")
DEFAULT_SDK_TOOLS = os.environ.get(
    "ANDROID_BUILD_TOOLS", os.path.join(ANDROID_SDK_MINI, "android-14")
)
DEFAULT_ANDROID_JAR = os.environ.get(
    "ANDROID_PLATFORM_JAR", os.path.join(ANDROID_SDK_MINI, "android-13", "android.jar")
)
DEFAULT_JDK_BIN = os.environ.get(
    "ANDROID_JDK_BIN", os.path.join(ANDROID_SDK_MINI, "jdk-17.0.21.0.2+1", "bin")
)
DEFAULT_PLATFORM_TOOLS = os.environ.get(
    "ANDROID_PLATFORM_TOOLS", os.path.join(ANDROID_SDK_MINI, "platform-tools")
)
DEFAULT_KEYSTORE = os.environ.get("ANDROID_KEYSTORE", "")
KEYSTORE_ALIAS = os.environ.get("ANDROID_KEY_ALIAS", "gcompris_vi")
KEYSTORE_PASS = os.environ.get("ANDROID_KEYSTORE_PASS", "")
EXPECTED_CERT_SHA256 = "5d008cf7aec583d7d477023b7ac4ddb41b4719fd05b4d6feb9313c031a145ec9"
PREFERRED_ADB_SERIAL = os.environ.get("ANDROID_SERIAL", "")

R5_APKSIGNER_VERIFY_JVM_ARGS = ["-Xmx64m", "-XX:+UseSerialGC"]
R5_APKSIGNER_SIGN_JVM_ARGS = ["-Xmx48m", "-XX:+UseSerialGC"]
R5_JAVA_TEST_JVM_ARGS = ["-Xmx64m", "-XX:+UseSerialGC"]
R5_GRADLE_ARGS = [
    "--no-daemon",
    "--max-workers=1",
    "-Dorg.gradle.jvmargs=-Xmx1024m -XX:+UseSerialGC",
]

APK_FILENAMES = {
    "ftm": "FeedTheMonster_v1.8.0_vi.apk",
    "tux": "TuxPaint_v0.9.35_vi.apk",
    "candy": "CandyMemory_v1.7.0_vi.apk",
    "gcompris": os.path.join("..", "GCompris-qt-vi", "dist", "GCompris-TiengViet-FullVoice.apk"),
}

APK_EXPECTED_PACKAGES = {
    "ftm": "vn.kids.feedthemonster",
    "tux": "org.tuxpaint",
    "candy": "se.tube42.kidsmem.android",
    "gcompris": "net.gcompris.full",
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
FTM_EXPECTED_MP3_COUNT = 103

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

CANDY_SFX_SOUNDS = (
    "end.ogg",
    "hit0.ogg",
    "hit1.ogg",
    "no0.ogg",
    "no1.ogg",
    "no2.ogg",
    "start.ogg",
    "yes0.ogg",
    "yes1.ogg",
    "yes2.ogg",
)

CANDY_SPOKEN_SOUNDS = (
    "talk_hardness0.ogg",
    "talk_hardness1.ogg",
    "talk_hardness2.ogg",
    "talk_off.ogg",
    "talk_on.ogg",
    "guide_intro.ogg",
    "guide_mismatch0.ogg",
    "guide_mismatch1.ogg",
    "guide_almost.ogg",
    "guide_win0.ogg",
    "guide_win1.ogg",
    "guide_tier_normal.ogg",
    "guide_tier_hard.ogg",
)

# Backward-compatible 15-file baseline list (10 SFX + 5 talk_*)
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

# Tux Paint R1/R3 customization & localization constants
TUX_SOLE_LAUNCHER_ACTIVITY = "org.tuxpaint.tuxpaintActivity"
TUX_HIDDEN_ACTIVITIES = ("org.tuxpaint.ConfigActivity",)

TUX_ACTIVE_TOOLS_9 = (
    ("brush", "brush.png", "Paint"),
    ("stamp", "stamp.png", "Stamp"),
    ("lines", "lines.png", "Lines"),
    ("shapes", "shapes.png", "Shapes"),
    ("fill", "fill.png", "Fill"),
    ("magic", "magic.png", "Magic"),
    ("undo", "undo.png", "Undo"),
    ("redo", "redo.png", "Redo"),
    ("eraser", "eraser.png", "Eraser"),
)

TUX_REMOVED_TOOLS_7 = (
    ("text", "text.png", "Text"),
    ("label", "label.png", "Label"),
    ("new", "new.png", "New"),
    ("open", "open.png", "Open"),
    ("save", "save.png", "Save"),
    ("print", "print.png", "Print"),
    ("quit", "quit.png", "Quit"),
)

TUX_COLORS_17 = (
    "black",
    "dark_grey",
    "light_grey",
    "white",
    "red",
    "orange",
    "yellow",
    "light_green",
    "dark_green",
    "sky_blue",
    "blue",
    "lavender",
    "purple",
    "pink",
    "brown",
    "tan",
    "beige",
)

TUX_COLOR_LABELS_17 = (
    "Black!",
    "Dark grey! Some people spell it \u201cdark gray\u201d.",
    "Light grey! Some people spell it \u201clight gray\u201d.",
    "White!",
    "Red!",
    "Orange!",
    "Yellow!",
    "Light green!",
    "Dark green!",
    "Sky blue!",
    "Blue!",
    "Lavender!",
    "Purple!",
    "Pink!",
    "Brown!",
    "Tan!",
    "Beige!",
)

TUX_ALLOWLIST_MO_MSGIDS = frozenset(
    {
        ",.?!",
        "017",
        "Aa",
        "Hangul",
        "Hiragana",
        "Katakana",
        "OK",
        "Picasso",
        "TV",
        "Tux Paint",
    }
)

TUX_STALE_BRUSH_TERMS = ("chổi", "của em", "chuột")
TUX_BASELINE_PANEL_W_2400 = 172
TUX_BASELINE_BTN_2400 = 86
TUX_EXPECTED_STAMP_DESCS = 951
TUX_EXPECTED_DIGIT_OGGS = 10
TUX_EXPECTED_SFX_OGGS = 136
TUX_EXPECTED_BRUSH_TXTS = 21
TUX_EXPECTED_UI_TOOLS = 9
TUX_EXPECTED_UI_COLORS = 20
TUX_EXPECTED_UI_OPTIONS = 293
TUX_EXPECTED_UI_INSTRUCTIONS = 29
TUX_EXPECTED_UI_VOICES = 351

TUX_NON_TRANSLATABLE_ARSC_STRINGS = frozenset(
    {
        "string/app_name",
        "string/app_config",
        "string/app_contact",
    }
)

TUX_CONFIG_ONLY_ARSC_STRINGS = frozenset(
    {
        "string/Allow_printing",
        "string/Allow_sysfonts",
        "string/Ask",
        "string/BTPerms",
        "string/Button_size",
        "string/Colors_rows",
        "string/Complexity",
        "string/Data_dir",
        "string/Disable_screen_saver",
        "string/Enable_autosave",
        "string/Enable_newcolorsfirst",
        "string/Enable_sound",
        "string/Enable_startblank",
        "string/Enable_stereo",
        "string/Export_dir",
        "string/Export_warn",
        "string/Groupmagictools",
        "string/Hide_Cursor",
        "string/Language",
        "string/New",
        "string/Orient",
        "string/Osk_layout",
        "string/Print_delay",
        "string/Replace",
        "string/Save_approach",
        "string/Save_dir",
        "string/Stamp_rotation",
        "string/Stamp_rotation_disabled",
        "string/Stamp_rotation_enabled",
        "string/autosave_disabled",
        "string/autosave_enabled",
        "string/back_from_import",
        "string/cancel",
        "string/cursor_hide",
        "string/cursor_show",
        "string/destination",
        "string/groupmagictools",
        "string/newcolorsfirsttoggle_false",
        "string/newcolorsfirsttoggle_true",
        "string/next",
        "string/ok",
        "string/orient_landscape",
        "string/orient_portrait",
        "string/previous",
        "string/print_disabled",
        "string/print_enabled",
        "string/requestrevoquebt",
        "string/screensaver_disabled",
        "string/screensaver_enabled",
        "string/sound_disabled",
        "string/sound_enabled",
        "string/startblanktoggle_false",
        "string/startblanktoggle_true",
        "string/stereo_disabled",
        "string/stereo_enabled",
        "string/sysfonts_disabled",
        "string/sysfonts_enabled",
        "string/textselect",
        "string/ungroupmagictools",
    }
)

TUX_REQUIRED_RUNTIME_ARSC_STRINGS = frozenset(
    {
        "string/Request_motivation",
        "string/Request_btmotivation",
        "string/request_understood",
        "string/BlueTooth_allowed",
        "string/BlueTooth_denied",
        "string/Files_installed",
        "string/Files_notinstalled",
        "string/title_activity_import_data",
        "string/please_select",
        "string/document_choose",
        "string/Selected_file",
        "string/proceed",
        "string/none",
        "string/Button_select",
    }
)

# GCompris & VieNeu-TTS R2/R3 constants
GCOMPRIS_EXPECTED_OGG_COUNT = 271
VIENEU_VOICE_ID = "Trúc Ly"
BASELINE_SNAPSHOT_UTC = "2026-11-29T08:33:00Z"

FORBIDDEN_AD_SDK_MARKERS = (
    b"com/google/android/gms/ads",
    b"com/facebook/ads",
    b"com/unity3d/ads",
    b"com/applovin",
    b"com/ironsource",
    b"com/appsflyer",
    b"com/adjust/sdk",
    b"com/chartboost",
    b"com/vungle",
    b"io/branch",
)

FORBIDDEN_OFFLINE_PERMISSIONS = (
    "android.permission.INTERNET",
    "android.permission.ACCESS_NETWORK_STATE",
    "com.google.android.gms.permission.AD_ID",
    "android.permission.ACCESS_ADSERVICES_AD_ID",
    "android.permission.ACCESS_FINE_LOCATION",
    "android.permission.ACCESS_COARSE_LOCATION",
)

GCOMPRIS_ALLOWED_BASELINE_PERMISSIONS = frozenset(
    {
        "android.permission.READ_EXTERNAL_STORAGE",
        "android.permission.WRITE_EXTERNAL_STORAGE",
        "android.permission.ACCESS_WIFI_STATE",
        "android.permission.CHANGE_WIFI_MULTICAST_STATE",
        "android.permission.WAKE_LOCK",
        "android.permission.INTERNET",
        "android.permission.ACCESS_NETWORK_STATE",
    }
)
