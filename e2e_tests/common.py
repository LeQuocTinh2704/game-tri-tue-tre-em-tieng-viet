"""
Shared low-RAM verification helpers for kids_games_vi E2E suite.
"""

from __future__ import annotations

import array
import gc
import hashlib
import io
import os
import re
import struct
import subprocess
import sys
import unicodedata
import zipfile
from dataclasses import dataclass, field
from typing import Any, Dict, Iterator, List, Optional, Tuple

import imageio_ffmpeg
import mutagen.mp3
import mutagen.oggvorbis
from fontTools.ttLib import TTFont

from e2e_tests import (
    APK_FILENAMES,
    DEFAULT_ANDROID_JAR,
    DEFAULT_JDK_BIN,
    DEFAULT_KEYSTORE,
    DEFAULT_PLATFORM_TOOLS,
    DEFAULT_SDK_TOOLS,
    EXPECTED_CERT_SHA256,
    R5_APKSIGNER_VERIFY_JVM_ARGS,
    VI_CHARSET_146,
)


@dataclass
class CheckResult:
    check_id: str
    apk_key: str
    tier: int
    status: str  # "PASS", "FAIL", "SKIP"
    message: str
    details: Optional[Dict[str, Any]] = field(default=None)

    def to_dict(self) -> Dict[str, Any]:
        out: Dict[str, Any] = {
            "check_id": self.check_id,
            "apk_key": self.apk_key,
            "tier": self.tier,
            "status": self.status,
            "message": self.message,
        }
        if self.details is not None:
            out["details"] = self.details
        return out


@dataclass
class ToolPaths:
    java_exe: str
    javac_exe: str
    aapt2_exe: str
    zipalign_exe: str
    apksigner_jar: str
    adb_exe: str
    dexdump_exe: str
    android_jar: str
    ffmpeg_exe: str
    keystore: str


def discover_tools(overrides: Optional[Dict[str, str]] = None) -> ToolPaths:
    """Resolve Android SDK, JDK, ADB, and FFmpeg binary paths."""
    ffmpeg_bin = ""
    try:
        ffmpeg_bin = imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        ffmpeg_bin = "ffmpeg"

    paths = ToolPaths(
        java_exe=os.path.join(DEFAULT_JDK_BIN, "java.exe"),
        javac_exe=os.path.join(DEFAULT_JDK_BIN, "javac.exe"),
        aapt2_exe=os.path.join(DEFAULT_SDK_TOOLS, "aapt2.exe"),
        zipalign_exe=os.path.join(DEFAULT_SDK_TOOLS, "zipalign.exe"),
        apksigner_jar=os.path.join(DEFAULT_SDK_TOOLS, "lib", "apksigner.jar"),
        adb_exe=os.path.join(DEFAULT_PLATFORM_TOOLS, "adb.exe"),
        dexdump_exe=os.path.join(DEFAULT_SDK_TOOLS, "dexdump.exe"),
        android_jar=DEFAULT_ANDROID_JAR,
        ffmpeg_exe=ffmpeg_bin,
        keystore=DEFAULT_KEYSTORE,
    )
    if overrides:
        for key, val in overrides.items():
            if hasattr(paths, key):
                setattr(paths, key, val)
    return paths


def resolve_apk_keys(apk_filter: str) -> List[str]:
    if apk_filter == "all":
        return ["ftm", "tux", "candy"]
    if apk_filter in APK_FILENAMES:
        return [apk_filter]
    raise ValueError(f"Unknown apk filter: {apk_filter!r}")


def run_cmd(
    cmd: List[str],
    timeout: int = 60,
    cwd: Optional[str] = None,
    input_bytes: Optional[bytes] = None,
) -> Tuple[int, str, str]:
    """Run a single subprocess strictly sequentially and return (rc, stdout, stderr)."""
    try:
        if input_bytes is not None:
            proc = subprocess.run(
                cmd,
                input=input_bytes,
                capture_output=True,
                timeout=timeout,
                cwd=cwd,
            )
            stdout = proc.stdout.decode("utf-8", errors="replace")
            stderr = proc.stderr.decode("utf-8", errors="replace")
        else:
            proc = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=timeout,
                cwd=cwd,
            )
            stdout = proc.stdout or ""
            stderr = proc.stderr or ""
        return proc.returncode, stdout, stderr
    except subprocess.TimeoutExpired as exc:
        return 124, "", f"Command timed out after {timeout}s: {' '.join(cmd)} ({exc})"
    except FileNotFoundError as exc:
        return 127, "", f"Executable not found: {exc}"


def sha256_file_streaming(path: str, chunk_size: int = 1024 * 1024) -> str:
    """Compute SHA-256 in 1 MB streaming chunks (R5 low-RAM)."""
    h = hashlib.sha256()
    with open(path, "rb") as fp:
        while True:
            chunk = fp.read(chunk_size)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def is_nfc(text: str) -> bool:
    return unicodedata.is_normalized("NFC", text)


def iter_json_strings(obj: Any, path: str = "$") -> Iterator[Tuple[str, str]]:
    if isinstance(obj, str):
        yield path, obj
    elif isinstance(obj, list):
        for idx, item in enumerate(obj):
            yield from iter_json_strings(item, f"{path}[{idx}]")
    elif isinstance(obj, dict):
        for k, v in obj.items():
            if isinstance(k, str):
                yield f"{path}.{k}<key>", k
            yield from iter_json_strings(v, f"{path}.{k}")


class OggVorbisParser:
    """Pure-Python Ogg Vorbis header & duration parser."""

    def __init__(self, data: bytes):
        self.raw_data = data
        self.channels: int = 0
        self.sample_rate: int = 0
        self.bitrate_nominal: int = 0
        self.total_samples: int = 0
        self.duration_seconds: float = 0.0
        self._parse()

    def _parse(self) -> None:
        if len(self.raw_data) < 58:
            raise ValueError(f"Ogg data too short: {len(self.raw_data)} bytes")
        if self.raw_data[:4] != b"OggS":
            raise ValueError(f"Invalid Ogg capture pattern: {self.raw_data[:4]!r}")

        num_segs = self.raw_data[26]
        if 27 + num_segs > len(self.raw_data):
            raise ValueError("Truncated Ogg segment table")
        segs = self.raw_data[27 : 27 + num_segs]
        payload_offset = 27 + num_segs
        payload_len = sum(segs)
        if payload_offset + payload_len > len(self.raw_data):
            raise ValueError("Truncated Ogg identification page")
        id_packet = self.raw_data[payload_offset : payload_offset + payload_len]

        if len(id_packet) < 28 or not id_packet.startswith(b"\x01vorbis"):
            raise ValueError("First page payload is not a Vorbis identification header")

        (
            _v_ver,
            self.channels,
            self.sample_rate,
            _max_br,
            self.bitrate_nominal,
            _min_br,
        ) = struct.unpack("<IBIiii", id_packet[7:28])

        if self.sample_rate <= 0:
            raise ValueError(f"Invalid Vorbis sample rate: {self.sample_rate}")

        last_pos = self.raw_data.rfind(b"OggS")
        if last_pos == -1 or last_pos + 14 > len(self.raw_data):
            raise ValueError("Could not find terminating Ogg page")

        self.total_samples = struct.unpack("<Q", self.raw_data[last_pos + 6 : last_pos + 14])[0]
        self.duration_seconds = self.total_samples / float(self.sample_rate)

    def is_likely_silent(self) -> bool:
        if self.total_samples == 0 or len(self.raw_data) < 256:
            return True
        sample = self.raw_data[100 : min(len(self.raw_data), 2000)]
        return len(set(sample)) < 10


class ApkZipInspector:
    """Streaming APK ZIP alignment and Signing Block v2/v3 parser."""

    SIGNING_BLOCK_MAGIC = b"APK Sig Block 42"
    ID_V2_SIGNING = 0x7109871A
    ID_V3_SIGNING = 0xF05368C0

    @staticmethod
    def verify_zip_alignment(file_path: str, alignment: int = 4) -> Dict[str, Any]:
        results: Dict[str, Any] = {
            "is_aligned": True,
            "total_entries": 0,
            "stored_entries": 0,
            "misaligned_entries": [],
        }
        with open(file_path, "rb") as f:
            with zipfile.ZipFile(f, "r") as zf:
                infolist = zf.infolist()
                results["total_entries"] = len(infolist)
                for info in infolist:
                    lho = info.header_offset
                    f.seek(lho)
                    fixed_header = f.read(30)
                    if len(fixed_header) < 30:
                        raise ValueError(f"Truncated local header at {lho}")
                    sig, _ver, _flag, method, _t, _d, _crc, _csz, _usz, n_len, e_len = struct.unpack(
                        "<IHHHHHIIIHH", fixed_header
                    )
                    if sig != 0x04034B50:
                        raise ValueError(f"Bad local header signature 0x{sig:08x} at {lho}")
                    if method == 0:
                        results["stored_entries"] += 1
                        data_offset = lho + 30 + n_len + e_len
                        target_align = 4096 if info.filename.endswith(".so") else alignment
                        if data_offset % target_align != 0:
                            results["is_aligned"] = False
                            results["misaligned_entries"].append(
                                {
                                    "filename": info.filename,
                                    "offset": data_offset,
                                    "target_align": target_align,
                                    "mod": data_offset % target_align,
                                }
                            )
        return results

    @staticmethod
    def parse_signing_block(file_path: str) -> Optional[Dict[str, Any]]:
        with open(file_path, "rb") as f:
            f.seek(0, 2)
            file_size = f.tell()
            search_len = min(65536, file_size)
            f.seek(file_size - search_len)
            tail = f.read(search_len)
            eocd_idx = tail.rfind(b"PK\x05\x06")
            if eocd_idx == -1:
                raise ValueError("ZIP End of Central Directory (EOCD) not found")
            eocd_pos = file_size - search_len + eocd_idx
            f.seek(eocd_pos)
            eocd_data = f.read(22)
            if len(eocd_data) < 22:
                raise ValueError("Truncated EOCD")
            _sig, _disk, _cd_disk, _de, _te, _cd_sz, cd_offset, _clen = struct.unpack(
                "<IHHHHIIH", eocd_data
            )
            if cd_offset < 24:
                return None
            f.seek(cd_offset - 24)
            trailing = f.read(24)
            size2, magic = struct.unpack("<Q16s", trailing)
            if magic != ApkZipInspector.SIGNING_BLOCK_MAGIC:
                return None
            block_start = cd_offset - size2 - 8
            if block_start < 0:
                raise ValueError("Invalid APK Signing Block size")
            f.seek(block_start)
            size1 = struct.unpack("<Q", f.read(8))[0]
            if size1 != size2:
                raise ValueError("APK Signing Block size mismatch")
            pairs_data = f.read(size1 - 24)
            pos = 0
            pair_ids = set()
            while pos + 12 <= len(pairs_data):
                pair_len = struct.unpack("<Q", pairs_data[pos : pos + 8])[0]
                pos += 8
                pair_id = struct.unpack("<I", pairs_data[pos : pos + 4])[0]
                pos += 4
                pos += pair_len - 4
                pair_ids.add(pair_id)
            return {
                "has_v2_signature": ApkZipInspector.ID_V2_SIGNING in pair_ids,
                "has_v3_signature": ApkZipInspector.ID_V3_SIGNING in pair_ids,
            }


def parse_aapt2_badging(apk_path: str, tools: ToolPaths) -> Dict[str, Any]:
    """Run aapt2 dump badging and parse package, sdk, launchable-activity, native-code."""
    rc, stdout, stderr = run_cmd([tools.aapt2_exe, "dump", "badging", apk_path], timeout=30)
    if rc != 0:
        raise RuntimeError(f"aapt2 dump badging failed (rc={rc}): {stderr.strip()}")

    info: Dict[str, Any] = {
        "package": "",
        "version_code": "",
        "version_name": "",
        "sdk_version": None,
        "target_sdk_version": None,
        "launchable_activities": [],
        "native_codes": [],
        "raw_output": stdout,
    }
    pkg_m = re.search(
        r"package:\s+name='([^']+)'\s+versionCode='([^']*)'\s+versionName='([^']*)'",
        stdout,
    )
    if pkg_m:
        info["package"] = pkg_m.group(1)
        info["version_code"] = pkg_m.group(2)
        info["version_name"] = pkg_m.group(3)

    sdk_m = re.search(r"sdkVersion:'(\d+)'", stdout)
    if sdk_m:
        info["sdk_version"] = int(sdk_m.group(1))

    tsdk_m = re.search(r"targetSdkVersion:'(\d+)'", stdout)
    if tsdk_m:
        info["target_sdk_version"] = int(tsdk_m.group(1))

    for act_m in re.finditer(r"launchable-activity:\s+name='([^']+)'", stdout):
        info["launchable_activities"].append(act_m.group(1))

    nc_line = re.search(r"native-code:\s+(.+)", stdout)
    if nc_line:
        info["native_codes"] = re.findall(r"'([^']+)'", nc_line.group(1))

    return info


def parse_aapt2_manifest_xmltree(apk_path: str, tools: ToolPaths) -> str:
    rc, stdout, stderr = run_cmd(
        [tools.aapt2_exe, "dump", "xmltree", "--file", "AndroidManifest.xml", apk_path],
        timeout=30,
    )
    if rc != 0:
        raise RuntimeError(f"aapt2 dump xmltree failed (rc={rc}): {stderr.strip()}")
    return stdout


def check_activity_exported(
    xmltree_text: str,
    target_activity: str,
    package_name: Optional[str] = None,
) -> Tuple[bool, Optional[bool]]:
    """
    Parse aapt2 xmltree output for AndroidManifest.xml and check whether
    the specified <activity> has android:exported=true.
    Returns (activity_found, exported_bool_or_none).
    """
    lines = xmltree_text.splitlines()
    activity_blocks: List[Tuple[str, Optional[bool]]] = []
    in_activity = False
    activity_indent = 0
    cur_name = ""
    cur_exported: Optional[bool] = None

    def _flush() -> None:
        nonlocal in_activity, cur_name, cur_exported
        if in_activity:
            activity_blocks.append((cur_name, cur_exported))
        in_activity = False
        cur_name = ""
        cur_exported = None

    for line in lines:
        stripped = line.lstrip(" ")
        indent = len(line) - len(stripped)
        if in_activity and stripped.startswith("E:") and indent <= activity_indent:
            _flush()
        if stripped.startswith("E: activity "):
            _flush()
            in_activity = True
            activity_indent = indent
            continue
        if in_activity and indent > activity_indent and stripped.startswith("A:"):
            # Only match direct attributes of this activity element (next indent level: +2 spaces)
            if indent == activity_indent + 2:
                if ":name(" in stripped or "android:name" in stripped:
                    m = re.search(r'="([^"]+)"', stripped)
                    if m:
                        cur_name = m.group(1)
                elif ":exported(" in stripped or "android:exported" in stripped:
                    if re.search(r"(?:=true\b|\)0xffffffff\b|=-1\b)", stripped):
                        cur_exported = True
                    elif re.search(r"(?:=false\b|\)0x0\b)", stripped):
                        cur_exported = False
    _flush()

    short_target = target_activity
    if package_name and target_activity.startswith(package_name):
        short_target = target_activity[len(package_name) :]
    tail_target = "." + target_activity.split(".")[-1]

    for name, exported in activity_blocks:
        if name in (target_activity, short_target, tail_target, target_activity.split(".")[-1]):
            return True, exported
        if package_name and name.startswith(".") and (package_name + name) == target_activity:
            return True, exported
    return False, None


def verify_zipalign(apk_path: str, tools: ToolPaths) -> Tuple[bool, str]:
    """Run zipalign -c -v 4 AND pure-Python ApkZipInspector check."""
    rc, stdout, stderr = run_cmd([tools.zipalign_exe, "-c", "-v", "4", apk_path], timeout=60)
    if rc != 0:
        msg = (stderr or stdout).strip()[:300]
        return False, f"zipalign -c -v 4 failed (rc={rc}): {msg}"
    try:
        inspect_res = ApkZipInspector.verify_zip_alignment(apk_path, 4)
        if not inspect_res["is_aligned"]:
            bad = inspect_res["misaligned_entries"][:3]
            return False, f"ApkZipInspector found misaligned stored entries: {bad}"
        return True, (
            f"zipalign OK ({inspect_res['total_entries']} entries, "
            f"{inspect_res['stored_entries']} stored)"
        )
    except Exception as exc:
        return False, f"ApkZipInspector error: {exc}"


def verify_apksigner(
    apk_path: str,
    tools: ToolPaths,
    expected_cert_sha256: str = EXPECTED_CERT_SHA256,
) -> Tuple[bool, Dict[str, Any], str]:
    """Run apksigner.jar verify with R5 JVM memory caps and check v1+v2+v3 + cert digest."""
    cmd = (
        [tools.java_exe]
        + R5_APKSIGNER_VERIFY_JVM_ARGS
        + [
            "-jar",
            tools.apksigner_jar,
            "verify",
            "--min-sdk-version",
            "21",
            "--verbose",
            "--print-certs",
            apk_path,
        ]
    )
    rc, stdout, stderr = run_cmd(cmd, timeout=60)
    info: Dict[str, Any] = {
        "rc": rc,
        "verifies": False,
        "v1": False,
        "v2": False,
        "v3": False,
        "num_signers": 0,
        "cert_sha256": "",
    }
    if rc != 0:
        return False, info, f"apksigner verify failed (rc={rc}): {(stderr or stdout).strip()[:300]}"

    info["verifies"] = "Verifies" in stdout
    info["v1"] = "Verified using v1 scheme (JAR signing): true" in stdout
    info["v2"] = "Verified using v2 scheme (APK Signature Scheme v2): true" in stdout
    info["v3"] = "Verified using v3 scheme (APK Signature Scheme v3): true" in stdout

    m_signers = re.search(r"Number of signers:\s*(\d+)", stdout)
    if m_signers:
        info["num_signers"] = int(m_signers.group(1))

    m_sha = re.search(r"Signer #1 certificate SHA-256 digest:\s*([0-9a-fA-F]{64})", stdout)
    if m_sha:
        info["cert_sha256"] = m_sha.group(1).lower()

    problems = []
    if not info["verifies"]:
        problems.append("missing 'Verifies'")
    if not (info["v1"] and info["v2"] and info["v3"]):
        problems.append(f"schemes v1={info['v1']}, v2={info['v2']}, v3={info['v3']}")
    if info["num_signers"] != 1:
        problems.append(f"num_signers={info['num_signers']} != 1")
    if expected_cert_sha256 and info["cert_sha256"] != expected_cert_sha256.lower():
        problems.append(
            f"cert sha256 {info['cert_sha256']!r} != expected {expected_cert_sha256.lower()!r}"
        )

    if problems:
        return False, info, "apksigner mismatch: " + "; ".join(problems)
    return True, info, f"v1+v2+v3 verified, 1 signer ({info['cert_sha256'][:12]}...)"


def verify_font_vn_coverage(
    font_bytes: bytes, required_chars: str = VI_CHARSET_146
) -> Tuple[bool, List[str]]:
    """Check TTF/OTF glyph coverage for all 146 Vietnamese NFC characters."""
    tt = TTFont(io.BytesIO(font_bytes))
    try:
        cmap = tt.getBestCmap() or {}
        missing = [ch for ch in required_chars if ord(ch) not in cmap]
        return len(missing) == 0, missing
    finally:
        tt.close()


def verify_ogg_bytes(
    data: bytes,
    tools: ToolPaths,
    expected_sr: int = 44100,
    expected_ch: int = 1,
    min_bytes: int = 1024,
    min_dur: float = 0.1,
    max_dur: float = 20.0,
    run_ffmpeg: bool = True,
) -> Tuple[bool, str, Dict[str, Any]]:
    meta: Dict[str, Any] = {"size": len(data)}
    if len(data) < min_bytes:
        return False, f"size {len(data)} < {min_bytes} B", meta
    try:
        parser = OggVorbisParser(data)
        meta["parser_sr"] = parser.sample_rate
        meta["parser_ch"] = parser.channels
        meta["parser_dur"] = parser.duration_seconds
        if parser.sample_rate != expected_sr:
            return False, f"sample_rate {parser.sample_rate} != {expected_sr}", meta
        if parser.channels != expected_ch:
            return False, f"channels {parser.channels} != {expected_ch}", meta
        if parser.is_likely_silent():
            return False, "audio appears silent/low-entropy", meta
        if not (min_dur <= parser.duration_seconds <= max_dur):
            return False, f"duration {parser.duration_seconds:.3f}s out of [{min_dur}, {max_dur}]", meta
    except Exception as exc:
        return False, f"OggVorbisParser error: {exc}", meta

    try:
        m = mutagen.oggvorbis.OggVorbis(io.BytesIO(data))
        meta["mutagen_sr"] = m.info.sample_rate
        meta["mutagen_ch"] = m.info.channels
        meta["mutagen_dur"] = m.info.length
        if m.info.sample_rate != expected_sr or m.info.channels != expected_ch:
            return (
                False,
                f"mutagen mismatch sr={m.info.sample_rate}, ch={m.info.channels}",
                meta,
            )
    except Exception as exc:
        return False, f"mutagen OggVorbis error: {exc}", meta

    if run_ffmpeg:
        ok_pcm, msg_pcm, peak = _decode_ffmpeg_pcm_non_silent(data, "ogg", tools)
        meta["pcm_peak"] = peak
        if not ok_pcm:
            return False, msg_pcm, meta

    return True, "OK", meta


def _decode_ffmpeg_pcm_non_silent(
    data: bytes,
    fmt: str,
    tools: ToolPaths,
    min_peak: int = 32,
) -> Tuple[bool, str, int]:
    """
    Single sequential ffmpeg call decoding compressed audio to low-RAM 8 kHz mono s16le PCM
    to verify both container/stream integrity and non-silent audio peak (>= -60 dBFS).
    """
    cmd = [
        tools.ffmpeg_exe,
        "-v",
        "error",
        "-f",
        fmt,
        "-i",
        "pipe:0",
        "-f",
        "s16le",
        "-ac",
        "1",
        "-ar",
        "8000",
        "pipe:1",
    ]
    try:
        proc = subprocess.run(cmd, input=data, capture_output=True, timeout=30)
    except subprocess.TimeoutExpired as exc:
        return False, f"ffmpeg decode timed out: {exc}", 0
    except FileNotFoundError as exc:
        return False, f"ffmpeg executable not found: {exc}", 0

    err_text = proc.stderr.decode("utf-8", errors="replace").strip()
    if proc.returncode != 0 or err_text:
        return False, f"ffmpeg decode failed (rc={proc.returncode}): {err_text[:200]}", 0

    pcm_bytes = proc.stdout
    even_len = len(pcm_bytes) - (len(pcm_bytes) % 2)
    if even_len == 0:
        return False, "ffmpeg decoded empty PCM stream", 0

    samples = array.array("h")
    samples.frombytes(pcm_bytes[:even_len])
    if sys.byteorder != "little":
        samples.byteswap()
    peak = max(abs(min(samples)), abs(max(samples)))
    if peak < min_peak:
        return False, f"audio appears digitally silent (PCM peak={peak} < {min_peak})", peak
    return True, "OK", peak


def verify_mp3_bytes(
    data: bytes,
    tools: ToolPaths,
    expected_sr: int = 44100,
    expected_ch: int = 1,
    min_bytes: int = 1024,
    min_bitrate: int = 48000,
    min_dur: float = 0.1,
    max_dur: float = 15.0,
    run_ffmpeg: bool = True,
) -> Tuple[bool, str, Dict[str, Any]]:
    meta: Dict[str, Any] = {"size": len(data)}
    if len(data) < min_bytes:
        return False, f"size {len(data)} < {min_bytes} B", meta
    try:
        m = mutagen.mp3.MP3(io.BytesIO(data))
        meta["sr"] = m.info.sample_rate
        meta["ch"] = m.info.channels
        meta["bitrate"] = m.info.bitrate
        meta["dur"] = m.info.length
        if m.info.sample_rate != expected_sr:
            return False, f"sample_rate {m.info.sample_rate} != {expected_sr}", meta
        if m.info.channels != expected_ch:
            return False, f"channels {m.info.channels} != {expected_ch}", meta
        if m.info.bitrate < min_bitrate:
            return False, f"bitrate {m.info.bitrate} < {min_bitrate}", meta
        if not (min_dur <= m.info.length <= max_dur):
            return False, f"duration {m.info.length:.3f}s out of [{min_dur}, {max_dur}]", meta
    except Exception as exc:
        return False, f"mutagen MP3 error: {exc}", meta

    if run_ffmpeg:
        ok_pcm, msg_pcm, peak = _decode_ffmpeg_pcm_non_silent(data, "mp3", tools)
        meta["pcm_peak"] = peak
        if not ok_pcm:
            return False, msg_pcm, meta

    return True, "OK", meta


def discover_ftm_web_root(zf: zipfile.ZipFile) -> Tuple[str, str]:
    """
    Dynamically locate **/lang/vietnamese/ftm_vietnamese.json inside an FTM APK.
    Supports Capacitor (assets/public/...), android-sdk-mini WebView (assets/ftm/... or assets/...), etc.
    Returns (web_root_prefix_with_trailing_slash, json_entry_name).
    """
    suffix = "lang/vietnamese/ftm_vietnamese.json"
    matches = [
        name for name in zf.namelist()
        if name.endswith(suffix) and (name == suffix or name.endswith("/" + suffix))
    ]
    asset_matches = [m for m in matches if m.startswith("assets/")]
    chosen = asset_matches if asset_matches else matches
    if len(chosen) != 1:
        raise ValueError(
            f"Expected exactly 1 '{suffix}' entry in APK, found {len(chosen)}: {chosen}"
        )
    json_entry = chosen[0]
    web_root = json_entry[: len(json_entry) - len(suffix)]
    return web_root, json_entry


def iter_apk_dex_entries(apk_path: str) -> Iterator[Tuple[str, bytes]]:
    """Yield (dex_name, raw_bytes) one at a time, collecting garbage between entries."""
    with zipfile.ZipFile(apk_path, "r") as zf:
        dex_names = sorted(
            n for n in zf.namelist() if re.fullmatch(r"classes\d*\.dex", n)
        )
        for name in dex_names:
            data = zf.read(name)
            yield name, data
            del data
            gc.collect()
