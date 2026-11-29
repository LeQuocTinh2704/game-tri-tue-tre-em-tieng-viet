"""
Tier 3 E2E Checks: Behavioral & offline verification for FTM (HTML/JS/dex scan,
web root resolution, default VN launch, font mapping) and Candy Memory (sequential
JVM logic test runner for CM-BEH-01..04 + classes.dex FONT_CHARSET verification),
plus cross-APK signing/package consistency.
"""

from __future__ import annotations

import gc
import json
import os
import re
import tempfile
import zipfile
from typing import Dict, List, Optional, Tuple

from e2e_tests import (
    APK_FILENAMES,
    EXCLUDED_PACKAGE_IDS,
    EXPECTED_CERT_SHA256,
    FTM_FORBIDDEN_DOMAINS,
    FTM_REQUIRED_OTHER_AUDIOS,
    R5_GRADLE_ARGS,
    R5_JAVA_TEST_JVM_ARGS,
)
from e2e_tests.common import (
    CheckResult,
    ToolPaths,
    discover_ftm_web_root,
    is_nfc,
    iter_apk_dex_entries,
    iter_json_strings,
    parse_aapt2_badging,
    resolve_apk_keys,
    run_cmd,
    verify_apksigner,
    verify_font_vn_coverage,
    verify_mp3_bytes,
)


def _check_ftm_tier3(apk_path: str, tools: ToolPaths) -> List[CheckResult]:
    results: List[CheckResult] = []
    try:
        with zipfile.ZipFile(apk_path, "r") as zf:
            names = set(zf.namelist())
            # FTM-T3-01: Dynamic web root & single-locale bundle
            try:
                web_root, json_entry = discover_ftm_web_root(zf)
            except Exception as exc:
                results.append(CheckResult("FTM-T3-01", "ftm", 3, "FAIL", str(exc)))
                return results

            index_entry = web_root + "index.html"
            lang_prefix = web_root + "lang/"
            lang_subdirs = {
                n[len(lang_prefix) :].split("/", 1)[0]
                for n in names
                if n.startswith(lang_prefix) and "/" in n[len(lang_prefix) :]
            }
            extra_langs = sorted(lang_subdirs - {"vietnamese"})
            if index_entry not in names:
                results.append(
                    CheckResult("FTM-T3-01", "ftm", 3, "FAIL", f"Missing {index_entry}")
                )
            elif extra_langs:
                results.append(
                    CheckResult(
                        "FTM-T3-01",
                        "ftm",
                        3,
                        "FAIL",
                        f"Unused language folders in {lang_prefix}: {extra_langs[:5]}",
                    )
                )
            else:
                results.append(
                    CheckResult(
                        "FTM-T3-01",
                        "ftm",
                        3,
                        "PASS",
                        f"Resolved web_root={web_root!r} with index.html and single locale ['vietnamese']",
                    )
                )

            # FTM-T3-02: 100% offline audio & 0 remote URLs + 3 OtherAudios decode
            raw_json_text = zf.read(json_entry).decode("utf-8")
            data = json.loads(raw_json_text)
            http_hits = [
                f"{p}={v[:60]}"
                for p, v in iter_json_strings(data)
                if "http://" in v.lower() or "https://" in v.lower()
            ]
            audio_refs: List[str] = []
            fb = data.get("FeedbackAudios", [])
            audio_refs.extend(fb if isinstance(fb, list) else fb.values())
            oa = data.get("OtherAudios", {})
            if isinstance(oa, dict):
                audio_refs.extend(oa.values())
            for lvl in data.get("Levels", []):
                for puz in lvl.get("Puzzles", []):
                    pr = puz.get("prompt", {})
                    if isinstance(pr, dict) and "PromptAudio" in pr:
                        audio_refs.append(pr["PromptAudio"])

            unique_refs = sorted(set(str(x) for x in audio_refs))
            missing_audio = []
            resolved_other: Dict[str, bytes] = {}
            for ref in unique_refs:
                rel = ref[2:] if ref.startswith("./") else ref
                entry = web_root + rel
                if entry not in names:
                    missing_audio.append(entry)
                elif os.path.basename(entry) in FTM_REQUIRED_OTHER_AUDIOS:
                    resolved_other[os.path.basename(entry)] = zf.read(entry)

            other_bad = []
            for req in FTM_REQUIRED_OTHER_AUDIOS:
                if req not in resolved_other:
                    other_bad.append(f"missing {req}")
                else:
                    ok_m, rsn_m, _ = verify_mp3_bytes(
                        resolved_other[req], tools, run_ffmpeg=True
                    )
                    if not ok_m:
                        other_bad.append(f"{req}: {rsn_m}")
            resolved_other.clear()

            probs2 = []
            if http_hits:
                probs2.append(f"remote URLs={http_hits[:3]}")
            if len(unique_refs) < 96:
                probs2.append(f"unique refs {len(unique_refs)} < 96")
            if missing_audio:
                probs2.append(f"missing entries={missing_audio[:5]}")
            if other_bad:
                probs2.append(f"OtherAudios={other_bad}")
            results.append(
                CheckResult(
                    "FTM-T3-02",
                    "ftm",
                    3,
                    "PASS" if not probs2 else "FAIL",
                    f"{len(unique_refs)} local audio refs resolved; 0 remote URLs; 3 OtherAudios decoded"
                    if not probs2
                    else "; ".join(probs2),
                )
            )

            # FTM-T3-03: Dataset & capitalization fixes + NFC
            probs3: List[str] = []
            fb_texts = data.get("FeedbackTexts", [])
            bad_fb = [
                t
                for t in (fb_texts if isinstance(fb_texts, list) else [])
                if not (
                    isinstance(t, str)
                    and len(t.strip()) > 0
                    and t == t.strip()
                    and not t[0].islower()
                )
            ]
            if not isinstance(fb_texts, list) or not fb_texts or bad_fb:
                probs3.append(f"bad FeedbackTexts={bad_fb or 'empty'}")

            l0_puzzles = data.get("Levels", [{}])[0].get("Puzzles", [])
            if len(l0_puzzles) < 4:
                probs3.append(f"L0 segments {len(l0_puzzles)} < 4")
            for seg_idx, puz in enumerate(l0_puzzles):
                t_raw = puz.get("targetstones", [])
                f_raw = puz.get("foilstones", [])
                t_texts = [x.get("StoneText", "") for x in t_raw if isinstance(x, dict)]
                f_texts = [x.get("StoneText", "") for x in f_raw if isinstance(x, dict)]
                if len(f_texts) != len(f_raw) or len(t_texts) != len(t_raw):
                    probs3.append(f"L0 seg {seg_idx} invalid StoneText schema")
                elif len(f_texts) != len(set(f_texts)):
                    probs3.append(f"L0 seg {seg_idx} duplicate foilstones: {f_texts}")
                elif set(t_texts) & set(f_texts):
                    probs3.append(
                        f"L0 seg {seg_idx} target overlaps foil: {sorted(set(t_texts) & set(f_texts))}"
                    )

            nfd_prompts = [
                f"{p}={v!r}"
                for p, v in iter_json_strings(data)
                if not is_nfc(v)
            ]
            if nfd_prompts:
                probs3.append(f"NFD strings remain (e.g. me\u0301p): {nfd_prompts[:3]}")

            results.append(
                CheckResult(
                    "FTM-T3-03",
                    "ftm",
                    3,
                    "PASS" if not probs3 else "FAIL",
                    "FeedbackTexts capitalized, L0 segments disjoint/unique, 100% NFC"
                    if not probs3
                    else "; ".join(probs3),
                )
            )

            # FTM-T3-04: Zero remote fetches / FB Pixel / GA / Workbox CDN in HTML, JS, classes.dex
            scan_hits: List[str] = []
            html_text = zf.read(index_entry).decode("utf-8", errors="replace")
            for dom in FTM_FORBIDDEN_DOMAINS:
                if dom in html_text:
                    scan_hits.append(f"index.html:{dom}")
            for m in re.finditer(r'<script[^>]+src=["\'](https?://[^"\']+)["\']', html_text, re.I):
                src_url = m.group(1)
                if not re.match(r"^https?://(ftm\.local|localhost|127\.0\.0\.1)(:|/|$)", src_url, re.I):
                    scan_hits.append(f"index.html external script:{src_url}")

            js_entries = sorted(
                n for n in names if n.startswith(web_root) and n.endswith(".js")
            )
            js_blobs: List[str] = []
            for je in js_entries:
                js_txt = zf.read(je).decode("utf-8", errors="replace")
                js_blobs.append(js_txt)
                for dom in FTM_FORBIDDEN_DOMAINS:
                    if dom in js_txt:
                        scan_hits.append(f"{os.path.basename(je)}:{dom}")

        for dex_name, dex_bytes in iter_apk_dex_entries(apk_path):
            for dom in FTM_FORBIDDEN_DOMAINS:
                if dom.encode("utf-8") in dex_bytes:
                    scan_hits.append(f"{dex_name}:{dom}")

        results.append(
            CheckResult(
                "FTM-T3-04",
                "ftm",
                3,
                "PASS" if not scan_hits else "FAIL",
                "0 telemetry/Workbox CDN/remote URLs across HTML, JS, and classes.dex"
                if not scan_hits
                else f"Forbidden remote/analytics refs: {scan_hits[:5]}",
            )
        )

        # FTM-T3-05: Vietnamese default launch & NotoSans-Regular font mapping
        combined_js = "\n".join(js_blobs)
        del js_blobs
        gc.collect()

        probs5: List[str] = []
        if not re.search(r'["\']vietnamese["\']', combined_js, re.I):
            probs5.append("missing 'vietnamese' literal in JS bundle")

        # Reject English default launch even when 'vietnamese' appears in a language list
        english_default_patterns = (
            r'cr_lang[^;\n]{0,120}(?:\?\?|\|\|)\s*["\']english["\']',
            r'void\s+0\s*!==\s*\w+\s*\?\s*\w+\s*:\s*["\']english["\']',
            r'\bdefault_?lang\s*[:=]\s*["\']english["\']',
            r'(?:default_?lang\s*[:=]|(?:^|[;,\s{])(?:lang|cr_lang)\s*=)\s*["\']english["\']',
        )
        for pat in english_default_patterns:
            if re.search(pat, combined_js, re.I):
                probs5.append(f"English default/fallback detected in JS ({pat})")
                break

        if re.search(r'\b(?:cr_lang|default_?lang)\b', combined_js, re.I):
            if not re.search(r'(?:\?\?|\|\||[:=])\s*["\']vietnamese["\']', combined_js, re.I):
                probs5.append("cr_lang/defaultLang present without Vietnamese default assignment/fallback")

        # Reject Atma-SemiBold mapped to Vietnamese in JS (quoted, unquoted, or dot-assigned keys)
        if re.search(r'["\']?Vietnamese["\']?\s*[:=]\s*["\']Atma-SemiBold["\']', combined_js, re.I):
            probs5.append("stale Vietnamese->Atma-SemiBold mapping in JS bundle")

        # Reject Atma-SemiBold mapped to Vietnamese in ftm_vietnamese.json
        custom_fonts = data.get("CustomFonts") or data.get("customFonts")
        json_atma_hit = False
        if isinstance(custom_fonts, dict):
            for fk, fv in custom_fonts.items():
                if str(fk).lower() == "vietnamese" and "atma-semibold" in str(fv).lower():
                    json_atma_hit = True
        if json_atma_hit or re.search(
            r'["\']?Vietnamese["\']?\s*:\s*["\']Atma-SemiBold["\']',
            raw_json_text,
            re.I,
        ):
            probs5.append("stale Vietnamese->Atma-SemiBold mapping in ftm_vietnamese.json")

        with zipfile.ZipFile(apk_path, "r") as zf:
            font_entry = web_root + "assets/fonts/NotoSans-Regular.ttf"
            if font_entry not in zf.namelist():
                probs5.append(f"missing {font_entry}")
            else:
                fb = zf.read(font_entry)
                ok_f, miss_f = verify_font_vn_coverage(fb)
                del fb
                if not ok_f:
                    probs5.append(f"NotoSans-Regular missing {len(miss_f)} VN chars")

        results.append(
            CheckResult(
                "FTM-T3-05",
                "ftm",
                3,
                "PASS" if not probs5 else "FAIL",
                "Vietnamese default literal present, Atma-SemiBold removed, NotoSans-Regular covers VN"
                if not probs5
                else "; ".join(probs5),
            )
        )
    except Exception as exc:
        results.append(CheckResult("FTM-T3-ERR", "ftm", 3, "FAIL", f"FTM Tier 3 error: {exc}"))
    gc.collect()
    return results


def _find_java_main_classes(java_files: List[str]) -> List[Tuple[str, str]]:
    """Return list of (package_dot_class, file_path) containing public static void main."""
    mains: List[Tuple[str, str]] = []
    for jf in java_files:
        with open(jf, "r", encoding="utf-8", errors="replace") as f:
            txt = f.read()
        if "public static void main" not in txt:
            continue
        pkg_m = re.search(r"^\s*package\s+([a-zA-Z0-9_.]+)\s*;", txt, re.M)
        cls_m = re.search(r"\b(?:public\s+)?class\s+([A-Za-z0-9_]+)\b", txt)
        if cls_m:
            cls_name = cls_m.group(1)
            fqcn = f"{pkg_m.group(1)}.{cls_name}" if pkg_m else cls_name
            mains.append((fqcn, jf))
    return mains


def _run_candy_jvm_tests(candy_dir: str, tools: ToolPaths) -> Tuple[bool, str, str]:
    """
    Discover and sequentially execute Candy Memory logic tests.
    Returns (passed, mode_used, combined_output).
    """
    py_runner = os.path.join(candy_dir, "tests", "run_logic_tests.py")
    if os.path.isfile(py_runner):
        import sys

        rc, out, err = run_cmd([sys.executable, py_runner], timeout=180, cwd=candy_dir)
        return rc == 0, "run_logic_tests.py", (out + "\n" + err).strip()

    java_candidates: List[str] = []
    for sub in ("tests", os.path.join("core", "src", "test", "java")):
        root_sub = os.path.join(candy_dir, sub)
        if os.path.isdir(root_sub):
            for r, _dirs, files in os.walk(root_sub):
                for fn in files:
                    if fn.endswith(".java"):
                        java_candidates.append(os.path.join(r, fn))

    pure_mains = _find_java_main_classes(java_candidates)
    if pure_mains:
        with tempfile.TemporaryDirectory() as tmpdir:
            # Compile test Java files (+ pure non-libGDX helper sources if no external jar needed)
            compile_cmd = [
                tools.javac_exe,
                "-encoding",
                "UTF-8",
                "-d",
                tmpdir,
            ] + java_candidates
            rc_c, out_c, err_c = run_cmd(compile_cmd, timeout=90, cwd=candy_dir)
            if rc_c != 0:
                # Retry with core/src on sourcepath if tests reference pure core classes
                core_src = os.path.join(candy_dir, "core", "src")
                if os.path.isdir(core_src):
                    compile_cmd2 = [
                        tools.javac_exe,
                        "-encoding",
                        "UTF-8",
                        "-sourcepath",
                        core_src,
                        "-d",
                        tmpdir,
                    ] + java_candidates
                    rc_c, out_c, err_c = run_cmd(compile_cmd2, timeout=90, cwd=candy_dir)
            if rc_c != 0:
                return False, "javac", f"javac failed (rc={rc_c}): {(err_c or out_c).strip()}"

            outputs: List[str] = []
            for fqcn, _jf in pure_mains:
                run_java = (
                    [tools.java_exe]
                    + R5_JAVA_TEST_JVM_ARGS
                    + ["-cp", tmpdir, fqcn]
                )
                rc_r, out_r, err_r = run_cmd(run_java, timeout=90, cwd=candy_dir)
                outputs.append(f"[{fqcn}] rc={rc_r}\n{out_r}\n{err_r}".strip())
                if rc_r != 0:
                    return False, f"java:{fqcn}", "\n".join(outputs)
            return True, f"java:{pure_mains[0][0]}", "\n".join(outputs)

    gradlew = os.path.join(candy_dir, "gradlew.bat")
    if os.path.isfile(gradlew):
        cmd = [gradlew, ":core:test"] + R5_GRADLE_ARGS
        rc, out, err = run_cmd(cmd, timeout=240, cwd=candy_dir)
        return rc == 0, "gradle :core:test", (out + "\n" + err).strip()

    return False, "none", f"No test runner found in {candy_dir}"


def _strip_comment_only_lines(text: str) -> str:
    """Drop standalone //, #, and /* * comment lines so comment-only stubs are ignored."""
    kept: List[str] = []
    for ln in text.splitlines():
        s = ln.strip()
        if s.startswith("//") or s.startswith("#") or s.startswith("/*") or s.startswith("*"):
            continue
        kept.append(ln)
    return "\n".join(kept)


def _verify_r3_behaviors_evidence(candy_dir: str, runner_output: str) -> Tuple[bool, str]:
    """
    Verify evidence from runner_output and tests/ (NEVER production core/src/) that
    all 4 R3 behavioral contracts are genuinely tested and executed:
    1) CM-BEH-01: Easy default (size=0) & reset on relaunch
    2) CM-BEH-02: Continuous play on win (no MenuScene exit)
    3) CM-BEH-03: 3-win streak difficulty progression
    4) CM-BEH-04: Mistake/frequency-gated Vietnamese voice guidance
    """
    ro_stripped = (runner_output or "").strip()
    if not ro_stripped:
        return False, "Test runner produced empty output (no execution evidence)"

    ro_lower = ro_stripped.lower()
    pass_hits = len(re.findall(r"\b(?:pass|passed|ok)\b", ro_lower))
    has_summary_ok = (
        "build successful" in ro_lower
        or pass_hits >= 4
        or bool(re.search(r"\bran\s+(?:[4-9]|[1-9]\d+)\s+tests?\b.*\bok\b", ro_lower, re.S))
    )
    if not has_summary_ok:
        return (
            False,
            "Runner output lacks per-behavior PASS/ok confirmation (>=4 markers, unittest summary, or BUILD SUCCESSFUL)",
        )

    test_parts: List[str] = []
    for sub in ("tests", os.path.join("core", "src", "test")):
        p = os.path.join(candy_dir, sub)
        if os.path.isdir(p):
            for r, _dirs, files in os.walk(p):
                for fn in files:
                    if fn.endswith((".java", ".py")):
                        try:
                            with open(os.path.join(r, fn), "r", encoding="utf-8", errors="replace") as f:
                                test_parts.append(f.read())
                        except OSError:
                            pass

    if not test_parts:
        return False, "No test files found under tests/ or core/src/test/"

    test_code = _strip_comment_only_lines("\n".join(test_parts))
    has_assertions = bool(
        re.search(
            r"\b(?:assert\w*|@Test|def\s+test_|unittest|AssertionError|RuntimeException|fail\(|check\(|verify\w*)\b",
            test_code,
        )
    )
    if not has_assertions:
        return False, "Test files under tests/ lack test methods or assertions"

    cl = (ro_stripped + "\n" + test_code).lower()

    missing = []
    if not (
        "cm-beh-01" in cl
        or (
            ("easy" in cl or "size = 0" in cl or "size == 0" in cl or "size=0" in cl)
            and (
                "reset" in cl
                or "relaunch" in cl
                or "loadsettings" in cl
                or "defaulteasy" in cl
                or "default_easy" in cl
            )
        )
    ):
        missing.append("CM-BEH-01(Easy default/reset)")
    if not (
        "cm-beh-02" in cl
        or "continuous" in cl
        or "staysingame" in cl
        or "nextround" in cl
        or "next_round" in cl
        or ("win" in cl and "menuscene" in cl)
    ):
        missing.append("CM-BEH-02(win continuous play)")
    if not (
        "cm-beh-03" in cl
        or "streak" in cl
        or "winstreak" in cl
        or "win_streak" in cl
        or "consecutive" in cl
    ):
        missing.append("CM-BEH-03(3-win streak tier-up)")
    if not (
        "cm-beh-04" in cl
        or "mistake" in cl
        or "mismatch" in cl
        or "cooldown" in cl
        or "guidance" in cl
    ):
        missing.append("CM-BEH-04(mistake-gated voice)")

    if missing:
        return False, "Missing R3 behavioral test coverage: " + ", ".join(missing)
    return True, "All 4 R3 behaviors (CM-BEH-01..04) covered with assertions and verified output"


def _check_candy_tier3(kids_dir: str, apk_path: str, tools: ToolPaths) -> List[CheckResult]:
    results: List[CheckResult] = []
    candy_dir = os.path.join(kids_dir, "candy_memory")

    if not os.path.isdir(candy_dir):
        results.append(
            CheckResult(
                "CM-T3-01",
                "candy",
                3,
                "FAIL",
                f"Missing candy_memory project directory: {candy_dir}",
            )
        )
    else:
        ok_run, mode, output = _run_candy_jvm_tests(candy_dir, tools)
        results.append(
            CheckResult(
                "CM-T3-01",
                "candy",
                3,
                "PASS" if ok_run else "FAIL",
                f"JVM logic runner ({mode}) passed"
                if ok_run
                else f"JVM logic runner ({mode}) failed: {output[:300]}",
            )
        )
        ok_beh, msg_beh = _verify_r3_behaviors_evidence(candy_dir, output)
        results.append(
            CheckResult(
                "CM-T3-02",
                "candy",
                3,
                "PASS" if (ok_run and ok_beh) else "FAIL",
                msg_beh if ok_run else f"Runner failed before behavioral check ({msg_beh})",
            )
        )

    # CM-T3-03: classes.dex Vietnamese FONT_CHARSET check (must include rare NFC & uppercase)
    try:
        has_ascii_charset = False
        vn_markers = (
            "à", "ê", "ô", "đ", "À", "Ê", "Ô", "Đ",
            "ợ", "ử", "ỹ", "ặ", "ề", "ổ", "ừ",
            "Ặ", "Ề", "Ổ", "Ợ", "Ử", "Ỹ",
        )
        found_markers = set()
        for _dex_name, dex_bytes in iter_apk_dex_entries(apk_path):
            if b"abcdefghijklmnopqrstuvwxyz" in dex_bytes:
                has_ascii_charset = True
            for ch in vn_markers:
                if ch.encode("utf-8") in dex_bytes:
                    found_markers.add(ch)

        missing_markers = [ch for ch in vn_markers if ch not in found_markers]
        if not missing_markers and has_ascii_charset:
            results.append(
                CheckResult(
                    "CM-T3-03",
                    "candy",
                    3,
                    "PASS",
                    f"classes.dex includes expanded Vietnamese NFC FONT_CHARSET ({len(vn_markers)}/{len(vn_markers)} markers)",
                )
            )
        else:
            results.append(
                CheckResult(
                    "CM-T3-03",
                    "candy",
                    3,
                    "FAIL",
                    f"classes.dex missing VN FONT_CHARSET (ascii={has_ascii_charset}, missing={missing_markers[:8]})",
                )
            )
    except Exception as exc:
        results.append(CheckResult("CM-T3-03", "candy", 3, "FAIL", f"dex scan error: {exc}"))

    return results


def _check_cross_apk_consistency(kids_dir: str, tools: ToolPaths) -> CheckResult:
    pkgs: Dict[str, str] = {}
    certs: Dict[str, str] = {}
    problems: List[str] = []

    for apk_key, fname in APK_FILENAMES.items():
        apk_path = os.path.join(kids_dir, fname)
        if not os.path.isfile(apk_path):
            problems.append(f"missing {fname}")
            continue
        try:
            badg = parse_aapt2_badging(apk_path, tools)
            pkg = badg.get("package", "")
            pkgs[apk_key] = pkg
            if pkg.lower() in EXCLUDED_PACKAGE_IDS:
                problems.append(f"{apk_key} uses excluded package {pkg}")
        except Exception as exc:
            problems.append(f"{apk_key} badging failed: {exc}")

        ok_s, info_s, msg_s = verify_apksigner(apk_path, tools, EXPECTED_CERT_SHA256)
        if not ok_s:
            problems.append(f"{apk_key} signer mismatch: {msg_s}")
        else:
            certs[apk_key] = info_s.get("cert_sha256", "")

    if len(set(pkgs.values())) != len(APK_FILENAMES) and not problems:
        problems.append(f"duplicate package IDs across deliverables: {pkgs}")
    if len(set(certs.values())) != 1 and not problems:
        problems.append(f"inconsistent signing certs: {certs}")

    if problems:
        return CheckResult(
            "T3.XAPK.01", "shared", 3, "FAIL", "; ".join(problems[:4])
        )
    return CheckResult(
        "T3.XAPK.01",
        "shared",
        3,
        "PASS",
        f"3 distinct packages {list(pkgs.values())} share gcompris_vi cert {EXPECTED_CERT_SHA256[:12]}...",
    )


def run_tier3(kids_dir: str, apk_filter: str, tools: ToolPaths) -> List[CheckResult]:
    """Execute Tier 3 behavioral & offline verification strictly sequentially."""
    results: List[CheckResult] = []
    for apk_key in resolve_apk_keys(apk_filter):
        apk_path = os.path.join(kids_dir, APK_FILENAMES[apk_key])
        if apk_key == "ftm":
            if not os.path.isfile(apk_path):
                results.append(
                    CheckResult("FTM-T3-EXISTS", "ftm", 3, "FAIL", f"Missing APK: {apk_path}")
                )
            else:
                results.extend(_check_ftm_tier3(apk_path, tools))
        elif apk_key == "candy":
            if not os.path.isfile(apk_path):
                results.append(
                    CheckResult("CM-T3-EXISTS", "candy", 3, "FAIL", f"Missing APK: {apk_path}")
                )
            else:
                results.extend(_check_candy_tier3(kids_dir, apk_path, tools))
        elif apk_key == "tux":
            # Tux Paint behavioral checks are covered in Tier 1/2 (cfg + mo + _desc_vi.ogg) and Tier 4 (ADB launch)
            results.append(
                CheckResult(
                    "TUX-T3-01",
                    "tux",
                    3,
                    "PASS" if os.path.isfile(apk_path) else "FAIL",
                    "Tux Paint APK ready for Tier 4 launch smoke"
                    if os.path.isfile(apk_path)
                    else f"Missing APK: {apk_path}",
                )
            )
        gc.collect()

    if apk_filter == "all":
        results.append(_check_cross_apk_consistency(kids_dir, tools))
    return results
