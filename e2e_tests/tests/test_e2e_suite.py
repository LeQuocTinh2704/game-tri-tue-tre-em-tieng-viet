"""
Self-test suite for kids_games_vi E2E verification framework (Tiers 1-4).
Run via: python -m unittest discover -s e2e_tests/tests -v
"""

from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
import unittest
import zipfile
from unittest import mock

# Ensure repo root (parent of e2e_tests/) is on sys.path
_TESTS_DIR = os.path.dirname(os.path.abspath(__file__))
_E2E_DIR = os.path.dirname(_TESTS_DIR)
_REPO_ROOT = os.path.dirname(_E2E_DIR)
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)

from e2e_tests import (
    APK_FILENAMES,
    CANDY_SFX_SOUNDS,
    EXPECTED_CERT_SHA256,
    GCOMPRIS_ALLOWED_BASELINE_PERMISSIONS,
    TUX_ACTIVE_TOOLS_9,
    VIENEU_VOICE_ID,
)
from e2e_tests.common import OggVorbisParser, check_activity_exported, discover_tools, verify_ogg_bytes
from e2e_tests.run_e2e import main as run_e2e_main
from e2e_tests.tier1_deliverables import run_tier1
from e2e_tests.tier2_assets import _check_provenance_tier2, run_tier2
from e2e_tests.tier3_behavior import _check_tux_tier3, run_tier3
from e2e_tests.tier4_adb import analyze_tux_panels_png, compute_tux_color_y, is_audio_active_output, run_tier4
from e2e_tests.tests.fixtures import (
    PREVIEW_CANDY_APK,
    PREVIEW_FTM_APK,
    PREVIEW_LALUMO_APK,
    PREVIEW_TUX_APK,
    build_apk,
    build_rcc_v2,
    generate_distinct_audio_clips,
    generate_silent_ogg,
    load_real_fonts,
    make_baseline_snapshot,
    make_candy_entries,
    make_ftm_entries,
    make_ftm_json,
    make_gcompris_entries,
    make_tux_entries,
    make_tux_libtuxpaint_so,
    make_tux_mo_bytes,
    make_tux_coldstart_panels_png,
    make_tux_panels_png,
    make_tux_string_resources,
    write_candy_java_tests,
    write_provenance_manifests,
    write_valid_docs,
    write_vieneu_selection_doc,
)


def _by_id(results):
    return {r.check_id: r for r in results}


def _rewrite_zip_apk(src_apk: str, dst_apk: str, replacements: dict, removals: set = None) -> None:
    """Copy a zip APK replacing/adding entries (for Tier 2/3 zip-level mutation tests)."""
    removals = removals or set()
    with zipfile.ZipFile(src_apk, "r") as zin, zipfile.ZipFile(dst_apk, "w") as zout:
        for item in zin.infolist():
            if item.filename in removals or item.filename in replacements:
                continue
            ct = (
                zipfile.ZIP_STORED
                if item.compress_type == zipfile.ZIP_STORED
                else zipfile.ZIP_DEFLATED
            )
            zout.writestr(item.filename, zin.read(item.filename), compress_type=ct)
        for name, (payload, ct) in replacements.items():
            zout.writestr(name, payload, compress_type=ct)


def _write_mock_gcompris_runner(gc_dir: str, total: int = 93, failed: int = 0, rc: int = 0) -> str:
    tests_dir = os.path.join(gc_dir, "tests")
    os.makedirs(tests_dir, exist_ok=True)
    runner_path = os.path.join(tests_dir, "run_e2e_tests.py")
    with open(runner_path, "w", encoding="utf-8") as f:
        f.write(
            f"""import argparse, json, sys
p = argparse.ArgumentParser()
p.add_argument("--no-color", action="store_true")
p.add_argument("--strict-apk", action="store_true")
p.add_argument("--apk", default="")
p.add_argument("--json", action="store_true")
p.add_argument("--json-file", default=None)
args = p.parse_args()
payload = {{"summary": {{"total": {total}, "passed": {total - failed}, "failed": {failed}, "skipped": 0}}}}
if args.json_file:
    with open(args.json_file, "w", encoding="utf-8") as out:
        json.dump(payload, out)
if args.json:
    print(json.dumps(payload))
sys.exit({rc})
"""
        )
    return runner_path


class E2ESuiteSelfTests(unittest.TestCase):
    """Positive & negative verification across Tiers 1-4 and CLI runner."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.tools = discover_tools()
        cls._class_tmp = tempfile.TemporaryDirectory()
        cls.cache_dir = cls._class_tmp.name

        cls.tux_font, cls.candy_font = load_real_fonts()
        cls.mp3_clips = generate_distinct_audio_clips(
            cls.tools, os.path.join(cls.cache_dir, "mp3s"), "mp3", 104, seg_sec=0.25
        )
        # Old Edge-TTS-like clips (300 Hz+), new VieNeu-TTS clips (700 Hz+), SFX clips (1100 Hz+)
        cls.old_ogg_clips = generate_distinct_audio_clips(
            cls.tools, os.path.join(cls.cache_dir, "old_oggs"), "ogg", 25, seg_sec=0.25, base_freq=300
        )
        cls.ogg_clips = generate_distinct_audio_clips(
            cls.tools, os.path.join(cls.cache_dir, "vie_oggs"), "ogg", 25, seg_sec=0.25, base_freq=700
        )
        cls.sfx_ogg_clips = generate_distinct_audio_clips(
            cls.tools, os.path.join(cls.cache_dir, "sfx_oggs"), "ogg", 12, seg_sec=0.25, base_freq=1100
        )
        cls.silent_ogg = generate_silent_ogg(
            cls.tools, os.path.join(cls.cache_dir, "silent_ogg"), dur_sec=1.0
        )

        # Build canonical valid signed APKs + sibling GCompris workspace once
        cls.base_ws = os.path.join(cls.cache_dir, "ws")
        cls.base_kids = os.path.join(cls.base_ws, "kids_games_vi")
        cls.base_gc = os.path.join(cls.base_ws, "GCompris-qt-vi")
        os.makedirs(cls.base_kids, exist_ok=True)
        os.makedirs(os.path.join(cls.base_gc, "dist"), exist_ok=True)
        write_valid_docs(cls.base_kids)
        write_candy_java_tests(os.path.join(cls.base_kids, "candy_memory"), should_pass=True)

        ftm_entries = make_ftm_entries(cls.mp3_clips, cls.candy_font, web_root="assets/public/")
        ftm_apk = os.path.join(cls.base_kids, APK_FILENAMES["ftm"])
        build_apk(
            ftm_apk,
            cls.tools,
            package="vn.kids.feedthemonster",
            version_code=180,
            version_name="1.8.0",
            target_sdk=34,
            activity_name="vn.kids.feedthemonster.MainActivity",
            exported=True,
            entries=ftm_entries,
        )

        tux_entries = make_tux_entries(
            cls.ogg_clips,
            cls.tux_font,
            sfx_clips=cls.sfx_ogg_clips,
        )
        tux_apk = os.path.join(cls.base_kids, APK_FILENAMES["tux"])
        build_apk(
            tux_apk,
            cls.tools,
            package="org.tuxpaint",
            version_code=9350,
            version_name="0.9.35",
            target_sdk=34,
            activity_name="org.tuxpaint.tuxpaintActivity",
            exported=True,
            entries=tux_entries,
            extra_activities_xml='<activity android:name="org.tuxpaint.ConfigActivity" android:exported="false" />',
            string_resources=make_tux_string_resources(include_vi=True),
        )

        candy_entries = make_candy_entries(
            cls.ogg_clips,
            cls.candy_font,
            sfx_clips=cls.sfx_ogg_clips,
        )
        candy_apk = os.path.join(cls.base_kids, APK_FILENAMES["candy"])
        build_apk(
            candy_apk,
            cls.tools,
            package="se.tube42.kidsmem.android",
            version_code=18,
            version_name="1.7.0",
            target_sdk=34,
            activity_name="se.tube42.kidsmem.android.MainActivity",
            exported=True,
            entries=candy_entries,
            permissions=("android.permission.WAKE_LOCK",),
        )

        gc_entries, cls.gc_rel_paths = make_gcompris_entries(cls.ogg_clips)
        gc_apk = os.path.join(cls.base_gc, "dist", "GCompris-TiengViet-FullVoice.apk")
        build_apk(
            gc_apk,
            cls.tools,
            package="net.gcompris.full",
            version_code=260201,
            version_name="26.2",
            target_sdk=36,
            activity_name="net.gcompris.GComprisActivity",
            exported=True,
            entries=gc_entries,
            permissions=sorted(GCOMPRIS_ALLOWED_BASELINE_PERMISSIONS),
        )

        _write_mock_gcompris_runner(cls.base_gc, total=93, failed=0, rc=0)
        write_provenance_manifests(cls.base_kids, cls.base_gc, gc_apk, tux_apk, candy_apk)

        cls.baseline_snapshot_path = os.path.join(cls.cache_dir, "baseline_snapshot.json")
        make_baseline_snapshot(
            cls.baseline_snapshot_path,
            cls.gc_rel_paths,
            cls.old_ogg_clips,
            cls.sfx_ogg_clips,
            ftm_entries,
            ftm_apk,
            tux_entries,
        )

    @classmethod
    def tearDownClass(cls) -> None:
        cls._class_tmp.cleanup()

    def _new_workspace(self):
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        ws = os.path.join(td.name, "ws")
        shutil.copytree(self.base_ws, ws)
        kids = os.path.join(ws, "kids_games_vi")
        gc_dir = os.path.join(ws, "GCompris-qt-vi")
        gc_apk = os.path.join(gc_dir, "dist", "GCompris-TiengViet-FullVoice.apk")
        return kids, gc_dir, gc_apk

    def _new_kids_dir(self) -> str:
        kids, _gc_dir, _gc_apk = self._new_workspace()
        return kids

    # ------------------------------------------------------------------
    # Tier 1 Tests
    # ------------------------------------------------------------------
    def test_tier1_valid_deliverables_pass_and_missing_fail(self) -> None:
        kids = self._new_kids_dir()
        res = run_tier1(kids, "all", self.tools, baseline_snapshot=self.baseline_snapshot_path)
        fails = [r for r in res if r.status != "PASS"]
        self.assertEqual(fails, [], f"Expected all Tier 1 PASS, got: {fails}")

        # Missing APK & missing doc must FAIL
        os.remove(os.path.join(kids, APK_FILENAMES["tux"]))
        os.remove(os.path.join(kids, "docs", "VOICE_INVESTIGATION_REPORT.md"))
        res2 = _by_id(run_tier1(kids, "all", self.tools, baseline_snapshot=self.baseline_snapshot_path))
        self.assertEqual(res2["T1.TUX.EXISTS"].status, "FAIL")
        self.assertEqual(res2["T1.DOC.02"].status, "FAIL")

    def test_tier1_vieneu_voice_selection_doc_and_offline_adfree_and_ftm_immutable(self) -> None:
        kids, _gc_dir, gc_apk = self._new_workspace()

        # 1. Invalid VIENEU_VOICE_SELECTION.md (int8, missing Trúc Ly) -> FAIL T1.DOC.03
        write_vieneu_selection_doc(kids, valid=False)
        res_doc = _by_id(run_tier1(kids, "all", self.tools, baseline_snapshot=self.baseline_snapshot_path))
        self.assertEqual(res_doc["T1.DOC.03"].status, "FAIL")

        # Restore valid doc; inject INTERNET into Tux Paint and AD_ID into GCompris + ad-SDK in Candy dex
        write_vieneu_selection_doc(kids, valid=True)
        tux_apk = os.path.join(kids, APK_FILENAMES["tux"])
        build_apk(
            tux_apk,
            self.tools,
            package="org.tuxpaint",
            version_code=9350,
            version_name="0.9.35",
            target_sdk=34,
            activity_name="org.tuxpaint.tuxpaintActivity",
            exported=True,
            entries=make_tux_entries(self.ogg_clips, self.tux_font, sfx_clips=self.sfx_ogg_clips),
            permissions=("android.permission.INTERNET",),
            string_resources=make_tux_string_resources(include_vi=True),
        )
        candy_apk = os.path.join(kids, APK_FILENAMES["candy"])
        c_entries = make_candy_entries(self.ogg_clips, self.candy_font, sfx_clips=self.sfx_ogg_clips)
        c_entries["classes.dex"] = (
            c_entries["classes.dex"][0] + b"com/google/android/gms/ads/AdView",
            zipfile.ZIP_DEFLATED,
        )
        build_apk(
            candy_apk,
            self.tools,
            package="se.tube42.kidsmem.android",
            version_code=18,
            version_name="1.7.0",
            target_sdk=34,
            activity_name="se.tube42.kidsmem.android.MainActivity",
            exported=True,
            entries=c_entries,
        )
        gc_entries, _ = make_gcompris_entries(self.ogg_clips)
        build_apk(
            gc_apk,
            self.tools,
            package="net.gcompris.full",
            version_code=260201,
            version_name="26.2",
            target_sdk=36,
            activity_name="net.gcompris.GComprisActivity",
            exported=True,
            entries=gc_entries,
            permissions=sorted(GCOMPRIS_ALLOWED_BASELINE_PERMISSIONS | {"com.google.android.gms.permission.AD_ID"}),
        )

        # Mutate FTM MP3 -> FAIL T1.FTM.IMMUTABLE
        ftm_apk = os.path.join(kids, APK_FILENAMES["ftm"])
        _rewrite_zip_apk(
            ftm_apk,
            ftm_apk + ".tmp",
            {"assets/public/lang/vietnamese/audios/amazing.mp3": (self.mp3_clips[0], zipfile.ZIP_STORED)},
        )
        shutil.move(ftm_apk + ".tmp", ftm_apk)

        res = _by_id(run_tier1(kids, "all", self.tools, baseline_snapshot=self.baseline_snapshot_path))
        self.assertEqual(res["T1.TUX.OFFLINE"].status, "FAIL")
        self.assertEqual(res["T1.CM.OFFLINE"].status, "FAIL")
        self.assertEqual(res["T1.GC.OFFLINE"].status, "FAIL")
        self.assertEqual(res["T1.FTM.IMMUTABLE"].status, "FAIL")

    def test_tier1_tux_sole_launcher_voices_brushes_arsc_and_preview_fail(self) -> None:
        kids = self._new_kids_dir()
        tux_apk = os.path.join(kids, APK_FILENAMES["tux"])

        # 1. ConfigActivity with MAIN+LAUNCHER must FAIL T1.TUX.01 and T1.TUX.02
        bad_cfg_act = '''        <activity android:name="org.tuxpaint.ConfigActivity" android:exported="true">
            <intent-filter>
                <action android:name="android.intent.action.MAIN" />
                <category android:name="android.intent.category.LAUNCHER" />
            </intent-filter>
        </activity>'''
        build_apk(
            tux_apk,
            self.tools,
            package="org.tuxpaint",
            version_code=9350,
            version_name="0.9.35",
            target_sdk=34,
            activity_name="org.tuxpaint.tuxpaintActivity",
            exported=True,
            entries=make_tux_entries(self.ogg_clips, self.tux_font, sfx_clips=self.sfx_ogg_clips),
            extra_activities_xml=bad_cfg_act,
            string_resources=make_tux_string_resources(include_vi=True),
        )
        r_launch = _by_id(run_tier1(kids, "tux", self.tools))
        self.assertEqual(r_launch["T1.TUX.01"].status, "FAIL")
        self.assertEqual(r_launch["T1.TUX.02"].status, "FAIL")

        # 2. Missing tool voice + missing digit voice + missing brush vi.utf8= + missing arsc (vi)
        bad_entries = make_tux_entries(
            self.ogg_clips,
            self.tux_font,
            sfx_clips=self.sfx_ogg_clips,
            digit_count=9,
        )
        bad_entries.pop("assets/data/sounds/vi/tools/brush.ogg")
        bad_entries["assets/data/brushes/brush_00.txt"] = (b"Brush 0\n", zipfile.ZIP_DEFLATED)
        build_apk(
            tux_apk,
            self.tools,
            package="org.tuxpaint",
            version_code=9350,
            version_name="0.9.35",
            target_sdk=34,
            activity_name="org.tuxpaint.tuxpaintActivity",
            exported=True,
            entries=bad_entries,
            string_resources=make_tux_string_resources(include_vi=False),
        )
        r_miss = _by_id(run_tier1(kids, "tux", self.tools))
        self.assertEqual(r_miss["T1.TUX.01"].status, "PASS")
        self.assertEqual(r_miss["T1.TUX.02"].status, "PASS")
        self.assertEqual(r_miss["T1.TUX.03"].status, "FAIL")
        self.assertEqual(r_miss["T1.TUX.04"].status, "FAIL")

    def test_tier1_exclusion_detection_name_and_package(self) -> None:
        kids = self._new_kids_dir()
        os.makedirs(os.path.join(kids, "Sugarizer"), exist_ok=True)
        res = _by_id(run_tier1(kids, "all", self.tools, baseline_snapshot=self.baseline_snapshot_path))
        self.assertEqual(res["T1.PKG.05"].status, "FAIL")

        kids2 = self._new_kids_dir()
        shutil.copyfile(PREVIEW_LALUMO_APK, os.path.join(kids2, "ExtraGame.apk"))
        res2 = _by_id(run_tier1(kids2, "all", self.tools, baseline_snapshot=self.baseline_snapshot_path))
        self.assertEqual(res2["T1.PKG.05"].status, "FAIL")
        self.assertIn("com.lalumo.app", res2["T1.PKG.05"].message)

        kids3 = self._new_kids_dir()
        with open(os.path.join(kids3, "CandyMemory_v1.7.0_vi.apk.idsig"), "wb") as f:
            f.write(b"stale")
        res3 = _by_id(run_tier1(kids3, "all", self.tools, baseline_snapshot=self.baseline_snapshot_path))
        self.assertEqual(res3["T1.PKG.05"].status, "FAIL")

        kids4 = self._new_kids_dir()
        os.makedirs(os.path.join(kids4, "candy_memory", "dist"), exist_ok=True)
        with open(
            os.path.join(kids4, "candy_memory", "dist", "CandyMemory_v1.7.0_vi.apk.idsig"),
            "wb",
        ) as f:
            f.write(b"stale")
        res4 = _by_id(run_tier1(kids4, "all", self.tools, baseline_snapshot=self.baseline_snapshot_path))
        self.assertEqual(res4["T1.PKG.05"].status, "FAIL")

    def test_tier1_negative_preview_apks_and_corrupt_apk(self) -> None:
        kids = self._new_kids_dir()
        shutil.copyfile(PREVIEW_CANDY_APK, os.path.join(kids, APK_FILENAMES["candy"]))
        shutil.copyfile(PREVIEW_TUX_APK, os.path.join(kids, APK_FILENAMES["tux"]))
        with open(os.path.join(kids, APK_FILENAMES["ftm"]), "wb") as f:
            f.write(b"PK\x03\x04corrupt" + b"\x00" * 2048)

        res = _by_id(run_tier1(kids, "all", self.tools, baseline_snapshot=self.baseline_snapshot_path))
        self.assertEqual(res["CM-T1-01"].status, "FAIL")
        self.assertEqual(res["CM-T1-02"].status, "FAIL")
        self.assertEqual(res["CM-T1-03"].status, "FAIL")
        self.assertEqual(res["T1.TUX.PKG.02"].status, "FAIL")
        self.assertEqual(res["T1.TUX.01"].status, "FAIL")
        self.assertEqual(res["T1.TUX.02"].status, "FAIL")
        self.assertEqual(res["T1.TUX.03"].status, "FAIL")
        self.assertEqual(res["T1.TUX.04"].status, "FAIL")
        self.assertEqual(res["T1.TUX.CORE"].status, "FAIL")
        self.assertEqual(res["T1.FTM.PKG.01"].status, "FAIL")
        self.assertEqual(res["T1.FTM.PKG.02"].status, "FAIL")

    def test_check_activity_exported_xmltree_tightening(self) -> None:
        xmltree = """N: android=http://schemas.android.com/apk/res/android
  E: manifest (line=2)
    E: application (line=5)
      E: activity (line=10)
        A: android:name(0x01010003)="se.tube42.kidsmem.android.MainActivity" (Raw: "se.tube42.kidsmem.android.MainActivity")
        A: android:exported(0x01010010)=true
        E: meta-data (line=14)
          A: android:name(0x01010003)="com.example.other" (Raw: "com.example.other")
          A: android:exported(0x01010010)=false
      E: activity (line=20)
        A: android:name(0x01010003)="se.tube42.kidsmem.android.HelperActivity" (Raw: "se.tube42.kidsmem.android.HelperActivity")
        A: android:exported(0x01010010)=@0x01010010
"""
        found_main, exp_main = check_activity_exported(
            xmltree, "se.tube42.kidsmem.android.MainActivity", "se.tube42.kidsmem.android"
        )
        self.assertTrue(found_main)
        self.assertIs(exp_main, True)

        found_helper, exp_helper = check_activity_exported(
            xmltree, "se.tube42.kidsmem.android.HelperActivity", "se.tube42.kidsmem.android"
        )
        self.assertTrue(found_helper)
        self.assertIsNone(exp_helper)

    # ------------------------------------------------------------------
    # Tier 2 Tests (FTM, Tux, Candy, GCompris, Provenance, Edge-TTS Diff)
    # ------------------------------------------------------------------
    def test_tier2_ftm_valid_and_negative_mutations(self) -> None:
        kids = self._new_kids_dir()
        res = run_tier2(kids, "ftm", self.tools, baseline_snapshot=self.baseline_snapshot_path)
        self.assertEqual([r for r in res if r.status != "PASS"], [])

        ftm_apk = os.path.join(kids, APK_FILENAMES["ftm"])
        base_ftm = os.path.join(self.base_kids, APK_FILENAMES["ftm"])
        json_path = "assets/public/lang/vietnamese/ftm_vietnamese.json"

        # (a) Remote https:// URL
        bad_json_url = make_ftm_json(remote_prefix="https://feedthemonster.curiouscontent.org/")
        _rewrite_zip_apk(base_ftm, ftm_apk, {json_path: (json.dumps(bad_json_url).encode("utf-8"), zipfile.ZIP_DEFLATED)})
        self.assertEqual(_by_id(run_tier2(kids, "ftm", self.tools, baseline_snapshot=self.baseline_snapshot_path))["T2.FTM.01"].status, "FAIL")

        # (b) Missing Select-your-player.mp3 -> fails T2.FTM.01 & T2.FTM.05
        _rewrite_zip_apk(base_ftm, ftm_apk, {}, removals={"assets/public/lang/vietnamese/audios/Select-your-player.mp3"})
        r_b = _by_id(run_tier2(kids, "ftm", self.tools, baseline_snapshot=self.baseline_snapshot_path))
        self.assertEqual(r_b["T2.FTM.01"].status, "FAIL")
        self.assertEqual(r_b["T2.FTM.05"].status, "FAIL")

        # (c) Duplicate OtherAudios SHA-256
        _rewrite_zip_apk(
            base_ftm,
            ftm_apk,
            {
                "assets/public/lang/vietnamese/audios/are-you-sure.mp3": (self.mp3_clips[93], zipfile.ZIP_STORED),
                "assets/public/lang/vietnamese/audios/Select-your-player.mp3": (self.mp3_clips[93], zipfile.ZIP_STORED),
            },
        )
        self.assertEqual(_by_id(run_tier2(kids, "ftm", self.tools, baseline_snapshot=self.baseline_snapshot_path))["T2.FTM.02"].status, "FAIL")

        # (d) Lowercase "tuyệt" in FeedbackTexts
        bad_fb = make_ftm_json(feedback_texts=["Tuyệt vời", "tuyệt", "Giỏi"])
        _rewrite_zip_apk(base_ftm, ftm_apk, {json_path: (json.dumps(bad_fb, ensure_ascii=False).encode("utf-8"), zipfile.ZIP_DEFLATED)})
        self.assertEqual(_by_id(run_tier2(kids, "ftm", self.tools, baseline_snapshot=self.baseline_snapshot_path))["T2.FTM.03"].status, "FAIL")

        # (e) L0 Seg 0 duplicate ["b", "b"]
        bad_l0_dup = make_ftm_json(l0_seg0_foil=["b", "b"])
        _rewrite_zip_apk(base_ftm, ftm_apk, {json_path: (json.dumps(bad_l0_dup, ensure_ascii=False).encode("utf-8"), zipfile.ZIP_DEFLATED)})
        self.assertEqual(_by_id(run_tier2(kids, "ftm", self.tools, baseline_snapshot=self.baseline_snapshot_path))["T2.FTM.03"].status, "FAIL")

        # (f) L0 Seg 1 target in foil ["d", "a"]
        bad_l0_ov = make_ftm_json(l0_seg1_foil=["d", "a"])
        _rewrite_zip_apk(base_ftm, ftm_apk, {json_path: (json.dumps(bad_l0_ov, ensure_ascii=False).encode("utf-8"), zipfile.ZIP_DEFLATED)})
        self.assertEqual(_by_id(run_tier2(kids, "ftm", self.tools, baseline_snapshot=self.baseline_snapshot_path))["T2.FTM.03"].status, "FAIL")

        # (g) NFD "me\u0301p"
        bad_nfd = make_ftm_json(prompt_text_l3="me\u0301p")
        _rewrite_zip_apk(base_ftm, ftm_apk, {json_path: (json.dumps(bad_nfd, ensure_ascii=False).encode("utf-8"), zipfile.ZIP_DEFLATED)})
        self.assertEqual(_by_id(run_tier2(kids, "ftm", self.tools, baseline_snapshot=self.baseline_snapshot_path))["T2.FTM.03"].status, "FAIL")

        # (h) Leading-space lowercase " giỏi" in FeedbackTexts
        bad_ws_fb = make_ftm_json(feedback_texts=["Tuyệt vời", "Tuyệt", " giỏi"])
        _rewrite_zip_apk(base_ftm, ftm_apk, {json_path: (json.dumps(bad_ws_fb, ensure_ascii=False).encode("utf-8"), zipfile.ZIP_DEFLATED)})
        self.assertEqual(_by_id(run_tier2(kids, "ftm", self.tools, baseline_snapshot=self.baseline_snapshot_path))["T2.FTM.03"].status, "FAIL")

    def test_tier2_tux_valid_and_negative_mutations(self) -> None:
        kids = self._new_kids_dir()
        res = run_tier2(kids, "tux", self.tools, baseline_snapshot=self.baseline_snapshot_path)
        self.assertEqual([r for r in res if r.status != "PASS"], [], f"Unexpected failures: {res}")

        base_tux = os.path.join(self.base_kids, APK_FILENAMES["tux"])
        tux_apk = os.path.join(kids, APK_FILENAMES["tux"])

        # Conflicting lang=english or small buttonsize=32 in tuxpaint.cfg -> FAIL T2.TUX.01
        _rewrite_zip_apk(
            base_tux,
            tux_apk,
            {"assets/etc/tuxpaint.cfg": (b"lang=vietnamese\nnolockfile=yes\nbuttonsize=32\n", zipfile.ZIP_DEFLATED)},
        )
        self.assertEqual(_by_id(run_tier2(kids, "tux", self.tools, baseline_snapshot=self.baseline_snapshot_path))["T2.TUX.01"].status, "FAIL")

        # Stale MO string + strict missing printf + untranslated k==v outside allowlist -> FAIL T2.TUX.02
        bad_mo = make_tux_mo_bytes({"Paint": "Sơn", "Save %s": "Lưu %99$s"})
        _rewrite_zip_apk(base_tux, tux_apk, {"assets/locale/vi/LC_MESSAGES/tuxpaint.mo": (bad_mo, zipfile.ZIP_DEFLATED)})
        self.assertEqual(_by_id(run_tier2(kids, "tux", self.tools, baseline_snapshot=self.baseline_snapshot_path))["T2.TUX.02"].status, "FAIL")

        bad_mo_eq = make_tux_mo_bytes({"Untranslated Key": "Untranslated Key"})
        _rewrite_zip_apk(base_tux, tux_apk, {"assets/locale/vi/LC_MESSAGES/tuxpaint.mo": (bad_mo_eq, zipfile.ZIP_DEFLATED)})
        self.assertEqual(_by_id(run_tier2(kids, "tux", self.tools, baseline_snapshot=self.baseline_snapshot_path))["T2.TUX.02"].status, "FAIL")

        bad_mo_printf = make_tux_mo_bytes({'Your picture has been exported to "%s"!': "Ảnh đã xuất!"})
        _rewrite_zip_apk(base_tux, tux_apk, {"assets/locale/vi/LC_MESSAGES/tuxpaint.mo": (bad_mo_printf, zipfile.ZIP_DEFLATED)})
        self.assertEqual(_by_id(run_tier2(kids, "tux", self.tools, baseline_snapshot=self.baseline_snapshot_path))["T2.TUX.02"].status, "FAIL")

        # Stale brush term "chổi" -> FAIL T2.TUX.06
        _rewrite_zip_apk(
            base_tux,
            tux_apk,
            {"assets/data/brushes/brush_00.txt": ("Brush 0\nvi.utf8=Kiểu chổi mới.\n".encode("utf-8"), zipfile.ZIP_DEFLATED)},
        )
        self.assertEqual(_by_id(run_tier2(kids, "tux", self.tools, baseline_snapshot=self.baseline_snapshot_path))["T2.TUX.06"].status, "FAIL")

        # Foreign _desc_fr.ogg + typo "Con gá." in .txt
        _rewrite_zip_apk(
            base_tux,
            tux_apk,
            {
                "assets/stamps/animals/hen_desc_fr.ogg": (self.ogg_clips[1], zipfile.ZIP_STORED),
                "assets/stamps/animals/hen.txt": ("vi.utf8=Con gá.\n".encode("utf-8"), zipfile.ZIP_DEFLATED),
            },
        )
        self.assertEqual(_by_id(run_tier2(kids, "tux", self.tools, baseline_snapshot=self.baseline_snapshot_path))["T2.TUX.04"].status, "FAIL")

        # Deflated or corrupt _desc_vi.ogg -> FAIL T2.TUX.05
        _rewrite_zip_apk(base_tux, tux_apk, {"assets/stamps/animals/hen_desc_vi.ogg": (self.ogg_clips[0], zipfile.ZIP_DEFLATED)})
        self.assertEqual(_by_id(run_tier2(kids, "tux", self.tools, baseline_snapshot=self.baseline_snapshot_path))["T2.TUX.05"].status, "FAIL")

        _rewrite_zip_apk(base_tux, tux_apk, {"assets/stamps/animals/hen_desc_vi.ogg": (b"OggS" + b"\x00" * 1200, zipfile.ZIP_STORED)})
        self.assertEqual(_by_id(run_tier2(kids, "tux", self.tools, baseline_snapshot=self.baseline_snapshot_path))["T2.TUX.05"].status, "FAIL")

        # Silent anullsrc in assets/data/sounds/vi/ -> FAIL T2.TUX.07
        ok_sil, reason_sil, _ = verify_ogg_bytes(self.silent_ogg, self.tools)
        self.assertFalse(ok_sil)
        self.assertIn("silent", reason_sil.lower())

        _rewrite_zip_apk(base_tux, tux_apk, {"assets/data/sounds/vi/tools/brush.ogg": (self.silent_ogg, zipfile.ZIP_STORED)})
        self.assertEqual(_by_id(run_tier2(kids, "tux", self.tools, baseline_snapshot=self.baseline_snapshot_path))["T2.TUX.07"].status, "FAIL")

    def test_tier2_provenance_and_edge_tts_diff_positive_and_negative(self) -> None:
        kids, gc_dir, gc_apk = self._new_workspace()

        # Positive across all 4 APKs
        res_all = _by_id(run_tier2(kids, "all", self.tools, baseline_snapshot=self.baseline_snapshot_path))
        self.assertEqual(res_all["T2.PROV.01"].status, "PASS")
        self.assertEqual(res_all["T2.GC.01"].status, "PASS")
        self.assertEqual(res_all["T2.GC.02"].status, "PASS")
        self.assertEqual(res_all["T2.TUX.08"].status, "PASS")
        self.assertEqual(res_all["CM-T2-03"].status, "PASS")
        self.assertEqual(res_all["T2.FTM.05"].status, "PASS")

        # Negative 1: Manifest with precision="int8" -> FAIL T2.PROV.01
        write_provenance_manifests(
            kids, gc_dir, gc_apk,
            os.path.join(kids, APK_FILENAMES["tux"]),
            os.path.join(kids, APK_FILENAMES["candy"]),
            precision="int8",
        )
        self.assertEqual(
            _by_id(run_tier2(kids, "all", self.tools, baseline_snapshot=self.baseline_snapshot_path))["T2.PROV.01"].status,
            "FAIL",
        )

        # Negative 2: Stale Edge-TTS hash left in GCompris voices-vi.rcc -> FAIL T2.GC.02
        stale_rcc_files = {
            f"gcompris/data/voices-ogg/vi/{rp}": (
                self.old_ogg_clips[0] if idx == 0 else self.ogg_clips[idx % len(self.ogg_clips)]
            )
            for idx, rp in enumerate(self.gc_rel_paths)
        }
        stale_rcc = build_rcc_v2(stale_rcc_files)
        _rewrite_zip_apk(
            os.path.join(self.base_gc, "dist", "GCompris-TiengViet-FullVoice.apk"),
            gc_apk,
            {
                "assets/share/GCompris/rcc/voices-vi.rcc": (stale_rcc, zipfile.ZIP_STORED),
                "assets/data3/voices-ogg/voices-vi.rcc": (stale_rcc, zipfile.ZIP_STORED),
                "assets/share/GCompris/rcc/core.rcc": (stale_rcc, zipfile.ZIP_STORED),
            },
        )
        self.assertEqual(
            _by_id(run_tier2(kids, "gcompris", self.tools, baseline_snapshot=self.baseline_snapshot_path))["T2.GC.02"].status,
            "FAIL",
        )

        # Negative 3: Stale Edge-TTS hash in Candy talk_on.ogg OR mutated SFX hit0.ogg -> FAIL CM-T2-03
        base_candy = os.path.join(self.base_kids, APK_FILENAMES["candy"])
        candy_apk = os.path.join(kids, APK_FILENAMES["candy"])
        _rewrite_zip_apk(base_candy, candy_apk, {"assets/sound/talk_on.ogg": (self.old_ogg_clips[0], zipfile.ZIP_STORED)})
        self.assertEqual(
            _by_id(run_tier2(kids, "candy", self.tools, baseline_snapshot=self.baseline_snapshot_path))["CM-T2-03"].status,
            "FAIL",
        )
        _rewrite_zip_apk(base_candy, candy_apk, {"assets/sound/hit0.ogg": (self.ogg_clips[0], zipfile.ZIP_STORED)})
        self.assertEqual(
            _by_id(run_tier2(kids, "candy", self.tools, baseline_snapshot=self.baseline_snapshot_path))["CM-T2-03"].status,
            "FAIL",
        )

        # Negative 4: Stale Edge-TTS hash in Tux hen_desc_vi.ogg OR mutated Tux SFX -> FAIL T2.TUX.08
        base_tux = os.path.join(self.base_kids, APK_FILENAMES["tux"])
        tux_apk = os.path.join(kids, APK_FILENAMES["tux"])
        _rewrite_zip_apk(base_tux, tux_apk, {"assets/stamps/animals/hen_desc_vi.ogg": (self.old_ogg_clips[0], zipfile.ZIP_STORED)})
        self.assertEqual(
            _by_id(run_tier2(kids, "tux", self.tools, baseline_snapshot=self.baseline_snapshot_path))["T2.TUX.08"].status,
            "FAIL",
        )
        _rewrite_zip_apk(base_tux, tux_apk, {"assets/stamps/sfx/sfx_000.ogg": (self.old_ogg_clips[0], zipfile.ZIP_STORED)})
        self.assertEqual(
            _by_id(run_tier2(kids, "tux", self.tools, baseline_snapshot=self.baseline_snapshot_path))["T2.TUX.08"].status,
            "FAIL",
        )

    def test_tier2_candy_valid_and_corrupt_ogg_fail(self) -> None:
        kids = self._new_kids_dir()
        res = run_tier2(kids, "candy", self.tools, baseline_snapshot=self.baseline_snapshot_path)
        self.assertEqual([r for r in res if r.status != "PASS"], [])

        base_candy = os.path.join(self.base_kids, APK_FILENAMES["candy"])
        candy_apk = os.path.join(kids, APK_FILENAMES["candy"])

        _rewrite_zip_apk(base_candy, candy_apk, {"assets/sound/guide_intro.ogg": (b"OggS" + b"\x00" * 1100, zipfile.ZIP_STORED)})
        self.assertEqual(_by_id(run_tier2(kids, "candy", self.tools, baseline_snapshot=self.baseline_snapshot_path))["CM-T2-02"].status, "FAIL")

        _rewrite_zip_apk(base_candy, candy_apk, {"assets/sound/guide_intro.ogg": (self.silent_ogg, zipfile.ZIP_STORED)})
        self.assertEqual(_by_id(run_tier2(kids, "candy", self.tools, baseline_snapshot=self.baseline_snapshot_path))["CM-T2-02"].status, "FAIL")

    # ------------------------------------------------------------------
    # Tier 3 Tests
    # ------------------------------------------------------------------
    def test_tier3_tux_elf64_tools_mo_voice_hooks_and_gcompris_4apk(self) -> None:
        kids, gc_dir, gc_apk = self._new_workspace()

        # 1. Positive all 4 APKs (TUX-T3-01..03, GC-T3-01, CM-T3-01..03, FTM-T3-01..05, T3.XAPK.01)
        res = _by_id(run_tier3(kids, "all", self.tools))
        self.assertEqual(res["TUX-T3-01"].status, "PASS", res["TUX-T3-01"].message)
        self.assertEqual(res["TUX-T3-02"].status, "PASS", res["TUX-T3-02"].message)
        self.assertEqual(res["TUX-T3-03"].status, "PASS", res["TUX-T3-03"].message)
        self.assertEqual(res["GC-T3-01"].status, "PASS", res["GC-T3-01"].message)
        self.assertEqual(res["T3.XAPK.01"].status, "PASS", res["T3.XAPK.01"].message)

        # 2. Negative TUX-T3-01 (16 tools in libtuxpaint.so)
        base_tux = os.path.join(self.base_kids, APK_FILENAMES["tux"])
        tux_apk = os.path.join(kids, APK_FILENAMES["tux"])
        _rewrite_zip_apk(
            base_tux,
            tux_apk,
            {
                "lib/arm64-v8a/libtuxpaint.so": (
                    make_tux_libtuxpaint_so(include_all_16_tools=True, include_voice_hooks=True),
                    zipfile.ZIP_DEFLATED,
                )
            },
        )
        self.assertEqual(_by_id(run_tier3(kids, "tux", self.tools))["TUX-T3-01"].status, "FAIL")

        # 3. Negative TUX-T3-02 (untranslated magic string) & TUX-T3-03 (missing voice hooks)
        bad_entries = make_tux_entries(
            self.ogg_clips,
            self.tux_font,
            sfx_clips=self.sfx_ogg_clips,
            include_voice_hooks=False,
            include_untranslated_magic=True,
        )
        build_apk(
            tux_apk,
            self.tools,
            package="org.tuxpaint",
            version_code=9350,
            version_name="0.9.35",
            target_sdk=34,
            activity_name="org.tuxpaint.tuxpaintActivity",
            exported=True,
            entries=bad_entries,
            string_resources=make_tux_string_resources(include_vi=True),
        )
        r_bad = _by_id(run_tier3(kids, "tux", self.tools))
        self.assertEqual(r_bad["TUX-T3-02"].status, "FAIL")
        self.assertEqual(r_bad["TUX-T3-03"].status, "FAIL")

        # 4. Negative GC-T3-01 (runner reports failed=1)
        _write_mock_gcompris_runner(gc_dir, total=93, failed=1, rc=1)
        self.assertEqual(_by_id(run_tier3(kids, "gcompris", self.tools))["GC-T3-01"].status, "FAIL")

        # 5. Negative T3.XAPK.01 (unsigned GCompris APK)
        gc_entries, _ = make_gcompris_entries(self.ogg_clips)
        build_apk(
            gc_apk,
            self.tools,
            package="net.gcompris.full",
            version_code=260201,
            version_name="26.2",
            target_sdk=36,
            activity_name="net.gcompris.GComprisActivity",
            exported=True,
            entries=gc_entries,
            sign=False,
            permissions=sorted(GCOMPRIS_ALLOWED_BASELINE_PERMISSIONS),
        )
        self.assertEqual(_by_id(run_tier3(kids, "all", self.tools))["T3.XAPK.01"].status, "FAIL")

    def test_tier3_ftm_both_web_roots_and_negative_offline_bugs(self) -> None:
        kids = self._new_kids_dir()
        res = run_tier3(kids, "ftm", self.tools)
        self.assertEqual([r for r in res if r.status != "PASS"], [])

        ftm_apk = os.path.join(kids, APK_FILENAMES["ftm"])
        build_apk(
            ftm_apk,
            self.tools,
            package="vn.kids.feedthemonster",
            version_code=180,
            version_name="1.8.0",
            target_sdk=34,
            activity_name="vn.kids.feedthemonster.MainActivity",
            exported=True,
            entries=make_ftm_entries(self.mp3_clips, self.candy_font, web_root="assets/ftm/"),
        )
        res_alt = run_tier3(kids, "ftm", self.tools)
        self.assertEqual([r for r in res_alt if r.status != "PASS"], [])

        _rewrite_zip_apk(
            ftm_apk,
            ftm_apk + ".tmp",
            {
                "assets/ftm/index.html": (
                    b'<script src="https://connect.facebook.net/en_US/fbevents.js"></script>',
                    zipfile.ZIP_DEFLATED,
                ),
                "assets/ftm/feedTheMonster.js": (
                    b'const fonts={"Vietnamese":"Atma-SemiBold"};const sw="workbox-cdn";',
                    zipfile.ZIP_DEFLATED,
                ),
                "assets/ftm/lang/french/ftm_french.json": (b"{}", zipfile.ZIP_DEFLATED),
                "classes.dex": (b"dex\n035\x00https://feedthemonster.curiouscontent.org", zipfile.ZIP_DEFLATED),
            },
        )
        shutil.move(ftm_apk + ".tmp", ftm_apk)
        r = _by_id(run_tier3(kids, "ftm", self.tools))
        self.assertEqual(r["FTM-T3-01"].status, "FAIL")
        self.assertEqual(r["FTM-T3-04"].status, "FAIL")
        self.assertEqual(r["FTM-T3-05"].status, "FAIL")

        shutil.copyfile(PREVIEW_FTM_APK, ftm_apk)
        r_prev = _by_id(run_tier3(kids, "ftm", self.tools))
        self.assertEqual(r_prev["FTM-T3-01"].status, "FAIL")

    def test_tier3_candy_jvm_runner_pass_fail_and_dex_charset(self) -> None:
        kids = self._new_kids_dir()
        res = _by_id(run_tier3(kids, "candy", self.tools))
        self.assertEqual(res["CM-T3-01"].status, "PASS")
        self.assertEqual(res["CM-T3-02"].status, "PASS")
        self.assertEqual(res["CM-T3-03"].status, "PASS")

        write_candy_java_tests(os.path.join(kids, "candy_memory"), should_pass=False)
        res_fail = _by_id(run_tier3(kids, "candy", self.tools))
        self.assertEqual(res_fail["CM-T3-01"].status, "FAIL")
        self.assertEqual(res_fail["CM-T3-02"].status, "FAIL")

        build_apk(
            os.path.join(kids, APK_FILENAMES["candy"]),
            self.tools,
            package="se.tube42.kidsmem.android",
            version_code=18,
            version_name="1.7.0",
            target_sdk=34,
            activity_name="se.tube42.kidsmem.android.MainActivity",
            exported=True,
            entries=make_candy_entries(self.ogg_clips, self.candy_font, include_vn_dex=False),
        )
        res_dex = _by_id(run_tier3(kids, "candy", self.tools))
        self.assertEqual(res_dex["CM-T3-03"].status, "FAIL")

        shutil.copyfile(PREVIEW_CANDY_APK, os.path.join(kids, APK_FILENAMES["candy"]))
        res_up = _by_id(run_tier3(kids, "candy", self.tools))
        self.assertEqual(res_up["CM-T3-03"].status, "FAIL")

    # ------------------------------------------------------------------
    # Tier 4 ADB tests (mocked; never touches a real device)
    # ------------------------------------------------------------------
    def test_tier4_no_device_require_device_and_mocked_smoke(self) -> None:
        kids = self._new_kids_dir()

        # 1. --no-device -> SKIP all 9 Tier 4 checks (5 tux + gc + candy + ftm + shared)
        r_skip = run_tier4(kids, "all", self.tools, no_device=True)
        self.assertEqual(len(r_skip), 9)
        self.assertTrue(all(r.status == "SKIP" for r in r_skip))

        # 2. --require-device with 0 online devices -> FAIL
        with mock.patch("e2e_tests.tier4_adb.list_online_adb_devices", return_value=[]):
            r_req = run_tier4(kids, "all", self.tools, require_device=True)
            self.assertEqual(r_req[0].status, "FAIL")

        # 3. Direct screencap PNG analyzer positive & negative tests
        good_png = make_tux_panels_png(width=2400, height=1080, left_w=240, right_w=240, num_tools=9)
        ok_p, msg_p, metrics_p = analyze_tux_panels_png(good_png)
        self.assertTrue(ok_p, msg_p)
        self.assertEqual(metrics_p["occupied_slots"], 9)

        small_png = make_tux_panels_png(width=2400, height=1080, left_w=172, right_w=172, num_tools=9)
        ok_sm, _msg_sm, _ = analyze_tux_panels_png(small_png)
        self.assertFalse(ok_sm)

        gray_png = make_tux_panels_png(width=2400, height=1080, left_w=240, right_w=240, num_tools=9, gray_slot=True)
        ok_gr, _msg_gr, _ = analyze_tux_panels_png(gray_png)
        self.assertFalse(ok_gr)

        # 4. Mocked device happy path across all 4 APKs
        def fake_run_pass(cmd, timeout=60, cwd=None, input_bytes=None):
            joined = " ".join(cmd)
            if "aapt2" in joined:
                if "GCompris" in joined:
                    return 0, "package: name='net.gcompris.full' versionCode='260201'\nlaunchable-activity: name='net.gcompris.GComprisActivity'\n", ""
                if "TuxPaint" in joined:
                    return 0, "package: name='org.tuxpaint' versionCode='9350'\nlaunchable-activity: name='org.tuxpaint.tuxpaintActivity'\n", ""
                if "CandyMemory" in joined:
                    return 0, "package: name='se.tube42.kidsmem.android' versionCode='18'\nlaunchable-activity: name='se.tube42.kidsmem.android.MainActivity'\n", ""
                return 0, "package: name='vn.kids.feedthemonster' versionCode='180'\nlaunchable-activity: name='vn.kids.feedthemonster.MainActivity'\n", ""
            if "query-activities" in joined:
                return 0, "org.tuxpaint/.tuxpaintActivity\n", ""
            if "install" in joined:
                return 0, "Success\n", ""
            if "pm path" in joined:
                return 0, "package:/data/app/base.apk\n", ""
            if "am start" in joined:
                return 0, "Status: ok\n", ""
            if "pidof" in joined:
                return 0, "12345\n", ""
            if "dumpsys media.audio_flinger" in joined:
                return 0, "Tracks of content: ACTIVE AudioTrack\n", ""
            if "logcat -d" in joined:
                return 0, "01-01 00:00:01.000 I/ActivityManager: Displayed ok\n", ""
            return 0, "", ""

        with mock.patch("e2e_tests.tier4_adb.list_online_adb_devices", return_value=["mock001"]), \
             mock.patch("e2e_tests.tier4_adb.run_cmd", side_effect=fake_run_pass), \
             mock.patch("e2e_tests.tier4_adb.run_cmd_bytes", return_value=(0, good_png, "")):
            r_ok = _by_id(run_tier4(kids, "all", self.tools, wait_seconds=0.0))
            self.assertEqual(r_ok["T4.TUX.LAUNCHER"].status, "PASS")
            self.assertEqual(r_ok["T4.TUX.COLDSTART"].status, "PASS")
            self.assertEqual(r_ok["T4.TUX.PANELS"].status, "PASS")
            self.assertEqual(r_ok["T4.TUX.VOICE.TOOLS"].status, "PASS")
            self.assertEqual(r_ok["T4.TUX.VOICE.STAMPS"].status, "PASS")
            self.assertEqual(r_ok["T4.GC.SMOKE"].status, "PASS")
            self.assertEqual(r_ok["T4.CANDY.SMOKE"].status, "PASS")
            self.assertEqual(r_ok["T4.FTM.SMOKE"].status, "PASS")
            self.assertEqual(r_ok["T4.SHARED.OFFLINE_LAUNCH"].status, "PASS")

        # 5. Mocked ConfigActivity in launcher -> FAIL T4.TUX.LAUNCHER
        def fake_run_dual_launcher(cmd, timeout=60, cwd=None, input_bytes=None):
            if "query-activities" in " ".join(cmd):
                return 0, "org.tuxpaint/.tuxpaintActivity\norg.tuxpaint/.ConfigActivity\n", ""
            return fake_run_pass(cmd, timeout=timeout, cwd=cwd, input_bytes=input_bytes)

        with mock.patch("e2e_tests.tier4_adb.list_online_adb_devices", return_value=["mock001"]), \
             mock.patch("e2e_tests.tier4_adb.run_cmd", side_effect=fake_run_dual_launcher), \
             mock.patch("e2e_tests.tier4_adb.run_cmd_bytes", return_value=(0, good_png, "")):
            r_bad_l = _by_id(run_tier4(kids, "tux", self.tools, wait_seconds=0.0))
            self.assertEqual(r_bad_l["T4.TUX.LAUNCHER"].status, "FAIL")

    # ------------------------------------------------------------------
    # CLI run_e2e.py End-to-End Test
    # ------------------------------------------------------------------
    def test_cli_run_e2e_json_and_exit_codes(self) -> None:
        kids, _gc_dir, gc_apk = self._new_workspace()
        json_out = os.path.join(kids, "e2e_report.json")
        rc = run_e2e_main(
            [
                "--kids-dir",
                kids,
                "--gcompris-apk",
                gc_apk,
                "--baseline-snapshot",
                self.baseline_snapshot_path,
                "--apk",
                "all",
                "--tier",
                "all",
                "--no-device",
                "--json-out",
                json_out,
            ]
        )
        self.assertEqual(rc, 0)
        self.assertTrue(os.path.isfile(json_out))
        with open(json_out, "r", encoding="utf-8") as f:
            report = json.load(f)
        self.assertEqual(report["failed"], 0)
        self.assertEqual(report["skipped"], 9)
        self.assertGreater(report["passed"], 35)

        os.remove(os.path.join(kids, APK_FILENAMES["candy"]))
        rc_fail = run_e2e_main(
            ["--kids-dir", kids, "--apk", "candy", "--tier", "1", "--no-device"]
        )
        self.assertEqual(rc_fail, 1)

    # ------------------------------------------------------------------
    # Gate 1 Hardening Regression Tests (Challenger / Reviewer / Auditor)
    # ------------------------------------------------------------------
    def test_tux_arsc_translatable_false_and_config_only_exemption(self) -> None:
        kids = self._new_kids_dir()
        tux_apk = os.path.join(kids, APK_FILENAMES["tux"])
        tux_entries = make_tux_entries(self.ogg_clips, self.tux_font, sfx_clips=self.sfx_ogg_clips)

        # Valid: values/ has app_name/app_config/app_contact + ConfigActivity settings;
        # values-vi/ omits translatable="false" & unused ConfigActivity strings, translates runtime keys
        build_apk(
            tux_apk,
            self.tools,
            package="org.tuxpaint",
            version_code=9350,
            version_name="0.9.35",
            target_sdk=34,
            activity_name="org.tuxpaint.tuxpaintActivity",
            exported=True,
            entries=tux_entries,
            extra_activities_xml='<activity android:name="org.tuxpaint.ConfigActivity" android:exported="false" />',
            string_resources=make_tux_string_resources(
                include_vi=True,
                include_translatable_false=True,
                include_config_only=True,
            ),
        )
        r1 = _by_id(run_tier1(kids, "tux", self.tools))
        r2 = _by_id(run_tier2(kids, "tux", self.tools, baseline_snapshot=self.baseline_snapshot_path))
        self.assertEqual(r1["T1.TUX.04"].status, "PASS", r1["T1.TUX.04"].message)
        self.assertEqual(r2["T2.TUX.06"].status, "PASS", r2["T2.TUX.06"].message)

        # Missing runtime-reachable string Request_motivation -> MUST FAIL both T1.TUX.04 and T2.TUX.06
        build_apk(
            tux_apk,
            self.tools,
            package="org.tuxpaint",
            version_code=9350,
            version_name="0.9.35",
            target_sdk=34,
            activity_name="org.tuxpaint.tuxpaintActivity",
            exported=True,
            entries=tux_entries,
            string_resources=make_tux_string_resources(
                include_vi=True,
                include_translatable_false=True,
                include_config_only=True,
                omit_vi_keys=("Request_motivation",),
            ),
        )
        r1_bad = _by_id(run_tier1(kids, "tux", self.tools))
        r2_bad = _by_id(run_tier2(kids, "tux", self.tools, baseline_snapshot=self.baseline_snapshot_path))
        self.assertEqual(r1_bad["T1.TUX.04"].status, "FAIL")
        self.assertEqual(r2_bad["T2.TUX.06"].status, "FAIL")

    def test_manifest_activity_alias_and_uses_permission_sdk_23_rejection(self) -> None:
        kids = self._new_kids_dir()
        tux_apk = os.path.join(kids, APK_FILENAMES["tux"])
        tux_entries = make_tux_entries(self.ogg_clips, self.tux_font, sfx_clips=self.sfx_ogg_clips)

        # 1. <activity-alias> with MAIN+LAUNCHER must FAIL T1.TUX.01 and T1.TUX.02
        alias_xml = '''        <activity-alias
            android:name="org.tuxpaint.ConfigAlias"
            android:targetActivity="org.tuxpaint.tuxpaintActivity"
            android:exported="true">
            <intent-filter>
                <action android:name="android.intent.action.MAIN" />
                <category android:name="android.intent.category.LAUNCHER" />
            </intent-filter>
        </activity-alias>'''
        build_apk(
            tux_apk,
            self.tools,
            package="org.tuxpaint",
            version_code=9350,
            version_name="0.9.35",
            target_sdk=34,
            activity_name="org.tuxpaint.tuxpaintActivity",
            exported=True,
            entries=tux_entries,
            extra_activities_xml=alias_xml,
            string_resources=make_tux_string_resources(include_vi=True),
        )
        r_alias = _by_id(run_tier1(kids, "tux", self.tools))
        self.assertEqual(r_alias["T1.TUX.01"].status, "FAIL")
        self.assertEqual(r_alias["T1.TUX.02"].status, "FAIL")

        # 2. <uses-permission-sdk-23 android:name="android.permission.INTERNET" /> must FAIL T1.TUX.OFFLINE
        build_apk(
            tux_apk,
            self.tools,
            package="org.tuxpaint",
            version_code=9350,
            version_name="0.9.35",
            target_sdk=34,
            activity_name="org.tuxpaint.tuxpaintActivity",
            exported=True,
            entries=tux_entries,
            string_resources=make_tux_string_resources(include_vi=True),
            extra_manifest_xml='    <uses-permission-sdk-23 android:name="android.permission.INTERNET" />',
        )
        r_perm = _by_id(run_tier1(kids, "tux", self.tools))
        self.assertEqual(r_perm["T1.TUX.OFFLINE"].status, "FAIL")

    def test_tier2_provenance_completeness_and_apk_ogg_entry_keys(self) -> None:
        kids, gc_dir, _gc_apk = self._new_workspace()

        # 1. Truncated 1-clip GCompris manifest -> FAIL T2.PROV.01
        gc_manifest_path = os.path.join(gc_dir, "build", "audio", "manifest.json")
        with open(gc_manifest_path, "r", encoding="utf-8") as f:
            gc_manifest = json.load(f)
        orig_gc_items = list(gc_manifest["items"])
        gc_manifest["items"] = orig_gc_items[:1]
        with open(gc_manifest_path, "w", encoding="utf-8") as f:
            json.dump(gc_manifest, f)
        r_trunc = _by_id(run_tier2(kids, "gcompris", self.tools, baseline_snapshot=self.baseline_snapshot_path))
        self.assertEqual(r_trunc["T2.PROV.01"].status, "FAIL")

        # 2. Full count + 1 missing nonexistent APK key -> FAIL T2.PROV.01
        gc_manifest["items"] = orig_gc_items[:-1] + [
            {"path": "words/nonexistent_fake.ogg", "sha256": orig_gc_items[-1]["sha256"]}
        ]
        with open(gc_manifest_path, "w", encoding="utf-8") as f:
            json.dump(gc_manifest, f)
        r_miss = _by_id(run_tier2(kids, "gcompris", self.tools, baseline_snapshot=self.baseline_snapshot_path))
        self.assertEqual(r_miss["T2.PROV.01"].status, "FAIL")

        # Restore GCompris manifest
        gc_manifest["items"] = orig_gc_items
        with open(gc_manifest_path, "w", encoding="utf-8") as f:
            json.dump(gc_manifest, f)

        # 3. Tux stamps manifest using "apk_entry" key passes T2.PROV.01;
        #    voice_manifest.json using "ogg_entry" passes TUX-T3-03 when valid, FAILS when missing
        stamps_manifest_path = os.path.join(kids, "tux_paint", "stamps_vi_manifest.json")
        with open(stamps_manifest_path, "r", encoding="utf-8") as f:
            st_data = json.load(f)
        st_data["entries"] = [
            {"apk_entry": rec["ogg_entry"], "sha256": rec["sha256"]}
            for rec in st_data["entries"]
        ]
        with open(stamps_manifest_path, "w", encoding="utf-8") as f:
            json.dump(st_data, f)

        voice_manifest_path = os.path.join(kids, "tux_paint", "voice_manifest.json")
        with open(voice_manifest_path, "r", encoding="utf-8") as f:
            vm_data = json.load(f)
        orig_vm_items = list(vm_data["items"])
        vm_data["items"] = [
            {"ogg_entry": rec["apk_entry"], "sha256": rec["sha256"]}
            for rec in orig_vm_items
        ]
        with open(voice_manifest_path, "w", encoding="utf-8") as f:
            json.dump(vm_data, f)

        r_t2 = _by_id(run_tier2(kids, "tux", self.tools, baseline_snapshot=self.baseline_snapshot_path))
        self.assertEqual(r_t2["T2.PROV.01"].status, "PASS", r_t2["T2.PROV.01"].message)
        r_t3 = _by_id(run_tier3(kids, "tux", self.tools))
        self.assertEqual(r_t3["TUX-T3-03"].status, "PASS", r_t3["TUX-T3-03"].message)

        # Missing file referenced via "ogg_entry" -> FAIL TUX-T3-03
        vm_data["items"].append({"ogg_entry": "assets/data/sounds/vi/options/missing_opt.ogg", "sha256": "0" * 64})
        with open(voice_manifest_path, "w", encoding="utf-8") as f:
            json.dump(vm_data, f)
        r_t3_bad = _by_id(run_tier3(kids, "tux", self.tools))
        self.assertEqual(r_t3_bad["TUX-T3-03"].status, "FAIL")

    def test_tier3_tux_multi_run_data_rel_ro_scan(self) -> None:
        kids = self._new_kids_dir()
        base_tux = os.path.join(self.base_kids, APK_FILENAMES["tux"])
        tux_apk = os.path.join(kids, APK_FILENAMES["tux"])
        _rewrite_zip_apk(
            base_tux,
            tux_apk,
            {
                "lib/arm64-v8a/libtuxpaint.so": (
                    make_tux_libtuxpaint_so(
                        include_all_16_tools=False,
                        include_voice_hooks=True,
                        prepend_unrelated_arrays=True,
                    ),
                    zipfile.ZIP_DEFLATED,
                )
            },
        )
        r = _by_id(run_tier3(kids, "tux", self.tools))
        self.assertEqual(r["TUX-T3-01"].status, "PASS", r["TUX-T3-01"].message)

    def test_tier4_panels_grayscale_high_contrast_2560x1600_and_audio_active_regex(self) -> None:
        # 1. Grayscale high-contrast (60..220 R=G=B) disabled slot alongside 8 colorful cells -> FAIL
        hc_gray_png = make_tux_panels_png(
            width=2400,
            height=1080,
            left_w=240,
            right_w=240,
            num_tools=8,
            gray_slot=True,
            gray_colors=((60, 60, 60), (220, 220, 220)),
        )
        ok_hc, msg_hc, metrics_hc = analyze_tux_panels_png(hc_gray_png)
        self.assertFalse(ok_hc, msg_hc)
        self.assertGreaterEqual(metrics_hc["gray_slots"], 1)

        # 2. 2560x1600 aspect-ratio scaling: enlarged 256px (128x128) passes, baseline 183px fails
        tall_enlarged = make_tux_panels_png(
            width=2560, height=1600, left_w=256, right_w=256, num_tools=9
        )
        ok_tall, msg_tall, _ = analyze_tux_panels_png(tall_enlarged)
        self.assertTrue(ok_tall, msg_tall)

        tall_baseline = make_tux_panels_png(
            width=2560, height=1600, left_w=183, right_w=183, num_tools=9
        )
        ok_tall_base, _msg_tb, _ = analyze_tux_panels_png(tall_baseline)
        self.assertFalse(ok_tall_base)

        # 3. _check_audio_active / is_audio_active_output regex tightening
        self.assertTrue(is_audio_active_output("Tracks of content: ACTIVE AudioTrack"))
        self.assertTrue(is_audio_active_output("state: ACTIVE"))
        self.assertTrue(is_audio_active_output("AudioPlaybackConfiguration state:started PLAYER_STATE_STARTED"))
        self.assertTrue(is_audio_active_output("AudioFlinger thread 0x123 ACTIVE"))
        self.assertTrue(is_audio_active_output("active=true"))

        self.assertFalse(is_audio_active_output("AudioTrack"))
        self.assertFalse(is_audio_active_output("Output thread (Mixer):\n  Mix"))
        self.assertFalse(is_audio_active_output("AudioTrack state: PAUSED\nPLAYER_STATE_PAUSED\nINACTIVE\n0 active tracks"))

        # 4. Mocked Tier 4 Tux check fails on idle/paused AudioTrack dumpsys output
        kids = self._new_kids_dir()
        good_png = make_tux_panels_png(width=2400, height=1080, left_w=240, right_w=240, num_tools=9)

        def fake_run_idle_audio(cmd, timeout=60, cwd=None, input_bytes=None):
            joined = " ".join(cmd)
            if "aapt2" in joined:
                return 0, "package: name='org.tuxpaint' versionCode='9350'\nlaunchable-activity: name='org.tuxpaint.tuxpaintActivity'\n", ""
            if "query-activities" in joined:
                return 0, "org.tuxpaint/.tuxpaintActivity\n", ""
            if "install" in joined:
                return 0, "Success\n", ""
            if "pm path" in joined:
                return 0, "package:/data/app/base.apk\n", ""
            if "am start" in joined:
                return 0, "Status: ok\n", ""
            if "pidof" in joined:
                return 0, "12345\n", ""
            if "dumpsys media.audio_flinger" in joined:
                return 0, "Output thread (Mixer):\n  AudioTrack state: PAUSED\n  0 active tracks\n", ""
            if "dumpsys audio" in joined:
                return 0, "AudioPlaybackConfiguration state:paused PLAYER_STATE_PAUSED\n", ""
            if "logcat -d" in joined:
                return 0, "01-01 00:00:01.000 I/ActivityManager: Displayed ok\n", ""
            return 0, "", ""

        with mock.patch("e2e_tests.tier4_adb.list_online_adb_devices", return_value=["mock001"]), \
             mock.patch("e2e_tests.tier4_adb.run_cmd", side_effect=fake_run_idle_audio), \
             mock.patch("e2e_tests.tier4_adb.run_cmd_bytes", return_value=(0, good_png, "")):
            r_idle = _by_id(run_tier4(kids, "tux", self.tools, wait_seconds=0.0))
            self.assertEqual(r_idle["T4.TUX.VOICE.TOOLS"].status, "FAIL")
            self.assertEqual(r_idle["T4.TUX.VOICE.STAMPS"].status, "FAIL")

    def test_tier4_faithful_coldstart_0gap_panels_from_real_apk_assets(self) -> None:
        # 1. Faithful 2400x1080 0-gap cold-start panels WITH r_tcolors + r_colors + r_tuxarea
        #    (buttons_tall=5 and buttons_tall=6, with and without text labels) -> PASS
        configs_pass = [
            ("2400x1080_tall6_labels", dict(width=2400, height=1080, left_w=240, right_w=240, buttons_tall=6, with_labels=True)),
            ("2400x1080_tall6_nolabels", dict(width=2400, height=1080, left_w=240, right_w=240, buttons_tall=6, with_labels=False)),
            ("2400x1080_tall5_240", dict(width=2400, height=1080, left_w=240, right_w=240, buttons_tall=5, with_labels=True)),
            ("2400x1080_tall5_264", dict(width=2400, height=1080, left_w=264, right_w=264, buttons_tall=5, with_labels=True)),
            ("2560x1600_256", dict(width=2560, height=1600, left_w=256, right_w=256, buttons_tall=8, with_labels=True)),
            ("2560x1600_354", dict(width=2560, height=1600, left_w=354, right_w=354, buttons_tall=6, with_labels=True)),
            ("1920x1080_240", dict(width=1920, height=1080, left_w=240, right_w=240, buttons_tall=6, with_labels=True)),
            ("1280x720_160", dict(width=1280, height=720, left_w=160, right_w=160, buttons_tall=6, with_labels=True)),
            ("2400x1080_0px_rttools", dict(width=2400, height=1080, left_w=240, right_w=240, buttons_tall=6, with_r_ttools=False, with_labels=True)),
        ]
        for label, kw in configs_pass:
            cold_png = make_tux_coldstart_panels_png(
                num_tools=9,
                off_slots=(6, 7),
                with_colors=True,
                **kw,
            )
            ok_c, msg_c, m_c = analyze_tux_panels_png(cold_png)
            self.assertTrue(ok_c, f"{label}: {msg_c}")
            self.assertEqual(m_c["rows"], 5, f"{label}: {m_c}")
            self.assertEqual(m_c["occupied_or_undo_redo"], 9, f"{label}: {m_c}")
            self.assertEqual(m_c["occupied_slots"], 7, f"{label}: {m_c}")
            self.assertEqual(m_c["coldstart_undo_redo_slots"], 2, f"{label}: {m_c}")
            self.assertEqual(m_c["gray_slots"], 0, f"{label}: {m_c}")
            self.assertEqual(m_c["extra_row_slots"], 0, f"{label}: {m_c}")

        # 2. Disabled Eraser (slot 8) or Stamp (slot 1) on btn_off.png -> MUST FAIL
        bad_eraser = make_tux_coldstart_panels_png(
            width=2400, height=1080, left_w=240, right_w=240, num_tools=9, off_slots=(6, 7, 8)
        )
        ok_e, msg_e, m_e = analyze_tux_panels_png(bad_eraser)
        self.assertFalse(ok_e, msg_e)
        self.assertGreaterEqual(m_e["gray_slots"], 1)

        bad_stamp = make_tux_coldstart_panels_png(
            width=2400, height=1080, left_w=240, right_w=240, num_tools=9, off_slots=(1, 6, 7)
        )
        ok_s, msg_s, m_s = analyze_tux_panels_png(bad_stamp)
        self.assertFalse(ok_s, msg_s)
        self.assertGreaterEqual(m_s["gray_slots"], 1)

        # Synthetic num_tools=8, gray_slot=True (places gray slot at row 4 col 0) -> MUST FAIL
        synth_gray = make_tux_panels_png(
            width=2400, height=1080, left_w=240, right_w=240, num_tools=8, gray_slot=True
        )
        ok_sg, msg_sg, _ = analyze_tux_panels_png(synth_gray)
        self.assertFalse(ok_sg, msg_sg)

        # 3. 16-tool tool_avail=0 cheat WITH r_tcolors + r_colors (>= 6 rows / extra slots) -> MUST FAIL
        cheat_16 = make_tux_coldstart_panels_png(
            width=2400,
            height=1080,
            left_w=240,
            right_w=240,
            num_tools=16,
            off_slots=tuple(range(6, 16)),
            with_colors=True,
        )
        ok_16, msg_16, m_16 = analyze_tux_panels_png(cheat_16)
        self.assertFalse(ok_16, msg_16)
        self.assertGreaterEqual(m_16["rows"], 6)
        self.assertGreater(m_16["extra_row_slots"], 0)

        cheat_16_tall8 = make_tux_coldstart_panels_png(
            width=2560,
            height=1600,
            left_w=256,
            right_w=256,
            num_tools=16,
            buttons_tall=8,
            off_slots=tuple(range(6, 16)),
            with_colors=True,
        )
        ok_16_t8, msg_16_t8, m_16_t8 = analyze_tux_panels_png(cheat_16_tall8)
        self.assertFalse(ok_16_t8, msg_16_t8)
        self.assertGreaterEqual(m_16_t8["rows"], 8)
        self.assertGreater(m_16_t8["extra_row_slots"], 0)

        # 4. Baseline 172 px panel width -> MUST FAIL
        base_172 = make_tux_coldstart_panels_png(
            width=2400, height=1080, left_w=172, right_w=172, num_tools=9, off_slots=(6, 7)
        )
        ok_b, _msg_b, _ = analyze_tux_panels_png(base_172)
        self.assertFalse(ok_b)

    # ------------------------------------------------------------------
    # Tier-5 Adversarial Hardening Regression Tests (G1-G7)
    # ------------------------------------------------------------------
    def test_g1_tier4_color_y_and_per_target_audio_isolation(self) -> None:
        # 1. color_y lands inside r_colors across phone/tablet/720p geometries and y_canvas_end is exported
        for W, H, bsize in [(2400, 1080, 120), (1920, 1080, 120), (2560, 1600, 120), (1280, 720, 80)]:
            y_tux = H - 140
            y_col = y_tux - bsize
            png = make_tux_coldstart_panels_png(
                width=W,
                height=H,
                left_w=2 * bsize,
                right_w=2 * bsize,
                num_tools=9,
                off_slots=(6, 7),
                with_colors=True,
            )
            ok_p, msg_p, metrics = analyze_tux_panels_png(png)
            self.assertTrue(ok_p, f"{W}x{H}: {msg_p}")
            self.assertIn("y_canvas_end", metrics)
            self.assertGreater(metrics["y_canvas_end"], 0)
            new_y = compute_tux_color_y(H, {**metrics, "y_canvas_end": y_col})
            self.assertTrue(
                y_col <= new_y < y_tux,
                f"{W}x{H}: hardened color_y={new_y} missed r_colors=[{y_col},{y_tux})",
            )

        # 2. T4.TUX.VOICE.TOOLS must FAIL if tool & option play audio but color tap is silent
        kids = self._new_kids_dir()
        good_png = make_tux_panels_png(width=2400, height=1080, left_w=240, right_w=240, num_tools=9)
        flinger_calls = {"n": 0}

        def fake_run_color_silent(cmd, timeout=60, cwd=None, input_bytes=None):
            joined = " ".join(cmd)
            if "aapt2" in joined:
                return 0, "package: name='org.tuxpaint' versionCode='9350'\nlaunchable-activity: name='org.tuxpaint.tuxpaintActivity'\n", ""
            if "query-activities" in joined:
                return 0, "org.tuxpaint/.tuxpaintActivity\n", ""
            if "install" in joined:
                return 0, "Success\n", ""
            if "pm path" in joined:
                return 0, "package:/data/app/base.apk\n", ""
            if "am start" in joined:
                return 0, "Status: ok\n", ""
            if "pidof" in joined:
                return 0, "12345\n", ""
            if "dumpsys media.audio_flinger" in joined:
                flinger_calls["n"] += 1
                # Call 1 (tool)=ACTIVE, Call 2 (option)=ACTIVE, Call 3 (color)=IDLE, Call 4 (stamps)=ACTIVE
                if flinger_calls["n"] == 3:
                    return 0, "Tracks of content: IDLE\n", ""
                return 0, "Tracks of content: ACTIVE AudioTrack\n", ""
            if "logcat -d" in joined:
                return 0, "01-01 00:00:01.000 I/ActivityManager: Displayed ok\n", ""
            return 0, "", ""

        with mock.patch("e2e_tests.tier4_adb.list_online_adb_devices", return_value=["mock001"]), \
             mock.patch("e2e_tests.tier4_adb.run_cmd", side_effect=fake_run_color_silent), \
             mock.patch("e2e_tests.tier4_adb.run_cmd_bytes", return_value=(0, good_png, "")):
            r_col_fail = _by_id(run_tier4(kids, "tux", self.tools, wait_seconds=0.0))
            self.assertEqual(r_col_fail["T4.TUX.VOICE.TOOLS"].status, "FAIL")
            self.assertEqual(r_col_fail["T4.TUX.VOICE.STAMPS"].status, "PASS")

    def test_g2_ogg_parser_rejects_anullsrc_and_handles_eos_negative_granule(self) -> None:
        # 1. Pure digital silence (anullsrc) must be rejected even by OggVorbisParser.is_likely_silent()
        parser_sil = OggVorbisParser(self.silent_ogg)
        self.assertTrue(parser_sil.is_likely_silent())
        ok_sil_no_ff, _, _ = verify_ogg_bytes(self.silent_ogg, self.tools, run_ffmpeg=False)
        self.assertFalse(ok_sil_no_ff)
        ok_sil_ff, msg_sil_ff, _ = verify_ogg_bytes(self.silent_ogg, self.tools, run_ffmpeg=True)
        self.assertFalse(ok_sil_ff)
        self.assertIn("silent", msg_sil_ff.lower())

        # 2. Trailing EOS page with granule=-1 (0xFFFFFFFFFFFFFFFF) must NOT corrupt duration_seconds
        valid_ogg = self.ogg_clips[0]
        orig_dur = OggVorbisParser(valid_ogg).duration_seconds
        fake_eos = bytearray(27)
        fake_eos[0:4] = b"OggS"
        fake_eos[5] = 0x04
        fake_eos[6:14] = b"\xff" * 8
        patched_parser = OggVorbisParser(valid_ogg + bytes(fake_eos))
        self.assertLess(patched_parser.duration_seconds, 10.0)
        self.assertAlmostEqual(patched_parser.duration_seconds, orig_dur, places=4)

    def test_g3_tightened_tux_ui_thresholds_reject_truncated_manifests_and_options(self) -> None:
        kids = self._new_kids_dir()
        # 1. Truncating voice_manifest to 135 entries must FAIL T2.PROV.01
        prov_dir = os.path.join(kids, "_mut_prov")
        os.makedirs(prov_dir, exist_ok=True)
        shutil.copyfile(
            os.path.join(kids, "tux_paint", "stamps_vi_manifest.json"),
            os.path.join(prov_dir, "tux_stamps_manifest.json"),
        )
        with open(os.path.join(kids, "tux_paint", "voice_manifest.json"), "r", encoding="utf-8") as f:
            vm = json.load(f)
        vm_mut = dict(vm)
        vm_mut["items"] = vm["items"][:135]
        with open(os.path.join(prov_dir, "tux_voice_manifest.json"), "w", encoding="utf-8") as f:
            json.dump(vm_mut, f)
        res_p = _check_provenance_tier2(kids, apk_filter="tux", provenance_dir=prov_dir)
        self.assertIsNotNone(res_p)
        self.assertEqual(res_p.status, "FAIL")

        # 2. Standalone APK check (no voice_manifest.json) with 193 options deleted (100 left) must FAIL TUX-T3-03
        base_tux = os.path.join(kids, APK_FILENAMES["tux"])
        with tempfile.TemporaryDirectory() as td:
            stripped_apk = os.path.join(td, "stripped_tux.apk")
            isolated_kids = os.path.join(td, "isolated_kids")
            os.makedirs(isolated_kids, exist_ok=True)
            removed = 0
            with zipfile.ZipFile(base_tux, "r") as zin, zipfile.ZipFile(stripped_apk, "w") as zout:
                for info in zin.infolist():
                    if info.filename.startswith("assets/data/sounds/vi/options/") and removed < 193:
                        removed += 1
                        continue
                    ct = zipfile.ZIP_STORED if info.compress_type == zipfile.ZIP_STORED else zipfile.ZIP_DEFLATED
                    zout.writestr(info.filename, zin.read(info.filename), compress_type=ct)
            self.assertEqual(removed, 193)
            r_t3 = _by_id(_check_tux_tier3(isolated_kids, stripped_apk, self.tools))
            self.assertEqual(r_t3["TUX-T3-03"].status, "FAIL")

    def test_g4_g5_g6_g7_workspace_remediation_regression(self) -> None:
        scratch_root = os.path.dirname(_REPO_ROOT)
        tux_c = os.path.join(
            _REPO_ROOT,
            "tux_paint",
            "Tuxpaint-Android",
            "app",
            "src",
            "main",
            "jni",
            "tuxpaint",
            "src",
            "tuxpaint.c",
        )
        if os.path.isfile(tux_c):
            with open(tux_c, "r", encoding="utf-8", errors="replace") as f:
                c_txt = f.read()
            # G4: play_vi_voice and stamp else-branch clear callback & halt channel 2
            self.assertIn("Mix_ChannelFinished(NULL);\n  Mix_HaltChannel(2);\n  Mix_HaltChannel(VOICE_CHAN);", c_txt)
            m_stamp = c_txt.split("Mix_ChannelFinished(playstampdesc);", 1)[1][:800]
            else_part = m_stamp.split("else", 1)[1]
            self.assertIn("Mix_ChannelFinished(NULL);", else_part)
            self.assertIn("Mix_HaltChannel(2);", else_part)
            # G5: autosave uses gettext(), not gettext_noop()
            self.assertNotIn('draw_tux_text(TUX_DEFAULT, gettext_noop("Your image has been saved!"), 1);', c_txt)
            self.assertIn('draw_tux_text(TUX_DEFAULT, gettext("Your image has been saved!"), 1);', c_txt)

        gc_e2e = os.path.join(scratch_root, "GCompris-qt-vi", "tests", "run_e2e_tests.py")
        if os.path.isfile(gc_e2e):
            with open(gc_e2e, "r", encoding="utf-8") as f:
                gc_txt = f.read()
            # G6: full qm.entries scan and full %1 placeholder scan
            self.assertNotIn("qm.entries[:200]", gc_txt)
            self.assertNotIn("if checked >= 5:", gc_txt)

        candy_menu = os.path.join(
            _REPO_ROOT, "candy_memory", "core", "src", "se", "tube42", "kidsmem", "view", "MenuScene.java"
        )
        candy_svc = os.path.join(
            _REPO_ROOT, "candy_memory", "core", "src", "se", "tube42", "kidsmem", "control", "ServiceProvider.java"
        )
        if os.path.isfile(candy_menu) and os.path.isfile(candy_svc):
            with open(candy_menu, "r", encoding="utf-8") as f:
                menu_txt = f.read()
            with open(candy_svc, "r", encoding="utf-8") as f:
                svc_txt = f.read()
            # G7: MenuScene uses playSoundToggle & ServiceProvider allows toggle confirmation when muted
            self.assertIn("ServiceProvider.playSoundToggle(talk_on, talk_off, Settings.sound);", menu_txt)
            self.assertIn("stopVoice();", svc_txt)
            self.assertIn("playSoundToggle", svc_txt)


if __name__ == "__main__":
    unittest.main()
