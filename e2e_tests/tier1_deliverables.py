"""
Tier 1 E2E Checks: Deliverables inventory, R5 exclusions, docs, zipalign,
apksigner (v1+v2+v3 + keystore cert), aapt2 badging/xmltree/permissions/resources,
offline & ad-free compliance, core VN layout, and FTM immutability.
"""

from __future__ import annotations

import gc
import hashlib
import os
import re
import zipfile
from typing import Any, Dict, List, Optional

from e2e_tests import (
    APK_EXPECTED_PACKAGES,
    APK_FILENAMES,
    CANDY_BASELINE_SOUNDS,
    DEFAULT_BASELINE_SNAPSHOT,
    EXCLUDED_GAME_NAMES,
    EXCLUDED_PACKAGE_IDS,
    EXPECTED_CERT_SHA256,
    FTM_EXPECTED_MP3_COUNT,
    GCOMPRIS_EXPECTED_OGG_COUNT,
    TUX_ACTIVE_TOOLS_9,
    TUX_CONFIG_ONLY_ARSC_STRINGS,
    TUX_EXPECTED_BRUSH_TXTS,
    TUX_EXPECTED_DIGIT_OGGS,
    TUX_HIDDEN_ACTIVITIES,
    TUX_NON_TRANSLATABLE_ARSC_STRINGS,
    TUX_SOLE_LAUNCHER_ACTIVITY,
)
from e2e_tests.common import (
    CheckResult,
    RccV2Reader,
    ToolPaths,
    check_activity_exported,
    check_offline_and_adfree,
    discover_ftm_web_root,
    load_baseline_snapshot,
    parse_aapt2_badging,
    parse_aapt2_launcher_activities,
    parse_aapt2_manifest_xmltree,
    parse_aapt2_string_resources,
    resolve_apk_keys,
    resolve_apk_path,
    sha256_file_streaming,
    verify_apksigner,
    verify_vieneu_provenance_doc,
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
            has_tts = (
                "hoaimy" in tl
                or "vi-vn-hoaimyneural" in tl
                or "vieneu" in tl
                or "trúc ly" in tl
            )
            has_candy = "candy memory" in tl
            if len(txt.strip()) < 500 or not (has_ftm and has_tts and has_candy):
                results.append(
                    CheckResult(
                        "T1.DOC.02",
                        "shared",
                        1,
                        "FAIL",
                        "VOICE_INVESTIGATION_REPORT.md missing required FTM / TTS / Candy Memory analysis",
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

        sel_doc = os.path.join(kids_dir, "docs", "VIENEU_VOICE_SELECTION.md")
        target_doc = sel_doc if os.path.isfile(sel_doc) else voice_doc
        ok_sel, msg_sel = verify_vieneu_provenance_doc(target_doc)
        results.append(
            CheckResult(
                "T1.DOC.03",
                "shared",
                1,
                "PASS" if ok_sel else "FAIL",
                msg_sel,
            )
        )
    return results


def _check_ftm_tier1(
    apk_path: str,
    tools: ToolPaths,
    snapshot: Optional[Dict[str, Any]] = None,
) -> List[CheckResult]:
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

    ok_off, msg_off = check_offline_and_adfree(apk_path, "ftm", tools)
    results.append(
        CheckResult("T1.FTM.OFFLINE", "ftm", 1, "PASS" if ok_off else "FAIL", msg_off)
    )

    if snapshot is None:
        results.append(
            CheckResult("T1.FTM.IMMUTABLE", "ftm", 1, "FAIL", "Baseline snapshot unavailable")
        )
    else:
        try:
            expected_apk_sha = snapshot.get("apk_sha256", {}).get(APK_FILENAMES["ftm"], "")
            actual_apk_sha = sha256_file_streaming(apk_path)
            expected_mp3s: Dict[str, Any] = snapshot.get("ftm_vi_mp3", {})
            mp3_mismatches: List[str] = []
            found_mp3s = 0
            with zipfile.ZipFile(apk_path, "r") as zf:
                web_root, _je = discover_ftm_web_root(zf)
                audio_prefix = web_root + "lang/vietnamese/audios/"
                actual_map = {
                    os.path.basename(n): n
                    for n in zf.namelist()
                    if n.startswith(audio_prefix) and n.endswith(".mp3")
                }
                found_mp3s = len(actual_map)
                for fn, meta in expected_mp3s.items():
                    exp_h = meta["sha256"] if isinstance(meta, dict) else str(meta)
                    if fn not in actual_map:
                        mp3_mismatches.append(f"missing:{fn}")
                    else:
                        h = hashlib.sha256(zf.read(actual_map[fn])).hexdigest()
                        if h != exp_h:
                            mp3_mismatches.append(f"changed:{fn}")
                extra_mp3s = sorted(set(actual_map.keys()) - set(expected_mp3s.keys()))
                if extra_mp3s:
                    mp3_mismatches.append(f"extra:{extra_mp3s[:3]}")
            probs_imm: List[str] = []
            if expected_apk_sha and actual_apk_sha != expected_apk_sha:
                probs_imm.append(
                    f"APK SHA-256 changed ({actual_apk_sha[:12]}... != {expected_apk_sha[:12]}...)"
                )
            if mp3_mismatches:
                probs_imm.append(f"MP3 diff: {mp3_mismatches[:5]}")
            if len(expected_mp3s) == FTM_EXPECTED_MP3_COUNT and found_mp3s != FTM_EXPECTED_MP3_COUNT:
                probs_imm.append(f"MP3 count {found_mp3s} != {FTM_EXPECTED_MP3_COUNT}")
            if probs_imm:
                results.append(
                    CheckResult("T1.FTM.IMMUTABLE", "ftm", 1, "FAIL", "; ".join(probs_imm))
                )
            else:
                results.append(
                    CheckResult(
                        "T1.FTM.IMMUTABLE",
                        "ftm",
                        1,
                        "PASS",
                        f"FTM APK ({actual_apk_sha[:12]}...) & {found_mp3s}/{len(expected_mp3s)} studio MP3s 100% immutable",
                    )
                )
        except Exception as exc:
            results.append(
                CheckResult("T1.FTM.IMMUTABLE", "ftm", 1, "FAIL", f"Immutability check error: {exc}")
            )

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

    ok_off, msg_off = check_offline_and_adfree(apk_path, "tux", tools)
    results.append(
        CheckResult("T1.TUX.OFFLINE", "tux", 1, "PASS" if ok_off else "FAIL", msg_off)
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

            parsed_acts: Optional[Dict[str, Any]] = None
            xmltree_exc: Optional[Exception] = None
            try:
                xmltree = parse_aapt2_manifest_xmltree(apk_path, tools)
                parsed_acts = parse_aapt2_launcher_activities(xmltree, APK_EXPECTED_PACKAGES["tux"])
            except Exception as exc:
                xmltree_exc = exc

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
            if acts != [TUX_SOLE_LAUNCHER_ACTIVITY]:
                probs.append(f"sole launchable-activity must be [{TUX_SOLE_LAUNCHER_ACTIVITY}], got {acts}")
            if parsed_acts is not None and parsed_acts["main_launcher_activities"] != [TUX_SOLE_LAUNCHER_ACTIVITY]:
                probs.append(
                    f"xmltree MAIN+LAUNCHER activities/aliases={parsed_acts['main_launcher_activities']}"
                )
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
                        f"org.tuxpaint, targetSdk={tsdk}, arm64-v8a, sole launcher={TUX_SOLE_LAUNCHER_ACTIVITY}, lang=vietnamese",
                    )
                )

            if xmltree_exc is not None or parsed_acts is None:
                results.append(CheckResult("T1.TUX.02", "tux", 1, "FAIL", f"xmltree error: {xmltree_exc}"))
            else:
                act_map = parsed_acts["activities"]
                main_launchers = parsed_acts["main_launcher_activities"]
                probs2: List[str] = []
                if TUX_SOLE_LAUNCHER_ACTIVITY not in act_map:
                    probs2.append(f"missing {TUX_SOLE_LAUNCHER_ACTIVITY}")
                elif act_map[TUX_SOLE_LAUNCHER_ACTIVITY]["exported"] is not True:
                    probs2.append(
                        f"{TUX_SOLE_LAUNCHER_ACTIVITY} exported={act_map[TUX_SOLE_LAUNCHER_ACTIVITY]['exported']}"
                    )
                if main_launchers != [TUX_SOLE_LAUNCHER_ACTIVITY]:
                    probs2.append(f"MAIN+LAUNCHER activities={main_launchers}")
                for hidden_act in TUX_HIDDEN_ACTIVITIES:
                    if hidden_act in main_launchers:
                        probs2.append(f"{hidden_act} still has MAIN+LAUNCHER")
                if probs2:
                    results.append(CheckResult("T1.TUX.02", "tux", 1, "FAIL", "; ".join(probs2)))
                else:
                    cfg_state = "absent" if "org.tuxpaint.ConfigActivity" not in act_map else "non-launcher"
                    results.append(
                        CheckResult(
                            "T1.TUX.02",
                            "tux",
                            1,
                            "PASS",
                            f"xmltree sole launcher={TUX_SOLE_LAUNCHER_ACTIVITY} (exported=true), ConfigActivity {cfg_state}",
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

            # T1.TUX.03: assets/data/sounds/vi/{tools,options,colors,instructions} + 10 027_0..9_vi.ogg
            tool_oggs = {
                n[len("assets/data/sounds/vi/tools/") :]
                for n in names
                if n.startswith("assets/data/sounds/vi/tools/") and n.endswith(".ogg")
            }
            missing_tools = [f"{tid}.ogg" for tid, _ic, _lb in TUX_ACTIVE_TOOLS_9 if f"{tid}.ogg" not in tool_oggs]
            color_oggs = [
                n for n in names if n.startswith("assets/data/sounds/vi/colors/") and n.endswith(".ogg")
            ]
            option_oggs = [
                n for n in names if n.startswith("assets/data/sounds/vi/options/") and n.endswith(".ogg")
            ]
            instr_oggs = [
                n for n in names if n.startswith("assets/data/sounds/vi/instructions/") and n.endswith(".ogg")
            ]
            digit_oggs = [
                f"assets/stamps/symbols/027_{d}_vi.ogg"
                for d in range(TUX_EXPECTED_DIGIT_OGGS)
                if f"assets/stamps/symbols/027_{d}_vi.ogg" in names
            ]
            probs3: List[str] = []
            if missing_tools:
                probs3.append(f"missing tool voices: {missing_tools}")
            if len(color_oggs) < 17:
                probs3.append(f"colors voice count {len(color_oggs)} < 17")
            if not option_oggs:
                probs3.append("0 files in assets/data/sounds/vi/options/")
            if not instr_oggs:
                probs3.append("0 files in assets/data/sounds/vi/instructions/")
            if len(digit_oggs) != TUX_EXPECTED_DIGIT_OGGS:
                probs3.append(f"027_0..9_vi.ogg count {len(digit_oggs)} != {TUX_EXPECTED_DIGIT_OGGS}")
            if probs3:
                results.append(CheckResult("T1.TUX.03", "tux", 1, "FAIL", "; ".join(probs3)))
            else:
                results.append(
                    CheckResult(
                        "T1.TUX.03",
                        "tux",
                        1,
                        "PASS",
                        f"sounds/vi/: {len(tool_oggs)} tools, {len(color_oggs)} colors, {len(option_oggs)} options, {len(instr_oggs)} instructions; {len(digit_oggs)} digit voices",
                    )
                )

            # T1.TUX.04: 21/21 brushes/*.txt have vi.utf8= & resources.arsc has (vi) config
            brush_txts = sorted(
                n for n in names if n.startswith("assets/data/brushes/") and n.endswith(".txt")
            )
            missing_brush_vi = []
            for bt in brush_txts:
                txt_b = zf.read(bt).decode("utf-8", errors="replace")
                if not any(
                    ln.startswith("vi.utf8=") and ln[len("vi.utf8=") :].strip()
                    for ln in txt_b.splitlines()
                ):
                    missing_brush_vi.append(os.path.basename(bt))
            probs4: List[str] = []
            if len(brush_txts) < TUX_EXPECTED_BRUSH_TXTS:
                probs4.append(f"brushes/*.txt count {len(brush_txts)} < {TUX_EXPECTED_BRUSH_TXTS}")
            if missing_brush_vi:
                probs4.append(f"brushes/*.txt missing vi.utf8=: {missing_brush_vi[:5]}")
            try:
                str_res = parse_aapt2_string_resources(apk_path, tools)
                non_abc = {
                    k: v
                    for k, v in str_res.items()
                    if not k.startswith(
                        ("string/abc_", "string/androidx_", "string/status_bar_", "string/call_notification_")
                    )
                }
                active_runtime = {
                    k: v
                    for k, v in non_abc.items()
                    if k not in TUX_NON_TRANSLATABLE_ARSC_STRINGS
                    and k not in TUX_CONFIG_ONLY_ARSC_STRINGS
                }
                if not active_runtime:
                    probs4.append("resources.arsc contains 0 active runtime Tux Paint string resources")
                else:
                    missing_arsc_vi = [
                        k for k, v in active_runtime.items()
                        if "vi" not in v or not v["vi"].strip()
                    ]
                    if missing_arsc_vi:
                        probs4.append(
                            f"resources.arsc missing (vi) on {len(missing_arsc_vi)}/{len(active_runtime)} runtime strings: {missing_arsc_vi[:4]}"
                        )
            except Exception as exc:
                probs4.append(f"aapt2 dump resources error: {exc}")

            if probs4:
                results.append(CheckResult("T1.TUX.04", "tux", 1, "FAIL", "; ".join(probs4)))
            else:
                results.append(
                    CheckResult(
                        "T1.TUX.04",
                        "tux",
                        1,
                        "PASS",
                        f"{len(brush_txts)} brushes/*.txt have vi.utf8= and resources.arsc has (vi) config",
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

    ok_off, msg_off = check_offline_and_adfree(apk_path, "candy", tools)
    results.append(
        CheckResult("T1.CM.OFFLINE", "candy", 1, "PASS" if ok_off else "FAIL", msg_off)
    )

    return results


def _check_gcompris_tier1(apk_path: str, tools: ToolPaths) -> List[CheckResult]:
    results: List[CheckResult] = []
    expected_pkg = APK_EXPECTED_PACKAGES["gcompris"]
    expected_act = "net.gcompris.GComprisActivity"

    ok_align, msg_align = verify_zipalign(apk_path, tools)
    results.append(
        CheckResult("T1.GC.PKG.01", "gcompris", 1, "PASS" if ok_align else "FAIL", msg_align)
    )

    ok_sign, sign_info, msg_sign = verify_apksigner(apk_path, tools, EXPECTED_CERT_SHA256)
    results.append(
        CheckResult(
            "T1.GC.PKG.02",
            "gcompris",
            1,
            "PASS" if ok_sign else "FAIL",
            msg_sign,
            sign_info,
        )
    )

    try:
        badging = parse_aapt2_badging(apk_path, tools)
        xmltree = parse_aapt2_manifest_xmltree(apk_path, tools)
        found, exported = check_activity_exported(xmltree, expected_act, expected_pkg)
        pkg = badging["package"]
        tsdk = badging["target_sdk_version"]
        acts = badging["launchable_activities"]
        ncs = badging["native_codes"]
        probs = []
        if pkg != expected_pkg:
            probs.append(f"package={pkg!r} != {expected_pkg!r}")
        if tsdk is None or tsdk < 33:
            probs.append(f"targetSdk={tsdk} < 33")
        if "arm64-v8a" not in ncs:
            probs.append(f"arm64-v8a missing from {ncs}")
        if expected_act not in acts:
            probs.append(f"{expected_act} not in launchable_activities={acts}")
        if not (found and exported is True):
            probs.append(f"{expected_act} exported={exported} (found={found})")
        if probs:
            results.append(CheckResult("T1.GC.PKG.03", "gcompris", 1, "FAIL", "; ".join(probs)))
        else:
            results.append(
                CheckResult(
                    "T1.GC.PKG.03",
                    "gcompris",
                    1,
                    "PASS",
                    f"{pkg}, targetSdk={tsdk}, arm64-v8a, {expected_act} exported=true",
                )
            )
    except Exception as exc:
        results.append(CheckResult("T1.GC.PKG.03", "gcompris", 1, "FAIL", f"aapt2 error: {exc}"))

    ok_off, msg_off = check_offline_and_adfree(apk_path, "gcompris", tools)
    results.append(
        CheckResult("T1.GC.OFFLINE", "gcompris", 1, "PASS" if ok_off else "FAIL", msg_off)
    )

    try:
        rcc_paths = (
            "assets/share/GCompris/rcc/voices-vi.rcc",
            "assets/data3/voices-ogg/voices-vi.rcc",
            "assets/share/GCompris/rcc/core.rcc",
        )
        counts: Dict[str, int] = {}
        probs_rcc: List[str] = []
        with zipfile.ZipFile(apk_path, "r") as zf:
            names = set(zf.namelist())
            for rp in rcc_paths:
                if rp not in names:
                    probs_rcc.append(f"missing {rp}")
                    continue
                raw = zf.read(rp)
                reader = RccV2Reader(raw)
                ok_off_r, msg_off_r = reader.validate_offsets()
                if not ok_off_r:
                    probs_rcc.append(f"{rp}: {msg_off_r}")
                vi_oggs = [
                    p
                    for p in reader.list_paths("gcompris/data/voices-ogg/vi/")
                    if p.endswith(".ogg")
                ]
                counts[os.path.basename(rp) + "@" + rp.split("/")[1]] = len(vi_oggs)
                if len(vi_oggs) != GCOMPRIS_EXPECTED_OGG_COUNT:
                    probs_rcc.append(
                        f"{rp} has {len(vi_oggs)} .ogg files != {GCOMPRIS_EXPECTED_OGG_COUNT}"
                    )
                if rp == "assets/data3/voices-ogg/voices-vi.rcc":
                    contents_entry = "assets/data3/voices-ogg/Contents"
                    if contents_entry not in names:
                        probs_rcc.append(f"missing {contents_entry}")
                    else:
                        md5_actual = hashlib.md5(raw).hexdigest()
                        contents_txt = zf.read(contents_entry).decode("utf-8", errors="replace")
                        if md5_actual not in contents_txt:
                            probs_rcc.append(
                                f"Contents MD5 mismatch for voices-vi.rcc ({md5_actual})"
                            )
                del raw, reader
                gc.collect()
        if probs_rcc:
            results.append(CheckResult("T1.GC.01", "gcompris", 1, "FAIL", "; ".join(probs_rcc)))
        else:
            results.append(
                CheckResult(
                    "T1.GC.01",
                    "gcompris",
                    1,
                    "PASS",
                    f"All 3 RCC bundles verified with {GCOMPRIS_EXPECTED_OGG_COUNT} vi .oggs + Contents MD5 match",
                )
            )
    except Exception as exc:
        results.append(CheckResult("T1.GC.01", "gcompris", 1, "FAIL", f"RCC error: {exc}"))

    return results


def run_tier1(
    kids_dir: str,
    apk_filter: str,
    tools: ToolPaths,
    gcompris_apk: Optional[str] = None,
    baseline_snapshot: Optional[str] = None,
) -> List[CheckResult]:
    """Execute Tier 1 checks strictly sequentially across selected deliverables."""
    results: List[CheckResult] = []
    results.append(_check_exclusions_and_stray(kids_dir, tools))
    results.extend(_check_docs(kids_dir, apk_filter))

    snapshot: Optional[Dict[str, Any]] = None
    try:
        snapshot = load_baseline_snapshot(baseline_snapshot or DEFAULT_BASELINE_SNAPSHOT)
    except Exception:
        snapshot = None

    for apk_key in resolve_apk_keys(apk_filter):
        apk_path = resolve_apk_path(kids_dir, apk_key, gcompris_apk=gcompris_apk)
        exists_id = "T1.GC.EXISTS" if apk_key == "gcompris" else f"T1.{apk_key.upper()}.EXISTS"
        if not os.path.isfile(apk_path) or os.path.getsize(apk_path) < 1024:
            results.append(
                CheckResult(
                    exists_id,
                    apk_key,
                    1,
                    "FAIL",
                    f"Missing or empty deliverable APK: {apk_path}",
                )
            )
            continue

        results.append(
            CheckResult(
                exists_id,
                apk_key,
                1,
                "PASS",
                f"{os.path.basename(apk_path)} ({os.path.getsize(apk_path):,} B)",
            )
        )
        if apk_key == "ftm":
            results.extend(_check_ftm_tier1(apk_path, tools, snapshot=snapshot))
        elif apk_key == "tux":
            results.extend(_check_tux_tier1(apk_path, tools))
        elif apk_key == "candy":
            results.extend(_check_candy_tier1(apk_path, tools))
        elif apk_key == "gcompris":
            results.extend(_check_gcompris_tier1(apk_path, tools))
        gc.collect()

    return results
