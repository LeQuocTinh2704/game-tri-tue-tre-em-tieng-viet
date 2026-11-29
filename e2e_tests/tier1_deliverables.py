"""
Tier 1 E2E Checks: Deliverables inventory, R5 exclusions, docs, zipalign,
apksigner (v1+v2+v3 + keystore cert), aapt2 badging & exported, core VN layout.
"""

from __future__ import annotations

import gc
import os
import re
import zipfile
from typing import List

from e2e_tests import (
    APK_EXPECTED_PACKAGES,
    APK_FILENAMES,
    CANDY_BASELINE_SOUNDS,
    EXCLUDED_GAME_NAMES,
    EXCLUDED_PACKAGE_IDS,
    EXPECTED_CERT_SHA256,
)
from e2e_tests.common import (
    CheckResult,
    ToolPaths,
    check_activity_exported,
    discover_ftm_web_root,
    parse_aapt2_badging,
    parse_aapt2_manifest_xmltree,
    resolve_apk_keys,
    verify_apksigner,
    verify_zipalign,
)


def _check_exclusions_and_stray(kids_dir: str, tools: ToolPaths) -> CheckResult:
    """Ensure zero excluded games (names or package IDs) or stray .idsig files exist."""
    hits: List[str] = []
    apk_paths: List[str] = []

    if os.path.isdir(kids_dir):
        for root, dirs, files in os.walk(kids_dir):
            # Exclude e2e_tests itself at root and .git anywhere in workspace scan
            rel_root = os.path.relpath(root, kids_dir)
            if rel_root == ".":
                dirs[:] = [d for d in dirs if d not in ("e2e_tests", ".git")]
            else:
                dirs[:] = [d for d in dirs if d != ".git"]
            for d in dirs:
                dl = d.lower()
                for ex in EXCLUDED_GAME_NAMES:
                    if ex in dl:
                        hits.append(f"excluded dir name '{d}' matches '{ex}'")
            for fn in files:
                fl = fn.lower()
                if fl.endswith(".idsig"):
                    rel_fn = os.path.relpath(os.path.join(root, fn), kids_dir)
                    hits.append(f"stray .idsig file: {rel_fn}")
                for ex in EXCLUDED_GAME_NAMES:
                    if ex in fl:
                        hits.append(f"excluded file name '{fn}' matches '{ex}'")
                if fl.endswith(".apk"):
                    apk_paths.append(os.path.join(root, fn))

    for apk_p in apk_paths:
        try:
            badging = parse_aapt2_badging(apk_p, tools)
            pkg = badging.get("package", "")
            if pkg.lower() in EXCLUDED_PACKAGE_IDS:
                hits.append(f"APK '{os.path.basename(apk_p)}' has excluded package '{pkg}'")
        except Exception:
            # Corrupt/non-badging APKs are caught by per-APK checks
            pass

    if hits:
        return CheckResult(
            check_id="T1.PKG.05",
            apk_key="shared",
            tier=1,
            status="FAIL",
            message="Excluded games or stray artifacts detected: " + "; ".join(hits[:5]),
            details={"hits": hits},
        )
    return CheckResult(
        check_id="T1.PKG.05",
        apk_key="shared",
        tier=1,
        status="PASS",
        message=f"Zero excluded games or stray .idsig files in {kids_dir}",
    )


def _check_docs(kids_dir: str, apk_filter: str) -> List[CheckResult]:
    results: List[CheckResult] = []
    if apk_filter in ("tux", "all"):
        tux_doc = os.path.join(kids_dir, "docs", "TUX_PAINT_INSPECTION.md")
        if not os.path.isfile(tux_doc):
            results.append(
                CheckResult(
                    "T1.DOC.01",
                    "tux",
                    1,
                    "FAIL",
                    f"Missing inspection note: {tux_doc}",
                )
            )
        else:
            with open(tux_doc, "r", encoding="utf-8", errors="replace") as f:
                txt = f.read()
            tl = txt.lower()
            if len(txt.strip()) < 300 or not any(
                kw in tl for kw in ("vietnamese", "tuxpaint", "stamp", "_desc_vi")
            ):
                results.append(
                    CheckResult(
                        "T1.DOC.01",
                        "tux",
                        1,
                        "FAIL",
                        "TUX_PAINT_INSPECTION.md is too short or missing R2 inspection topics",
                    )
                )
            else:
                results.append(
                    CheckResult(
                        "T1.DOC.01",
                        "tux",
                        1,
                        "PASS",
                        f"TUX_PAINT_INSPECTION.md present ({len(txt)} chars)",
                    )
                )

    if apk_filter == "all":
        voice_doc = os.path.join(kids_dir, "docs", "VOICE_INVESTIGATION_REPORT.md")
        if not os.path.isfile(voice_doc):
            results.append(
                CheckResult(
                    "T1.DOC.02",
                    "shared",
                    1,
                    "FAIL",
                    f"Missing R4 voice report: {voice_doc}",
                )
            )
        else:
            with open(voice_doc, "r", encoding="utf-8", errors="replace") as f:
                txt = f.read()
            tl = txt.lower()
            has_ftm = "feed the monster" in tl or "ftm" in tl
            has_hoaimy = "hoaimy" in tl or "vi-vn-hoaimyneural" in tl
            has_candy = "candy memory" in tl
            if len(txt.strip()) < 500 or not (has_ftm and has_hoaimy and has_candy):
                results.append(
                    CheckResult(
                        "T1.DOC.02",
                        "shared",
                        1,
                        "FAIL",
                        "VOICE_INVESTIGATION_REPORT.md missing required FTM / HoaiMyNeural / Candy Memory analysis",
                    )
                )
            else:
                results.append(
                    CheckResult(
                        "T1.DOC.02",
                        "shared",
                        1,
                        "PASS",
                        f"VOICE_INVESTIGATION_REPORT.md present ({len(txt)} chars)",
                    )
                )
    return results


def _check_ftm_tier1(apk_path: str, tools: ToolPaths) -> List[CheckResult]:
    results: List[CheckResult] = []

    ok_align, msg_align = verify_zipalign(apk_path, tools)
    results.append(
        CheckResult(
            "T1.FTM.PKG.01",
            "ftm",
            1,
            "PASS" if ok_align else "FAIL",
            msg_align,
        )
    )

    ok_sign, sign_info, msg_sign = verify_apksigner(apk_path, tools, EXPECTED_CERT_SHA256)
    results.append(
        CheckResult(
            "T1.FTM.PKG.02",
            "ftm",
            1,
            "PASS" if ok_sign else "FAIL",
            msg_sign,
            sign_info,
        )
    )

    try:
        badging = parse_aapt2_badging(apk_path, tools)
        pkg = badging["package"]
        tsdk = badging["target_sdk_version"]
        acts = badging["launchable_activities"]
        if not pkg or pkg.lower() in EXCLUDED_PACKAGE_IDS:
            results.append(
                CheckResult("T1.FTM.PKG.03", "ftm", 1, "FAIL", f"Invalid package name: {pkg!r}")
            )
        elif tsdk is None or tsdk < 33:
            results.append(
                CheckResult(
                    "T1.FTM.PKG.03", "ftm", 1, "FAIL", f"targetSdkVersion {tsdk} < 33"
                )
            )
        elif not acts:
            results.append(
                CheckResult("T1.FTM.PKG.03", "ftm", 1, "FAIL", "No launchable-activity in badging")
            )
        else:
            results.append(
                CheckResult(
                    "T1.FTM.PKG.03",
                    "ftm",
                    1,
                    "PASS",
                    f"package={pkg}, targetSdk={tsdk}, activity={acts[0]}",
                )
            )
    except Exception as exc:
        results.append(CheckResult("T1.FTM.PKG.03", "ftm", 1, "FAIL", f"aapt2 error: {exc}"))

    try:
        with zipfile.ZipFile(apk_path, "r") as zf:
            web_root, json_entry = discover_ftm_web_root(zf)
            names = set(zf.namelist())
            missing = []
            if (web_root + "index.html") not in names:
                missing.append(web_root + "index.html")
            if (web_root + "assets/fonts/NotoSans-Regular.ttf") not in names:
                missing.append(web_root + "assets/fonts/NotoSans-Regular.ttf")
            js_files = [
                n for n in names if n.startswith(web_root) and n.endswith(".js")
            ]
            if not js_files:
                missing.append(web_root + "*.js")

            lang_prefix = web_root + "lang/"
            lang_subdirs = {
                n[len(lang_prefix) :].split("/", 1)[0]
                for n in names
                if n.startswith(lang_prefix) and "/" in n[len(lang_prefix) :]
            }
            extra_langs = sorted(lang_subdirs - {"vietnamese"})

            if missing or extra_langs:
                parts = []
                if missing:
                    parts.append(f"missing={missing}")
                if extra_langs:
                    parts.append(f"unused lang packs={extra_langs[:5]}")
                results.append(
                    CheckResult("T1.FTM.01", "ftm", 1, "FAIL", "; ".join(parts))
                )
            else:
                results.append(
                    CheckResult(
                        "T1.FTM.01",
                        "ftm",
                        1,
                        "PASS",
                        f"web_root={web_root!r}, json={json_entry}, {len(js_files)} JS file(s), lang=['vietnamese']",
                    )
                )
    except Exception as exc:
        results.append(CheckResult("T1.FTM.01", "ftm", 1, "FAIL", f"Zip layout error: {exc}"))

    return results


def _check_tux_tier1(apk_path: str, tools: ToolPaths) -> List[CheckResult]:
    results: List[CheckResult] = []

    ok_align, msg_align = verify_zipalign(apk_path, tools)
    results.append(
        CheckResult("T1.TUX.PKG.01", "tux", 1, "PASS" if ok_align else "FAIL", msg_align)
    )

    ok_sign, sign_info, msg_sign = verify_apksigner(apk_path, tools, EXPECTED_CERT_SHA256)
    results.append(
        CheckResult(
            "T1.TUX.PKG.02",
            "tux",
            1,
            "PASS" if ok_sign else "FAIL",
            msg_sign,
            sign_info,
        )
    )

    cfg_ok = False
    cfg_msg = ""
    try:
        with zipfile.ZipFile(apk_path, "r") as zf:
            names = set(zf.namelist())
            has_so = "lib/arm64-v8a/libtuxpaint.so" in names
            cfg_entry = "assets/etc/tuxpaint.cfg"
            if cfg_entry not in names:
                cfg_msg = "missing assets/etc/tuxpaint.cfg"
            else:
                cfg_lines = zf.read(cfg_entry).decode("utf-8", errors="replace").splitlines()
                active_langs = [
                    ln.strip()
                    for ln in cfg_lines
                    if ln.strip() and not ln.strip().startswith("#") and ln.strip().startswith("lang=")
                ]
                cfg_ok = active_langs == ["lang=vietnamese"]
                if not cfg_ok:
                    cfg_msg = f"tuxpaint.cfg lang lines={active_langs}"

            badging = parse_aapt2_badging(apk_path, tools)
            pkg = badging["package"]
            tsdk = badging["target_sdk_version"]
            acts = badging["launchable_activities"]
            ncs = badging["native_codes"]
            probs = []
            if pkg != APK_EXPECTED_PACKAGES["tux"]:
                probs.append(f"package={pkg!r}")
            if tsdk is None or tsdk < 33:
                probs.append(f"targetSdk={tsdk} < 33")
            if "arm64-v8a" not in ncs:
                probs.append(f"native-code={ncs}")
            if "org.tuxpaint.tuxpaintActivity" not in acts:
                probs.append(f"activities={acts}")
            if not has_so:
                probs.append("missing lib/arm64-v8a/libtuxpaint.so")
            if not cfg_ok:
                probs.append(cfg_msg)

            if probs:
                results.append(CheckResult("T1.TUX.01", "tux", 1, "FAIL", "; ".join(probs)))
            else:
                results.append(
                    CheckResult(
                        "T1.TUX.01",
                        "tux",
                        1,
                        "PASS",
                        f"org.tuxpaint, targetSdk={tsdk}, arm64-v8a, lang=vietnamese",
                    )
                )

            mo_ok = "assets/locale/vi/LC_MESSAGES/tuxpaint.mo" in names
            def_font = "assets/data/fonts/default_font.ttf" in names
            vi_font = "assets/data/fonts/locale/vi.ttf" in names
            vi_oggs: List[str] = []
            foreign_desc_oggs: List[str] = []
            for n in names:
                if not n.startswith("assets/stamps/"):
                    continue
                m_desc = re.search(r"_desc(?:_([a-zA-Z0-9_@-]+))?\.ogg$", n)
                if m_desc:
                    tag = m_desc.group(1)
                    if (tag or "").lower() == "vi":
                        vi_oggs.append(n)
                    else:
                        foreign_desc_oggs.append(n)
            core_probs = []
            if not mo_ok:
                core_probs.append("missing tuxpaint.mo")
            if not def_font:
                core_probs.append("missing default_font.ttf")
            if not vi_font:
                core_probs.append("missing locale/vi.ttf")
            if not vi_oggs:
                core_probs.append("0 *_desc_vi.ogg files")
            if foreign_desc_oggs:
                core_probs.append(
                    f"{len(foreign_desc_oggs)} foreign/English _desc*.ogg remain: {sorted(foreign_desc_oggs)[:3]}"
                )
            if core_probs:
                results.append(
                    CheckResult("T1.TUX.CORE", "tux", 1, "FAIL", "; ".join(core_probs))
                )
            else:
                results.append(
                    CheckResult(
                        "T1.TUX.CORE",
                        "tux",
                        1,
                        "PASS",
                        f"tuxpaint.mo, vi.ttf, and {len(vi_oggs)} *_desc_vi.ogg present",
                    )
                )
    except Exception as exc:
        results.append(CheckResult("T1.TUX.01", "tux", 1, "FAIL", f"Error: {exc}"))

    return results


def _check_candy_tier1(apk_path: str, tools: ToolPaths) -> List[CheckResult]:
    results: List[CheckResult] = []
    expected_pkg = APK_EXPECTED_PACKAGES["candy"]
    expected_act = "se.tube42.kidsmem.android.MainActivity"

    try:
        badging = parse_aapt2_badging(apk_path, tools)
        pkg = badging["package"]
        tsdk = badging["target_sdk_version"]
        acts = badging["launchable_activities"]
        ncs = badging["native_codes"]
        probs = []
        if pkg != expected_pkg:
            probs.append(f"package={pkg!r} != {expected_pkg!r}")
        if tsdk is None or tsdk < 33:
            probs.append(f"targetSdkVersion={tsdk} < 33")
        if expected_act not in acts:
            probs.append(f"launchable-activity {expected_act!r} not in {acts}")
        if "arm64-v8a" not in ncs:
            probs.append(f"arm64-v8a missing from native-code={ncs}")
        if probs:
            results.append(CheckResult("CM-T1-01", "candy", 1, "FAIL", "; ".join(probs)))
        else:
            results.append(
                CheckResult(
                    "CM-T1-01",
                    "candy",
                    1,
                    "PASS",
                    f"{pkg}, targetSdk={tsdk}, {expected_act}, arm64-v8a",
                )
            )
    except Exception as exc:
        results.append(CheckResult("CM-T1-01", "candy", 1, "FAIL", f"aapt2 badging error: {exc}"))

    try:
        xmltree = parse_aapt2_manifest_xmltree(apk_path, tools)
        found, exported = check_activity_exported(xmltree, expected_act, expected_pkg)
        if found and exported is True:
            results.append(
                CheckResult(
                    "CM-T1-02",
                    "candy",
                    1,
                    "PASS",
                    f"{expected_act} has android:exported=true",
                )
            )
        else:
            results.append(
                CheckResult(
                    "CM-T1-02",
                    "candy",
                    1,
                    "FAIL",
                    f"android:exported=true missing on {expected_act} (found={found}, exported={exported})",
                )
            )
    except Exception as exc:
        results.append(CheckResult("CM-T1-02", "candy", 1, "FAIL", f"xmltree error: {exc}"))

    ok_align, msg_align = verify_zipalign(apk_path, tools)
    ok_sign, sign_info, msg_sign = verify_apksigner(apk_path, tools, EXPECTED_CERT_SHA256)
    if ok_align and ok_sign:
        results.append(
            CheckResult(
                "CM-T1-03",
                "candy",
                1,
                "PASS",
                f"{msg_align}; {msg_sign}",
                sign_info,
            )
        )
    else:
        results.append(
            CheckResult(
                "CM-T1-03",
                "candy",
                1,
                "FAIL",
                f"align={ok_align} ({msg_align}); sign={ok_sign} ({msg_sign})",
                sign_info,
            )
        )

    try:
        with zipfile.ZipFile(apk_path, "r") as zf:
            names = set(zf.namelist())
            font_ok = "assets/fonts/Roboto-Regular.ttf" in names
            sound_oggs = {
                n[len("assets/sound/") :]
                for n in names
                if re.fullmatch(r"assets/sound/[^/]+\.ogg", n)
            }
            missing_base = [s for s in CANDY_BASELINE_SOUNDS if s not in sound_oggs]
            extra_guidance = sorted(sound_oggs - set(CANDY_BASELINE_SOUNDS))
            probs = []
            if not font_ok:
                probs.append("missing assets/fonts/Roboto-Regular.ttf")
            if missing_base:
                probs.append(f"missing baseline sounds: {missing_base}")
            if not extra_guidance:
                probs.append("no new Vietnamese guidance .ogg found in assets/sound/")
            if probs:
                results.append(CheckResult("CM-T1-04", "candy", 1, "FAIL", "; ".join(probs)))
            else:
                results.append(
                    CheckResult(
                        "CM-T1-04",
                        "candy",
                        1,
                        "PASS",
                        f"Roboto-Regular.ttf + 15 baseline + {len(extra_guidance)} guidance .ogg(s)",
                    )
                )
    except Exception as exc:
        results.append(CheckResult("CM-T1-04", "candy", 1, "FAIL", f"Zip asset error: {exc}"))

    return results


def run_tier1(kids_dir: str, apk_filter: str, tools: ToolPaths) -> List[CheckResult]:
    """Execute Tier 1 checks strictly sequentially across selected deliverables."""
    results: List[CheckResult] = []
    results.append(_check_exclusions_and_stray(kids_dir, tools))
    results.extend(_check_docs(kids_dir, apk_filter))

    for apk_key in resolve_apk_keys(apk_filter):
        apk_path = os.path.join(kids_dir, APK_FILENAMES[apk_key])
        if not os.path.isfile(apk_path) or os.path.getsize(apk_path) < 1024:
            results.append(
                CheckResult(
                    f"T1.{apk_key.upper()}.EXISTS",
                    apk_key,
                    1,
                    "FAIL",
                    f"Missing or empty deliverable APK: {apk_path}",
                )
            )
            continue

        results.append(
            CheckResult(
                f"T1.{apk_key.upper()}.EXISTS",
                apk_key,
                1,
                "PASS",
                f"{os.path.basename(apk_path)} ({os.path.getsize(apk_path):,} B)",
            )
        )
        if apk_key == "ftm":
            results.extend(_check_ftm_tier1(apk_path, tools))
        elif apk_key == "tux":
            results.extend(_check_tux_tier1(apk_path, tools))
        elif apk_key == "candy":
            results.extend(_check_candy_tier1(apk_path, tools))
        gc.collect()

    return results
