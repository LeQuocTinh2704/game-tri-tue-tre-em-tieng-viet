"""
Tier 2 E2E Checks: Boundary & asset integrity validation across FTM, Tux Paint,
Candy Memory, and GCompris (audio encoding/decoding, NFC, fonts, MO catalog,
brushes, resources.arsc, VieNeu-TTS provenance, and Edge-TTS baseline SHA-256 diff).
"""

from __future__ import annotations

import gc
import gettext
import io
import json
import os
import re
import zipfile
from typing import Any, Dict, List, Optional, Tuple

from e2e_tests import (
    APK_FILENAMES,
    CANDY_BASELINE_SOUNDS,
    CANDY_SFX_SOUNDS,
    CANDY_SPOKEN_SOUNDS,
    DEFAULT_BASELINE_SNAPSHOT,
    FTM_EXPECTED_MP3_COUNT,
    FTM_REQUIRED_OTHER_AUDIOS,
    GCOMPRIS_EXPECTED_OGG_COUNT,
    TUX_ALLOWLIST_MO_MSGIDS,
    TUX_CONFIG_ONLY_ARSC_STRINGS,
    TUX_EXPECTED_BRUSH_TXTS,
    TUX_EXPECTED_DIGIT_OGGS,
    TUX_EXPECTED_SFX_OGGS,
    TUX_EXPECTED_STAMP_DESCS,
    TUX_EXPECTED_UI_VOICES,
    TUX_NON_TRANSLATABLE_ARSC_STRINGS,
    TUX_STALE_BRUSH_TERMS,
    VIENEU_VOICE_ID,
)
from e2e_tests.common import (
    CheckResult,
    RccV2Reader,
    ToolPaths,
    discover_ftm_web_root,
    is_nfc,
    iter_json_strings,
    load_baseline_snapshot,
    parse_aapt2_string_resources,
    resolve_apk_keys,
    resolve_apk_path,
    resolve_gcompris_dir,
    sha256_bytes,
    sha256_file_streaming,
    verify_font_vn_coverage,
    verify_mp3_bytes,
    verify_ogg_bytes,
    verify_provenance_manifest,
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
    if len(d_specs) != len(s_specs):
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


def _verify_ogg_cached(
    data: bytes,
    tools: ToolPaths,
    pcm_cache: Dict[str, Tuple[bool, str, Dict[str, Any]]],
    expected_sr: int = 44100,
    expected_ch: int = 1,
    min_bytes: int = 1024,
    min_dur: float = 0.1,
    max_dur: float = 20.0,
) -> Tuple[bool, str, Dict[str, Any]]:
    digest = sha256_bytes(data)
    cached = pcm_cache.get(digest)
    if cached is not None:
        return cached
    res = verify_ogg_bytes(
        data,
        tools,
        expected_sr=expected_sr,
        expected_ch=expected_ch,
        min_bytes=min_bytes,
        min_dur=min_dur,
        max_dur=max_dur,
        run_ffmpeg=True,
    )
    pcm_cache[digest] = res
    return res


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


def _check_ftm_tier2(
    kids_dir: str,
    apk_path: str,
    tools: ToolPaths,
    snapshot: Optional[Dict[str, Any]] = None,
) -> List[CheckResult]:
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

            # T2.FTM.05: 103/103 studio MP3s match baseline SHA-256 on disk & in APK
            if snapshot is None:
                results.append(
                    CheckResult("T2.FTM.05", "ftm", 2, "FAIL", "Baseline SHA-256 snapshot unavailable")
                )
            else:
                expected_mp3s: Dict[str, Any] = snapshot.get("ftm_vi_mp3", {})
                audio_prefix = web_root + "lang/vietnamese/audios/"
                apk_mp3s = {
                    os.path.basename(n): n
                    for n in names
                    if n.startswith(audio_prefix) and n.endswith(".mp3")
                }
                probs5: List[str] = []
                for fn, meta in expected_mp3s.items():
                    exp_h = meta["sha256"] if isinstance(meta, dict) else str(meta)
                    if fn not in apk_mp3s:
                        probs5.append(f"apk missing:{fn}")
                    else:
                        h = sha256_bytes(zf.read(apk_mp3s[fn]))
                        if h != exp_h:
                            probs5.append(f"apk changed:{fn}")
                extra_apk = sorted(set(apk_mp3s.keys()) - set(expected_mp3s.keys()))
                if extra_apk:
                    probs5.append(f"apk extra:{extra_apk[:3]}")

                disk_dir = os.path.join(
                    kids_dir, "feed_the_monster", "FeedTheMonsterJS", "lang", "vietnamese", "audios"
                )
                disk_checked = 0
                if os.path.isdir(disk_dir):
                    disk_files = {
                        fn: os.path.join(disk_dir, fn)
                        for fn in os.listdir(disk_dir)
                        if fn.endswith(".mp3")
                    }
                    for fn, meta in expected_mp3s.items():
                        exp_h = meta["sha256"] if isinstance(meta, dict) else str(meta)
                        if fn not in disk_files:
                            probs5.append(f"disk missing:{fn}")
                        else:
                            h = sha256_file_streaming(disk_files[fn])
                            disk_checked += 1
                            if h != exp_h:
                                probs5.append(f"disk changed:{fn}")
                    extra_disk = sorted(set(disk_files.keys()) - set(expected_mp3s.keys()))
                    if extra_disk:
                        probs5.append(f"disk extra:{extra_disk[:3]}")

                if len(expected_mp3s) == FTM_EXPECTED_MP3_COUNT and len(apk_mp3s) != FTM_EXPECTED_MP3_COUNT:
                    probs5.append(f"APK MP3 count {len(apk_mp3s)} != {FTM_EXPECTED_MP3_COUNT}")

                if probs5:
                    results.append(CheckResult("T2.FTM.05", "ftm", 2, "FAIL", "; ".join(probs5[:5])))
                else:
                    disk_note = f" + {disk_checked} on-disk MP3s" if disk_checked else ""
                    results.append(
                        CheckResult(
                            "T2.FTM.05",
                            "ftm",
                            2,
                            "PASS",
                            f"{len(apk_mp3s)}/{len(expected_mp3s)} APK MP3s{disk_note} match baseline SHA-256 100%",
                        )
                    )
    except Exception as exc:
        results.append(CheckResult("T2.FTM.ERR", "ftm", 2, "FAIL", f"FTM Tier 2 error: {exc}"))
    gc.collect()
    return results


def _check_tux_tier2(
    apk_path: str,
    tools: ToolPaths,
    snapshot: Optional[Dict[str, Any]] = None,
) -> List[CheckResult]:
    results: List[CheckResult] = []
    pcm_cache: Dict[str, Tuple[bool, str, Dict[str, Any]]] = {}
    try:
        with zipfile.ZipFile(apk_path, "r") as zf:
            infolist = zf.infolist()
            info_map = {i.filename: i for i in infolist}
            names = set(info_map.keys())

            # T2.TUX.01: tuxpaint.cfg lang=vietnamese, nolockfile=yes, sound=yes, stamps=yes, buttonsize not <= 48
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
                sound_no = [ln for ln in cfg_lines if ln == "sound=no"]
                btn_small = []
                for ln in cfg_lines:
                    if ln.startswith("buttonsize="):
                        val = ln.split("=", 1)[1].strip()
                        if val.isdigit() and int(val) <= 48:
                            btn_small.append(ln)
                probs1: List[str] = []
                if langs != ["lang=vietnamese"]:
                    probs1.append(f"langs={langs}")
                if not nolock:
                    probs1.append("missing nolockfile=yes")
                if sound_no:
                    probs1.append("sound=no disables voice playback")
                if btn_small:
                    probs1.append(f"buttonsize forced small: {btn_small}")
                if probs1:
                    results.append(
                        CheckResult("T2.TUX.01", "tux", 2, "FAIL", f"Invalid tuxpaint.cfg: {'; '.join(probs1)}")
                    )
                else:
                    results.append(
                        CheckResult(
                            "T2.TUX.01",
                            "tux",
                            2,
                            "PASS",
                            "tuxpaint.cfg has single active lang=vietnamese, nolockfile=yes, sound enabled, buttonsize not <=48",
                        )
                    )

            # T2.TUX.02: tuxpaint.mo headers, >=488 entries, NFC, child-friendly, strict printf, 0 k==v outside allowlist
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
                untranslated_eq = []
                for k, v in cat.items():
                    if k == "":
                        continue
                    src = k[0] if isinstance(k, tuple) else str(k)
                    if not v:
                        empty_keys.append(src)
                        continue
                    if v == src and src not in TUX_ALLOWLIST_MO_MSGIDS:
                        untranslated_eq.append(src)
                    if not is_nfc(v):
                        nfd_vals.append(f"{src!r}->{v!r}")
                    if not _printf_compatible(src, v):
                        bad_printf.append(f"{src!r}->{v!r}")

                if empty_keys:
                    probs_mo.append(f"{len(empty_keys)} empty MO translations: {empty_keys[:3]}")
                if untranslated_eq:
                    probs_mo.append(f"{len(untranslated_eq)} untranslated k==v outside allowlist: {untranslated_eq[:4]}")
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
                            f"tuxpaint.mo ({len(cat)} entries) valid Language:vi, UTF-8, NFC, strict printf, 0 untranslated k==v",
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

            # T2.TUX.04: Zero foreign _desc_<lang>.ogg, 951 _desc_vi.ogg + 10 027_0..9_vi.ogg = 961, NFC .txt
            stamp_entries = [n for n in names if n.startswith("assets/stamps/")]
            foreign_oggs = []
            vi_oggs = []
            digit_oggs = []
            txt_entries = []
            for n in stamp_entries:
                m = re.search(r"_desc(?:_([a-zA-Z0-9_@-]+))?\.ogg$", n)
                if m:
                    lang_tag = m.group(1)
                    if (lang_tag or "").lower() != "vi" or lang_tag != "vi":
                        foreign_oggs.append(n)
                    else:
                        vi_oggs.append(n)
                elif re.fullmatch(r"assets/stamps/symbols/027_\d_vi\.ogg", n):
                    digit_oggs.append(n)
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
            if len(vi_oggs) != TUX_EXPECTED_STAMP_DESCS:
                probs4.append(f"*_desc_vi.ogg count {len(vi_oggs)} != {TUX_EXPECTED_STAMP_DESCS}")
            if len(digit_oggs) != TUX_EXPECTED_DIGIT_OGGS:
                probs4.append(f"027_0..9_vi.ogg count {len(digit_oggs)} != {TUX_EXPECTED_DIGIT_OGGS}")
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
                        f"0 foreign _desc_*.ogg, {len(vi_oggs)} *_desc_vi.ogg + {len(digit_oggs)} digit voices = 961 paired, {len(txt_entries)} .txt NFC clean",
                    )
                )

            # T2.TUX.05: ZIP_STORED resources.arsc + 961 stamp/digit OGGs Vorbis decode
            probs5: List[str] = []
            if "resources.arsc" in info_map and info_map["resources.arsc"].compress_type != zipfile.ZIP_STORED:
                probs5.append("resources.arsc is not ZIP_STORED")
            all_stamp_voices = sorted(vi_oggs + digit_oggs)
            if not all_stamp_voices:
                probs5.append("no stamp/digit .ogg to decode")
            else:
                for ogg in all_stamp_voices:
                    if info_map[ogg].compress_type != zipfile.ZIP_STORED:
                        probs5.append(f"{ogg} is not ZIP_STORED (compress_type={info_map[ogg].compress_type})")
                        break
                    ob = zf.read(ogg)
                    ok_o, reason_o, _m = _verify_ogg_cached(
                        ob,
                        tools,
                        pcm_cache,
                        expected_sr=44100,
                        expected_ch=1,
                        min_bytes=1024,
                        min_dur=0.2,
                        max_dur=20.0,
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
                        f"All {len(all_stamp_voices)} stamp/digit .ogg are ZIP_STORED, 44100Hz mono, ffmpeg-verified",
                    )
                )

            # T2.TUX.06: 21/21 brushes/*.txt NFC vi.utf8= (no stale terms) + non-ABC resources.arsc (vi)
            brush_txts = sorted(
                n for n in names if n.startswith("assets/data/brushes/") and n.endswith(".txt")
            )
            probs6: List[str] = []
            if len(brush_txts) < TUX_EXPECTED_BRUSH_TXTS:
                probs6.append(f"brushes/*.txt count {len(brush_txts)} < {TUX_EXPECTED_BRUSH_TXTS}")
            for bt in brush_txts:
                bn = os.path.basename(bt)
                try:
                    txt_b = zf.read(bt).decode("utf-8")
                except UnicodeDecodeError as exc:
                    probs6.append(f"{bn} invalid UTF-8: {exc}")
                    continue
                vi_lines = [ln[len("vi.utf8=") :] for ln in txt_b.splitlines() if ln.startswith("vi.utf8=")]
                if not vi_lines or not vi_lines[0].strip():
                    probs6.append(f"{bn} missing/empty vi.utf8=")
                    continue
                val = vi_lines[0]
                if not is_nfc(val):
                    probs6.append(f"{bn} NFD vi.utf8={val!r}")
                val_low = val.lower()
                for stale in TUX_STALE_BRUSH_TERMS:
                    if stale in val_low:
                        probs6.append(f"{bn} contains stale term '{stale}'")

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
                    probs6.append("resources.arsc contains 0 active runtime Tux Paint strings")
                else:
                    missing_vi = []
                    nfd_vi = []
                    for k, cfg_map in active_runtime.items():
                        if "vi" not in cfg_map or not cfg_map["vi"].strip():
                            missing_vi.append(k)
                        elif not is_nfc(cfg_map["vi"]):
                            nfd_vi.append(k)
                    for k, cfg_map in non_abc.items():
                        if k == "string/app_name":
                            vi_val = cfg_map.get("vi") or cfg_map.get("", "")
                            if not vi_val:
                                missing_vi.append(k)
                        elif "vi" in cfg_map and cfg_map["vi"].strip() and not is_nfc(cfg_map["vi"]):
                            if k not in nfd_vi:
                                nfd_vi.append(k)
                    if missing_vi:
                        probs6.append(
                            f"resources.arsc missing (vi) on {len(missing_vi)}/{len(active_runtime)} runtime strings: {missing_vi[:4]}"
                        )
                    if nfd_vi:
                        probs6.append(f"resources.arsc NFD (vi) strings: {nfd_vi[:4]}")
            except Exception as exc:
                probs6.append(f"aapt2 dump resources error: {exc}")

            if probs6:
                results.append(CheckResult("T2.TUX.06", "tux", 2, "FAIL", "; ".join(probs6[:5])))
            else:
                results.append(
                    CheckResult(
                        "T2.TUX.06",
                        "tux",
                        2,
                        "PASS",
                        f"{len(brush_txts)} brushes/*.txt NFC clean + all non-ABC resources.arsc strings have (vi)",
                    )
                )

            # T2.TUX.07: assets/data/sounds/vi/**/*.ogg ZIP_STORED, 44100 Hz mono Vorbis, >=1024 B, non-silent
            ui_oggs = sorted(
                n for n in names if n.startswith("assets/data/sounds/vi/") and n.endswith(".ogg")
            )
            probs7: List[str] = []
            if not ui_oggs:
                probs7.append("0 files under assets/data/sounds/vi/")
            else:
                for ogg in ui_oggs:
                    if info_map[ogg].compress_type != zipfile.ZIP_STORED:
                        probs7.append(f"{ogg} is not ZIP_STORED")
                        break
                    ob = zf.read(ogg)
                    ok_o, reason_o, _m = _verify_ogg_cached(
                        ob,
                        tools,
                        pcm_cache,
                        expected_sr=44100,
                        expected_ch=1,
                        min_bytes=1024,
                        min_dur=0.1,
                        max_dur=20.0,
                    )
                    del ob
                    if not ok_o:
                        probs7.append(f"{ogg}: {reason_o}")
                        break
            gc.collect()
            if probs7:
                results.append(CheckResult("T2.TUX.07", "tux", 2, "FAIL", "; ".join(probs7)))
            else:
                results.append(
                    CheckResult(
                        "T2.TUX.07",
                        "tux",
                        2,
                        "PASS",
                        f"All {len(ui_oggs)} assets/data/sounds/vi/*.ogg are ZIP_STORED, 44100Hz mono, ffmpeg-verified",
                    )
                )

            # T2.TUX.08: 961/961 stamp/digit OGGs differ 100% from Edge-TTS baseline; 136/136 stamp SFX match 100%
            if snapshot is None:
                results.append(
                    CheckResult("T2.TUX.08", "tux", 2, "FAIL", "Baseline SHA-256 snapshot unavailable")
                )
            else:
                base_desc: Dict[str, Any] = snapshot.get("tux_desc_vi_ogg", {})
                base_digit: Dict[str, Any] = snapshot.get("tux_digit_vi_ogg", {})
                base_sfx: Dict[str, Any] = snapshot.get("tux_sfx_ogg", {})
                base_spoken_hashes = {
                    (v["sha256"] if isinstance(v, dict) else str(v))
                    for d in (base_desc, base_digit)
                    for v in d.values()
                }
                stale_hits: List[str] = []
                for ogg in all_stamp_voices:
                    h = sha256_bytes(zf.read(ogg))
                    if h in base_spoken_hashes:
                        stale_hits.append(ogg)

                sfx_diffs: List[str] = []
                for sfx_entry, meta in base_sfx.items():
                    exp_h = meta["sha256"] if isinstance(meta, dict) else str(meta)
                    if sfx_entry not in names:
                        sfx_diffs.append(f"missing:{sfx_entry}")
                    else:
                        h = sha256_bytes(zf.read(sfx_entry))
                        if h != exp_h:
                            sfx_diffs.append(f"changed:{sfx_entry}")

                probs8: List[str] = []
                if len(all_stamp_voices) != (TUX_EXPECTED_STAMP_DESCS + TUX_EXPECTED_DIGIT_OGGS):
                    probs8.append(
                        f"stamp+digit count {len(all_stamp_voices)} != {TUX_EXPECTED_STAMP_DESCS + TUX_EXPECTED_DIGIT_OGGS}"
                    )
                if stale_hits:
                    probs8.append(
                        f"{len(stale_hits)}/{len(all_stamp_voices)} Tux voice clips still match Edge-TTS baseline: {stale_hits[:3]}"
                    )
                if len(base_sfx) == TUX_EXPECTED_SFX_OGGS and sfx_diffs:
                    probs8.append(f"Tux stamp SFX mismatch ({len(sfx_diffs)}): {sfx_diffs[:3]}")
                elif sfx_diffs:
                    probs8.append(f"Tux stamp SFX mismatch ({len(sfx_diffs)}): {sfx_diffs[:3]}")

                if probs8:
                    results.append(CheckResult("T2.TUX.08", "tux", 2, "FAIL", "; ".join(probs8)))
                else:
                    results.append(
                        CheckResult(
                            "T2.TUX.08",
                            "tux",
                            2,
                            "PASS",
                            f"{len(all_stamp_voices)}/{len(all_stamp_voices)} Tux stamp/digit OGGs differ 100% from Edge-TTS; {len(base_sfx)}/{len(base_sfx)} stamp SFX immutable",
                        )
                    )
    except Exception as exc:
        results.append(CheckResult("T2.TUX.ERR", "tux", 2, "FAIL", f"Tux Tier 2 error: {exc}"))
    gc.collect()
    return results


def _check_candy_tier2(
    apk_path: str,
    tools: ToolPaths,
    snapshot: Optional[Dict[str, Any]] = None,
) -> List[CheckResult]:
    results: List[CheckResult] = []
    pcm_cache: Dict[str, Tuple[bool, str, Dict[str, Any]]] = {}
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
            all_hashes: Dict[str, str] = {}
            if missing_base:
                ogg_probs.append(f"missing baseline sounds: {missing_base}")
            if not guidance:
                ogg_probs.append("0 new Vietnamese guidance .ogg files in assets/sound/")

            for entry in sound_entries:
                ob = zf.read(entry)
                ok_o, reason_o, _m = _verify_ogg_cached(
                    ob,
                    tools,
                    pcm_cache,
                    expected_sr=44100,
                    expected_ch=1,
                    min_bytes=1024,
                    min_dur=0.1,
                    max_dur=20.0,
                )
                bn = os.path.basename(entry)
                h = sha256_bytes(ob)
                all_hashes[bn] = h
                if bn in guidance:
                    guidance_hashes[bn] = h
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
                        f"All {len(sound_entries)} .ogg files (15 baseline + {len(guidance)} guidance) valid 44100Hz mono",
                    )
                )

            # CM-T2-03: 13 spoken .oggs distinct & 0 match Edge-TTS baseline; 10 SFX match 100%
            if snapshot is None:
                results.append(
                    CheckResult("CM-T2-03", "candy", 2, "FAIL", "Baseline SHA-256 snapshot unavailable")
                )
            else:
                base_spoken: Dict[str, Any] = snapshot.get("candy_spoken_ogg", {})
                base_sfx: Dict[str, Any] = snapshot.get("candy_sfx_ogg", {})
                base_spoken_hashes = {
                    (v["sha256"] if isinstance(v, dict) else str(v))
                    for v in base_spoken.values()
                }
                probs3: List[str] = []
                spoken_hashes: Dict[str, str] = {}
                for fn in CANDY_SPOKEN_SOUNDS:
                    if fn not in all_hashes:
                        probs3.append(f"missing spoken:{fn}")
                    else:
                        h = all_hashes[fn]
                        spoken_hashes[fn] = h
                        if h in base_spoken_hashes:
                            probs3.append(f"stale Edge-TTS hash:{fn}")

                if len(spoken_hashes) == len(CANDY_SPOKEN_SOUNDS) and len(set(spoken_hashes.values())) != len(CANDY_SPOKEN_SOUNDS):
                    probs3.append(
                        f"spoken OGGs do not have {len(CANDY_SPOKEN_SOUNDS)} distinct hashes ({len(set(spoken_hashes.values()))})"
                    )

                for fn in CANDY_SFX_SOUNDS:
                    meta = base_sfx.get(fn)
                    if meta is None:
                        probs3.append(f"baseline missing sfx:{fn}")
                        continue
                    exp_h = meta["sha256"] if isinstance(meta, dict) else str(meta)
                    if fn not in all_hashes:
                        probs3.append(f"missing sfx:{fn}")
                    elif all_hashes[fn] != exp_h:
                        probs3.append(f"sfx changed:{fn}")

                if probs3:
                    results.append(
                        CheckResult("CM-T2-03", "candy", 2, "FAIL", "; ".join(probs3[:5]))
                    )
                else:
                    results.append(
                        CheckResult(
                            "CM-T2-03",
                            "candy",
                            2,
                            "PASS",
                            f"{len(CANDY_SPOKEN_SOUNDS)}/{len(CANDY_SPOKEN_SOUNDS)} spoken OGGs distinct & regenerated from Edge-TTS; {len(CANDY_SFX_SOUNDS)}/{len(CANDY_SFX_SOUNDS)} SFX immutable",
                        )
                    )
    except Exception as exc:
        results.append(CheckResult("CM-T2-ERR", "candy", 2, "FAIL", f"Candy Tier 2 error: {exc}"))
    gc.collect()
    return results


def _check_gcompris_tier2(
    apk_path: str,
    tools: ToolPaths,
    snapshot: Optional[Dict[str, Any]] = None,
) -> List[CheckResult]:
    results: List[CheckResult] = []
    pcm_cache: Dict[str, Tuple[bool, str, Dict[str, Any]]] = {}
    try:
        with zipfile.ZipFile(apk_path, "r") as zf:
            names = set(zf.namelist())
            v1_path = "assets/share/GCompris/rcc/voices-vi.rcc"
            v2_path = "assets/data3/voices-ogg/voices-vi.rcc"
            core_path = "assets/share/GCompris/rcc/core.rcc"
            for req in (v1_path, v2_path, core_path):
                if req not in names:
                    results.append(
                        CheckResult("T2.GC.01", "gcompris", 2, "FAIL", f"Missing {req} in GCompris APK")
                    )
                    return results

            rcc_v1 = RccV2Reader(zf.read(v1_path))
            rcc_v2 = RccV2Reader(zf.read(v2_path))
            rcc_core = RccV2Reader(zf.read(core_path))

            prefix = "gcompris/data/voices-ogg/vi/"
            ogg_paths = sorted(p for p in rcc_v1.list_paths(prefix) if p.endswith(".ogg"))
            probs1: List[str] = []
            if len(ogg_paths) != GCOMPRIS_EXPECTED_OGG_COUNT:
                probs1.append(f"voices-vi.rcc ogg count {len(ogg_paths)} != {GCOMPRIS_EXPECTED_OGG_COUNT}")

            ogg_hashes: Dict[str, str] = {}
            for p in ogg_paths:
                data = rcc_v1.read_bytes(p)
                h = sha256_bytes(data)
                rel = p[len(prefix) :]
                ogg_hashes[rel] = h
                if not rcc_v2.has_file(p) or sha256_bytes(rcc_v2.read_bytes(p)) != h:
                    probs1.append(f"data3 voices-vi.rcc mismatch: {rel}")
                    break
                if not rcc_core.has_file(p) or sha256_bytes(rcc_core.read_bytes(p)) != h:
                    probs1.append(f"core.rcc mismatch: {rel}")
                    break
                if rcc_v1.is_compressed_map.get(p, False):
                    probs1.append(f"{rel} is zlib-compressed inside voices-vi.rcc (expected uncompressed)")
                    break
                ok_o, reason_o, _m = _verify_ogg_cached(
                    data,
                    tools,
                    pcm_cache,
                    expected_sr=44100,
                    expected_ch=1,
                    min_bytes=1024,
                    min_dur=0.1,
                    max_dur=15.0,
                )
                if not ok_o:
                    probs1.append(f"{rel}: {reason_o}")
                    break

            del rcc_v1, rcc_v2, rcc_core
            gc.collect()

            if probs1:
                results.append(CheckResult("T2.GC.01", "gcompris", 2, "FAIL", "; ".join(probs1)))
            else:
                results.append(
                    CheckResult(
                        "T2.GC.01",
                        "gcompris",
                        2,
                        "PASS",
                        f"All {len(ogg_paths)} GCompris .oggs (voices-vi.rcc x2 + core.rcc) valid 44100Hz mono Vorbis & ffmpeg non-silent",
                    )
                )

            if snapshot is None:
                results.append(
                    CheckResult("T2.GC.02", "gcompris", 2, "FAIL", "Baseline SHA-256 snapshot unavailable")
                )
            else:
                base_gc: Dict[str, Any] = snapshot.get("gcompris_ogg", {})
                base_hashes = {
                    (v["sha256"] if isinstance(v, dict) else str(v))
                    for v in base_gc.values()
                }
                stale = [rel for rel, h in ogg_hashes.items() if h in base_hashes]
                probs2: List[str] = []
                if len(ogg_hashes) != GCOMPRIS_EXPECTED_OGG_COUNT:
                    probs2.append(f"ogg count {len(ogg_hashes)} != {GCOMPRIS_EXPECTED_OGG_COUNT}")
                if stale:
                    probs2.append(
                        f"{len(stale)}/{len(ogg_hashes)} GCompris .oggs still match Edge-TTS baseline: {stale[:3]}"
                    )
                if probs2:
                    results.append(CheckResult("T2.GC.02", "gcompris", 2, "FAIL", "; ".join(probs2)))
                else:
                    results.append(
                        CheckResult(
                            "T2.GC.02",
                            "gcompris",
                            2,
                            "PASS",
                            f"{len(ogg_hashes)}/{len(ogg_hashes)} GCompris .oggs differ 100% from Edge-TTS baseline",
                        )
                    )
    except Exception as exc:
        results.append(CheckResult("T2.GC.ERR", "gcompris", 2, "FAIL", f"GCompris Tier 2 error: {exc}"))
    gc.collect()
    return results


def _collect_apk_sha_map_for_provenance(
    apk_key: str,
    apk_path: str,
) -> Dict[str, str]:
    out: Dict[str, str] = {}
    if not os.path.isfile(apk_path):
        return out
    with zipfile.ZipFile(apk_path, "r") as zf:
        if apk_key == "gcompris":
            v1 = "assets/share/GCompris/rcc/voices-vi.rcc"
            if v1 in zf.namelist():
                rcc = RccV2Reader(zf.read(v1))
                prefix = "gcompris/data/voices-ogg/vi/"
                for p in rcc.list_paths(prefix):
                    if p.endswith(".ogg"):
                        out[p[len(prefix) :]] = sha256_bytes(rcc.read_bytes(p))
        elif apk_key == "tux":
            for n in zf.namelist():
                if n.endswith(".ogg") and (
                    n.startswith("assets/stamps/") or n.startswith("assets/data/sounds/vi/")
                ):
                    h = sha256_bytes(zf.read(n))
                    out[n] = h
                    if n.startswith("assets/data/sounds/vi/"):
                        out[n[len("assets/data/sounds/vi/") :]] = h
        elif apk_key == "candy":
            for n in zf.namelist():
                if n.startswith("assets/sound/") and n.endswith(".ogg"):
                    h = sha256_bytes(zf.read(n))
                    out[n] = h
                    out[os.path.basename(n)] = h
    return out


def _check_provenance_tier2(
    kids_dir: str,
    apk_filter: str,
    gcompris_apk: Optional[str] = None,
    provenance_dir: Optional[str] = None,
) -> Optional[CheckResult]:
    keys = [k for k in resolve_apk_keys(apk_filter) if k in ("tux", "candy", "gcompris")]
    if not keys:
        return None

    probs: List[str] = []
    verified_apps: List[str] = []
    gc_dir = resolve_gcompris_dir(kids_dir, gcompris_apk=gcompris_apk)

    for k in keys:
        apk_path = resolve_apk_path(kids_dir, k, gcompris_apk=gcompris_apk)
        apk_hashes = _collect_apk_sha_map_for_provenance(k, apk_path)

        candidates: List[str] = []
        if provenance_dir:
            if k == "gcompris":
                candidates.append(os.path.join(provenance_dir, "gcompris_manifest.json"))
            elif k == "tux":
                candidates.append(os.path.join(provenance_dir, "tux_stamps_manifest.json"))
            elif k == "candy":
                candidates.append(os.path.join(provenance_dir, "candy_manifest.json"))

        if k == "gcompris":
            candidates.append(os.path.join(gc_dir, "build", "audio", "manifest.json"))
        elif k == "tux":
            candidates.append(os.path.join(kids_dir, "tux_paint", "stamps_vi_manifest.json"))
        elif k == "candy":
            candidates.extend(
                [
                    os.path.join(kids_dir, "candy_memory", "build", "audio_manifest.json"),
                    os.path.join(kids_dir, "candy_memory", "audio_manifest.json"),
                ]
            )

        manifest_path = next((p for p in candidates if os.path.isfile(p)), candidates[0])
        ok_m, msg_m, sha_map = verify_provenance_manifest(manifest_path, expected_voice=VIENEU_VOICE_ID)
        if not ok_m:
            probs.append(f"{k}: {msg_m}")
            continue

        expected_counts = {
            "gcompris": GCOMPRIS_EXPECTED_OGG_COUNT,
            "tux": TUX_EXPECTED_STAMP_DESCS + TUX_EXPECTED_DIGIT_OGGS,
            "candy": len(CANDY_SPOKEN_SOUNDS),
        }
        exp_count = expected_counts[k]
        mismatches = 0
        matched = 0
        missing_in_apk: List[str] = []
        for rel_k, exp_sha in sha_map.items():
            norm_k = rel_k.lstrip("/")
            if norm_k in apk_hashes:
                matched += 1
                if apk_hashes[norm_k] != exp_sha:
                    mismatches += 1
            else:
                missing_in_apk.append(norm_k)

        app_probs: List[str] = []
        if matched == 0:
            app_probs.append(f"{k}: 0 manifest keys matched APK entries")
        if missing_in_apk:
            app_probs.append(
                f"{k}: {len(missing_in_apk)} manifest key(s) missing from APK: {missing_in_apk[:3]}"
            )
        if matched != exp_count or len(sha_map) != exp_count:
            app_probs.append(
                f"{k}: manifest clip count {matched}/{len(sha_map)} != expected {exp_count}"
            )
        if mismatches > 0:
            app_probs.append(f"{k}: {mismatches}/{matched} manifest SHA-256 mismatches vs APK")

        if k == "tux":
            ui_candidates = []
            if provenance_dir:
                ui_candidates.append(os.path.join(provenance_dir, "tux_voice_manifest.json"))
            ui_candidates.extend(
                [
                    os.path.join(kids_dir, "tux_paint", "voice_manifest.json"),
                    os.path.join(kids_dir, "tux_paint", "ui_voice_manifest.json"),
                ]
            )
            ui_manifest = next((p for p in ui_candidates if os.path.isfile(p)), ui_candidates[-1])
            ok_u, msg_u, ui_sha = verify_provenance_manifest(ui_manifest, expected_voice=VIENEU_VOICE_ID)
            if not ok_u:
                app_probs.append(f"tux_ui: {msg_u}")
            else:
                ui_missing = [rk.lstrip("/") for rk in ui_sha if rk.lstrip("/") not in apk_hashes]
                ui_mm = sum(
                    1
                    for rk, es in ui_sha.items()
                    if rk.lstrip("/") in apk_hashes and apk_hashes[rk.lstrip("/")] != es
                )
                ui_hit = sum(1 for rk in ui_sha if rk.lstrip("/") in apk_hashes)
                if (
                    ui_hit == 0
                    or ui_mm > 0
                    or ui_missing
                    or ui_hit < TUX_EXPECTED_UI_VOICES
                    or len(ui_sha) < TUX_EXPECTED_UI_VOICES
                ):
                    app_probs.append(
                        f"tux_ui: matched={ui_hit}/{len(ui_sha)} (expected >= {TUX_EXPECTED_UI_VOICES}), missing_in_apk={len(ui_missing)}, mismatches={ui_mm}"
                    )

        if app_probs:
            probs.extend(app_probs)
        else:
            verified_apps.append(f"{k}({matched})")

    apk_label = "shared" if len(keys) > 1 else keys[0]
    if probs:
        return CheckResult("T2.PROV.01", apk_label, 2, "FAIL", "; ".join(probs))
    return CheckResult(
        "T2.PROV.01",
        apk_label,
        2,
        "PASS",
        f"VieNeu-TTS ({VIENEU_VOICE_ID}, fp32) provenance + SHA-256 parity verified for {', '.join(verified_apps)}",
    )


def run_tier2(
    kids_dir: str,
    apk_filter: str,
    tools: ToolPaths,
    gcompris_apk: Optional[str] = None,
    baseline_snapshot: Optional[str] = None,
    provenance_dir: Optional[str] = None,
) -> List[CheckResult]:
    """Execute Tier 2 asset & boundary checks strictly sequentially."""
    results: List[CheckResult] = []
    snapshot: Optional[Dict[str, Any]] = None
    try:
        snapshot = load_baseline_snapshot(baseline_snapshot or DEFAULT_BASELINE_SNAPSHOT)
    except Exception:
        snapshot = None

    prov_res = _check_provenance_tier2(
        kids_dir,
        apk_filter,
        gcompris_apk=gcompris_apk,
        provenance_dir=provenance_dir,
    )
    if prov_res is not None:
        results.append(prov_res)

    for apk_key in resolve_apk_keys(apk_filter):
        apk_path = resolve_apk_path(kids_dir, apk_key, gcompris_apk=gcompris_apk)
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
            results.extend(_check_ftm_tier2(kids_dir, apk_path, tools, snapshot=snapshot))
        elif apk_key == "tux":
            results.extend(_check_tux_tier2(apk_path, tools, snapshot=snapshot))
        elif apk_key == "candy":
            results.extend(_check_candy_tier2(apk_path, tools, snapshot=snapshot))
        elif apk_key == "gcompris":
            results.extend(_check_gcompris_tier2(apk_path, tools, snapshot=snapshot))
        gc.collect()
    return results
