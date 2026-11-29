"""
Synthetic & preview-derived test fixtures for e2e_tests self-tests.

All artifacts are created strictly inside caller-owned TemporaryDirectory() paths
and cleaned up automatically when the TemporaryDirectory exits.
"""

from __future__ import annotations

import glob
import json
import os
import struct
import tempfile
import zipfile
from typing import Dict, List, Optional, Tuple

from e2e_tests import (
    CANDY_BASELINE_SOUNDS,
    DEFAULT_KEYSTORE,
    FTM_REQUIRED_OTHER_AUDIOS,
    KEYSTORE_ALIAS,
    KEYSTORE_PASS,
    R5_APKSIGNER_SIGN_JVM_ARGS,
    VI_CHARSET_146,
)
from e2e_tests.common import ToolPaths, run_cmd

PREVIEW_APKS_DIR = (
    r"C:\Users\ADMIN\.gemini\antigravity\brain\24ecc44c-f12f-403e-95ea-2278658556b1"
    r"\scratch\apks\preview"
)
PREVIEW_TUX_APK = os.path.join(PREVIEW_APKS_DIR, "TuxPaint_v0.9.35.apk")
PREVIEW_CANDY_APK = os.path.join(PREVIEW_APKS_DIR, "CandyMemory_v1.7.0.apk")
PREVIEW_FTM_APK = os.path.join(PREVIEW_APKS_DIR, "FeedTheMonster_Preview.apk")
PREVIEW_LALUMO_APK = os.path.join(PREVIEW_APKS_DIR, "Lalumo_v7.2.apk")


def build_mo_bytes(catalog: Dict[str, str]) -> bytes:
    """Compile a dict of msgid->msgstr into standard GNU gettext .mo binary bytes."""
    items = sorted(catalog.items(), key=lambda kv: kv[0].encode("utf-8"))
    n = len(items)
    orig_tab_offset = 28
    trans_tab_offset = orig_tab_offset + n * 8
    data_offset = trans_tab_offset + n * 8

    orig_entries: List[Tuple[int, int]] = []
    trans_entries: List[Tuple[int, int]] = []
    blobs: List[bytes] = []
    cur = data_offset

    for k, _v in items:
        b = k.encode("utf-8")
        orig_entries.append((len(b), cur))
        blobs.append(b + b"\x00")
        cur += len(b) + 1

    for _k, v in items:
        b = v.encode("utf-8")
        trans_entries.append((len(b), cur))
        blobs.append(b + b"\x00")
        cur += len(b) + 1

    header = struct.pack(
        "<IIIIIII",
        0x950412DE,
        0,
        n,
        orig_tab_offset,
        trans_tab_offset,
        0,
        0,
    )
    orig_tab = b"".join(struct.pack("<II", ln, off) for ln, off in orig_entries)
    trans_tab = b"".join(struct.pack("<II", ln, off) for ln, off in trans_entries)
    return header + orig_tab + trans_tab + b"".join(blobs)


def generate_distinct_audio_clips(
    tools: ToolPaths,
    out_dir: str,
    fmt: str,
    count: int,
    seg_sec: float = 0.25,
) -> List[bytes]:
    """
    Generate `count` distinct valid 44100 Hz mono audio clips (.mp3 or .ogg)
    using a single sequential ffmpeg segment invocation.
    """
    os.makedirs(out_dir, exist_ok=True)
    total_dur = count * seg_sec + 0.1
    pat = os.path.join(out_dir, f"seg_%03d.{fmt}")
    codec_args = (
        ["-b:a", "64k"]
        if fmt == "mp3"
        else ["-c:a", "libvorbis", "-b:a", "96k"]
    )
    cmd = [
        tools.ffmpeg_exe,
        "-v",
        "error",
        "-f",
        "lavfi",
        "-i",
        f"aevalsrc=0.4*sin(2*PI*(300+8*floor(t/{seg_sec}))*t):s=44100:d={total_dur:.2f}",
        "-ar",
        "44100",
        "-ac",
        "1",
        *codec_args,
        "-map_metadata",
        "-1",
        "-f",
        "segment",
        "-segment_time",
        f"{seg_sec:.2f}",
        "-y",
        pat,
    ]
    rc, _out, err = run_cmd(cmd, timeout=60)
    if rc != 0:
        raise RuntimeError(f"ffmpeg segment generation failed: {err}")
    files = sorted(glob.glob(os.path.join(out_dir, f"seg_*.{fmt}")))[:count]
    if len(files) < count:
        raise RuntimeError(f"Expected {count} {fmt} segments, got {len(files)}")
    clips: List[bytes] = []
    for fp in files:
        with open(fp, "rb") as f:
            clips.append(f.read())
    return clips


def generate_silent_ogg(tools: ToolPaths, out_dir: str, dur_sec: float = 1.0) -> bytes:
    """Synthesize a valid 44100 Hz mono Ogg Vorbis clip of pure digital silence (anullsrc)."""
    os.makedirs(out_dir, exist_ok=True)
    out_path = os.path.join(out_dir, "silent_anullsrc.ogg")
    cmd = [
        tools.ffmpeg_exe,
        "-v",
        "error",
        "-f",
        "lavfi",
        "-i",
        "anullsrc=r=44100:cl=mono",
        "-t",
        f"{dur_sec:.2f}",
        "-c:a",
        "libvorbis",
        "-b:a",
        "96k",
        "-y",
        out_path,
    ]
    rc, _out, err = run_cmd(cmd, timeout=30)
    if rc != 0:
        raise RuntimeError(f"ffmpeg anullsrc generation failed: {err}")
    with open(out_path, "rb") as f:
        return f.read()


def load_real_fonts() -> Tuple[bytes, bytes]:
    """Read real Roboto-Regular.ttf and DejaVu default_font.ttf from preview APKs."""
    with zipfile.ZipFile(PREVIEW_TUX_APK, "r") as zt:
        tux_font = zt.read("assets/data/fonts/default_font.ttf")
    with zipfile.ZipFile(PREVIEW_CANDY_APK, "r") as zc:
        candy_font = zc.read("assets/fonts/Roboto-Regular.ttf")
    return tux_font, candy_font


def build_apk(
    out_apk: str,
    tools: ToolPaths,
    package: str,
    version_code: int,
    version_name: str,
    target_sdk: int,
    activity_name: str,
    exported: Optional[bool],
    entries: Dict[str, Tuple[bytes, int]],
    sign: bool = True,
    align: bool = True,
) -> None:
    """
    Assemble, optionally zipalign, and optionally v1+v2+v3 sign a genuine Android APK
    using aapt2 link + zipalign + apksigner.jar.
    `entries` maps zip_path -> (bytes, compress_type).
    """
    os.makedirs(os.path.dirname(os.path.abspath(out_apk)), exist_ok=True)
    exp_attr = ""
    if exported is True:
        exp_attr = ' android:exported="true"'
    elif exported is False:
        exp_attr = ' android:exported="false"'

    with tempfile.TemporaryDirectory() as td:
        manifest_path = os.path.join(td, "AndroidManifest.xml")
        with open(manifest_path, "w", encoding="utf-8") as f:
            f.write(
                f'''<?xml version="1.0" encoding="utf-8"?>
<manifest xmlns:android="http://schemas.android.com/apk/res/android"
    package="{package}"
    android:versionCode="{version_code}"
    android:versionName="{version_name}">
    <uses-sdk android:minSdkVersion="21" android:targetSdkVersion="{target_sdk}" />
    <application android:label="FixtureApp">
        <activity android:name="{activity_name}"{exp_attr}>
            <intent-filter>
                <action android:name="android.intent.action.MAIN" />
                <category android:name="android.intent.category.LAUNCHER" />
            </intent-filter>
        </activity>
    </application>
</manifest>
'''
            )
        linked_apk = os.path.join(td, "linked.apk")
        rc_l, _out_l, err_l = run_cmd(
            [
                tools.aapt2_exe,
                "link",
                "-I",
                tools.android_jar,
                "--manifest",
                manifest_path,
                "-o",
                linked_apk,
            ],
            timeout=30,
        )
        if rc_l != 0:
            raise RuntimeError(f"aapt2 link failed: {err_l}")

        unaligned_apk = os.path.join(td, "unaligned.apk")
        with zipfile.ZipFile(linked_apk, "r") as zin, zipfile.ZipFile(
            unaligned_apk, "w"
        ) as zout:
            for item in zin.infolist():
                ct = (
                    zipfile.ZIP_STORED
                    if item.filename == "resources.arsc"
                    else zipfile.ZIP_DEFLATED
                )
                zout.writestr(item.filename, zin.read(item.filename), compress_type=ct)
            for zpath, (payload, ct) in entries.items():
                zout.writestr(zpath, payload, compress_type=ct)

        cur_apk = unaligned_apk
        if align:
            aligned_apk = os.path.join(td, "aligned.apk")
            rc_z, _out_z, err_z = run_cmd(
                [tools.zipalign_exe, "-p", "-f", "4", cur_apk, aligned_apk],
                timeout=30,
            )
            if rc_z != 0:
                raise RuntimeError(f"zipalign failed: {err_z}")
            cur_apk = aligned_apk

        if sign:
            ks = tools.keystore if os.path.isfile(tools.keystore) else DEFAULT_KEYSTORE
            cmd_s = (
                [tools.java_exe]
                + R5_APKSIGNER_SIGN_JVM_ARGS
                + [
                    "-jar",
                    tools.apksigner_jar,
                    "sign",
                    "--ks",
                    ks,
                    "--ks-key-alias",
                    KEYSTORE_ALIAS,
                    "--ks-pass",
                    f"pass:{KEYSTORE_PASS}",
                    "--key-pass",
                    f"pass:{KEYSTORE_PASS}",
                    "--min-sdk-version",
                    "21",
                    "--v1-signing-enabled",
                    "true",
                    "--v2-signing-enabled",
                    "true",
                    "--v3-signing-enabled",
                    "true",
                    "--v4-signing-enabled",
                    "false",
                    "--out",
                    out_apk,
                    cur_apk,
                ]
            )
            rc_s, _out_s, err_s = run_cmd(cmd_s, timeout=45)
            if rc_s != 0:
                raise RuntimeError(f"apksigner sign failed: {err_s}")
        else:
            with open(cur_apk, "rb") as src, open(out_apk, "wb") as dst:
                dst.write(src.read())


def make_ftm_json(
    n_puzzles_audio: int = 90,
    remote_prefix: str = "",
    feedback_texts: Optional[List[str]] = None,
    l0_seg0_foil: Optional[List[str]] = None,
    l0_seg1_foil: Optional[List[str]] = None,
    prompt_text_l3: str = "mép",
) -> dict:
    """Build a valid (or mutated) ftm_vietnamese.json matching upstream schema."""
    fb_texts = feedback_texts if feedback_texts is not None else ["Tuyệt vời", "Tuyệt", "Giỏi"]
    s0_foil = l0_seg0_foil if l0_seg0_foil is not None else ["b", "x"]
    s1_foil = l0_seg1_foil if l0_seg1_foil is not None else ["d", "x"]

    puzzles_l0 = [
        {
            "SegmentNumber": 0,
            "prompt": {"PromptText": "d", "PromptAudio": f"{remote_prefix}./lang/vietnamese/audios/syl_00.mp3"},
            "targetstones": [{"StoneText": "d"}],
            "foilstones": [{"StoneText": s} for s in s0_foil],
        },
        {
            "SegmentNumber": 1,
            "prompt": {"PromptText": "a", "PromptAudio": f"{remote_prefix}./lang/vietnamese/audios/syl_01.mp3"},
            "targetstones": [{"StoneText": "a"}],
            "foilstones": [{"StoneText": s} for s in s1_foil],
        },
        {
            "SegmentNumber": 2,
            "prompt": {"PromptText": "b", "PromptAudio": f"{remote_prefix}./lang/vietnamese/audios/syl_02.mp3"},
            "targetstones": [{"StoneText": "b"}],
            "foilstones": [{"StoneText": "x"}, {"StoneText": "a"}],
        },
        {
            "SegmentNumber": 3,
            "prompt": {"PromptText": "nh", "PromptAudio": f"{remote_prefix}./lang/vietnamese/audios/syl_03.mp3"},
            "targetstones": [{"StoneText": "nh"}],
            "foilstones": [{"StoneText": "a"}, {"StoneText": "x"}],
        },
    ]
    puzzles_l1 = []
    for i in range(4, n_puzzles_audio):
        pt = prompt_text_l3 if i == 4 else f"s{i}"
        puzzles_l1.append(
            {
                "SegmentNumber": i,
                "prompt": {
                    "PromptText": pt,
                    "PromptAudio": f"{remote_prefix}./lang/vietnamese/audios/syl_{i:02d}.mp3",
                },
                "targetstones": [{"StoneText": "m"}],
                "foilstones": [{"StoneText": "n"}, {"StoneText": "p"}],
            }
        )

    return {
        "title": "Nuôi quái vật",
        "RightToLeft": False,
        "FeedbackTexts": fb_texts,
        "majversion": 1,
        "minversion": 8,
        "langname": "VIETNAMESE",
        "FeedbackAudios": [
            f"{remote_prefix}./lang/vietnamese/audios/fantastic.mp3",
            f"{remote_prefix}./lang/vietnamese/audios/great.mp3",
            f"{remote_prefix}./lang/vietnamese/audios/amazing.mp3",
        ],
        "OtherAudios": {
            "Select your player": f"{remote_prefix}./lang/vietnamese/audios/Select-your-player.mp3",
            "Watch me grow": f"{remote_prefix}./lang/vietnamese/audios/watch-me-grow.mp3",
            "Are you sure": f"{remote_prefix}./lang/vietnamese/audios/are-you-sure.mp3",
        },
        "Levels": [
            {"LevelNumber": 0, "Puzzles": puzzles_l0},
            {"LevelNumber": 1, "Puzzles": puzzles_l1},
        ],
    }


def make_ftm_entries(
    mp3_clips: List[bytes],
    candy_font: bytes,
    web_root: str = "assets/public/",
    ftm_json: Optional[dict] = None,
    html_text: Optional[str] = None,
    js_text: Optional[str] = None,
    extra_entries: Optional[Dict[str, Tuple[bytes, int]]] = None,
) -> Dict[str, Tuple[bytes, int]]:
    data = ftm_json or make_ftm_json()
    entries: Dict[str, Tuple[bytes, int]] = {
        "classes.dex": (b"dex\n035\x00" + b"offline_webview", zipfile.ZIP_DEFLATED),
        "lib/arm64-v8a/libdummy.so": (b"\x7fELF" + b"\x00" * 64, zipfile.ZIP_DEFLATED),
        web_root + "index.html": (
            (
                html_text
                or '<!doctype html><html><head><title>Nuôi quái vật</title></head>'
                '<body><script src="./feedTheMonster.js"></script></body></html>'
            ).encode("utf-8"),
            zipfile.ZIP_DEFLATED,
        ),
        web_root + "feedTheMonster.js": (
            (
                js_text
                or 'const cr_lang=new URLSearchParams(location.search).get("cr_lang")??"vietnamese";const lang=cr_lang;const fonts={Vietnamese:"NotoSans-Regular"};'
            ).encode("utf-8"),
            zipfile.ZIP_DEFLATED,
        ),
        web_root + "assets/fonts/NotoSans-Regular.ttf": (candy_font, zipfile.ZIP_DEFLATED),
        web_root + "lang/vietnamese/ftm_vietnamese.json": (
            json.dumps(data, ensure_ascii=False).encode("utf-8"),
            zipfile.ZIP_DEFLATED,
        ),
    }

    idx = 0
    for i in range(90):
        entries[f"{web_root}lang/vietnamese/audios/syl_{i:02d}.mp3"] = (
            mp3_clips[idx],
            zipfile.ZIP_STORED,
        )
        idx += 1
    for fn in ("fantastic.mp3", "great.mp3", "amazing.mp3", *FTM_REQUIRED_OTHER_AUDIOS):
        entries[f"{web_root}lang/vietnamese/audios/{fn}"] = (
            mp3_clips[idx],
            zipfile.ZIP_STORED,
        )
        idx += 1

    if extra_entries:
        entries.update(extra_entries)
    return entries


def make_tux_mo_bytes(overrides: Optional[Dict[str, str]] = None) -> bytes:
    cat: Dict[str, str] = {
        "": (
            "Project-Id-Version: tuxpaint-0.9.35\n"
            "Language: vi\n"
            "MIME-Version: 1.0\n"
            "Content-Type: text/plain; charset=UTF-8\n"
            "Content-Transfer-Encoding: 8bit\n"
        ),
        "Paint": "Vẽ",
        "Stamp": "Hình dán",
        "About Tux Paint": "Giới thiệu Tux Paint",
        "3D Glasses": "Kính 3D",
        'Your picture has been exported to "%s"!': "Ảnh của em đã được in ra!",
        "`%_@$~#{<(^&*": "`\\%_@$~#{<(^&*đ",
        "Save": "Lưu",
        "Quit": "Thoát",
    }
    for i in range(485):
        cat[f"Label {i} (%d)"] = f"Nhãn {i} (%d)"
    if overrides:
        cat.update(overrides)
    return build_mo_bytes(cat)


def make_tux_entries(
    ogg_clips: List[bytes],
    tux_font: bytes,
    cfg_text: str = "fullscreen=yes\nsound=yes\nstamps=yes\nnolockfile=yes\nlang=vietnamese\n",
    mo_bytes: Optional[bytes] = None,
    txt_text: str = "A cute hen.\nvi.utf8=Con gà.\n",
    ogg_compress: int = zipfile.ZIP_STORED,
    extra_entries: Optional[Dict[str, Tuple[bytes, int]]] = None,
) -> Dict[str, Tuple[bytes, int]]:
    entries: Dict[str, Tuple[bytes, int]] = {
        "classes.dex": (b"dex\n035\x00", zipfile.ZIP_DEFLATED),
        "lib/arm64-v8a/libtuxpaint.so": (b"\x7fELF" + b"\x00" * 64, zipfile.ZIP_DEFLATED),
        "assets/etc/tuxpaint.cfg": (cfg_text.encode("utf-8"), zipfile.ZIP_DEFLATED),
        "assets/locale/vi/LC_MESSAGES/tuxpaint.mo": (
            mo_bytes if mo_bytes is not None else make_tux_mo_bytes(),
            zipfile.ZIP_DEFLATED,
        ),
        "assets/data/fonts/default_font.ttf": (tux_font, zipfile.ZIP_DEFLATED),
        "assets/data/fonts/locale/vi.ttf": (tux_font, zipfile.ZIP_DEFLATED),
        "assets/stamps/animals/hen.png": (b"\x89PNG\r\n\x1a\n", zipfile.ZIP_STORED),
        "assets/stamps/animals/hen.txt": (txt_text.encode("utf-8"), zipfile.ZIP_DEFLATED),
        "assets/stamps/animals/hen_desc_vi.ogg": (ogg_clips[0], ogg_compress),
    }
    if extra_entries:
        entries.update(extra_entries)
    return entries


def make_candy_entries(
    ogg_clips: List[bytes],
    candy_font: bytes,
    guidance_names: Tuple[str, ...] = ("guide_match.ogg", "guide_diff.ogg"),
    include_vn_dex: bool = True,
    extra_entries: Optional[Dict[str, Tuple[bytes, int]]] = None,
) -> Dict[str, Tuple[bytes, int]]:
    dex_payload = (
        b"dex\n035\x00abcdefghijklmnopqrstuvwxyz"
        + (VI_CHARSET_146.encode("utf-8") if include_vn_dex else b"")
    )
    entries: Dict[str, Tuple[bytes, int]] = {
        "classes.dex": (dex_payload, zipfile.ZIP_DEFLATED),
        "lib/arm64-v8a/libgdx.so": (b"\x7fELF" + b"\x00" * 64, zipfile.ZIP_DEFLATED),
        "assets/fonts/Roboto-Regular.ttf": (candy_font, zipfile.ZIP_DEFLATED),
    }
    idx = 0
    for name in CANDY_BASELINE_SOUNDS:
        entries[f"assets/sound/{name}"] = (ogg_clips[idx], zipfile.ZIP_STORED)
        idx += 1
    for gname in guidance_names:
        entries[f"assets/sound/{gname}"] = (ogg_clips[idx], zipfile.ZIP_STORED)
        idx += 1
    if extra_entries:
        entries.update(extra_entries)
    return entries


def write_valid_docs(kids_dir: str) -> None:
    docs_dir = os.path.join(kids_dir, "docs")
    os.makedirs(docs_dir, exist_ok=True)
    with open(os.path.join(docs_dir, "TUX_PAINT_INSPECTION.md"), "w", encoding="utf-8") as f:
        f.write(
            "# Tux Paint v0.9.35 Inspection Note\n\n"
            + "Inspected TuxPaint_v0.9.35.apk: tuxpaint.cfg needs lang=vietnamese, "
            + "tuxpaint.mo updated for preschool Vietnamese, vi.ttf added, and "
            + "spoken stamp audio packaged as *_desc_vi.ogg with foreign _desc_*.ogg stripped.\n" * 4
        )
    with open(
        os.path.join(docs_dir, "VOICE_INVESTIGATION_REPORT.md"), "w", encoding="utf-8"
    ) as f:
        f.write(
            "# Voice Investigation Report\n\n"
            + "Feed The Monster uses a built-in human Vietnamese female voiceover; "
            + "it sounds warmer and more natural than GCompris-qt-vi vi-VN-HoaiMyNeural. "
            + "Missing clips were recovered from ftm-languagepacks, while Candy Memory "
            + "uses Southern Vietnamese vi-VN-HoaiMyNeural guidance clips.\n" * 5
        )


def write_candy_java_tests(candy_dir: str, should_pass: bool = True) -> None:
    tests_dir = os.path.join(candy_dir, "tests")
    os.makedirs(tests_dir, exist_ok=True)
    expected_tier = 1 if should_pass else 99
    java_code = f'''public class LogicSelfTest {{
    static void assertTrue(boolean cond, String msg) {{
        if (!cond) {{
            throw new AssertionError("Assertion failed: " + msg);
        }}
    }}

    static void testEasyDefaultAndReset() {{
        int size = 0;
        assertTrue(size == 0, "Easy default size == 0");
        size = 2;
        size = 0; // reset on relaunch
        assertTrue(size == 0, "Easy reset on relaunch");
        System.out.println("PASS CM-BEH-01 Easy default and reset on relaunch");
    }}

    static void testWinContinuousPlay() {{
        boolean staysInGame = true;
        boolean returnedToMenuScene = false;
        assertTrue(staysInGame && !returnedToMenuScene, "Win triggers continuous next round");
        System.out.println("PASS CM-BEH-02 Win continuous play");
    }}

    static void testThreeWinStreakTierUp() {{
        int tier = 0;
        int winStreak = 0;
        for (int i = 0; i < 3; i++) {{
            winStreak++;
            if (winStreak >= 3 && tier < 2) {{
                tier++;
                winStreak = 0;
            }}
        }}
        assertTrue(tier == {expected_tier}, "3-win streak tier-up");
        System.out.println("PASS CM-BEH-03 3-win streak difficulty progression");
    }}

    static void testMistakeGatedVoiceGuidance() {{
        int mismatchCount = 0;
        boolean playedOnFirst = false;
        boolean playedOnThreshold = false;
        for (int turn = 1; turn <= 3; turn++) {{
            mismatchCount++;
            boolean shouldPlay = (mismatchCount >= 2);
            if (turn == 1) playedOnFirst = shouldPlay;
            if (turn == 2) playedOnThreshold = shouldPlay;
        }}
        assertTrue(!playedOnFirst && playedOnThreshold, "Mistake-gated voice guidance cooldown");
        System.out.println("PASS CM-BEH-04 Mistake-gated voice guidance");
    }}

    public static void main(String[] args) {{
        testEasyDefaultAndReset();
        testWinContinuousPlay();
        testThreeWinStreakTierUp();
        testMistakeGatedVoiceGuidance();
    }}
}}
'''
    with open(os.path.join(tests_dir, "LogicSelfTest.java"), "w", encoding="utf-8") as f:
        f.write(java_code)
