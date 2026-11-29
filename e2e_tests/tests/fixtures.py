"""
Synthetic & preview-derived test fixtures for e2e_tests self-tests.

All artifacts are created strictly inside caller-owned TemporaryDirectory() paths
and cleaned up automatically when the TemporaryDirectory exits.
"""

from __future__ import annotations

import glob
import hashlib
import io
import json
import os
import struct
import tempfile
import zipfile
from typing import Any, Dict, List, Optional, Sequence, Tuple

from PIL import Image, ImageDraw

from e2e_tests import (
    CANDY_SFX_SOUNDS,
    CANDY_SPOKEN_SOUNDS,
    DEFAULT_KEYSTORE,
    FTM_REQUIRED_OTHER_AUDIOS,
    GCOMPRIS_EXPECTED_OGG_COUNT,
    KEYSTORE_ALIAS,
    KEYSTORE_PASS,
    R5_APKSIGNER_SIGN_JVM_ARGS,
    TUX_ACTIVE_TOOLS_9,
    TUX_COLOR_LABELS_17,
    TUX_COLORS_17,
    TUX_EXPECTED_BRUSH_TXTS,
    TUX_EXPECTED_DIGIT_OGGS,
    TUX_EXPECTED_SFX_OGGS,
    TUX_EXPECTED_STAMP_DESCS,
    TUX_REMOVED_TOOLS_7,
    VI_CHARSET_146,
    VIENEU_VOICE_ID,
)
from e2e_tests.common import ToolPaths, run_cmd, sha256_bytes, sha256_file_streaming

PREVIEW_APKS_DIR = os.environ.get(
    "KIDS_PREVIEW_APKS_DIR",
    os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures", "previews"),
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


def _qt_hash(name: str) -> int:
    h = 0
    for ch in name:
        h = (h << 4) + ord(ch)
        g = h & 0xF0000000
        if g:
            h ^= g >> 23
        h &= ~g
    return h & 0xFFFFFFFF


def build_rcc_v2(files: Dict[str, bytes]) -> bytes:
    """Build a valid uncompressed Qt RCC v2 binary archive from {virtual_path: bytes}."""
    # Build directory tree
    root: Dict[str, Any] = {"children": {}}
    for vpath, payload in files.items():
        parts = [p for p in vpath.strip("/").split("/") if p]
        cur = root
        for part in parts[:-1]:
            cur = cur["children"].setdefault(part, {"children": {}})
        cur["children"][parts[-1]] = {"payload": payload}

    data_buf = bytearray()
    names_buf = bytearray()
    name_offsets: Dict[str, int] = {}

    def _intern_name(name: str) -> int:
        if name in name_offsets:
            return name_offsets[name]
        off = len(names_buf)
        enc = name.encode("utf-16be")
        names_buf.extend(struct.pack(">HI", len(name), _qt_hash(name)))
        names_buf.extend(enc)
        name_offsets[name] = off
        return off

    # BFS layout of nodes so siblings are contiguous
    nodes_spec: List[Tuple[str, Dict[str, Any]]] = [("", root)]
    node_children_ranges: Dict[int, Tuple[int, int]] = {}
    idx = 0
    while idx < len(nodes_spec):
        _nm, nd = nodes_spec[idx]
        if "children" in nd:
            sorted_kids = sorted(nd["children"].items(), key=lambda kv: (_qt_hash(kv[0]), kv[0]))
            start_idx = len(nodes_spec)
            for kname, kobj in sorted_kids:
                nodes_spec.append((kname, kobj))
            node_children_ranges[idx] = (len(sorted_kids), start_idx)
        idx += 1

    tree_buf = bytearray()
    for n_idx, (n_name, nd) in enumerate(nodes_spec):
        name_off = 0xFFFFFFFF if n_idx == 0 else _intern_name(n_name)
        if "children" in nd:
            cnt, first_child = node_children_ranges[n_idx]
            tree_buf.extend(struct.pack(">IHIIQ", name_off, 2, cnt, first_child, 0))
        else:
            payload = nd["payload"]
            d_off = len(data_buf)
            data_buf.extend(struct.pack(">I", len(payload)))
            data_buf.extend(payload)
            tree_buf.extend(struct.pack(">IHHHIQ", name_off, 0, 0, 0, d_off, 0))

    data_offset = 20
    names_offset = data_offset + len(data_buf)
    tree_offset = names_offset + len(names_buf)
    header = struct.pack(">4sIIII", b"qres", 2, tree_offset, data_offset, names_offset)
    return header + bytes(data_buf) + bytes(names_buf) + bytes(tree_buf)


def build_elf64_so(
    tables: Sequence[Sequence[str]],
    extra_rodata_strings: Sequence[str] = (),
    dynsyms: Sequence[str] = (),
) -> bytes:
    """
    Build a minimal, genuine ELF64 little-endian shared object containing
    .shstrtab, .dynstr, .dynsym, .rodata, .rela.dyn (R_AARCH64_RELATIVE),
    and .data.rel.ro pointer tables.
    """
    ro_buf = bytearray()
    ro_offsets: Dict[str, int] = {}

    def _add_ro(s: str) -> int:
        if s in ro_offsets:
            return ro_offsets[s]
        off = len(ro_buf)
        ro_buf.extend(s.encode("utf-8") + b"\x00")
        ro_offsets[s] = off
        return off

    for tab in tables:
        for s in tab:
            _add_ro(s)
    for s in extra_rodata_strings:
        _add_ro(s)

    dynstr_buf = bytearray(b"\x00")
    dynsym_buf = bytearray(b"\x00" * 24)
    for sym in dynsyms:
        st_name = len(dynstr_buf)
        dynstr_buf.extend(sym.encode("ascii") + b"\x00")
        dynsym_buf.extend(struct.pack("<IBBHQQ", st_name, 0x12, 0, 1, 0, 0))

    # Layout sections cleanly at non-overlapping vaddrs == file offsets
    # Sections: 0=NULL, 1=.dynstr, 2=.dynsym, 3=.rodata, 4=.rela.dyn, 5=.data.rel.ro, 6=.shstrtab
    sh_names = ["", ".dynstr", ".dynsym", ".rodata", ".rela.dyn", ".data.rel.ro", ".shstrtab"]
    shstr_buf = bytearray()
    sh_name_offs = []
    for nm in sh_names:
        sh_name_offs.append(len(shstr_buf))
        shstr_buf.extend(nm.encode("ascii") + b"\x00")

    def _align8(x: int) -> int:
        return (x + 7) & ~7

    off_dynstr = 64
    off_dynsym = _align8(off_dynstr + len(dynstr_buf))
    off_rodata = _align8(off_dynsym + len(dynsym_buf))

    # Count pointer slots in .data.rel.ro (separated by a 0x0 qword between tables)
    ptr_count = sum(len(t) for t in tables) + max(0, len(tables) - 1)
    rela_size = sum(len(t) for t in tables) * 24
    off_rela = _align8(off_rodata + len(ro_buf))
    off_relro = _align8(off_rela + rela_size)
    relro_size = ptr_count * 8
    off_shstr = _align8(off_relro + relro_size)
    off_shdrs = _align8(off_shstr + len(shstr_buf))
    total_size = off_shdrs + 7 * 64

    buf = bytearray(total_size)
    # ELF64 header
    buf[0:16] = b"\x7fELF\x02\x01\x01" + b"\x00" * 9
    struct.pack_into("<HHIQQQIHHHHHH", buf, 16, 3, 183, 1, 0, 0, off_shdrs, 0, 64, 0, 0, 64, 7, 6)

    buf[off_dynstr : off_dynstr + len(dynstr_buf)] = dynstr_buf
    buf[off_dynsym : off_dynsym + len(dynsym_buf)] = dynsym_buf
    buf[off_rodata : off_rodata + len(ro_buf)] = ro_buf
    buf[off_shstr : off_shstr + len(shstr_buf)] = shstr_buf

    rela_pos = off_rela
    relro_pos = off_relro
    for t_idx, tab in enumerate(tables):
        for s in tab:
            target_va = off_rodata + ro_offsets[s]
            struct.pack_into("<QQq", buf, rela_pos, relro_pos, 1027, target_va)
            rela_pos += 24
            relro_pos += 8
        if t_idx + 1 < len(tables):
            relro_pos += 8  # null separator between distinct tables

    # Section headers
    sh_specs = [
        (sh_name_offs[0], 0, 0, 0, 0, 0, 0, 0, 0, 0),
        (sh_name_offs[1], 3, 2, off_dynstr, off_dynstr, len(dynstr_buf), 0, 0, 1, 0),
        (sh_name_offs[2], 11, 2, off_dynsym, off_dynsym, len(dynsym_buf), 1, 1, 8, 24),
        (sh_name_offs[3], 1, 2, off_rodata, off_rodata, len(ro_buf), 0, 0, 8, 0),
        (sh_name_offs[4], 4, 2, off_rela, off_rela, rela_size, 2, 0, 8, 24),
        (sh_name_offs[5], 1, 3, off_relro, off_relro, relro_size, 0, 0, 8, 0),
        (sh_name_offs[6], 3, 0, 0, off_shstr, len(shstr_buf), 0, 0, 1, 0),
    ]
    for i, sp in enumerate(sh_specs):
        struct.pack_into("<IIQQQQIIQQ", buf, off_shdrs + i * 64, *sp)
    return bytes(buf)


def generate_distinct_audio_clips(
    tools: ToolPaths,
    out_dir: str,
    fmt: str,
    count: int,
    seg_sec: float = 0.25,
    base_freq: int = 300,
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
        f"aevalsrc=0.4*sin(2*PI*({base_freq}+8*floor(t/{seg_sec}))*t):s=44100:d={total_dur:.2f}",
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
    permissions: Sequence[str] = (),
    extra_activities_xml: str = "",
    string_resources: Optional[Dict[str, Dict[str, str]]] = None,
    extra_manifest_xml: str = "",
) -> None:
    """
    Assemble, optionally zipalign, and optionally v1+v2+v3 sign a genuine Android APK
    using aapt2 compile/link + zipalign + apksigner.jar.
    `entries` maps zip_path -> (bytes, compress_type).
    """
    os.makedirs(os.path.dirname(os.path.abspath(out_apk)), exist_ok=True)
    exp_attr = ""
    if exported is True:
        exp_attr = ' android:exported="true"'
    elif exported is False:
        exp_attr = ' android:exported="false"'

    perm_xml = "\n".join(f'    <uses-permission android:name="{p}" />' for p in permissions)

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
{perm_xml}
{extra_manifest_xml}
    <application android:label="FixtureApp">
        <activity android:name="{activity_name}"{exp_attr}>
            <intent-filter>
                <action android:name="android.intent.action.MAIN" />
                <category android:name="android.intent.category.LAUNCHER" />
            </intent-filter>
        </activity>
{extra_activities_xml}
    </application>
</manifest>
'''
            )

        res_args: List[str] = []
        if string_resources:
            res_dir = os.path.join(td, "res")
            for cfg, kv in string_resources.items():
                vdir = os.path.join(res_dir, "values" if not cfg else f"values-{cfg}")
                os.makedirs(vdir, exist_ok=True)
                lines = ['<?xml version="1.0" encoding="utf-8"?>', "<resources>"]
                for rk, rv in kv.items():
                    esc = rv.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
                    lines.append(f'    <string name="{rk}">{esc}</string>')
                lines.append("</resources>")
                with open(os.path.join(vdir, "strings.xml"), "w", encoding="utf-8") as rf:
                    rf.write("\n".join(lines))
            compiled_zip = os.path.join(td, "res_compiled.zip")
            rc_c, _oc, err_c = run_cmd(
                [tools.aapt2_exe, "compile", "--dir", res_dir, "-o", compiled_zip],
                timeout=30,
            )
            if rc_c != 0:
                raise RuntimeError(f"aapt2 compile failed: {err_c}")
            res_args = [compiled_zip]

        linked_apk = os.path.join(td, "linked.apk")
        rc_l, _out_l, err_l = run_cmd(
            [
                tools.aapt2_exe,
                "link",
                "-I",
                tools.android_jar,
                "--manifest",
                manifest_path,
                *res_args,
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
    for u_i in range(7):
        entries[f"{web_root}lang/vietnamese/audios/unused_{u_i}.mp3"] = (
            mp3_clips[idx % len(mp3_clips)],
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
        "Lines": "Đường thẳng",
        "Shapes": "Hình dạng",
        "Fill": "Tô màu",
        "Magic": "Phép thuật",
        "Undo": "Hoàn tác",
        "Redo": "Làm lại",
        "Eraser": "Tẩy",
        "Tools": "Công cụ",
        "Colors": "Màu sắc",
        "Brushes": "Cọ vẽ",
        "Erasers": "Cục tẩy",
        "Stamps": "Hình dán",
        "Fills": "Kiểu tô",
        "Solid": "Tô đặc",
        "Brush": "Bằng cọ",
        "Linear": "Tuyến tính",
        "Radial": "Tỏa tròn",
        "Shaped": "Theo hình",
        "Click to fill an area with a solid color.": "Chạm để tô một vùng bằng màu đặc.",
        "Click and drag to fill an area by hand, using a brush.": "Chạm và kéo để tô tay bằng cọ vẽ.",
        "Click and drag to fill an area with a linear gradient (from the chosen color to transparent).": "Chạm và kéo để tô chuyển sắc thẳng.",
        "Click to fill an area with a radial gradient (from the chosen color to transparent).": "Chạm để tô chuyển sắc tròn.",
        "Click to fill an area with a shaped gradient (from the chosen color to transparent).": "Chạm để tô chuyển sắc theo hình.",
        "Click to erase an area, filling it with the background color or image.": "Chạm để xóa vùng vẽ bằng màu nền hoặc ảnh nền.",
        "About Tux Paint": "Giới thiệu Tux Paint",
        "3D Glasses": "Kính 3D",
        'Your picture has been exported to "%s"!': 'Ảnh của em đã được xuất ra "%s"!',
        "`%_@$~#{<(^&*": "`\\%_@$~#{<(^&*",
        "Comic Dots": "Chấm truyện tranh",
        "Click and drag to draw a dot pattern on your picture.": "Chạm và kéo để vẽ chấm lên tranh.",
    }
    for idx, c_lbl in enumerate(TUX_COLOR_LABELS_17):
        cat[c_lbl] = f"Màu số {idx + 1}!"
    for i in range(470):
        cat[f"Label {i} (%d)"] = f"Nhãn {i} (%d)"
    if overrides:
        cat.update(overrides)
    return build_mo_bytes(cat)


def make_tux_string_resources(
    include_vi: bool = True,
    include_translatable_false: bool = False,
    include_config_only: bool = False,
    omit_vi_keys: Sequence[str] = (),
) -> Dict[str, Dict[str, str]]:
    en_map = {
        "app_name": "Tux Paint",
        "proceed": "Proceed",
        "Request_motivation": "Permission needed",
        "Files_installed": "Files installed",
    }
    if include_translatable_false:
        en_map["app_config"] = "Tux Paint Config"
        en_map["app_contact"] = "tuxpaint-devel@lists.sourceforge.net"
    if include_config_only:
        en_map["Allow_printing"] = "Printing"
        en_map["Button_size"] = "Button size"
        en_map["Language"] = "Language"
        en_map["Export_warn"] = "Picture exported"
        en_map["ok"] = "Save and quit"
        en_map["cancel"] = "Discard changes"
        en_map["BTPerms"] = "BlueTooth"
    res: Dict[str, Dict[str, str]] = {"": en_map}
    if include_vi:
        vi_map = {
            "proceed": "Tiếp tục",
            "Request_motivation": "Cần cấp quyền",
            "Files_installed": "Đã cài tệp",
        }
        if not include_translatable_false:
            vi_map["app_name"] = "Tux Paint"
        for k in omit_vi_keys:
            vi_map.pop(k, None)
        res["vi"] = vi_map
    return res


def make_tux_libtuxpaint_so(
    include_all_16_tools: bool = False,
    include_voice_hooks: bool = True,
    prepend_unrelated_arrays: bool = False,
) -> bytes:
    tools = list(TUX_ACTIVE_TOOLS_9)
    if include_all_16_tools:
        tools.extend(TUX_REMOVED_TOOLS_7)
    tool_names = [t[2] for t in tools]
    tool_icons = [f"data/images/tools/{t[1]}" for t in tools]
    tables: List[Sequence[str]] = []
    if prepend_unrelated_arrays:
        tables.append(tool_names[:5])
        tables.append(tool_icons[:5])
    tables.extend([tool_names, tool_icons])
    extra_ro = (
        list(TUX_COLOR_LABELS_17)
        + ["Tools", "Colors", "Brushes", "Erasers", "Stamps", "Shapes", "Magic", "Fills", "Solid", "Brush", "Linear", "Radial", "Shaped"]
        + ["Click to erase an area, filling it with the background color or image."]
        + (["data/sounds/vi/%s/%s.ogg"] if include_voice_hooks else [])
    )
    dyns = ["SDL_main"]
    if include_voice_hooks:
        dyns.extend(["Mix_LoadWAV_RW", "Mix_PlayChannelTimed"])
    return build_elf64_so(tables, extra_rodata_strings=extra_ro, dynsyms=dyns)


def make_tux_magic_so(include_untranslated: bool = False) -> bytes:
    relocs = ["novice", "beginner", "Comic Dots"]
    if include_untranslated:
        relocs.append("Untranslated Magic Effect")
    ro_extra = ["Click and drag to draw a dot pattern on your picture."]
    return build_elf64_so(
        [relocs],
        extra_rodata_strings=ro_extra,
        dynsyms=["comicdot_api_version", "comicdot_get_name", "comicdot_get_description"],
    )


def make_tux_entries(
    ogg_clips: List[bytes],
    tux_font: bytes,
    cfg_text: str = "fullscreen=yes\nsound=yes\nstamps=yes\nnolockfile=yes\nlang=vietnamese\n",
    mo_bytes: Optional[bytes] = None,
    txt_text: str = "A cute hen.\nvi.utf8=Con gà.\n",
    ogg_compress: int = zipfile.ZIP_STORED,
    include_all_16_tools: bool = False,
    include_voice_hooks: bool = True,
    include_untranslated_magic: bool = False,
    include_sounds_vi: bool = True,
    brush_count: int = TUX_EXPECTED_BRUSH_TXTS,
    stamp_desc_count: int = TUX_EXPECTED_STAMP_DESCS,
    digit_count: int = TUX_EXPECTED_DIGIT_OGGS,
    sfx_count: int = TUX_EXPECTED_SFX_OGGS,
    sfx_clips: Optional[List[bytes]] = None,
    extra_entries: Optional[Dict[str, Tuple[bytes, int]]] = None,
) -> Dict[str, Tuple[bytes, int]]:
    entries: Dict[str, Tuple[bytes, int]] = {
        "classes.dex": (b"dex\n035\x00", zipfile.ZIP_DEFLATED),
        "lib/arm64-v8a/libtuxpaint.so": (
            make_tux_libtuxpaint_so(
                include_all_16_tools=include_all_16_tools,
                include_voice_hooks=include_voice_hooks,
            ),
            zipfile.ZIP_DEFLATED,
        ),
        "lib/arm64-v8a/libcomicdot.so": (
            make_tux_magic_so(include_untranslated=include_untranslated_magic),
            zipfile.ZIP_DEFLATED,
        ),
        "assets/etc/tuxpaint.cfg": (cfg_text.encode("utf-8"), zipfile.ZIP_DEFLATED),
        "assets/locale/vi/LC_MESSAGES/tuxpaint.mo": (
            mo_bytes if mo_bytes is not None else make_tux_mo_bytes(),
            zipfile.ZIP_DEFLATED,
        ),
        "assets/data/fonts/default_font.ttf": (tux_font, zipfile.ZIP_DEFLATED),
        "assets/data/fonts/locale/vi.ttf": (tux_font, zipfile.ZIP_DEFLATED),
    }

    for b_i in range(brush_count):
        entries[f"assets/data/brushes/brush_{b_i:02d}.txt"] = (
            f"Brush {b_i}\nvi.utf8=Cọ vẽ số {b_i + 1}.\n".encode("utf-8"),
            zipfile.ZIP_DEFLATED,
        )

    if include_sounds_vi:
        for t_idx, (tid, _ic, _lb) in enumerate(TUX_ACTIVE_TOOLS_9):
            entries[f"assets/data/sounds/vi/tools/{tid}.ogg"] = (
                ogg_clips[t_idx % len(ogg_clips)],
                ogg_compress,
            )
        for c_idx, cname in enumerate(list(TUX_COLORS_17) + ["color_selector", "color_picker", "color_mixer"]):
            entries[f"assets/data/sounds/vi/colors/{cname}.ogg"] = (
                ogg_clips[(c_idx + 3) % len(ogg_clips)],
                ogg_compress,
            )
        for o_idx in range(293):
            entries[f"assets/data/sounds/vi/options/opt_{o_idx:03d}.ogg"] = (
                ogg_clips[o_idx % len(ogg_clips)],
                ogg_compress,
            )
        for i_idx in range(29):
            entries[f"assets/data/sounds/vi/instructions/inst_{i_idx:02d}.ogg"] = (
                ogg_clips[i_idx % len(ogg_clips)],
                ogg_compress,
            )

    if stamp_desc_count >= 1:
        entries["assets/stamps/animals/hen.png"] = (b"\x89PNG\r\n\x1a\n", zipfile.ZIP_STORED)
        entries["assets/stamps/animals/hen.txt"] = (txt_text.encode("utf-8"), zipfile.ZIP_DEFLATED)
        entries["assets/stamps/animals/hen_desc_vi.ogg"] = (ogg_clips[0], ogg_compress)
    for s_i in range(1, stamp_desc_count):
        base = f"assets/stamps/animals/stamp_{s_i:03d}"
        entries[base + ".png"] = (b"\x89PNG\r\n\x1a\n", zipfile.ZIP_STORED)
        entries[base + ".txt"] = (f"Stamp {s_i}\nvi.utf8=Hình dán {s_i}.\n".encode("utf-8"), zipfile.ZIP_DEFLATED)
        entries[base + "_desc_vi.ogg"] = (ogg_clips[s_i % len(ogg_clips)], ogg_compress)

    for d_i in range(digit_count):
        entries[f"assets/stamps/symbols/027_{d_i}_vi.ogg"] = (
            ogg_clips[(d_i + 1) % len(ogg_clips)],
            ogg_compress,
        )

    sfx_src = sfx_clips or ogg_clips
    for x_i in range(sfx_count):
        entries[f"assets/stamps/sfx/sfx_{x_i:03d}.ogg"] = (
            sfx_src[x_i % len(sfx_src)],
            ogg_compress,
        )

    if extra_entries:
        entries.update(extra_entries)
    return entries


def make_candy_entries(
    ogg_clips: List[bytes],
    candy_font: bytes,
    sfx_clips: Optional[List[bytes]] = None,
    guidance_names: Tuple[str, ...] = (
        "guide_intro.ogg",
        "guide_mismatch0.ogg",
        "guide_mismatch1.ogg",
        "guide_almost.ogg",
        "guide_win0.ogg",
        "guide_win1.ogg",
        "guide_tier_normal.ogg",
        "guide_tier_hard.ogg",
    ),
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
    sfx_src = sfx_clips or ogg_clips
    for i, name in enumerate(CANDY_SFX_SOUNDS):
        entries[f"assets/sound/{name}"] = (sfx_src[i % len(sfx_src)], zipfile.ZIP_STORED)

    spoken_only_names = [s for s in CANDY_SPOKEN_SOUNDS if s.startswith("talk_")] + list(guidance_names)
    for idx, sname in enumerate(spoken_only_names):
        entries[f"assets/sound/{sname}"] = (ogg_clips[idx % len(ogg_clips)], zipfile.ZIP_STORED)

    if extra_entries:
        entries.update(extra_entries)
    return entries


def make_gcompris_entries(
    ogg_clips: List[bytes],
    count: int = GCOMPRIS_EXPECTED_OGG_COUNT,
    extra_entries: Optional[Dict[str, Tuple[bytes, int]]] = None,
) -> Tuple[Dict[str, Tuple[bytes, int]], List[str]]:
    rel_paths = [f"words/w_{i:03d}.ogg" for i in range(count)]
    rcc_files = {
        f"gcompris/data/voices-ogg/vi/{rp}": ogg_clips[i % len(ogg_clips)]
        for i, rp in enumerate(rel_paths)
    }
    voices_rcc = build_rcc_v2(rcc_files)
    core_rcc = build_rcc_v2(rcc_files)
    md5_hex = hashlib.md5(voices_rcc).hexdigest()
    contents_bytes = f"{md5_hex}  voices-vi.rcc\n".encode("utf-8")

    entries: Dict[str, Tuple[bytes, int]] = {
        "classes.dex": (b"dex\n035\x00net/gcompris/GComprisActivity", zipfile.ZIP_DEFLATED),
        "lib/arm64-v8a/libGCompris.so": (b"\x7fELF" + b"\x00" * 64, zipfile.ZIP_DEFLATED),
        "assets/share/GCompris/rcc/voices-vi.rcc": (voices_rcc, zipfile.ZIP_STORED),
        "assets/data3/voices-ogg/voices-vi.rcc": (voices_rcc, zipfile.ZIP_STORED),
        "assets/data3/voices-ogg/Contents": (contents_bytes, zipfile.ZIP_DEFLATED),
        "assets/share/GCompris/rcc/core.rcc": (core_rcc, zipfile.ZIP_STORED),
    }
    if extra_entries:
        entries.update(extra_entries)
    return entries, rel_paths


def make_baseline_snapshot(
    out_path: str,
    gcompris_rel_paths: Sequence[str],
    old_ogg_clips: List[bytes],
    sfx_ogg_clips: List[bytes],
    ftm_entries: Dict[str, Tuple[bytes, int]],
    ftm_apk_path: str,
    tux_entries: Dict[str, Tuple[bytes, int]],
) -> Dict[str, Any]:
    """Generate a synthetic Edge-TTS/FTM baseline SHA-256 snapshot JSON."""
    snap: Dict[str, Any] = {
        "generated_at_utc": "2026-11-29T08:33:00Z",
        "purpose": "Synthetic pre-M3 baseline snapshot",
        "gcompris_ogg": {
            rp: {"sha256": sha256_bytes(old_ogg_clips[i % len(old_ogg_clips)])}
            for i, rp in enumerate(gcompris_rel_paths)
        },
        "candy_spoken_ogg": {
            fn: {"sha256": sha256_bytes(old_ogg_clips[i % len(old_ogg_clips)])}
            for i, fn in enumerate(CANDY_SPOKEN_SOUNDS)
        },
        "candy_sfx_ogg": {
            fn: {"sha256": sha256_bytes(sfx_ogg_clips[i % len(sfx_ogg_clips)])}
            for i, fn in enumerate(CANDY_SFX_SOUNDS)
        },
        "tux_desc_vi_ogg": {
            k: {"sha256": sha256_bytes(old_ogg_clips[0])}
            for k in sorted(tux_entries)
            if k.startswith("assets/stamps/") and k.endswith("_desc_vi.ogg")
        },
        "tux_digit_vi_ogg": {
            f"assets/stamps/symbols/027_{d}_vi.ogg": {
                "sha256": sha256_bytes(old_ogg_clips[(d + 1) % len(old_ogg_clips)])
            }
            for d in range(TUX_EXPECTED_DIGIT_OGGS)
        },
        "tux_sfx_ogg": {
            k: {"sha256": sha256_bytes(v[0])}
            for k, v in sorted(tux_entries.items())
            if k.startswith("assets/stamps/sfx/")
        },
        "ftm_vi_mp3": {
            os.path.basename(k): {"sha256": sha256_bytes(v[0])}
            for k, v in sorted(ftm_entries.items())
            if "/lang/vietnamese/audios/" in k and k.endswith(".mp3")
        },
        "apk_sha256": {
            "FeedTheMonster_v1.8.0_vi.apk": sha256_file_streaming(ftm_apk_path),
        },
    }
    # Ensure tux_desc_vi_ogg includes every old_ogg_clips hash so any reused old clip matches baseline
    for idx, k in enumerate(sorted(snap["tux_desc_vi_ogg"].keys())):
        snap["tux_desc_vi_ogg"][k] = {"sha256": sha256_bytes(old_ogg_clips[idx % len(old_ogg_clips)])}
    os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(snap, f, indent=2)
    return snap


def write_vieneu_selection_doc(kids_dir: str, valid: bool = True) -> str:
    docs_dir = os.path.join(kids_dir, "docs")
    os.makedirs(docs_dir, exist_ok=True)
    doc_path = os.path.join(docs_dir, "VIENEU_VOICE_SELECTION.md")
    with open(doc_path, "w", encoding="utf-8") as f:
        if valid:
            f.write(
                "# VieNeu-TTS Setup & Female Voice Selection Record\n\n"
                + "Selected voice: Trúc Ly (featured: 2) from vieneu==3.8.5.\n"
                + "Configuration: Vieneu(mode='v3turbo', backend='onnx', precision='fp32', threads=2).\n"
                + "Host CPU: i3-6100 AVX2=True, AVX512F=False (NO VNNI; int8 forbidden).\n"
                + "Strict sequential workload: CONCURRENCY_LIMIT = 1.\n" * 6
            )
        else:
            f.write("# Incomplete doc\nprecision='int8' only.\n")
    return doc_path


def write_provenance_manifests(
    kids_dir: str,
    gc_dir: str,
    gcompris_apk: str,
    tux_apk: str,
    candy_apk: str,
    voice: str = VIENEU_VOICE_ID,
    precision: str = "fp32",
    timestamp: str = "2026-11-29T10:00:00Z",
) -> None:
    from e2e_tests.common import RccV2Reader

    # 1. GCompris manifest
    gc_items = []
    with zipfile.ZipFile(gcompris_apk, "r") as zf:
        rcc = RccV2Reader(zf.read("assets/share/GCompris/rcc/voices-vi.rcc"))
        pref = "gcompris/data/voices-ogg/vi/"
        for p in sorted(rcc.list_paths(pref)):
            if p.endswith(".ogg"):
                gc_items.append({"path": p[len(pref) :], "sha256": sha256_bytes(rcc.read_bytes(p))})
    os.makedirs(os.path.join(gc_dir, "build", "audio"), exist_ok=True)
    with open(os.path.join(gc_dir, "build", "audio", "manifest.json"), "w", encoding="utf-8") as f:
        json.dump(
            {
                "engine": "vieneu-tts",
                "voice": voice,
                "precision": precision,
                "generated_at_utc": timestamp,
                "total_prompts": len(gc_items),
                "items": gc_items,
            },
            f,
        )

    # 2. Tux Paint stamps + UI voice manifests
    stamps_items = []
    ui_items = []
    with zipfile.ZipFile(tux_apk, "r") as zf:
        for n in sorted(zf.namelist()):
            if n.startswith("assets/stamps/") and n.endswith("_vi.ogg"):
                stamps_items.append({"ogg_entry": n, "sha256": sha256_bytes(zf.read(n))})
            elif n.startswith("assets/data/sounds/vi/") and n.endswith(".ogg"):
                ui_items.append({"apk_entry": n, "path": n, "sha256": sha256_bytes(zf.read(n))})
    os.makedirs(os.path.join(kids_dir, "tux_paint"), exist_ok=True)
    with open(os.path.join(kids_dir, "tux_paint", "stamps_vi_manifest.json"), "w", encoding="utf-8") as f:
        json.dump(
            {
                "engine": "vieneu-tts",
                "voice": voice,
                "precision": precision,
                "generated_at_utc": timestamp,
                "entries": stamps_items,
            },
            f,
        )
    with open(os.path.join(kids_dir, "tux_paint", "voice_manifest.json"), "w", encoding="utf-8") as f:
        json.dump(
            {
                "engine": "vieneu-tts",
                "voice": voice,
                "precision": precision,
                "generated_at_utc": timestamp,
                "items": ui_items,
            },
            f,
        )

    # 3. Candy Memory manifest
    candy_items = []
    with zipfile.ZipFile(candy_apk, "r") as zf:
        for fn in CANDY_SPOKEN_SOUNDS:
            ent = f"assets/sound/{fn}"
            if ent in zf.namelist():
                candy_items.append({"file": fn, "sha256": sha256_bytes(zf.read(ent))})
    os.makedirs(os.path.join(kids_dir, "candy_memory", "build"), exist_ok=True)
    with open(
        os.path.join(kids_dir, "candy_memory", "build", "audio_manifest.json"),
        "w",
        encoding="utf-8",
    ) as f:
        json.dump(
            {
                "engine": "vieneu-tts",
                "voice": voice,
                "precision": precision,
                "generated_at_utc": timestamp,
                "items": candy_items,
            },
            f,
        )


def make_tux_panels_png(
    width: int = 2400,
    height: int = 1080,
    left_w: int = 240,
    right_w: int = 240,
    num_tools: int = 9,
    gray_slot: bool = False,
    gray_colors: Tuple[Tuple[int, int, int], Tuple[int, int, int]] = ((120, 120, 120), (150, 150, 150)),
) -> bytes:
    """Create a synthetic Tux Paint screenshot PNG for T4.TUX.PANELS geometry testing."""
    img = Image.new("RGB", (width, height), (45, 70, 120))
    draw = ImageDraw.Draw(img)
    # White central canvas
    draw.rectangle([left_w, 0, width - right_w - 1, int(0.85 * height)], fill=(255, 255, 255))

    # Draw 2-column tool buttons inside left panel
    btn_w = left_w // 2
    btn_h = btn_w
    y_start = int(0.08 * height)
    palette = [(220, 60, 60), (60, 180, 75), (60, 110, 220), (235, 180, 40)]
    for i in range(num_tools):
        r = i // 2
        c = i % 2
        x0 = c * btn_w + 8
        y0 = y_start + r * (btn_h + 6)
        x1 = (c + 1) * btn_w - 8
        y1 = y0 + btn_h - 6
        if y1 >= int(0.85 * height):
            break
        draw.rectangle([x0, y0, x1, y1], fill=(230, 235, 245))
        draw.ellipse([x0 + 12, y0 + 12, x1 - 12, y1 - 12], fill=palette[i % len(palette)])

    if gray_slot:
        r = num_tools // 2
        c = num_tools % 2
        x0 = c * btn_w + 8
        y0 = y_start + r * (btn_h + 6)
        x1 = (c + 1) * btn_w - 8
        y1 = y0 + btn_h - 6
        draw.rectangle([x0, y0, x1, y1], fill=gray_colors[0])
        draw.ellipse([x0 + 12, y0 + 12, x1 - 12, y1 - 12], fill=gray_colors[1])

    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def make_tux_coldstart_panels_png(
    width: int = 2400,
    height: int = 1080,
    left_w: int = 240,
    right_w: int = 240,
    num_tools: int = 9,
    off_slots: Tuple[int, ...] = (6, 7),
    with_labels: bool = True,
    buttons_tall: Optional[int] = None,
    with_r_ttools: bool = True,
    with_colors: bool = True,
) -> bytes:
    """
    Composite a faithful Tux Paint cold-start layout PNG using real UI assets
    (title.png, title_large.png, btn_up.png, btn_down.png, btn_off.png,
    color_btn_up.png, color_btn_down.png, and tools/*.png) from PREVIEW_TUX_APK
    matching tuxpaint.c:875-968, 8964-9023, 9336-9366, 11794-11859.
    """
    btn_w = left_w // 2
    btn_h = btn_w
    r_ttools_h = int((40.0 * btn_w) / 48.0) if with_r_ttools else 0
    if buttons_tall is None:
        tux_min_h = int(round((56.0 * btn_w) / 48.0))
        buttons_tall = max(5, (height - r_ttools_h - tux_min_h - btn_h) // max(1, btn_h))
    r_canvas_h = r_ttools_h + buttons_tall * btn_h

    canvas = Image.new("RGB", (width, height), (255, 255, 255))
    draw = ImageDraw.Draw(canvas)

    tool_names = [
        "brush", "stamp", "lines", "shapes", "fill", "magic", "undo", "redo", "eraser",
        "text", "label", "new", "open", "save", "print", "quit",
    ]
    with zipfile.ZipFile(PREVIEW_TUX_APK, "r") as zf:
        if with_r_ttools and r_ttools_h > 0:
            title = Image.open(io.BytesIO(zf.read("assets/data/images/ui/title.png"))).convert("RGB").resize(
                (left_w, r_ttools_h), Image.BILINEAR
            )
            title_r = title.resize((right_w, r_ttools_h), Image.BILINEAR)
            canvas.paste(title, (0, 0))
            canvas.paste(title_r, (width - right_w, 0))
            if with_labels:
                draw.rectangle(
                    [left_w // 4, int(0.30 * r_ttools_h), (3 * left_w) // 4, int(0.70 * r_ttools_h)],
                    fill=(0, 0, 0),
                )

        btn_up = Image.open(io.BytesIO(zf.read("assets/data/images/ui/btn_up.png"))).convert("RGB").resize(
            (btn_w, btn_h), Image.BILINEAR
        )
        btn_dn = Image.open(io.BytesIO(zf.read("assets/data/images/ui/btn_down.png"))).convert("RGB").resize(
            (btn_w, btn_h), Image.BILINEAR
        )
        btn_off = Image.open(io.BytesIO(zf.read("assets/data/images/ui/btn_off.png"))).convert("RGB").resize(
            (btn_w, btn_h), Image.BILINEAR
        )

        # Populate right option panel (e.g., Brushes) up to buttons_tall rows
        opt_bw = right_w // 2
        opt_up = btn_up.resize((opt_bw, opt_bw), Image.BILINEAR)
        opt_dn = btn_dn.resize((opt_bw, opt_bw), Image.BILINEAR)
        for rr in range(buttons_tall):
            for cc in range(2):
                oy = r_ttools_h + rr * opt_bw
                if oy + opt_bw <= min(height, r_canvas_h):
                    canvas.paste(opt_dn if (rr == 0 and cc == 0) else opt_up, (width - right_w + cc * opt_bw, oy))

        icon_w = max(8, int((40 * btn_w) / 48))
        icon_h = max(8, int((30 * btn_h) / 48))
        ix_off = int((4 * btn_w) / 48)
        iy_off = int((2 * btn_h) / 48)

        max_slots = buttons_tall * 2 if with_colors else num_tools
        for i in range(min(num_tools, max_slots)):
            r = i // 2
            c = i % 2
            x = c * btn_w
            y = r_ttools_h + r * btn_h
            if y + btn_h > height:
                break
            if i == 0 and 0 not in off_slots:
                body = btn_dn
                fg = (0, 0, 0)
            elif i in off_slots:
                body = btn_off
                fg = (0x88, 0x88, 0x88)
            else:
                body = btn_up
                fg = (0, 0, 0)
            canvas.paste(body, (x, y))
            ic = Image.open(
                io.BytesIO(zf.read(f"assets/data/images/tools/{tool_names[i]}.png"))
            ).convert("RGBA").resize((icon_w, icon_h), Image.BILINEAR)
            canvas.paste(Image.new("RGB", ic.size, fg), (x + ix_off, y + iy_off), ic.split()[3])
            if with_labels:
                draw.rectangle(
                    [x + btn_w // 4, y + int(0.80 * btn_h), x + (3 * btn_w) // 4, y + int(0.92 * btn_h)],
                    fill=fg,
                )

        if with_colors and r_canvas_h + btn_h <= height:
            # r_tcolors: title_large.png at x=0..left_w, y=r_canvas.h (tuxpaint.c:946, 9355)
            title_large = Image.open(
                io.BytesIO(zf.read("assets/data/images/ui/title_large.png"))
            ).convert("RGB").resize((left_w, btn_h), Image.BILINEAR)
            canvas.paste(title_large, (0, r_canvas_h))
            if with_labels:
                draw.rectangle(
                    [left_w // 4, r_canvas_h + int(0.35 * btn_h), (3 * left_w) // 4, r_canvas_h + int(0.65 * btn_h)],
                    fill=(0, 0, 0),
                )

            # r_colors: swatches across x=left_w..width, y=r_canvas.h (tuxpaint.c:902-905, 9336-9342)
            swatch_palette = [
                (0, 0, 0), (80, 80, 80), (160, 160, 160), (255, 255, 255),
                (220, 30, 30), (245, 130, 30), (245, 225, 30), (130, 220, 40),
                (20, 175, 50), (20, 190, 190), (30, 130, 235), (30, 50, 210),
                (140, 40, 210), (220, 40, 200), (245, 150, 195), (140, 75, 25),
                (210, 170, 110),
            ]
            r_colors_w = width - left_w
            n_colors = len(swatch_palette)
            col_w = max(4, r_colors_w // n_colors)
            c_up = Image.open(io.BytesIO(zf.read("assets/data/images/ui/color_btn_up.png"))).convert("RGB")
            c_dn = Image.open(io.BytesIO(zf.read("assets/data/images/ui/color_btn_down.png"))).convert("RGB")
            for ci, rgb in enumerate(swatch_palette):
                cx = left_w + ci * col_w
                cw = (width - cx) if ci == n_colors - 1 else col_w
                base_tile = (c_dn if ci == 0 else c_up).resize((cw, btn_h), Image.BILINEAR)
                canvas.paste(base_tile, (cx, r_canvas_h))
                pad_x = max(2, cw // 5)
                pad_y = max(2, btn_h // 5)
                draw.ellipse(
                    [cx + pad_x, r_canvas_h + pad_y, cx + cw - pad_x, r_canvas_h + btn_h - pad_y],
                    fill=rgb,
                )

            # r_tuxarea: bottom strip y=r_colors.y + r_colors.h .. height (tuxpaint.c:948-950, 11794)
            tux_y = r_canvas_h + btn_h
            if tux_y < height:
                draw.rectangle([0, tux_y, width - 1, height - 1], fill=(255, 255, 255))
                tux_h = height - tux_y
                if tux_h >= 12:
                    draw.rectangle(
                        [max(4, left_w // 8), tux_y + 4, max(8, (3 * left_w) // 8), height - 4],
                        fill=(50, 50, 60),
                    )
                    draw.rectangle(
                        [left_w + 16, tux_y + tux_h // 3, min(width - 16, left_w + width // 3), tux_y + (2 * tux_h) // 3],
                        fill=(30, 30, 30),
                    )

    buf = io.BytesIO()
    canvas.save(buf, format="PNG")
    return buf.getvalue()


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
            + "it sounds warmer and more natural than Edge-TTS vi-VN-HoaiMyNeural. "
            + "Missing clips were recovered from ftm-languagepacks, while Candy Memory "
            + "and Tux Paint are re-voiced with VieNeu-TTS Trúc Ly.\n" * 5
        )
    write_vieneu_selection_doc(kids_dir, valid=True)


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
