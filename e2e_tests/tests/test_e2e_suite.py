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

from e2e_tests import APK_FILENAMES
from e2e_tests.common import check_activity_exported, discover_tools, verify_ogg_bytes
from e2e_tests.run_e2e import main as run_e2e_main
from e2e_tests.tier1_deliverables import run_tier1
from e2e_tests.tier2_assets import run_tier2
from e2e_tests.tier3_behavior import run_tier3
from e2e_tests.tier4_adb import run_tier4
from e2e_tests.tests.fixtures import (
    PREVIEW_CANDY_APK,
    PREVIEW_FTM_APK,
    PREVIEW_LALUMO_APK,
    PREVIEW_TUX_APK,
    build_apk,
    generate_distinct_audio_clips,
    generate_silent_ogg,
    load_real_fonts,
    make_candy_entries,
    make_ftm_entries,
    make_ftm_json,
    make_tux_entries,
    make_tux_mo_bytes,
    write_candy_java_tests,
    write_valid_docs,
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


class E2ESuiteSelfTests(unittest.TestCase):
    """Positive & negative verification across Tiers 1-4 and CLI runner."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.tools = discover_tools()
        cls._class_tmp = tempfile.TemporaryDirectory()
        cls.cache_dir = cls._class_tmp.name

        cls.tux_font, cls.candy_font = load_real_fonts()
        cls.mp3_clips = generate_distinct_audio_clips(
            cls.tools, os.path.join(cls.cache_dir, "mp3s"), "mp3", 98, seg_sec=0.25
        )
        cls.ogg_clips = generate_distinct_audio_clips(
            cls.tools, os.path.join(cls.cache_dir, "oggs"), "ogg", 18, seg_sec=0.25
        )
        cls.silent_ogg = generate_silent_ogg(
            cls.tools, os.path.join(cls.cache_dir, "silent_ogg"), dur_sec=1.0
        )

        # Build canonical valid signed APKs once for fast copying/mutation per test
        cls.base_kids = os.path.join(cls.cache_dir, "valid_kids")
        os.makedirs(cls.base_kids, exist_ok=True)
        write_valid_docs(cls.base_kids)
        write_candy_java_tests(os.path.join(cls.base_kids, "candy_memory"), should_pass=True)

        build_apk(
            os.path.join(cls.base_kids, APK_FILENAMES["ftm"]),
            cls.tools,
            package="vn.kids.feedthemonster",
            version_code=180,
            version_name="1.8.0",
            target_sdk=34,
            activity_name="vn.kids.feedthemonster.MainActivity",
            exported=True,
            entries=make_ftm_entries(cls.mp3_clips, cls.candy_font, web_root="assets/public/"),
        )
        build_apk(
            os.path.join(cls.base_kids, APK_FILENAMES["tux"]),
            cls.tools,
            package="org.tuxpaint",
            version_code=9350,
            version_name="0.9.35",
            target_sdk=34,
            activity_name="org.tuxpaint.tuxpaintActivity",
            exported=True,
            entries=make_tux_entries(cls.ogg_clips, cls.tux_font),
        )
        build_apk(
            os.path.join(cls.base_kids, APK_FILENAMES["candy"]),
            cls.tools,
            package="se.tube42.kidsmem.android",
            version_code=18,
            version_name="1.7.0",
            target_sdk=34,
            activity_name="se.tube42.kidsmem.android.MainActivity",
            exported=True,
            entries=make_candy_entries(cls.ogg_clips, cls.candy_font),
        )

    @classmethod
    def tearDownClass(cls) -> None:
        cls._class_tmp.cleanup()

    def _new_kids_dir(self) -> str:
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        dst = os.path.join(td.name, "kids_games_vi")
        shutil.copytree(self.base_kids, dst)
        return dst

    # ------------------------------------------------------------------
    # Tier 1 Tests
    # ------------------------------------------------------------------
    def test_tier1_valid_deliverables_pass_and_missing_fail(self) -> None:
        kids = self._new_kids_dir()
        res = run_tier1(kids, "all", self.tools)
        fails = [r for r in res if r.status != "PASS"]
        self.assertEqual(fails, [], f"Expected all Tier 1 PASS, got: {fails}")

        # Missing APK & missing doc must FAIL
        os.remove(os.path.join(kids, APK_FILENAMES["tux"]))
        os.remove(os.path.join(kids, "docs", "VOICE_INVESTIGATION_REPORT.md"))
        res2 = _by_id(run_tier1(kids, "all", self.tools))
        self.assertEqual(res2["T1.TUX.EXISTS"].status, "FAIL")
        self.assertEqual(res2["T1.DOC.02"].status, "FAIL")

    def test_tier1_exclusion_detection_name_and_package(self) -> None:
        # 1. Exact excluded name / dir
        kids = self._new_kids_dir()
        os.makedirs(os.path.join(kids, "Sugarizer"), exist_ok=True)
        res = _by_id(run_tier1(kids, "all", self.tools))
        self.assertEqual(res["T1.PKG.05"].status, "FAIL")

        # 2. Renamed excluded APK (Lalumo_v7.2.apk renamed to ExtraGame.apk)
        kids2 = self._new_kids_dir()
        shutil.copyfile(PREVIEW_LALUMO_APK, os.path.join(kids2, "ExtraGame.apk"))
        res2 = _by_id(run_tier1(kids2, "all", self.tools))
        self.assertEqual(res2["T1.PKG.05"].status, "FAIL")
        self.assertIn("com.lalumo.app", res2["T1.PKG.05"].message)

        # 3. Stray .idsig file (root & nested subdirectory)
        kids3 = self._new_kids_dir()
        with open(os.path.join(kids3, "CandyMemory_v1.7.0_vi.apk.idsig"), "wb") as f:
            f.write(b"stale")
        res3 = _by_id(run_tier1(kids3, "all", self.tools))
        self.assertEqual(res3["T1.PKG.05"].status, "FAIL")

        kids4 = self._new_kids_dir()
        os.makedirs(os.path.join(kids4, "candy_memory", "dist"), exist_ok=True)
        with open(
            os.path.join(kids4, "candy_memory", "dist", "CandyMemory_v1.7.0_vi.apk.idsig"),
            "wb",
        ) as f:
            f.write(b"stale")
        res4 = _by_id(run_tier1(kids4, "all", self.tools))
        self.assertEqual(res4["T1.PKG.05"].status, "FAIL")

    def test_tier1_negative_preview_apks_and_corrupt_apk(self) -> None:
        kids = self._new_kids_dir()
        # Replace Candy Memory with baseline v1.7.0 (targetSdk=26, v2/v3=false, no exported)
        shutil.copyfile(PREVIEW_CANDY_APK, os.path.join(kids, APK_FILENAMES["candy"]))
        # Replace Tux Paint with upstream v0.9.35 (wrong cert SHA-256, no lang=vietnamese)
        shutil.copyfile(PREVIEW_TUX_APK, os.path.join(kids, APK_FILENAMES["tux"]))
        # Replace FTM with truncated corrupt file
        with open(os.path.join(kids, APK_FILENAMES["ftm"]), "wb") as f:
            f.write(b"PK\x03\x04corrupt" + b"\x00" * 2048)

        res = _by_id(run_tier1(kids, "all", self.tools))
        self.assertEqual(res["CM-T1-01"].status, "FAIL")
        self.assertEqual(res["CM-T1-02"].status, "FAIL")
        self.assertEqual(res["CM-T1-03"].status, "FAIL")
        self.assertEqual(res["T1.TUX.PKG.02"].status, "FAIL")
        self.assertEqual(res["T1.TUX.01"].status, "FAIL")
        self.assertEqual(res["T1.TUX.CORE"].status, "FAIL")
        self.assertEqual(res["T1.FTM.PKG.01"].status, "FAIL")
        self.assertEqual(res["T1.FTM.PKG.02"].status, "FAIL")

    def test_check_activity_exported_xmltree_tightening(self) -> None:
        # Child meta-data android:name and attribute ID (0x01010010) must not corrupt activity parsing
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
    # Tier 2 FTM Tests
    # ------------------------------------------------------------------
    def test_tier2_ftm_valid_and_negative_mutations(self) -> None:
        kids = self._new_kids_dir()
        res = run_tier2(kids, "ftm", self.tools)
        self.assertEqual([r for r in res if r.status != "PASS"], [])

        ftm_apk = os.path.join(kids, APK_FILENAMES["ftm"])
        json_path = "assets/public/lang/vietnamese/ftm_vietnamese.json"

        # (a) Remote https:// URL
        bad_json_url = make_ftm_json(remote_prefix="https://feedthemonster.curiouscontent.org/")
        _rewrite_zip_apk(
            self.base_kids + os.sep + APK_FILENAMES["ftm"],
            ftm_apk,
            {json_path: (json.dumps(bad_json_url).encode("utf-8"), zipfile.ZIP_DEFLATED)},
        )
        r = _by_id(run_tier2(kids, "ftm", self.tools))
        self.assertEqual(r["T2.FTM.01"].status, "FAIL")

        # (b) Missing Select-your-player.mp3
        _rewrite_zip_apk(
            self.base_kids + os.sep + APK_FILENAMES["ftm"],
            ftm_apk,
            {},
            removals={"assets/public/lang/vietnamese/audios/Select-your-player.mp3"},
        )
        r = _by_id(run_tier2(kids, "ftm", self.tools))
        self.assertEqual(r["T2.FTM.01"].status, "FAIL")

        # (c) Duplicate OtherAudios SHA-256
        _rewrite_zip_apk(
            self.base_kids + os.sep + APK_FILENAMES["ftm"],
            ftm_apk,
            {
                "assets/public/lang/vietnamese/audios/are-you-sure.mp3": (
                    self.mp3_clips[93],
                    zipfile.ZIP_STORED,
                ),
                "assets/public/lang/vietnamese/audios/Select-your-player.mp3": (
                    self.mp3_clips[93],
                    zipfile.ZIP_STORED,
                ),
            },
        )
        r = _by_id(run_tier2(kids, "ftm", self.tools))
        self.assertEqual(r["T2.FTM.02"].status, "FAIL")

        # (d) Lowercase "tuyệt" in FeedbackTexts
        bad_fb = make_ftm_json(feedback_texts=["Tuyệt vời", "tuyệt", "Giỏi"])
        _rewrite_zip_apk(
            self.base_kids + os.sep + APK_FILENAMES["ftm"],
            ftm_apk,
            {json_path: (json.dumps(bad_fb, ensure_ascii=False).encode("utf-8"), zipfile.ZIP_DEFLATED)},
        )
        r = _by_id(run_tier2(kids, "ftm", self.tools))
        self.assertEqual(r["T2.FTM.03"].status, "FAIL")

        # (e) L0 Seg 0 duplicate ["b", "b"]
        bad_l0_dup = make_ftm_json(l0_seg0_foil=["b", "b"])
        _rewrite_zip_apk(
            self.base_kids + os.sep + APK_FILENAMES["ftm"],
            ftm_apk,
            {json_path: (json.dumps(bad_l0_dup, ensure_ascii=False).encode("utf-8"), zipfile.ZIP_DEFLATED)},
        )
        r = _by_id(run_tier2(kids, "ftm", self.tools))
        self.assertEqual(r["T2.FTM.03"].status, "FAIL")

        # (f) L0 Seg 1 target in foil ["d", "a"]
        bad_l0_ov = make_ftm_json(l0_seg1_foil=["d", "a"])
        _rewrite_zip_apk(
            self.base_kids + os.sep + APK_FILENAMES["ftm"],
            ftm_apk,
            {json_path: (json.dumps(bad_l0_ov, ensure_ascii=False).encode("utf-8"), zipfile.ZIP_DEFLATED)},
        )
        r = _by_id(run_tier2(kids, "ftm", self.tools))
        self.assertEqual(r["T2.FTM.03"].status, "FAIL")

        # (g) NFD "me\u0301p"
        bad_nfd = make_ftm_json(prompt_text_l3="me\u0301p")
        _rewrite_zip_apk(
            self.base_kids + os.sep + APK_FILENAMES["ftm"],
            ftm_apk,
            {json_path: (json.dumps(bad_nfd, ensure_ascii=False).encode("utf-8"), zipfile.ZIP_DEFLATED)},
        )
        r = _by_id(run_tier2(kids, "ftm", self.tools))
        self.assertEqual(r["T2.FTM.03"].status, "FAIL")

        # (h) Leading-space lowercase " giỏi" in FeedbackTexts
        bad_ws_fb = make_ftm_json(feedback_texts=["Tuyệt vời", "Tuyệt", " giỏi"])
        _rewrite_zip_apk(
            self.base_kids + os.sep + APK_FILENAMES["ftm"],
            ftm_apk,
            {json_path: (json.dumps(bad_ws_fb, ensure_ascii=False).encode("utf-8"), zipfile.ZIP_DEFLATED)},
        )
        r = _by_id(run_tier2(kids, "ftm", self.tools))
        self.assertEqual(r["T2.FTM.03"].status, "FAIL")

    # ------------------------------------------------------------------
    # Tier 2 Tux Paint Tests
    # ------------------------------------------------------------------
    def test_tier2_tux_valid_and_negative_mutations(self) -> None:
        kids = self._new_kids_dir()
        res = run_tier2(kids, "tux", self.tools)
        self.assertEqual([r for r in res if r.status != "PASS"], [])

        base_tux = os.path.join(self.base_kids, APK_FILENAMES["tux"])
        tux_apk = os.path.join(kids, APK_FILENAMES["tux"])

        # Conflicting lang=english in tuxpaint.cfg
        _rewrite_zip_apk(
            base_tux,
            tux_apk,
            {
                "assets/etc/tuxpaint.cfg": (
                    b"lang=vietnamese\nlang=english\nnolockfile=yes\n",
                    zipfile.ZIP_DEFLATED,
                )
            },
        )
        self.assertEqual(_by_id(run_tier2(kids, "tux", self.tools))["T2.TUX.01"].status, "FAIL")

        # Stale MO string + broken printf specifier
        bad_mo = make_tux_mo_bytes({"Paint": "Sơn", "Save %s": "Lưu %99$s"})
        _rewrite_zip_apk(
            base_tux,
            tux_apk,
            {"assets/locale/vi/LC_MESSAGES/tuxpaint.mo": (bad_mo, zipfile.ZIP_DEFLATED)},
        )
        self.assertEqual(_by_id(run_tier2(kids, "tux", self.tools))["T2.TUX.02"].status, "FAIL")

        # Foreign _desc_fr.ogg + typo "Con gá." in .txt
        _rewrite_zip_apk(
            base_tux,
            tux_apk,
            {
                "assets/stamps/animals/hen_desc_fr.ogg": (self.ogg_clips[1], zipfile.ZIP_STORED),
                "assets/stamps/animals/hen.txt": ("vi.utf8=Con gá.\n".encode("utf-8"), zipfile.ZIP_DEFLATED),
            },
        )
        self.assertEqual(_by_id(run_tier2(kids, "tux", self.tools))["T2.TUX.04"].status, "FAIL")

        # Deflated or corrupt _desc_vi.ogg
        _rewrite_zip_apk(
            base_tux,
            tux_apk,
            {"assets/stamps/animals/hen_desc_vi.ogg": (self.ogg_clips[0], zipfile.ZIP_DEFLATED)},
        )
        self.assertEqual(_by_id(run_tier2(kids, "tux", self.tools))["T2.TUX.05"].status, "FAIL")

        _rewrite_zip_apk(
            base_tux,
            tux_apk,
            {"assets/stamps/animals/hen_desc_vi.ogg": (b"OggS" + b"\x00" * 1200, zipfile.ZIP_STORED)},
        )
        self.assertEqual(_by_id(run_tier2(kids, "tux", self.tools))["T2.TUX.05"].status, "FAIL")

        # English *_desc.ogg must fail T1.TUX.CORE and T2.TUX.04
        _rewrite_zip_apk(
            base_tux,
            tux_apk,
            {"assets/stamps/animals/hen_desc.ogg": (self.ogg_clips[1], zipfile.ZIP_STORED)},
        )
        self.assertEqual(_by_id(run_tier1(kids, "tux", self.tools))["T1.TUX.CORE"].status, "FAIL")
        self.assertEqual(_by_id(run_tier2(kids, "tux", self.tools))["T2.TUX.04"].status, "FAIL")

        # Hyphenated foreign *_desc_zh-tw.ogg must fail T1.TUX.CORE and T2.TUX.04
        _rewrite_zip_apk(
            base_tux,
            tux_apk,
            {"assets/stamps/animals/hen_desc_zh-tw.ogg": (self.ogg_clips[1], zipfile.ZIP_STORED)},
        )
        self.assertEqual(_by_id(run_tier1(kids, "tux", self.tools))["T1.TUX.CORE"].status, "FAIL")
        self.assertEqual(_by_id(run_tier2(kids, "tux", self.tools))["T2.TUX.04"].status, "FAIL")

        # Non-_desc sound effect (cow.ogg) must remain allowed in T1.TUX.CORE and T2.TUX.04
        _rewrite_zip_apk(
            base_tux,
            tux_apk,
            {"assets/stamps/animals/cow.ogg": (self.ogg_clips[1], zipfile.ZIP_STORED)},
        )
        self.assertEqual(_by_id(run_tier1(kids, "tux", self.tools))["T1.TUX.CORE"].status, "PASS")
        self.assertEqual(_by_id(run_tier2(kids, "tux", self.tools))["T2.TUX.04"].status, "PASS")

        # 1.0s anullsrc digital silence OGG must be rejected by verify_ogg_bytes and T2.TUX.05
        ok_sil, reason_sil, _ = verify_ogg_bytes(self.silent_ogg, self.tools)
        self.assertFalse(ok_sil, f"Expected anullsrc silence to fail, got ok={ok_sil}")
        self.assertIn("silent", reason_sil.lower())

        _rewrite_zip_apk(
            base_tux,
            tux_apk,
            {"assets/stamps/animals/hen_desc_vi.ogg": (self.silent_ogg, zipfile.ZIP_STORED)},
        )
        self.assertEqual(_by_id(run_tier2(kids, "tux", self.tools))["T2.TUX.05"].status, "FAIL")

    # ------------------------------------------------------------------
    # Tier 2 Candy Memory Tests
    # ------------------------------------------------------------------
    def test_tier2_candy_valid_and_corrupt_ogg_fail(self) -> None:
        kids = self._new_kids_dir()
        res = run_tier2(kids, "candy", self.tools)
        self.assertEqual([r for r in res if r.status != "PASS"], [])

        base_candy = os.path.join(self.base_kids, APK_FILENAMES["candy"])
        candy_apk = os.path.join(kids, APK_FILENAMES["candy"])

        # Corrupt .ogg payload
        _rewrite_zip_apk(
            base_candy,
            candy_apk,
            {"assets/sound/guide_match.ogg": (b"OggS" + b"\x00" * 1100, zipfile.ZIP_STORED)},
        )
        self.assertEqual(_by_id(run_tier2(kids, "candy", self.tools))["CM-T2-02"].status, "FAIL")

        # Missing guidance .ogg
        _rewrite_zip_apk(
            base_candy,
            candy_apk,
            {},
            removals={"assets/sound/guide_match.ogg", "assets/sound/guide_diff.ogg"},
        )
        self.assertEqual(_by_id(run_tier2(kids, "candy", self.tools))["CM-T2-02"].status, "FAIL")

        # Digital silence guidance .ogg (anullsrc) must fail CM-T2-02
        _rewrite_zip_apk(
            base_candy,
            candy_apk,
            {"assets/sound/guide_match.ogg": (self.silent_ogg, zipfile.ZIP_STORED)},
        )
        self.assertEqual(_by_id(run_tier2(kids, "candy", self.tools))["CM-T2-02"].status, "FAIL")

    # ------------------------------------------------------------------
    # Tier 3 Tests
    # ------------------------------------------------------------------
    def test_tier3_ftm_both_web_roots_and_negative_offline_bugs(self) -> None:
        kids = self._new_kids_dir()
        res = run_tier3(kids, "ftm", self.tools)
        self.assertEqual([r for r in res if r.status != "PASS"], [])

        # Alternative android-sdk-mini WebView layout: assets/ftm/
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

        # Mutate: FB Pixel + workbox-cdn + Atma-SemiBold + unused lang + dex URL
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

        # Subtle FTM Tier 3 bypass mutations against valid assets/ftm/ APK
        base_ftm_alt = ftm_apk + ".base"
        build_apk(
            base_ftm_alt,
            self.tools,
            package="vn.kids.feedthemonster",
            version_code=180,
            version_name="1.8.0",
            target_sdk=34,
            activity_name="vn.kids.feedthemonster.MainActivity",
            exported=True,
            entries=make_ftm_entries(self.mp3_clips, self.candy_font, web_root="assets/ftm/"),
        )

        # (1) Unquoted JS key {Vietnamese:"Atma-SemiBold"}
        _rewrite_zip_apk(
            base_ftm_alt,
            ftm_apk,
            {
                "assets/ftm/feedTheMonster.js": (
                    b'const cr_lang="vietnamese";const fonts={Vietnamese:"Atma-SemiBold"};',
                    zipfile.ZIP_DEFLATED,
                )
            },
        )
        self.assertEqual(_by_id(run_tier3(kids, "ftm", self.tools))["FTM-T3-05"].status, "FAIL")

        # (2) CustomFonts in ftm_vietnamese.json mapped to Atma-SemiBold
        bad_json_font = make_ftm_json()
        bad_json_font["CustomFonts"] = {"Vietnamese": "Atma-SemiBold"}
        _rewrite_zip_apk(
            base_ftm_alt,
            ftm_apk,
            {
                "assets/ftm/lang/vietnamese/ftm_vietnamese.json": (
                    json.dumps(bad_json_font, ensure_ascii=False).encode("utf-8"),
                    zipfile.ZIP_DEFLATED,
                )
            },
        )
        self.assertEqual(_by_id(run_tier3(kids, "ftm", self.tools))["FTM-T3-05"].status, "FAIL")

        # (3) English default launch even when "vietnamese" is in supported list
        _rewrite_zip_apk(
            base_ftm_alt,
            ftm_apk,
            {
                "assets/ftm/feedTheMonster.js": (
                    b'const defaultLang="english";const langs=["english","vietnamese"];const fonts={Vietnamese:"NotoSans-Regular"};',
                    zipfile.ZIP_DEFLATED,
                )
            },
        )
        self.assertEqual(_by_id(run_tier3(kids, "ftm", self.tools))["FTM-T3-05"].status, "FAIL")

        # (4) cr_lang fallback to "english"
        _rewrite_zip_apk(
            base_ftm_alt,
            ftm_apk,
            {
                "assets/ftm/feedTheMonster.js": (
                    b'const cr_lang=getParam("cr_lang")??"english";const langs=["vietnamese"];',
                    zipfile.ZIP_DEFLATED,
                )
            },
        )
        self.assertEqual(_by_id(run_tier3(kids, "ftm", self.tools))["FTM-T3-05"].status, "FAIL")

        # (5) Leading-space " giỏi" in FeedbackTexts fails FTM-T3-03
        bad_ws_fb = make_ftm_json(feedback_texts=["Tuyệt vời", "Tuyệt", " giỏi"])
        _rewrite_zip_apk(
            base_ftm_alt,
            ftm_apk,
            {
                "assets/ftm/lang/vietnamese/ftm_vietnamese.json": (
                    json.dumps(bad_ws_fb, ensure_ascii=False).encode("utf-8"),
                    zipfile.ZIP_DEFLATED,
                )
            },
        )
        self.assertEqual(_by_id(run_tier3(kids, "ftm", self.tools))["FTM-T3-03"].status, "FAIL")

        # (6) Property dot-assignment fonts.Vietnamese="Atma-SemiBold" must FAIL FTM-T3-05
        _rewrite_zip_apk(
            base_ftm_alt,
            ftm_apk,
            {
                "assets/ftm/feedTheMonster.js": (
                    b'const cr_lang=new URLSearchParams(location.search).get("cr_lang")??"vietnamese";const fonts={};fonts.Vietnamese="Atma-SemiBold";',
                    zipfile.ZIP_DEFLATED,
                )
            },
        )
        self.assertEqual(_by_id(run_tier3(kids, "ftm", self.tools))["FTM-T3-05"].status, "FAIL")

        # (7) Harmless language-table {code:"en",lang:"english"} alongside cr_lang??"vietnamese" must PASS FTM-T3-05
        _rewrite_zip_apk(
            base_ftm_alt,
            ftm_apk,
            {
                "assets/ftm/feedTheMonster.js": (
                    b'const langs=[{code:"en",lang:"english"},{code:"vi",lang:"vietnamese"}];const cr_lang=getParam("cr_lang")??"vietnamese";const fonts={Vietnamese:"NotoSans-Regular"};',
                    zipfile.ZIP_DEFLATED,
                )
            },
        )
        self.assertEqual(_by_id(run_tier3(kids, "ftm", self.tools))["FTM-T3-05"].status, "PASS")

        # (8) Direct lang="english" and defaultLang:"english" must still FAIL FTM-T3-05
        _rewrite_zip_apk(
            base_ftm_alt,
            ftm_apk,
            {
                "assets/ftm/feedTheMonster.js": (
                    b'var lang="english";const cr_lang=getParam("cr_lang")||"vietnamese";const fonts={Vietnamese:"NotoSans-Regular"};',
                    zipfile.ZIP_DEFLATED,
                )
            },
        )
        self.assertEqual(_by_id(run_tier3(kids, "ftm", self.tools))["FTM-T3-05"].status, "FAIL")

        _rewrite_zip_apk(
            base_ftm_alt,
            ftm_apk,
            {
                "assets/ftm/feedTheMonster.js": (
                    b'const cfg={defaultLang:"english"};const cr_lang=getParam("cr_lang")||"vietnamese";const fonts={Vietnamese:"NotoSans-Regular"};',
                    zipfile.ZIP_DEFLATED,
                )
            },
        )
        self.assertEqual(_by_id(run_tier3(kids, "ftm", self.tools))["FTM-T3-05"].status, "FAIL")
        os.remove(base_ftm_alt)

        # Online Preview APK must also fail Tier 3
        shutil.copyfile(PREVIEW_FTM_APK, ftm_apk)
        r_prev = _by_id(run_tier3(kids, "ftm", self.tools))
        self.assertEqual(r_prev["FTM-T3-01"].status, "FAIL")

    def test_tier3_candy_jvm_runner_pass_fail_and_dex_charset(self) -> None:
        kids = self._new_kids_dir()
        res = _by_id(run_tier3(kids, "candy", self.tools))
        self.assertEqual(res["CM-T3-01"].status, "PASS")
        self.assertEqual(res["CM-T3-02"].status, "PASS")
        self.assertEqual(res["CM-T3-03"].status, "PASS")

        # Failing Java test
        write_candy_java_tests(os.path.join(kids, "candy_memory"), should_pass=False)
        res_fail = _by_id(run_tier3(kids, "candy", self.tools))
        self.assertEqual(res_fail["CM-T3-01"].status, "FAIL")
        self.assertEqual(res_fail["CM-T3-02"].status, "FAIL")

        # Missing Vietnamese diacritics in classes.dex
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

        # Trivial sys.exit(0) runner + core/src/Dummy.java keywords must FAIL CM-T3-02
        kids_triv = self._new_kids_dir()
        candy_triv = os.path.join(kids_triv, "candy_memory")
        shutil.rmtree(os.path.join(candy_triv, "tests"))
        os.makedirs(os.path.join(candy_triv, "tests"), exist_ok=True)
        with open(os.path.join(candy_triv, "tests", "run_logic_tests.py"), "w", encoding="utf-8") as f:
            f.write("import sys\nsys.exit(0)\n")
        os.makedirs(os.path.join(candy_triv, "core", "src"), exist_ok=True)
        with open(os.path.join(candy_triv, "core", "src", "Dummy.java"), "w", encoding="utf-8") as f:
            f.write("// easy default continue streak mistake\nclass Dummy { void f() { continue; } }\n")
        res_triv = _by_id(run_tier3(kids_triv, "candy", self.tools))
        self.assertEqual(res_triv["CM-T3-01"].status, "PASS")
        self.assertEqual(res_triv["CM-T3-02"].status, "FAIL")

        # Unmodified upstream CandyMemory_v1.7.0.apk must FAIL CM-T3-03 (lacks rare VN NFC chars)
        shutil.copyfile(PREVIEW_CANDY_APK, os.path.join(kids_triv, APK_FILENAMES["candy"]))
        res_up = _by_id(run_tier3(kids_triv, "candy", self.tools))
        self.assertEqual(res_up["CM-T3-03"].status, "FAIL")

        # 10-test unittest.main() runner (verbosity=1 -> "Ran 10 tests ... OK") covering R3 behaviors must PASS CM-T3-02
        kids_10 = self._new_kids_dir()
        candy_10 = os.path.join(kids_10, "candy_memory")
        shutil.rmtree(os.path.join(candy_10, "tests"))
        os.makedirs(os.path.join(candy_10, "tests"), exist_ok=True)
        with open(os.path.join(candy_10, "tests", "run_logic_tests.py"), "w", encoding="utf-8") as f:
            f.write(
                """import unittest

class CandyStateModel:
    def __init__(self):
        self.size = 0
        self.win_streak = 0
        self.scene = "GameScene"
        self.mistakes = 0
        self.cooldown = 0

    def relaunch(self):
        self.size = 0
        self.win_streak = 0

    def on_win(self):
        self.win_streak += 1
        if self.win_streak >= 3:
            self.size = min(2, self.size + 1)
            self.win_streak = 0
        self.scene = "GameScene"
        return self.scene

    def on_loss(self):
        self.win_streak = 0

    def on_mismatch(self):
        self.mistakes += 1
        if self.cooldown > 0:
            self.cooldown -= 1
            return False
        if self.mistakes >= 2:
            self.cooldown = 2
            return True
        return False


class R3RegressionTests(unittest.TestCase):
    def test_01_easy_default(self):
        m = CandyStateModel()
        self.assertEqual(m.size, 0)

    def test_02_easy_reset_on_relaunch(self):
        m = CandyStateModel()
        m.size = 2
        m.relaunch()
        self.assertEqual(m.size, 0)

    def test_03_win_continuous_play(self):
        m = CandyStateModel()
        self.assertEqual(m.on_win(), "GameScene")

    def test_04_three_win_streak_tier_up(self):
        m = CandyStateModel()
        for _ in range(3):
            m.on_win()
        self.assertEqual(m.size, 1)

    def test_05_mistake_gated_guidance(self):
        m = CandyStateModel()
        self.assertFalse(m.on_mismatch())
        self.assertTrue(m.on_mismatch())

    def test_06_guidance_cooldown(self):
        m = CandyStateModel()
        m.on_mismatch()
        self.assertTrue(m.on_mismatch())
        self.assertFalse(m.on_mismatch())

    def test_07_streak_resets_on_loss(self):
        m = CandyStateModel()
        m.on_win()
        m.on_loss()
        self.assertEqual(m.win_streak, 0)

    def test_08_hard_tier_cap(self):
        m = CandyStateModel()
        m.size = 2
        for _ in range(3):
            m.on_win()
        self.assertEqual(m.size, 2)

    def test_09_continuous_round_keeps_gamescene(self):
        m = CandyStateModel()
        m.on_win()
        self.assertNotEqual(m.scene, "MenuScene")

    def test_10_easy_grid_dimensions(self):
        m = CandyStateModel()
        dims = {0: (2, 3), 1: (3, 4), 2: (4, 5)}
        self.assertEqual(dims[m.size], (2, 3))


if __name__ == "__main__":
    unittest.main(verbosity=1)
"""
            )
        res_10 = _by_id(run_tier3(kids_10, "candy", self.tools))
        self.assertEqual(res_10["CM-T3-01"].status, "PASS")
        self.assertEqual(res_10["CM-T3-02"].status, "PASS")

        # 2-test unittest.main() runner ("Ran 2 tests ... OK") must still FAIL CM-T3-02 (< 4 tests)
        with open(os.path.join(candy_10, "tests", "run_logic_tests.py"), "w", encoding="utf-8") as f:
            f.write(
                """import unittest

class TwoTestsOnly(unittest.TestCase):
    def test_01_easy_reset_continuous(self):
        size = 0
        self.assertEqual(size, 0)
        self.assertNotEqual("GameScene", "MenuScene")

    def test_02_streak_mistake_guidance(self):
        win_streak = 3
        mistake_guidance = win_streak >= 3
        self.assertTrue(mistake_guidance)


if __name__ == "__main__":
    unittest.main(verbosity=1)
"""
            )
        res_2 = _by_id(run_tier3(kids_10, "candy", self.tools))
        self.assertEqual(res_2["CM-T3-01"].status, "PASS")
        self.assertEqual(res_2["CM-T3-02"].status, "FAIL")

    # ------------------------------------------------------------------
    # Tier 4 ADB Tests (Mocked — NEVER touches real device d233b37a)
    # ------------------------------------------------------------------
    def test_tier4_no_device_require_device_and_mocked_smoke(self) -> None:
        kids = self._new_kids_dir()

        # 1. --no-device -> SKIP
        r_skip = run_tier4(kids, "all", self.tools, no_device=True)
        self.assertEqual(len(r_skip), 3)
        self.assertTrue(all(r.status == "SKIP" for r in r_skip))

        # 2. --require-device with 0 online devices -> FAIL
        with mock.patch("e2e_tests.tier4_adb.list_online_adb_devices", return_value=[]):
            r_req = run_tier4(kids, "all", self.tools, require_device=True)
            self.assertEqual(r_req[0].status, "FAIL")

        # 3. Mocked device happy path PASS
        def fake_run_pass(cmd, timeout=60, cwd=None, input_bytes=None):
            joined = " ".join(cmd)
            if "aapt2" in joined:
                return 0, "package: name='se.tube42.kidsmem.android' versionCode='18' versionName='1.7.0'\nlaunchable-activity: name='se.tube42.kidsmem.android.MainActivity'\n", ""
            if "install" in joined:
                return 0, "Success\n", ""
            if "pm path" in joined:
                return 0, "package:/data/app/base.apk\n", ""
            if "am start" in joined:
                return 0, "Status: ok\n", ""
            if "pidof" in joined:
                return 0, "12345\n", ""
            if "logcat -d" in joined:
                return 0, "01-01 00:00:01.000 I/ActivityManager: Displayed ok\n", ""
            return 0, "", ""

        with mock.patch("e2e_tests.tier4_adb.list_online_adb_devices", return_value=["mock001"]), \
             mock.patch("e2e_tests.tier4_adb.run_cmd", side_effect=fake_run_pass):
            r_ok = run_tier4(kids, "candy", self.tools, wait_seconds=0.0)
            self.assertEqual(r_ok[0].status, "PASS")

        # 4. Mocked device FATAL EXCEPTION in logcat -> FAIL
        def fake_run_crash(cmd, timeout=60, cwd=None, input_bytes=None):
            joined = " ".join(cmd)
            if "logcat -d" in joined:
                return 0, "E/AndroidRuntime(12345): FATAL EXCEPTION: main\nProcess: se.tube42.kidsmem.android, PID: 12345\n", ""
            return fake_run_pass(cmd, timeout=timeout, cwd=cwd, input_bytes=input_bytes)

        with mock.patch("e2e_tests.tier4_adb.list_online_adb_devices", return_value=["mock001"]), \
             mock.patch("e2e_tests.tier4_adb.run_cmd", side_effect=fake_run_crash):
            r_crash = run_tier4(kids, "candy", self.tools, wait_seconds=0.0)
            self.assertEqual(r_crash[0].status, "FAIL")
            self.assertIn("Crash in logcat", r_crash[0].message)

    # ------------------------------------------------------------------
    # CLI run_e2e.py End-to-End Test
    # ------------------------------------------------------------------
    def test_cli_run_e2e_json_and_exit_codes(self) -> None:
        kids = self._new_kids_dir()
        json_out = os.path.join(kids, "e2e_report.json")
        rc = run_e2e_main(
            [
                "--kids-dir",
                kids,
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
        self.assertEqual(report["skipped"], 3)
        self.assertGreater(report["passed"], 20)

        # Remove a deliverable -> exit code 1
        os.remove(os.path.join(kids, APK_FILENAMES["candy"]))
        rc_fail = run_e2e_main(
            ["--kids-dir", kids, "--apk", "candy", "--tier", "1", "--no-device"]
        )
        self.assertEqual(rc_fail, 1)


if __name__ == "__main__":
    unittest.main()
