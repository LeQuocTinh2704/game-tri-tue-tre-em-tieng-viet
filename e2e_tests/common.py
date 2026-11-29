"""
Shared low-RAM verification helpers for kids_games_vi E2E suite.
"""

from __future__ import annotations

import array
import gc
import hashlib
import io
import json
import os
import re
import shutil
import struct
import subprocess
import sys
import unicodedata
import zipfile
import zlib
from dataclasses import dataclass, field
from typing import Any, Dict, Iterator, List, Optional, Tuple

import imageio_ffmpeg
import mutagen.mp3
import mutagen.oggvorbis
from fontTools.ttLib import TTFont

from e2e_tests import (
    APK_FILENAMES,
    BASELINE_SNAPSHOT_UTC,
    DEFAULT_ANDROID_JAR,
    DEFAULT_BASELINE_SNAPSHOT,
    DEFAULT_GCOMPRIS_DIR,
    DEFAULT_JDK_BIN,
    DEFAULT_KEYSTORE,
    DEFAULT_PLATFORM_TOOLS,
    DEFAULT_SDK_TOOLS,
    EXPECTED_CERT_SHA256,
    FORBIDDEN_AD_SDK_MARKERS,
    FORBIDDEN_OFFLINE_PERMISSIONS,
    GCOMPRIS_ALLOWED_BASELINE_PERMISSIONS,
    R5_APKSIGNER_VERIFY_JVM_ARGS,
    VI_CHARSET_146,
    VIENEU_VOICE_ID,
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
        return ["ftm", "tux", "candy", "gcompris"]
    if apk_filter in APK_FILENAMES:
        return [apk_filter]
    raise ValueError(f"Unknown apk filter: {apk_filter!r}")


def resolve_apk_path(
    kids_dir: str,
    apk_key: str,
    gcompris_apk: Optional[str] = None,
) -> str:
    if apk_key == "gcompris":
        if gcompris_apk:
            return gcompris_apk
        local_candidate = os.path.join(kids_dir, "GCompris-TiengViet-FullVoice.apk")
        if os.path.isfile(local_candidate):
            return local_candidate
        rel_candidate = os.path.normpath(os.path.join(kids_dir, APK_FILENAMES["gcompris"]))
        if os.path.isfile(rel_candidate):
            return rel_candidate
        return rel_candidate
    if apk_key not in APK_FILENAMES:
        raise ValueError(f"Unknown apk key: {apk_key!r}")
    return os.path.join(kids_dir, APK_FILENAMES[apk_key])


def resolve_gcompris_dir(
    kids_dir: str,
    gcompris_apk: Optional[str] = None,
) -> str:
    sibling = os.path.normpath(os.path.join(kids_dir, "..", "GCompris-qt-vi"))
    if os.path.isdir(sibling):
        return sibling
    local_gc = os.path.join(kids_dir, "GCompris-qt-vi")
    if os.path.isdir(local_gc):
        return local_gc
    if gcompris_apk:
        parent = os.path.dirname(os.path.dirname(os.path.abspath(gcompris_apk)))
        if os.path.isdir(parent):
            return parent
    return DEFAULT_GCOMPRIS_DIR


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

        search_end = len(self.raw_data)
        total_samples: Optional[int] = None
        while search_end >= 14:
            pos = self.raw_data.rfind(b"OggS", 0, search_end)
            if pos == -1:
                break
            if pos + 14 <= len(self.raw_data):
                granule = struct.unpack("<Q", self.raw_data[pos + 6 : pos + 14])[0]
                if granule != 0xFFFFFFFFFFFFFFFF:
                    total_samples = granule
                    break
            search_end = pos

        if total_samples is None:
            raise ValueError("Could not find terminating Ogg page with valid granule position")

        self.total_samples = total_samples
        self.duration_seconds = self.total_samples / float(self.sample_rate)

    _SILENCE_PCM_CACHE: Dict[str, bool] = {}

    @staticmethod
    def _find_ffmpeg_exe() -> Optional[str]:
        exe = shutil.which("ffmpeg")
        if exe:
            return exe
        try:
            import imageio_ffmpeg
            return imageio_ffmpeg.get_ffmpeg_exe()
        except Exception:
            return None

    def is_likely_silent(self, ffmpeg_exe: Optional[str] = None, min_pcm_peak: int = 32) -> bool:
        if self.total_samples == 0 or len(self.raw_data) < 256:
            return True

        exe = ffmpeg_exe or self._find_ffmpeg_exe()
        if exe:
            digest = hashlib.sha256(self.raw_data).hexdigest()
            cached = self._SILENCE_PCM_CACHE.get(digest)
            if cached is not None:
                return cached
            try:
                proc = subprocess.run(
                    [
                        exe,
                        "-v",
                        "error",
                        "-f",
                        "ogg",
                        "-i",
                        "pipe:0",
                        "-f",
                        "s16le",
                        "-ac",
                        "1",
                        "-ar",
                        str(self.sample_rate),
                        "pipe:1",
                    ],
                    input=self.raw_data,
                    capture_output=True,
                    timeout=30,
                )
                if proc.returncode == 0 and proc.stdout:
                    even_len = len(proc.stdout) - (len(proc.stdout) % 2)
                    if even_len == 0:
                        is_sil = True
                    else:
                        samples = array.array("h")
                        samples.frombytes(proc.stdout[:even_len])
                        if sys.byteorder != "little":
                            samples.byteswap()
                        peak = max(abs(min(samples)), abs(max(samples)))
                        is_sil = peak < min_pcm_peak
                    if len(self._SILENCE_PCM_CACHE) > 512:
                        self._SILENCE_PCM_CACHE.clear()
                    self._SILENCE_PCM_CACHE[digest] = is_sil
                    return is_sil
            except Exception:
                pass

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


def _normalize_activity_name(raw_name: str, package_name: Optional[str]) -> str:
    if not raw_name:
        return ""
    if package_name and raw_name.startswith("."):
        return package_name + raw_name
    if package_name and "." not in raw_name:
        return f"{package_name}.{raw_name}"
    return raw_name


def parse_aapt2_launcher_activities(
    xmltree_text: str,
    package_name: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Parse `aapt2 dump xmltree --file AndroidManifest.xml` to inspect every <activity>,
    its android:exported attribute, and its <intent-filter> action/category pairs.
    """
    activities: Dict[str, Dict[str, Any]] = {}
    main_launchers: List[str] = []
    exported_acts: List[str] = []

    in_activity = False
    activity_indent = 0
    cur_name = ""
    cur_exported: Optional[bool] = None
    cur_filters: List[Dict[str, List[str]]] = []

    in_filter = False
    filter_indent = 0
    cur_actions: List[str] = []
    cur_categories: List[str] = []
    cur_tag = ""

    def _flush_filter() -> None:
        nonlocal in_filter, cur_actions, cur_categories, cur_tag
        if in_filter:
            cur_filters.append({"actions": cur_actions, "categories": cur_categories})
        in_filter = False
        cur_actions = []
        cur_categories = []
        cur_tag = ""

    def _flush_activity() -> None:
        nonlocal in_activity, cur_name, cur_exported, cur_filters
        _flush_filter()
        if in_activity and cur_name:
            norm = _normalize_activity_name(cur_name, package_name)
            activities[norm] = {
                "raw_name": cur_name,
                "exported": cur_exported,
                "intent_filters": cur_filters,
            }
            if cur_exported is True and norm not in exported_acts:
                exported_acts.append(norm)
            for flt in cur_filters:
                if (
                    "android.intent.action.MAIN" in flt["actions"]
                    and "android.intent.category.LAUNCHER" in flt["categories"]
                ):
                    if norm not in main_launchers:
                        main_launchers.append(norm)
        in_activity = False
        cur_name = ""
        cur_exported = None
        cur_filters = []

    for line in xmltree_text.splitlines():
        stripped = line.lstrip(" ")
        indent = len(line) - len(stripped)

        if in_filter and stripped.startswith("E:") and indent <= filter_indent:
            _flush_filter()
        if in_activity and stripped.startswith("E:") and indent <= activity_indent:
            _flush_activity()

        if (
            stripped.startswith("E: activity ")
            or stripped == "E: activity"
            or stripped.startswith("E: activity-alias ")
            or stripped == "E: activity-alias"
        ):
            _flush_activity()
            in_activity = True
            activity_indent = indent
            continue

        if not in_activity:
            continue

        if stripped.startswith("E: intent-filter"):
            _flush_filter()
            in_filter = True
            filter_indent = indent
            cur_tag = ""
            continue

        if in_filter and stripped.startswith("E: ") and indent > filter_indent:
            tag_name = stripped[3:].split(" ", 1)[0].strip()
            cur_tag = tag_name
            continue

        if stripped.startswith("A:"):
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
            elif in_filter and cur_tag in ("action", "category"):
                if ":name(" in stripped or "android:name" in stripped:
                    m = re.search(r'="([^"]+)"', stripped)
                    if m:
                        if cur_tag == "action":
                            cur_actions.append(m.group(1))
                        else:
                            cur_categories.append(m.group(1))

    _flush_activity()
    return {
        "activities": activities,
        "main_launcher_activities": main_launchers,
        "exported_activities": exported_acts,
    }


def parse_aapt2_permissions(apk_path: str, tools: ToolPaths) -> List[str]:
    """Run `aapt2 dump permissions` and return declared uses-permission names."""
    rc, stdout, stderr = run_cmd([tools.aapt2_exe, "dump", "permissions", apk_path], timeout=30)
    if rc != 0:
        raise RuntimeError(f"aapt2 dump permissions failed (rc={rc}): {stderr.strip()}")
    perms: List[str] = []
    for m in re.finditer(r"uses-permission(?:-sdk-23)?:\s*name='([^']+)'", stdout):
        if m.group(1) not in perms:
            perms.append(m.group(1))
    return perms


def check_offline_and_adfree(
    apk_path: str,
    apk_key: str,
    tools: ToolPaths,
) -> Tuple[bool, str]:
    """
    Verify offline & ad-free compliance via `aapt2 dump permissions` and streaming
    `classes*.dex` ad/analytics SDK marker scan.
    """
    probs: List[str] = []
    try:
        perms = parse_aapt2_permissions(apk_path, tools)
    except Exception as exc:
        return False, f"aapt2 permissions error: {exc}"

    if apk_key == "gcompris":
        unexpected = [p for p in perms if p not in GCOMPRIS_ALLOWED_BASELINE_PERMISSIONS]
        if unexpected:
            probs.append(f"unexpected GCompris permissions: {unexpected}")
    else:
        bad_perms = [p for p in perms if p in FORBIDDEN_OFFLINE_PERMISSIONS]
        if bad_perms:
            probs.append(f"forbidden network/ad/location permissions: {bad_perms}")

    dex_hits: List[str] = []
    try:
        for dex_name, dex_bytes in iter_apk_dex_entries(apk_path):
            for marker in FORBIDDEN_AD_SDK_MARKERS:
                if marker in dex_bytes:
                    dex_hits.append(f"{dex_name}:{marker.decode('ascii', errors='replace')}")
    except Exception as exc:
        probs.append(f"dex scan error: {exc}")

    if dex_hits:
        probs.append(f"ad/tracker SDK markers in dex: {dex_hits[:5]}")

    if probs:
        return False, "; ".join(probs)
    return True, f"0 forbidden permissions ({len(perms)} declared) and 0 ad-SDK markers in classes*.dex"


def parse_aapt2_string_resources(
    apk_path: str,
    tools: ToolPaths,
) -> Dict[str, Dict[str, str]]:
    """
    Run `aapt2 dump resources` and parse `type string` entries into
    { "string/<key>": { "<config>": "<value>" } }.
    """
    rc, stdout, stderr = run_cmd([tools.aapt2_exe, "dump", "resources", apk_path], timeout=45)
    if rc != 0:
        raise RuntimeError(f"aapt2 dump resources failed (rc={rc}): {stderr.strip()}")

    strings: Dict[str, Dict[str, str]] = {}
    in_str_type = False
    cur_res: Optional[str] = None
    for line in stdout.splitlines():
        s = line.strip()
        if s.startswith("type string "):
            in_str_type = True
            cur_res = None
            continue
        if in_str_type and s.startswith("type ") and not s.startswith("type string "):
            in_str_type = False
            cur_res = None
            continue
        if not in_str_type:
            continue
        m_res = re.match(r"^resource\s+0x[0-9a-fA-F]+\s+(string/[^\s]+)", s)
        if m_res:
            cur_res = m_res.group(1)
            strings.setdefault(cur_res, {})
            continue
        m_cfg = re.match(r'^\(([^)]*)\)\s+"(.*)"$', s)
        if m_cfg and cur_res is not None:
            strings[cur_res][m_cfg.group(1)] = m_cfg.group(2)
    return strings


def extract_elf64_so_info(so_bytes: bytes) -> Dict[str, Any]:
    """
    Pure-Python ELF64 little-endian inspector parsing section headers, .dynsym/.dynstr,
    .rela.dyn (R_AARCH64_RELATIVE=1027), .data.rel.ro/.data string-pointer tables,
    and .rodata strings without external dependencies.
    """
    if len(so_bytes) < 64 or so_bytes[:4] != b"\x7fELF":
        raise ValueError("Not a valid ELF binary")
    if so_bytes[4] != 2 or so_bytes[5] != 1:
        raise ValueError(f"Unsupported ELF class/endian: class={so_bytes[4]} data={so_bytes[5]}")

    e_shoff = struct.unpack_from("<Q", so_bytes, 40)[0]
    e_shentsize, e_shnum, e_shstrndx = struct.unpack_from("<HHH", so_bytes, 58)
    if e_shoff == 0 or e_shnum == 0 or e_shoff + e_shnum * e_shentsize > len(so_bytes):
        raise ValueError("Truncated or missing ELF64 section headers")

    secs: List[Tuple[int, int, int, int, int, int, int, int, int, int]] = []
    for i in range(e_shnum):
        off = e_shoff + i * e_shentsize
        secs.append(struct.unpack_from("<IIQQQQIIQQ", so_bytes, off))

    if e_shstrndx >= len(secs):
        raise ValueError("Invalid ELF64 shstrndx")
    shstr_sec = secs[e_shstrndx]
    shstr = so_bytes[shstr_sec[4] : shstr_sec[4] + shstr_sec[5]]

    sec_map: Dict[str, Tuple[int, int, int, int, int, int, int, int, int, int]] = {}
    for s in secs:
        end = shstr.find(b"\x00", s[0])
        name = shstr[s[0] : end if end != -1 else len(shstr)].decode("ascii", errors="replace")
        sec_map[name] = s

    def _vaddr_to_off(va: int) -> Optional[int]:
        for s in secs:
            sh_type, sh_addr, sh_off, sh_sz = s[1], s[3], s[4], s[5]
            if sh_type != 8 and sh_addr <= va < sh_addr + sh_sz:
                return va - sh_addr + sh_off
        return None

    dynsyms: set = set()
    dynstr_sec = sec_map.get(".dynstr")
    dynsym_sec = sec_map.get(".dynsym")
    dynstr_bytes = b""
    if dynstr_sec:
        dynstr_bytes = so_bytes[dynstr_sec[4] : dynstr_sec[4] + dynstr_sec[5]]
    if dynsym_sec and dynstr_bytes:
        for pos in range(dynsym_sec[4], dynsym_sec[4] + dynsym_sec[5], 24):
            if pos + 24 > len(so_bytes):
                break
            st_name = struct.unpack_from("<I", so_bytes, pos)[0]
            if st_name < len(dynstr_bytes):
                end = dynstr_bytes.find(b"\x00", st_name)
                sym = dynstr_bytes[st_name : end if end != -1 else len(dynstr_bytes)].decode(
                    "ascii", errors="replace"
                )
                if sym:
                    dynsyms.add(sym)

    ro_sec = sec_map.get(".rodata")
    rodata_bytes = so_bytes[ro_sec[4] : ro_sec[4] + ro_sec[5]] if ro_sec else b""

    def _read_rodata_cstr(va: int) -> Optional[str]:
        if not ro_sec:
            return None
        if not (ro_sec[3] <= va < ro_sec[3] + ro_sec[5]):
            return None
        off = _vaddr_to_off(va)
        if off is None:
            return None
        ro_end = ro_sec[4] + ro_sec[5]
        end = so_bytes.find(b"\x00", off, ro_end)
        if end == -1:
            return None
        try:
            return so_bytes[off:end].decode("utf-8")
        except UnicodeDecodeError:
            return None

    reloc_map: Dict[int, int] = {}
    rela_sec = sec_map.get(".rela.dyn")
    if rela_sec:
        for pos in range(rela_sec[4], rela_sec[4] + rela_sec[5], 24):
            if pos + 24 > len(so_bytes):
                break
            r_offset, r_info, r_addend = struct.unpack_from("<QQq", so_bytes, pos)
            if (r_info & 0xFFFFFFFF) == 1027:  # R_AARCH64_RELATIVE
                reloc_map[r_offset] = r_addend

    reloc_strings: List[str] = []
    seen_reloc = set()
    for _r_off, target_va in sorted(reloc_map.items()):
        s = _read_rodata_cstr(target_va)
        if s is not None and s not in seen_reloc:
            seen_reloc.add(s)
            reloc_strings.append(s)

    tables: List[List[str]] = []
    for sname in (".data.rel.ro", ".data"):
        sec = sec_map.get(sname)
        if not sec:
            continue
        cur: List[str] = []
        for va in range(sec[3], sec[3] + sec[5], 8):
            target = reloc_map.get(va)
            s = _read_rodata_cstr(target) if target is not None else None
            if s is not None:
                cur.append(s)
            else:
                if len(cur) >= 2:
                    tables.append(cur)
                cur = []
        if len(cur) >= 2:
            tables.append(cur)

    rodata_strings: List[str] = []
    for raw in rodata_bytes.split(b"\x00"):
        if raw:
            try:
                rodata_strings.append(raw.decode("utf-8"))
            except UnicodeDecodeError:
                pass

    return {
        "dynsyms": dynsyms,
        "dynstr_bytes": dynstr_bytes,
        "reloc_strings": reloc_strings,
        "rodata_strings": rodata_strings,
        "rodata_bytes": rodata_bytes,
        "tables": tables,
    }


def extract_elf64_rodata_tables(so_bytes: bytes) -> Tuple[List[List[str]], List[str]]:
    """Return (contiguous_rodata_pointer_tables, rodata_strings) from an ELF64 binary."""
    info = extract_elf64_so_info(so_bytes)
    return info["tables"], info["rodata_strings"]


class RccV2Reader:
    """Lightweight pure-Python Qt RCC Version 2 binary archive reader."""

    NODE_SIZE = 22

    def __init__(self, data: bytes):
        self.total_size = len(data)
        if self.total_size < 20:
            raise ValueError(f"RCC data too short: {self.total_size} bytes")
        magic, self.version, self.tree_off, self.data_off, self.names_off = struct.unpack(
            ">4sIIII", data[:20]
        )
        if magic != b"qres":
            raise ValueError(f"Invalid RCC magic: {magic!r}")
        if self.version != 2:
            raise ValueError(f"Unsupported RCC version: {self.version} (expected 2)")
        self.entries: Dict[str, bytes] = {}
        self.is_compressed_map: Dict[str, bool] = {}
        self.max_node_offset: int = 0
        self._parse(data)

    def _get_name(self, data: bytes, off: int) -> str:
        pos = self.names_off + off
        if pos + 6 > self.total_size:
            return ""
        nlen, _nhash = struct.unpack(">HI", data[pos : pos + 6])
        end_pos = pos + 6 + nlen * 2
        if end_pos > self.total_size:
            return ""
        return data[pos + 6 : end_pos].decode("utf-16be", errors="replace")

    def _parse(self, data: bytes) -> None:
        stack: List[Tuple[int, str, int]] = [(0, "", 0)]
        max_depth = 256
        while stack:
            node_idx, parent_path, depth = stack.pop()
            if depth > max_depth:
                raise RecursionError(f"RCC directory depth exceeded {max_depth}")
            node_pos = self.tree_off + node_idx * self.NODE_SIZE
            if node_pos + self.NODE_SIZE > self.total_size:
                continue
            if node_pos + self.NODE_SIZE > self.max_node_offset:
                self.max_node_offset = node_pos + self.NODE_SIZE
            node_bytes = data[node_pos : node_pos + self.NODE_SIZE]
            name_off, flags = struct.unpack(">IH", node_bytes[:6])
            name = (
                self._get_name(data, name_off)
                if (node_idx > 0 and name_off != 0xFFFFFFFF)
                else ""
            )
            cur_path = f"{parent_path}/{name}" if parent_path else name
            if flags & 2:
                child_count, child_idx, _ = struct.unpack(">IIQ", node_bytes[6:22])
                for c in range(child_count - 1, -1, -1):
                    stack.append((child_idx + c, cur_path, depth + 1))
            else:
                _country, _lang, f_data_off, _ts = struct.unpack(">HHIQ", node_bytes[6:22])
                dpos = self.data_off + f_data_off
                if dpos + 4 > self.total_size:
                    continue
                dlen = struct.unpack(">I", data[dpos : dpos + 4])[0]
                raw_payload = data[dpos + 4 : dpos + 4 + dlen]
                is_comp = bool(flags & 1)
                self.is_compressed_map[cur_path] = is_comp
                if is_comp and len(raw_payload) >= 4:
                    try:
                        self.entries[cur_path] = zlib.decompress(raw_payload[4:])
                    except Exception:
                        self.entries[cur_path] = raw_payload
                else:
                    self.entries[cur_path] = raw_payload

    def validate_offsets(self) -> Tuple[bool, str]:
        if self.tree_off >= self.total_size:
            return False, f"tree_offset {self.tree_off} >= {self.total_size}"
        if self.data_off >= self.total_size:
            return False, f"data_offset {self.data_off} >= {self.total_size}"
        if self.names_off >= self.total_size:
            return False, f"names_offset {self.names_off} >= {self.total_size}"
        if self.max_node_offset > self.total_size:
            return False, f"max_node_offset {self.max_node_offset} > {self.total_size}"
        return True, "Offsets valid"

    def has_file(self, path: str) -> bool:
        return path.lstrip("/") in self.entries

    def read_bytes(self, path: str) -> bytes:
        clean = path.lstrip("/")
        if clean not in self.entries:
            raise KeyError(f"File not found in RCC: {path}")
        return self.entries[clean]

    def list_paths(self, prefix: str = "") -> List[str]:
        clean = prefix.lstrip("/")
        return [p for p in self.entries if p.startswith(clean)]


def load_baseline_snapshot(snapshot_path: Optional[str] = None) -> Dict[str, Any]:
    """Load the pre-M3 Edge-TTS & FTM SHA-256 baseline snapshot JSON."""
    path = snapshot_path or DEFAULT_BASELINE_SNAPSHOT
    if not os.path.isfile(path):
        raise FileNotFoundError(f"Baseline SHA-256 snapshot not found: {path}")
    with open(path, "r", encoding="utf-8") as f:
        data = json.load(f)
    required_keys = (
        "gcompris_ogg",
        "candy_spoken_ogg",
        "candy_sfx_ogg",
        "tux_desc_vi_ogg",
        "tux_digit_vi_ogg",
        "tux_sfx_ogg",
        "ftm_vi_mp3",
        "apk_sha256",
    )
    missing = [k for k in required_keys if k not in data]
    if missing:
        raise ValueError(f"Baseline snapshot missing keys: {missing}")
    return data


def verify_vieneu_provenance_doc(doc_path: str) -> Tuple[bool, str]:
    """Verify documented VieNeu-TTS female voice selection & ISA safety record."""
    if not os.path.isfile(doc_path):
        return False, f"Missing VieNeu-TTS selection record: {doc_path}"
    with open(doc_path, "r", encoding="utf-8", errors="replace") as f:
        txt = f.read()
    if len(txt.strip()) < 500:
        return False, f"{os.path.basename(doc_path)} too short ({len(txt)} chars < 500)"

    tl = txt.lower()
    missing: List[str] = []
    if VIENEU_VOICE_ID.lower() not in tl:
        missing.append(f"voice '{VIENEU_VOICE_ID}'")
    if "vieneu" not in tl:
        missing.append("'vieneu'")
    if "v3turbo" not in tl:
        missing.append("'v3turbo'")
    if "fp32" not in tl:
        missing.append("'fp32'")
    if "avx2" not in tl:
        missing.append("'AVX2'")
    if "vnni" not in tl and "avx512" not in tl and "avx-512" not in tl:
        missing.append("no-VNNI/AVX-512 warning")
    if "concurrency_limit" not in tl:
        missing.append("'CONCURRENCY_LIMIT'")

    if missing:
        return False, f"{os.path.basename(doc_path)} missing required provenance items: {missing}"
    return True, f"{os.path.basename(doc_path)} ({len(txt)} chars) documents {VIENEU_VOICE_ID} / v3turbo / fp32 / AVX2 / CONCURRENCY_LIMIT=1"


def verify_provenance_manifest(
    manifest_path: str,
    expected_voice: str = VIENEU_VOICE_ID,
    min_timestamp_utc: str = BASELINE_SNAPSHOT_UTC,
) -> Tuple[bool, str, Dict[str, str]]:
    """
    Validate a synthesis provenance JSON manifest:
    - engine records vieneu-tts
    - voice == expected_voice ('Trúc Ly')
    - precision == 'fp32'
    - generated_at_utc / timestamp > min_timestamp_utc
    - extracts {path_key: sha256} map from items/entries/files
    """
    if not os.path.isfile(manifest_path):
        return False, f"Missing manifest: {manifest_path}", {}
    try:
        with open(manifest_path, "r", encoding="utf-8") as f:
            data = json.load(f)
    except Exception as exc:
        return False, f"Invalid JSON in {manifest_path}: {exc}", {}

    engine = str(data.get("engine") or data.get("tts_engine") or "").strip()
    voice = str(data.get("voice") or data.get("voice_id") or "").strip()
    precision = str(data.get("precision") or "").strip().lower()
    ts = str(
        data.get("generated_at_utc") or data.get("timestamp") or data.get("created_at_utc") or ""
    ).strip()

    probs: List[str] = []
    if "vieneu" not in engine.lower():
        probs.append(f"engine={engine!r} (expected vieneu-tts)")
    if unicodedata.normalize("NFC", voice) != unicodedata.normalize("NFC", expected_voice):
        probs.append(f"voice={voice!r} != {expected_voice!r}")
    if precision != "fp32":
        probs.append(f"precision={precision!r} != 'fp32'")
    if not ts or ts <= min_timestamp_utc:
        probs.append(f"timestamp={ts!r} not > baseline {min_timestamp_utc!r}")

    sha_map: Dict[str, str] = {}
    records = data.get("items") or data.get("entries") or data.get("clips")
    if isinstance(records, list):
        for rec in records:
            if not isinstance(rec, dict):
                continue
            key = str(
                rec.get("apk_entry")
                or rec.get("ogg_entry")
                or rec.get("path")
                or rec.get("file")
                or rec.get("filename")
                or ""
            ).strip()
            digest = str(rec.get("sha256") or "").strip().lower()
            if key and re.fullmatch(r"[0-9a-f]{64}", digest):
                sha_map[key] = digest
    elif isinstance(data.get("files"), dict):
        for k, v in data["files"].items():
            digest = (
                str(v.get("sha256") if isinstance(v, dict) else v).strip().lower()
            )
            if re.fullmatch(r"[0-9a-f]{64}", digest):
                sha_map[str(k)] = digest

    if not sha_map:
        probs.append("manifest contains 0 valid SHA-256 clip records")

    if probs:
        return False, "; ".join(probs), sha_map
    return True, f"engine={engine}, voice={voice}, fp32, ts={ts}, {len(sha_map)} SHA-256s", sha_map
