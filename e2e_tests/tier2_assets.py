"""
Tier 2 E2E Checks: Boundary & asset integrity validation across FTM, Tux Paint,
and Candy Memory (audio encoding/decoding, NFC, fonts, MO catalog, datasets).
"""

from __future__ import annotations

import gc
import gettext
import io
import json
import os
import re
import zipfile
from typing import Dict, List, Set

from e2e_tests import (
    APK_FILENAMES,
    CANDY_BASELINE_SOUNDS,
    FTM_REQUIRED_OTHER_AUDIOS,
)
from e2e_tests.common import (
    CheckResult,
    ToolPaths,
    discover_ftm_web_root,
    is_nfc,
    iter_json_strings,
    resolve_apk_keys,
    sha256_bytes,
    verify_font_vn_coverage,
    verify_mp3_bytes,
    verify_ogg_bytes,
)

_PRINTF_RE = re.compile(
    r"%(?:(\d+)\$)?[-+ #0]*(?:\d+|\*)?(?:\.(?:\d+|\*))?(?:hh|h|l|ll|j|z|t|L)?([diuoxXfFeEgGaAcspn%])"
)


def _extract_printf_specs(text: str) -> List[tuple]:
    """Return list of (positional_index_or_None, conv_char) ignoring '%%'."""
    specs = []
    for m in _PRINTF_RE.finditer(text):
        pos_str, conv = m.group(1), m.group(2)
        if conv == "%":
            continue
        specs.append((int(pos_str) if pos_str else None, conv))
    return specs


def _printf_compatible(src: str, dst: str) -> bool:
    s_specs = _extract_printf_specs(src)
    d_specs = _extract_printf_specs(dst)
    if not s_specs:
        return len(d_specs) == 0
    if not d_specs:
        # Allowing fewer trailing specs (e.g. upstream Tux Paint export message omitting %s)
        return True
    if len(d_specs) > len(s_specs):
        return False
    for idx, (d_pos, d_conv) in enumerate(d_specs):
        if d_pos is not None:
            if d_pos < 1 or d_pos > len(s_specs):
                return False
            if s_specs[d_pos - 1][1] != d_conv:
                return False
        else:
            if s_specs[idx][1] != d_conv:
                return False
    return True


def _collect_ftm_audio_refs(data: dict) -> List[str]:
    refs: List[str] = []
    fb = data.get("FeedbackAudios", [])
    if isinstance(fb, list):
        refs.extend(str(x) for x in fb)
    elif isinstance(fb, dict):
        refs.extend(str(x) for x in fb.values())

    oa = data.get("OtherAudios", {})
    if isinstance(oa, dict):
        refs.extend(str(x) for x in oa.values())

    for lvl in data.get("Levels", []):
        for puz in lvl.get("Puzzles", []):
            prompt = puz.get("prompt", {})
            if isinstance(prompt, dict) and "PromptAudio" in prompt:
                refs.append(str(prompt["PromptAudio"]))
    return refs


def _check_ftm_tier2(apk_path: str, tools: ToolPaths) -> List[CheckResult]:
    results: List[CheckResult] = []
    try:
        with zipfile.ZipFile(apk_path, "r") as zf:
            web_root, json_entry = discover_ftm_web_root(zf)
            raw_json = zf.read(json_entry)
            data = json.loads(raw_json.decode("utf-8"))
            del raw_json

            # T2.FTM.01: Zero remote URLs in JSON + >= 96 local MP3 refs resolving in APK
            http_hits = [
                f"{p}={v[:80]}"
                for p, v in iter_json_strings(data)
                if "http://" in v.lower() or "https://" in v.lower()
            ]
            audio_refs = _collect_ftm_audio_refs(data)
            unique_refs = sorted(set(audio_refs))
            names = set(zf.namelist())
            bad_format = [
                r for r in unique_refs if not re.fullmatch(r"\./lang/vietnamese/audios/[^/]+\.mp3", r)
            ]
            missing_entries = []
            resolved_entries: List[str] = []
            for r in unique_refs:
                rel = r[2:] if r.startswith("./") else r
                entry = web_root + rel
                if entry not in names:
                    missing_entries.append(entry)
                else:
                    resolved_entries.append(entry)

            other_basenames = {os.path.basename(e) for e in resolved_entries}
            missing_other = [m for m in FTM_REQUIRED_OTHER_AUDIOS if m not in other_basenames]

            probs1 = []
            if http_hits:
                probs1.append(f"remote URLs in JSON: {http_hits[:3]}")
            if len(unique_refs) < 96:
                probs1.append(f"unique audio refs {len(unique_refs)} < 96")
            if bad_format:
                probs1.append(f"unexpected audio path format: {bad_format[:3]}")
            if missing_entries:
                probs1.append(f"missing MP3s in APK: {missing_entries[:5]}")
            if missing_other:
                probs1.append(f"missing OtherAudios: {missing_other}")

            if probs1:
                results.append(CheckResult("T2.FTM.01", "ftm", 2, "FAIL", "; ".join(probs1)))
            else:
                results.append(
                    CheckResult(
                        "T2.FTM.01",
                        "ftm",
                        2,
                        "PASS",
                        f"0 remote URLs, {len(unique_refs)} unique local MP3s ({len(audio_refs)} refs) resolved under {web_root!r}",
                    )
                )

            # T2.FTM.02: MP3 decode check + unique SHA-256 hashes (3 OtherAudios distinct)
            mp3_failures: List[str] = []
            hashes: Dict[str, List[str]] = {}
            other_hashes: Dict[str, str] = {}
            for entry in resolved_entries:
                mp3_bytes = zf.read(entry)
                ok, reason, _meta = verify_mp3_bytes(
                    mp3_bytes,
                    tools,
                    expected_sr=44100,
                    expected_ch=1,
                    min_bytes=1024,
                    min_bitrate=48000,
                    min_dur=0.1,
                    max_dur=15.0,
                    run_ffmpeg=True,
                )
                h = sha256_bytes(mp3_bytes)
                del mp3_bytes
                bn = os.path.basename(entry)
                hashes.setdefault(h, []).append(bn)
                if bn in FTM_REQUIRED_OTHER_AUDIOS:
                    other_hashes[bn] = h
                if not ok:
                    mp3_failures.append(f"{bn}: {reason}")
            gc.collect()

            dup_groups = [v for v in hashes.values() if len(v) > 1]
            probs2 = []
            if mp3_failures:
                probs2.append(f"{len(mp3_failures)} MP3 decode error(s): {mp3_failures[:3]}")
            if len(set(other_hashes.values())) != len(FTM_REQUIRED_OTHER_AUDIOS):
                probs2.append(f"OtherAudios do not have 3 distinct hashes: {other_hashes}")
            if dup_groups:
                probs2.append(f"duplicate MP3 SHA-256 groups: {dup_groups[:3]}")

            if probs2:
                results.append(CheckResult("T2.FTM.02", "ftm", 2, "FAIL", "; ".join(probs2)))
            else:
                results.append(
                    CheckResult(
                        "T2.FTM.02",
                        "ftm",
                        2,
                        "PASS",
                        f"{len(resolved_entries)} MP3s decoded cleanly (44100Hz mono) with {len(hashes)} unique hashes",
                    )
                )

            # T2.FTM.03: FeedbackTexts capitalization, Level 0 Seg 0/1/3 StoneText, NFC
            probs3: List[str] = []
            fb_texts = data.get("FeedbackTexts", [])
            if not isinstance(fb_texts, list) or not fb_texts:
                probs3.append("FeedbackTexts missing or empty")
            else:
                bad_fb = [
                    t
                    for t in fb_texts
                    if not (
                        isinstance(t, str)
                        and len(t.strip()) > 0
                        and t == t.strip()
                        and not t[0].islower()
                    )
                ]
                if bad_fb:
                    probs3.append(f"invalid/lowercase FeedbackTexts: {bad_fb}")

            levels = data.get("Levels", [])
            if not levels:
                probs3.append("Levels empty")
            else:
                l0_puzzles = levels[0].get("Puzzles", [])
                if len(l0_puzzles) < 4:
                    probs3.append(f"Levels[0].Puzzles has {len(l0_puzzles)} segments (<4)")
                for seg_idx, puz in enumerate(l0_puzzles):
                    t_raw = puz.get("targetstones", [])
                    f_raw = puz.get("foilstones", [])
                    if not t_raw or not f_raw:
                        probs3.append(f"L0 seg {seg_idx} empty target/foil")
                        continue
                    if not all(isinstance(x, dict) and "StoneText" in x for x in t_raw + f_raw):
                        probs3.append(f"L0 seg {seg_idx} missing StoneText schema")
                        continue
                    t_texts = [x["StoneText"] for x in t_raw]
                    f_texts = [x["StoneText"] for x in f_raw]
                    if len(f_texts) != len(set(f_texts)):
                        probs3.append(f"L0 seg {seg_idx} duplicate foilstones: {f_texts}")
                    overlap = set(t_texts) & set(f_texts)
                    if overlap:
                        probs3.append(f"L0 seg {seg_idx} target in foil: {sorted(overlap)}")
                    if len(set(t_texts) | set(f_texts)) > 8:
                        probs3.append(f"L0 seg {seg_idx} stone count > 8")

                for l_idx, lvl in enumerate(levels):
                    for p_idx, puz in enumerate(lvl.get("Puzzles", [])):
                        if not puz.get("targetstones") or not puz.get("foilstones"):
                            probs3.append(f"L{l_idx} P{p_idx} empty stones")
                            break

            nfd_json = [f"{p}={v!r}" for p, v in iter_json_strings(data) if not is_nfc(v)]
            nfd_entries = [e for e in resolved_entries if not is_nfc(e)]
            if nfd_json:
                probs3.append(f"NFD strings in JSON: {nfd_json[:3]}")
            if nfd_entries:
                probs3.append(f"NFD MP3 zip entries: {nfd_entries[:3]}")

            if probs3:
                results.append(CheckResult("T2.FTM.03", "ftm", 2, "FAIL", "; ".join(probs3)))
            else:
                results.append(
                    CheckResult(
                        "T2.FTM.03",
                        "ftm",
                        2,
                        "PASS",
                        f"FeedbackTexts capitalized, {len(levels)} levels valid, L0 segments disjoint/unique, 100% NFC",
                    )
                )

            # T2.FTM.04: NotoSans-Regular.ttf Vietnamese glyph coverage
            font_entry = web_root + "assets/fonts/NotoSans-Regular.ttf"
            if font_entry not in names:
                results.append(
                    CheckResult("T2.FTM.04", "ftm", 2, "FAIL", f"Missing {font_entry}")
                )
            else:
                font_bytes = zf.read(font_entry)
                ok_font, missing_chars = verify_font_vn_coverage(font_bytes)
                del font_bytes
                results.append(
                    CheckResult(
                        "T2.FTM.04",
                        "ftm",
                        2,
                        "PASS" if ok_font else "FAIL",
                        "NotoSans-Regular.ttf covers all 146 VN chars"
                        if ok_font
                        else f"NotoSans-Regular.ttf missing {len(missing_chars)} VN chars: {missing_chars[:10]}",
                    )
                )
    except Exception as exc:
        results.append(CheckResult("T2.FTM.ERR", "ftm", 2, "FAIL", f"FTM Tier 2 error: {exc}"))
    gc.collect()
    return results


def _check_tux_tier2(apk_path: str, tools: ToolPaths) -> List[CheckResult]:
    results: List[CheckResult] = []
    try:
        with zipfile.ZipFile(apk_path, "r") as zf:
            infolist = zf.infolist()
            info_map = {i.filename: i for i in infolist}
            names = set(info_map.keys())

            # T2.TUX.01: tuxpaint.cfg lang=vietnamese (no conflicting override) & nolockfile=yes
            cfg_entry = "assets/etc/tuxpaint.cfg"
            if cfg_entry not in names:
                results.append(CheckResult("T2.TUX.01", "tux", 2, "FAIL", f"Missing {cfg_entry}"))
            else:
                cfg_lines = [
                    ln.strip()
                    for ln in zf.read(cfg_entry).decode("utf-8", errors="replace").splitlines()
                    if ln.strip() and not ln.strip().startswith("#")
                ]
                langs = [ln for ln in cfg_lines if ln.startswith("lang=")]
                nolock = [ln for ln in cfg_lines if ln == "nolockfile=yes"]
                if langs != ["lang=vietnamese"] or not nolock:
                    results.append(
                        CheckResult(
                            "T2.TUX.01",
                            "tux",
                            2,
                            "FAIL",
                            f"Invalid tuxpaint.cfg: langs={langs}, nolock={nolock}",
                        )
                    )
                else:
                    results.append(
                        CheckResult(
                            "T2.TUX.01",
                            "tux",
                            2,
                            "PASS",
                            "tuxpaint.cfg has single active lang=vietnamese and nolockfile=yes",
                        )
                    )

            # T2.TUX.02: tuxpaint.mo headers, >=488 entries, NFC, child-friendly terms, safe printf
            mo_entry = "assets/locale/vi/LC_MESSAGES/tuxpaint.mo"
            if mo_entry not in names:
                results.append(CheckResult("T2.TUX.02", "tux", 2, "FAIL", f"Missing {mo_entry}"))
            else:
                mo_bytes = zf.read(mo_entry)
                tr = gettext.GNUTranslations(io.BytesIO(mo_bytes))
                del mo_bytes
                cat = tr._catalog
                header = cat.get("", "")
                probs_mo: List[str] = []
                if len(cat) < 488:
                    probs_mo.append(f"catalog entries {len(cat)} < 488")
                if "Language: vi" not in header:
                    probs_mo.append("MO header missing 'Language: vi'")
                if "charset=UTF-8" not in header and "charset=utf-8" not in header:
                    probs_mo.append("MO header missing 'charset=UTF-8'")

                stale_checks = {
                    "Paint": "Sơn",
                    "Stamp": "Dấu",
                    "About Tux Paint": "Về Tux Sơn",
                    "3D Glasses": "Gạch thu\u0309y tinh",
                }
                for src, bad_val in stale_checks.items():
                    got = cat.get(src)
                    if got is None or got == bad_val or got == "Gạch thủy tinh":
                        if src == "3D Glasses" and got in ("Gạch thu\u0309y tinh", "Gạch thủy tinh"):
                            probs_mo.append(f"{src!r} still untranslated/wrong: {got!r}")
                        elif got is None or got == bad_val:
                            probs_mo.append(f"{src!r} still {got!r}")

                empty_keys = []
                nfd_vals = []
                bad_printf = []
                for k, v in cat.items():
                    if k == "":
                        continue
                    src = k[0] if isinstance(k, tuple) else str(k)
                    if not v:
                        empty_keys.append(src)
                        continue
                    if not is_nfc(v):
                        nfd_vals.append(f"{src!r}->{v!r}")
                    if not _printf_compatible(src, v):
                        bad_printf.append(f"{src!r}->{v!r}")

                if empty_keys:
                    probs_mo.append(f"{len(empty_keys)} empty MO translations: {empty_keys[:3]}")
                if nfd_vals:
                    probs_mo.append(f"{len(nfd_vals)} NFD MO translations: {nfd_vals[:3]}")
                if bad_printf:
                    probs_mo.append(f"{len(bad_printf)} unsafe printf specs: {bad_printf[:3]}")

                if probs_mo:
                    results.append(CheckResult("T2.TUX.02", "tux", 2, "FAIL", "; ".join(probs_mo)))
                else:
                    results.append(
                        CheckResult(
                            "T2.TUX.02",
                            "tux",
                            2,
                            "PASS",
                            f"tuxpaint.mo ({len(cat)} entries) valid Language:vi, UTF-8, NFC, child-friendly, safe printf",
                        )
                    )

            # T2.TUX.03: default_font.ttf & locale/vi.ttf VN coverage
            font_probs: List[str] = []
            for fp in ("assets/data/fonts/default_font.ttf", "assets/data/fonts/locale/vi.ttf"):
                if fp not in names:
                    font_probs.append(f"missing {fp}")
                else:
                    fb = zf.read(fp)
                    ok_f, miss_f = verify_font_vn_coverage(fb)
                    del fb
                    if not ok_f:
                        font_probs.append(f"{fp} missing {len(miss_f)} VN chars: {miss_f[:8]}")
            if font_probs:
                results.append(CheckResult("T2.TUX.03", "tux", 2, "FAIL", "; ".join(font_probs)))
            else:
                results.append(
                    CheckResult(
                        "T2.TUX.03",
                        "tux",
                        2,
                        "PASS",
                        "default_font.ttf and locale/vi.ttf cover all 146 VN chars",
                    )
                )

            # T2.TUX.04: Zero foreign _desc_<lang>.ogg, _desc_vi.ogg parity & NFC .txt
            stamp_entries = [n for n in names if n.startswith("assets/stamps/")]
            foreign_oggs = []
            vi_oggs = []
            txt_entries = []
            for n in stamp_entries:
                m = re.search(r"_desc(?:_([a-zA-Z0-9_@-]+))?\.ogg$", n)
                if m:
                    lang_tag = m.group(1)
                    if (lang_tag or "").lower() != "vi" or lang_tag != "vi":
                        foreign_oggs.append(n)
                    else:
                        vi_oggs.append(n)
                elif n.endswith(".txt"):
                    txt_entries.append(n)

            missing_pairs = []
            for ogg in vi_oggs:
                base = ogg[: -len("_desc_vi.ogg")]
                if (base + ".png") not in names or (base + ".txt") not in names:
                    missing_pairs.append(ogg)

            txt_probs = []
            for tpath in txt_entries:
                try:
                    content = zf.read(tpath).decode("utf-8")
                except UnicodeDecodeError as exc:
                    txt_probs.append(f"{tpath} invalid UTF-8: {exc}")
                    continue
                for line in content.splitlines():
                    if line.startswith("vi.utf8="):
                        val = line[len("vi.utf8=") :]
                        if not val.strip():
                            txt_probs.append(f"{tpath} empty vi.utf8=")
                        elif not is_nfc(val):
                            txt_probs.append(f"{tpath} NFD vi.utf8={val!r}")
                        elif "Con gá." in val:
                            txt_probs.append(f"{tpath} contains typo 'Con gá.'")

            probs4: List[str] = []
            if foreign_oggs:
                probs4.append(f"{len(foreign_oggs)} foreign/English _desc*.ogg remain: {foreign_oggs[:3]}")
            if not vi_oggs:
                probs4.append("0 *_desc_vi.ogg found")
            if missing_pairs:
                probs4.append(f"{len(missing_pairs)} _desc_vi.ogg lack .png/.txt: {missing_pairs[:3]}")
            if txt_probs:
                probs4.append("; ".join(txt_probs[:3]))

            if probs4:
                results.append(CheckResult("T2.TUX.04", "tux", 2, "FAIL", "; ".join(probs4)))
            else:
                results.append(
                    CheckResult(
                        "T2.TUX.04",
                        "tux",
                        2,
                        "PASS",
                        f"0 foreign _desc_*.ogg, {len(vi_oggs)} *_desc_vi.ogg paired, {len(txt_entries)} .txt NFC clean",
                    )
                )

            # T2.TUX.05: ZIP_STORED resources.arsc + _desc_vi.ogg & Ogg Vorbis decode
            probs5: List[str] = []
            if "resources.arsc" in info_map and info_map["resources.arsc"].compress_type != zipfile.ZIP_STORED:
                probs5.append("resources.arsc is not ZIP_STORED")
            if not vi_oggs:
                probs5.append("no *_desc_vi.ogg to decode")
            else:
                for ogg in sorted(vi_oggs):
                    if info_map[ogg].compress_type != zipfile.ZIP_STORED:
                        probs5.append(f"{ogg} is not ZIP_STORED (compress_type={info_map[ogg].compress_type})")
                        break
                    ob = zf.read(ogg)
                    ok_o, reason_o, _m = verify_ogg_bytes(
                        ob,
                        tools,
                        expected_sr=44100,
                        expected_ch=1,
                        min_bytes=1024,
                        min_dur=0.2,
                        max_dur=20.0,
                        run_ffmpeg=True,
                    )
                    del ob
                    if not ok_o:
                        probs5.append(f"{ogg}: {reason_o}")
                        break
            gc.collect()
            if probs5:
                results.append(CheckResult("T2.TUX.05", "tux", 2, "FAIL", "; ".join(probs5)))
            else:
                results.append(
                    CheckResult(
                        "T2.TUX.05",
                        "tux",
                        2,
                        "PASS",
                        f"All {len(vi_oggs)} *_desc_vi.ogg are ZIP_STORED, 44100Hz mono, ffmpeg-verified",
                    )
                )
    except Exception as exc:
        results.append(CheckResult("T2.TUX.ERR", "tux", 2, "FAIL", f"Tux Tier 2 error: {exc}"))
    gc.collect()
    return results


def _check_candy_tier2(apk_path: str, tools: ToolPaths) -> List[CheckResult]:
    results: List[CheckResult] = []
    try:
        with zipfile.ZipFile(apk_path, "r") as zf:
            names = set(zf.namelist())

            # CM-T2-01: Roboto-Regular.ttf Vietnamese coverage
            font_entry = "assets/fonts/Roboto-Regular.ttf"
            if font_entry not in names:
                results.append(
                    CheckResult("CM-T2-01", "candy", 2, "FAIL", f"Missing {font_entry}")
                )
            else:
                fb = zf.read(font_entry)
                ok_f, miss_f = verify_font_vn_coverage(fb)
                del fb
                results.append(
                    CheckResult(
                        "CM-T2-01",
                        "candy",
                        2,
                        "PASS" if ok_f else "FAIL",
                        "Roboto-Regular.ttf covers all 146 VN chars"
                        if ok_f
                        else f"Roboto-Regular.ttf missing {len(miss_f)} VN chars: {miss_f[:10]}",
                    )
                )

            # CM-T2-02: All 15 baseline + >=1 new Vietnamese guidance .ogg decoded cleanly
            sound_entries = sorted(
                n for n in names if re.fullmatch(r"assets/sound/[^/]+\.ogg", n)
            )
            basenames = {os.path.basename(n) for n in sound_entries}
            missing_base = [s for s in CANDY_BASELINE_SOUNDS if s not in basenames]
            guidance = sorted(basenames - set(CANDY_BASELINE_SOUNDS))

            ogg_probs: List[str] = []
            guidance_hashes: Dict[str, str] = {}
            if missing_base:
                ogg_probs.append(f"missing baseline sounds: {missing_base}")
            if not guidance:
                ogg_probs.append("0 new Vietnamese guidance .ogg files in assets/sound/")

            for entry in sound_entries:
                ob = zf.read(entry)
                ok_o, reason_o, _m = verify_ogg_bytes(
                    ob,
                    tools,
                    expected_sr=44100,
                    expected_ch=1,
                    min_bytes=1024,
                    min_dur=0.1,
                    max_dur=20.0,
                    run_ffmpeg=True,
                )
                bn = os.path.basename(entry)
                if bn in guidance:
                    guidance_hashes[bn] = sha256_bytes(ob)
                del ob
                if not ok_o:
                    ogg_probs.append(f"{bn}: {reason_o}")
            gc.collect()

            if len(guidance) > 1 and len(set(guidance_hashes.values())) < len(guidance):
                ogg_probs.append("duplicate SHA-256 across guidance .ogg files")

            if ogg_probs:
                results.append(
                    CheckResult("CM-T2-02", "candy", 2, "FAIL", "; ".join(ogg_probs[:4]))
                )
            else:
                results.append(
                    CheckResult(
                        "CM-T2-02",
                        "candy",
                        2,
                        "PASS",
                        f"All {len(sound_entries)} .ogg files (15 baseline + {len(guidance)} guidance: {guidance}) valid 44100Hz mono",
                    )
                )
    except Exception as exc:
        results.append(CheckResult("CM-T2-ERR", "candy", 2, "FAIL", f"Candy Tier 2 error: {exc}"))
    gc.collect()
    return results


def run_tier2(kids_dir: str, apk_filter: str, tools: ToolPaths) -> List[CheckResult]:
    """Execute Tier 2 asset & boundary checks strictly sequentially."""
    results: List[CheckResult] = []
    for apk_key in resolve_apk_keys(apk_filter):
        apk_path = os.path.join(kids_dir, APK_FILENAMES[apk_key])
        if not os.path.isfile(apk_path):
            results.append(
                CheckResult(
                    f"T2.{apk_key.upper()}.EXISTS",
                    apk_key,
                    2,
                    "FAIL",
                    f"Missing APK for Tier 2: {apk_path}",
                )
            )
            continue
        if apk_key == "ftm":
            results.extend(_check_ftm_tier2(apk_path, tools))
        elif apk_key == "tux":
            results.extend(_check_tux_tier2(apk_path, tools))
        elif apk_key == "candy":
            results.extend(_check_candy_tier2(apk_path, tools))
        gc.collect()
    return results
