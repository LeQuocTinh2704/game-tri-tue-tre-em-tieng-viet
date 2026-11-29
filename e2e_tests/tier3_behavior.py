"""
Tier 3 E2E Checks: Behavioral & pairwise verification for FTM (HTML/JS/dex scan,
web root resolution, default VN launch, font mapping), Tux Paint (ELF64 .data.rel.ro
9-tool audit, active .so + 73 magic plugin strings -> .mo coverage, C voice hooks x
tuxpaint.cfg x sounds/vi parity), Candy Memory (sequential JVM logic test runner +
classes.dex FONT_CHARSET), GCompris (93-check --strict-apk suite + manifest-to-RCC
parity), and 4-APK cross-package signing/offline consistency.
"""

from __future__ import annotations

import gc
import gettext
import io
import json
import os
import re
import sys
import tempfile
import zipfile
from typing import Any, Dict, List, Optional, Set, Tuple

from e2e_tests import (
    APK_FILENAMES,
    EXCLUDED_PACKAGE_IDS,
    EXPECTED_CERT_SHA256,
    FTM_FORBIDDEN_DOMAINS,
    FTM_REQUIRED_OTHER_AUDIOS,
    GCOMPRIS_EXPECTED_OGG_COUNT,
    R5_GRADLE_ARGS,
    R5_JAVA_TEST_JVM_ARGS,
    TUX_ACTIVE_TOOLS_9,
    TUX_ALLOWLIST_MO_MSGIDS,
    TUX_COLOR_LABELS_17,
    TUX_EXPECTED_UI_COLORS,
    TUX_EXPECTED_UI_INSTRUCTIONS,
    TUX_EXPECTED_UI_OPTIONS,
    TUX_EXPECTED_UI_VOICES,
    TUX_REMOVED_TOOLS_7,
)
from e2e_tests.common import (
    CheckResult,
    RccV2Reader,
    ToolPaths,
    check_offline_and_adfree,
    discover_ftm_web_root,
    extract_elf64_rodata_tables,
    extract_elf64_so_info,
    is_nfc,
    iter_apk_dex_entries,
    iter_json_strings,
    parse_aapt2_badging,
    resolve_apk_keys,
    resolve_apk_path,
    resolve_gcompris_dir,
    run_cmd,
    verify_apksigner,
    verify_font_vn_coverage,
    verify_mp3_bytes,
)

_ALL_TOOL_ICONS = frozenset(t[1] for t in TUX_ACTIVE_TOOLS_9) | frozenset(t[1] for t in TUX_REMOVED_TOOLS_7)
_ALL_TOOL_NAMES = frozenset(t[2] for t in TUX_ACTIVE_TOOLS_9) | frozenset(t[2] for t in TUX_REMOVED_TOOLS_7)
_KEPT_TOOL_ICONS = [t[1] for t in TUX_ACTIVE_TOOLS_9]
_KEPT_TOOL_NAMES = [t[2] for t in TUX_ACTIVE_TOOLS_9]
_REMOVED_TOOL_ICONS = frozenset(t[1] for t in TUX_REMOVED_TOOLS_7)
_REMOVED_TOOL_NAMES = frozenset(t[2] for t in TUX_REMOVED_TOOLS_7)

_TUX_FILL_LABELS = (
    "Solid",
    "Brush",
    "Linear",
    "Radial",
    "Shaped",
    "Eraser",
    "Click to fill an area with a solid color.",
    "Click and drag to fill an area by hand, using a brush.",
    "Click and drag to fill an area with a linear gradient (from the chosen color to transparent).",
    "Click to fill an area with a radial gradient (from the chosen color to transparent).",
    "Click to fill an area with a shaped gradient (from the chosen color to transparent).",
    "Click to erase an area, filling it with the background color or image.",
)
_TUX_CORE_TITLES = ("Tools", "Colors", "Brushes", "Erasers", "Stamps", "Shapes", "Magic", "Fills")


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

        if re.search(r'["\']?Vietnamese["\']?\s*[:=]\s*["\']Atma-SemiBold["\']', combined_js, re.I):
            probs5.append("stale Vietnamese->Atma-SemiBold mapping in JS bundle")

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


def _find_contiguous_runs(items: List[str], predicate, min_len: int) -> List[List[str]]:
    runs: List[List[str]] = []
    cur: List[str] = []
    for item in items:
        if predicate(item):
            cur.append(item)
        else:
            if len(cur) >= min_len:
                runs.append(cur)
            cur = []
    if len(cur) >= min_len:
        runs.append(cur)
    return runs


def _check_tux_tier3(kids_dir: str, apk_path: str, tools: ToolPaths) -> List[CheckResult]:
    results: List[CheckResult] = []
    try:
        with zipfile.ZipFile(apk_path, "r") as zf:
            info_map = {i.filename: i for i in zf.infolist()}
            names = set(info_map.keys())

            so_entry = "lib/arm64-v8a/libtuxpaint.so"
            if so_entry not in names:
                results.append(CheckResult("TUX-T3-01", "tux", 3, "FAIL", f"Missing {so_entry}"))
                results.append(CheckResult("TUX-T3-02", "tux", 3, "FAIL", f"Missing {so_entry}"))
                results.append(CheckResult("TUX-T3-03", "tux", 3, "FAIL", f"Missing {so_entry}"))
                return results

            so_bytes = zf.read(so_entry)
            try:
                so_info = extract_elf64_so_info(so_bytes)
                tables, _ro_strs = extract_elf64_rodata_tables(so_bytes)
            except Exception as exc:
                results.append(CheckResult("TUX-T3-01", "tux", 3, "FAIL", f"ELF64 parse error: {exc}"))
                results.append(CheckResult("TUX-T3-02", "tux", 3, "FAIL", f"ELF64 parse error: {exc}"))
                results.append(CheckResult("TUX-T3-03", "tux", 3, "FAIL", f"ELF64 parse error: {exc}"))
                return results

            # TUX-T3-01: ELF64 .data.rel.ro tool-table audit (9 kept tools only, 0 of 7 removed)
            icon_runs: List[List[str]] = []
            name_runs: List[List[str]] = []
            for tab in tables:
                for r in _find_contiguous_runs(
                    tab,
                    lambda s: bool(re.fullmatch(r"data/images/tools/[a-z0-9_]+\.png", s)),
                    min_len=5,
                ):
                    icon_runs.append([os.path.basename(x) for x in r])
                for r in _find_contiguous_runs(tab, lambda s: s in _ALL_TOOL_NAMES, min_len=5):
                    name_runs.append(r)

            probs1: List[str] = []
            if not icon_runs:
                probs1.append("could not locate tool_img_fnames table in .data.rel.ro")
            else:
                removed_i = [x for r in icon_runs for x in r if x in _REMOVED_TOOL_ICONS]
                valid_icon_runs = [
                    r
                    for r in icon_runs
                    if len(r) == len(_KEPT_TOOL_ICONS) and set(r) == set(_KEPT_TOOL_ICONS)
                ]
                if removed_i or not valid_icon_runs:
                    sample_i = icon_runs[-1]
                    probs1.append(
                        f"tool_img_fnames runs={[len(r) for r in icon_runs]} ({sample_i[:5]}...); removed_present={sorted(set(removed_i))}"
                    )
            if not name_runs:
                probs1.append("could not locate tool_names table in .data.rel.ro")
            else:
                removed_n = [x for r in name_runs for x in r if x in _REMOVED_TOOL_NAMES]
                valid_name_runs = [
                    r
                    for r in name_runs
                    if len(r) == len(_KEPT_TOOL_NAMES) and set(r) == set(_KEPT_TOOL_NAMES)
                ]
                if removed_n or not valid_name_runs:
                    sample_n = name_runs[-1]
                    probs1.append(
                        f"tool_names runs={[len(r) for r in name_runs]} ({sample_n[:5]}...); removed_present={sorted(set(removed_n))}"
                    )

            if probs1:
                results.append(CheckResult("TUX-T3-01", "tux", 3, "FAIL", "; ".join(probs1)))
            else:
                results.append(
                    CheckResult(
                        "TUX-T3-01",
                        "tux",
                        3,
                        "PASS",
                        f"libtuxpaint.so tool tables exact 9 kept tools ({_KEPT_TOOL_NAMES}); 0 of 7 removed tools present",
                    )
                )

            # TUX-T3-02: 100% active libtuxpaint.so + magic .so UI strings in tuxpaint.mo
            mo_entry = "assets/locale/vi/LC_MESSAGES/tuxpaint.mo"
            if mo_entry not in names:
                results.append(CheckResult("TUX-T3-02", "tux", 3, "FAIL", f"Missing {mo_entry}"))
            else:
                cat = gettext.GNUTranslations(io.BytesIO(zf.read(mo_entry)))._catalog
                reloc_set = set(so_info["reloc_strings"])
                rodata_set = set(so_info["rodata_strings"])
                core_candidates: List[str] = []
                for s in (
                    list(_KEPT_TOOL_NAMES)
                    + list(TUX_COLOR_LABELS_17)
                    + list(_TUX_FILL_LABELS)
                    + list(_TUX_CORE_TITLES)
                ):
                    if s in reloc_set or s in rodata_set:
                        core_candidates.append(s)

                missing_mo: List[str] = []
                for s in core_candidates:
                    tr = cat.get(s)
                    if not tr or (tr == s and s not in TUX_ALLOWLIST_MO_MSGIDS):
                        missing_mo.append(f"libtuxpaint.so:{s!r}")

                magic_count = 0
                for n in sorted(names):
                    if not (
                        n.startswith("lib/arm64-v8a/")
                        and n.endswith(".so")
                        and n != so_entry
                    ):
                        continue
                    m_bytes = zf.read(n)
                    try:
                        m_info = extract_elf64_so_info(m_bytes)
                    except Exception:
                        continue
                    finally:
                        del m_bytes
                    dyns = m_info["dynsyms"]
                    if not (
                        any(sym.endswith("_api_version") for sym in dyns)
                        and any(sym.endswith("_get_description") for sym in dyns)
                    ):
                        continue
                    magic_count += 1
                    fn = os.path.basename(n)
                    checked_magic: Set[str] = set()
                    for s in m_info["reloc_strings"]:
                        if (
                            s in ("novice", "beginner", "advanced")
                            or s.endswith((".png", ".ogg", ".wav", ".jpg", ".dat", ".txt"))
                            or re.fullmatch(r"[a-z0-9_]+", s)
                        ):
                            continue
                        checked_magic.add(s)
                        tr = cat.get(s)
                        if not tr or (tr == s and s not in TUX_ALLOWLIST_MO_MSGIDS):
                            missing_mo.append(f"{fn}:{s!r}")

                    for m in re.finditer(rb"[ -~]{4,}\x00", m_info["rodata_bytes"]):
                        s = m.group(0)[:-1].decode("ascii", errors="ignore")
                        if not (re.search(r"[A-Z][a-z]{2,}", s) and (" " in s or s.isalpha())):
                            continue
                        if (
                            s in ("novice", "beginner", "advanced")
                            or s.endswith((".png", ".ogg", ".wav", ".c", ".h", "\n"))
                            or "/" in s
                            or s.startswith(("Error", "Cannot", "Unknown", "WARNING", "DEBUG", "SDL_", "IMG_", "Tux"))
                        ):
                            continue
                        if any(s[i:] in cat for i in range(len(s))):
                            continue
                        if s not in checked_magic:
                            missing_mo.append(f"{fn}:{s!r}")

                if missing_mo:
                    results.append(
                        CheckResult(
                            "TUX-T3-02",
                            "tux",
                            3,
                            "FAIL",
                            f"{len(missing_mo)} untranslated/missing active .so UI strings in tuxpaint.mo: {missing_mo[:5]}",
                        )
                    )
                else:
                    results.append(
                        CheckResult(
                            "TUX-T3-02",
                            "tux",
                            3,
                            "PASS",
                            f"100% active libtuxpaint.so ({len(core_candidates)} core) + {magic_count} magic .so UI strings translated in tuxpaint.mo",
                        )
                    )

            # TUX-T3-03: libtuxpaint.so voice hooks x tuxpaint.cfg x assets/data/sounds/vi parity
            probs3: List[str] = []
            if b"sounds/vi" not in so_bytes:
                probs3.append("libtuxpaint.so missing 'sounds/vi' path literal")
            dyns_all = so_info["dynsyms"]
            dynstr_b = so_info["dynstr_bytes"]
            has_loadwav = any(s.startswith("Mix_LoadWAV") for s in dyns_all) or (b"Mix_LoadWAV" in dynstr_b)
            has_play = any(s.startswith("Mix_PlayChannel") for s in dyns_all) or (b"Mix_PlayChannel" in dynstr_b)
            if not has_loadwav:
                probs3.append("libtuxpaint.so missing Mix_LoadWAV import")
            if not has_play:
                probs3.append("libtuxpaint.so missing Mix_PlayChannel import")

            cfg_entry = "assets/etc/tuxpaint.cfg"
            if cfg_entry not in names:
                probs3.append("missing assets/etc/tuxpaint.cfg")
            else:
                cfg_lines = [
                    ln.strip()
                    for ln in zf.read(cfg_entry).decode("utf-8", errors="replace").splitlines()
                    if ln.strip() and not ln.strip().startswith("#")
                ]
                if "sound=yes" not in cfg_lines:
                    probs3.append("tuxpaint.cfg missing sound=yes")
                if "stamps=yes" not in cfg_lines:
                    probs3.append("tuxpaint.cfg missing stamps=yes")

            vi_sound_files = [
                n for n in names if n.startswith("assets/data/sounds/vi/") and n.endswith(".ogg")
            ]
            for vf in vi_sound_files:
                if info_map[vf].compress_type != zipfile.ZIP_STORED or info_map[vf].file_size < 1024:
                    probs3.append(f"invalid sound asset storage/size: {vf}")
                    break

            tool_oggs = {
                os.path.basename(n)
                for n in vi_sound_files
                if n.startswith("assets/data/sounds/vi/tools/")
            }
            missing_t = [f"{tid}.ogg" for tid, _ic, _lb in TUX_ACTIVE_TOOLS_9 if f"{tid}.ogg" not in tool_oggs]
            if missing_t:
                probs3.append(f"missing tool voice files: {missing_t}")

            color_oggs = [n for n in vi_sound_files if n.startswith("assets/data/sounds/vi/colors/")]
            if len(color_oggs) < TUX_EXPECTED_UI_COLORS:
                probs3.append(f"color voice count {len(color_oggs)} < {TUX_EXPECTED_UI_COLORS}")

            option_oggs = [n for n in vi_sound_files if n.startswith("assets/data/sounds/vi/options/")]
            if len(option_oggs) < TUX_EXPECTED_UI_OPTIONS:
                probs3.append(f"options voice count {len(option_oggs)} < {TUX_EXPECTED_UI_OPTIONS}")

            instr_oggs = [n for n in vi_sound_files if n.startswith("assets/data/sounds/vi/instructions/")]
            if len(instr_oggs) < TUX_EXPECTED_UI_INSTRUCTIONS:
                probs3.append(f"instructions voice count {len(instr_oggs)} < {TUX_EXPECTED_UI_INSTRUCTIONS}")

            if len(vi_sound_files) < TUX_EXPECTED_UI_VOICES:
                probs3.append(f"total UI voice count {len(vi_sound_files)} < {TUX_EXPECTED_UI_VOICES}")

            voice_manifest = os.path.join(kids_dir, "tux_paint", "voice_manifest.json")
            if os.path.isfile(voice_manifest):
                try:
                    with open(voice_manifest, "r", encoding="utf-8") as vm_f:
                        vm_data = json.load(vm_f)
                    vm_entries = (
                        vm_data.get("items")
                        or vm_data.get("entries")
                        or vm_data.get("clips")
                        or []
                    )
                    missing_vm = []
                    checked_vm = 0
                    if isinstance(vm_entries, list) and vm_entries:
                        for rec in vm_entries:
                            if not isinstance(rec, dict):
                                continue
                            checked_vm += 1
                            p = str(
                                rec.get("apk_entry")
                                or rec.get("path")
                                or rec.get("ogg_entry")
                                or rec.get("file")
                                or rec.get("filename")
                                or ""
                            ).strip().lstrip("/")
                            if p and not p.startswith("assets/"):
                                p = "assets/data/sounds/vi/" + p
                            if not p or p not in names:
                                missing_vm.append(p or "<empty>")
                    elif isinstance(vm_data.get("files"), dict) and vm_data["files"]:
                        for fk in vm_data["files"]:
                            checked_vm += 1
                            p = str(fk).strip().lstrip("/")
                            if p and not p.startswith("assets/"):
                                p = "assets/data/sounds/vi/" + p
                            if not p or p not in names:
                                missing_vm.append(p or "<empty>")
                    if checked_vm == 0:
                        probs3.append("voice_manifest contains 0 clip entries")
                    if missing_vm:
                        probs3.append(f"voice_manifest missing in APK: {missing_vm[:3]}")
                except Exception as exc:
                    probs3.append(f"voice_manifest parse error: {exc}")

            if probs3:
                results.append(CheckResult("TUX-T3-03", "tux", 3, "FAIL", "; ".join(probs3)))
            else:
                results.append(
                    CheckResult(
                        "TUX-T3-03",
                        "tux",
                        3,
                        "PASS",
                        f"libtuxpaint.so sounds/vi + Mix_LoadWAV/Mix_PlayChannel, sound=yes, stamps=yes, and {len(vi_sound_files)} sounds/vi/*.ogg verified",
                    )
                )
    except Exception as exc:
        results.append(CheckResult("TUX-T3-ERR", "tux", 3, "FAIL", f"Tux Tier 3 error: {exc}"))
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
            compile_cmd = [
                tools.javac_exe,
                "-encoding",
                "UTF-8",
                "-d",
                tmpdir,
            ] + java_candidates
            rc_c, out_c, err_c = run_cmd(compile_cmd, timeout=90, cwd=candy_dir)
            if rc_c != 0:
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


def _check_gcompris_tier3(
    kids_dir: str,
    apk_path: str,
    gcompris_apk: Optional[str] = None,
    gcompris_runner: Optional[str] = None,
) -> List[CheckResult]:
    results: List[CheckResult] = []
    gc_dir = resolve_gcompris_dir(kids_dir, gcompris_apk=gcompris_apk or apk_path)
    runner_path = gcompris_runner or os.path.join(gc_dir, "tests", "run_e2e_tests.py")

    if not os.path.isfile(runner_path):
        results.append(
            CheckResult("GC-T3-01", "gcompris", 3, "FAIL", f"Missing GCompris E2E runner: {runner_path}")
        )
        return results

    gc.collect()
    probs: List[str] = []
    summary_info = ""
    with tempfile.TemporaryDirectory() as tmpdir:
        json_file = os.path.join(tmpdir, "gc_report.json")
        cmd = [
            sys.executable,
            runner_path,
            "--no-color",
            "--strict-apk",
            "--apk",
            apk_path,
            "--json",
            "--json-file",
            json_file,
        ]
        rc, out, err = run_cmd(cmd, timeout=180, cwd=gc_dir)
        data: Optional[Dict[str, Any]] = None
        if os.path.isfile(json_file):
            try:
                with open(json_file, "r", encoding="utf-8") as f:
                    data = json.load(f)
            except Exception as exc:
                probs.append(f"invalid --json-file output: {exc}")
        elif out.strip():
            # Fallback: extract trailing JSON block from --json stdout
            idx = out.rfind("\n{")
            if idx == -1 and out.lstrip().startswith("{"):
                idx = 0
            if idx != -1:
                try:
                    data = json.loads(out[idx:].strip())
                except Exception:
                    data = None
        if rc != 0:
            probs.append(f"GCompris runner rc={rc}: {(err or out).strip()[:200]}")
        if data is None:
            probs.append("GCompris runner did not produce JSON summary")
        else:
            s = data.get("summary", {})
            tot = int(s.get("total", 0))
            passed = int(s.get("passed", 0))
            failed = int(s.get("failed", 0))
            if tot < 93:
                probs.append(f"GCompris total checks {tot} < 93")
            if failed != 0:
                probs.append(f"GCompris failed={failed}")
            summary_info = f"{passed}/{tot} PASS"

    # Also verify manifest-to-RCC parity if manifest exists
    manifest_path = os.path.join(gc_dir, "build", "audio", "manifest.json")
    manifest_note = ""
    if os.path.isfile(manifest_path) and os.path.isfile(apk_path):
        try:
            with open(manifest_path, "r", encoding="utf-8") as f:
                m_data = json.load(f)
            expected_paths = {
                f"gcompris/data/voices-ogg/vi/{it['path']}"
                for it in m_data.get("items", [])
                if isinstance(it, dict) and it.get("path")
            }
            if expected_paths:
                with zipfile.ZipFile(apk_path, "r") as zf:
                    for rp in ("assets/share/GCompris/rcc/voices-vi.rcc", "assets/share/GCompris/rcc/core.rcc"):
                        if rp in zf.namelist():
                            rcc = RccV2Reader(zf.read(rp))
                            miss = sorted(p for p in expected_paths if not rcc.has_file(p))
                            del rcc
                            if miss:
                                probs.append(f"{os.path.basename(rp)} missing manifest keys: {miss[:3]}")
                manifest_note = f" + {len(expected_paths)} manifest-to-RCC parity"
        except Exception as exc:
            probs.append(f"manifest parity error: {exc}")
    gc.collect()

    if probs:
        results.append(CheckResult("GC-T3-01", "gcompris", 3, "FAIL", "; ".join(probs)))
    else:
        results.append(
            CheckResult(
                "GC-T3-01",
                "gcompris",
                3,
                "PASS",
                f"GCompris E2E suite {summary_info}{manifest_note}",
            )
        )
    return results


def _check_cross_apk_consistency(
    kids_dir: str,
    tools: ToolPaths,
    gcompris_apk: Optional[str] = None,
) -> CheckResult:
    pkgs: Dict[str, str] = {}
    certs: Dict[str, str] = {}
    problems: List[str] = []

    for apk_key in resolve_apk_keys("all"):
        apk_path = resolve_apk_path(kids_dir, apk_key, gcompris_apk=gcompris_apk)
        if not os.path.isfile(apk_path):
            problems.append(f"missing {os.path.basename(apk_path)}")
            continue
        try:
            badg = parse_aapt2_badging(apk_path, tools)
            pkg = badg.get("package", "")
            tsdk = badg.get("target_sdk_version")
            ncs = badg.get("native_codes", [])
            pkgs[apk_key] = pkg
            if pkg.lower() in EXCLUDED_PACKAGE_IDS:
                problems.append(f"{apk_key} uses excluded package {pkg}")
            if tsdk is None or tsdk < 33:
                problems.append(f"{apk_key} targetSdk={tsdk} < 33")
            if apk_key in ("tux", "candy", "gcompris") and "arm64-v8a" not in ncs:
                problems.append(f"{apk_key} missing arm64-v8a ({ncs})")
        except Exception as exc:
            problems.append(f"{apk_key} badging failed: {exc}")

        ok_off, msg_off = check_offline_and_adfree(apk_path, apk_key, tools)
        if not ok_off:
            problems.append(f"{apk_key} offline/ad-free failed: {msg_off}")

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
            "T3.XAPK.01", "shared", 3, "FAIL", "; ".join(problems[:5])
        )
    return CheckResult(
        "T3.XAPK.01",
        "shared",
        3,
        "PASS",
        f"4 distinct packages {list(pkgs.values())} (offline/ad-free, targetSdk>=33, arm64-v8a) share gcompris_vi cert {EXPECTED_CERT_SHA256[:12]}...",
    )


def run_tier3(
    kids_dir: str,
    apk_filter: str,
    tools: ToolPaths,
    gcompris_apk: Optional[str] = None,
    gcompris_runner: Optional[str] = None,
) -> List[CheckResult]:
    """Execute Tier 3 behavioral & pairwise verification strictly sequentially."""
    results: List[CheckResult] = []
    for apk_key in resolve_apk_keys(apk_filter):
        apk_path = resolve_apk_path(kids_dir, apk_key, gcompris_apk=gcompris_apk)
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
            if not os.path.isfile(apk_path):
                results.append(
                    CheckResult("TUX-T3-EXISTS", "tux", 3, "FAIL", f"Missing APK: {apk_path}")
                )
            else:
                results.extend(_check_tux_tier3(kids_dir, apk_path, tools))
        elif apk_key == "gcompris":
            if not os.path.isfile(apk_path):
                results.append(
                    CheckResult("GC-T3-EXISTS", "gcompris", 3, "FAIL", f"Missing APK: {apk_path}")
                )
            else:
                results.extend(
                    _check_gcompris_tier3(
                        kids_dir,
                        apk_path,
                        gcompris_apk=gcompris_apk,
                        gcompris_runner=gcompris_runner,
                    )
                )
        gc.collect()

    if apk_filter == "all":
        results.append(_check_cross_apk_consistency(kids_dir, tools, gcompris_apk=gcompris_apk))
    return results
