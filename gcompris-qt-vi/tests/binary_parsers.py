"""
Pure Python 3.13 Binary File Parsers for GCompris E2E Testing.

This module provides standalone binary inspection and validation classes without
requiring external C/C++ dependencies or Java:
- QmParser: Qt QM binary message catalogs (magic 0x3C 0xB8 0x64 0x18, sections 0x42 & 0x69)
- RccV2Parser: Qt RCC Version 2 resource archives (magic 'qres', version 2, tree/data/names)
- OggVorbisParser: Ogg Vorbis audio container (magic 'OggS', header '\\x01vorbis', channels, sample rate, duration)
- ApkZipInspector: Zip alignment checking (mod 4 / mod 4096) and APK Signing Block parser (v2 0x7109871a, v3 0xf05368c0)
"""

import array
import json
import shutil
import struct
import subprocess
import sys
import zlib
from typing import Any, Dict, List, Optional, Tuple

_FFMPEG_EXE_CACHE: Optional[str] = None


def _get_ffmpeg_exe() -> Optional[str]:
    global _FFMPEG_EXE_CACHE
    if _FFMPEG_EXE_CACHE is not None:
        return _FFMPEG_EXE_CACHE or None
    exe = shutil.which("ffmpeg")
    if not exe:
        try:
            import imageio_ffmpeg
            exe = imageio_ffmpeg.get_ffmpeg_exe()
        except Exception:
            exe = ""
    _FFMPEG_EXE_CACHE = exe or ""
    return _FFMPEG_EXE_CACHE or None


# ============================================================================
# 1. Qt QM Binary Catalog Parser
# ============================================================================

def elf_hash(val: str) -> int:
    """Exact Qt ELF hash algorithm for QM message lookup."""
    h = 0
    for b in val.encode('utf-8'):
        h = (h << 4) + b
        g = h & 0xF0000000
        if g:
            h ^= (g >> 24)
        h &= ~g
    return h & 0xFFFFFFFF


class QmParser:
    """
    Parser for compiled Qt QM translation catalogs.
    
    Structure:
      - 16-byte magic header:
          0x3C, 0xB8, 0x64, 0x18, 0xCA, 0xEF, 0x9C, 0x95,
          0xCD, 0x21, 0x1C, 0xBF, 0x60, 0xA1, 0xBD, 0xDD
      - Repeated sections:
          uint8  tag
          uint32 length (big-endian)
          bytes  payload
      - Key Section Tags:
          0x42 ('B'): Hash table containing (uint32 hash, uint32 offset) entries
          0x69 ('i'): Message stream containing TLV encoded translation entries
          0xA7: Locale string / numerus rules
      - Message Stream Tags:
          0x01: Tag_End (record boundary)
          0x02: Tag_SourceText16 (uint32 length + UTF-16BE bytes)
          0x03: Tag_Translation (uint32 length + UTF-16BE bytes; multiple for plurals)
          0x04: Tag_Context16 (uint32 length + UTF-16BE bytes)
          0x06: Tag_SourceText (uint32 length + UTF-8 bytes)
          0x07: Tag_Context (uint32 length + UTF-8 bytes)
          0x08: Tag_Comment (uint32 length + UTF-8 bytes)
          0x09: Tag_Id (uint32 length + UTF-8 bytes)
    """

    QM_MAGIC_PREFIX = bytes([0x3C, 0xB8, 0x64, 0x18])
    TAG_END = 1
    TAG_SOURCETEXT16 = 2
    TAG_TRANSLATION = 3
    TAG_CONTEXT16 = 4
    TAG_SOURCETEXT = 6
    TAG_CONTEXT = 7
    TAG_COMMENT = 8
    TAG_ID = 9

    def __init__(self, data: bytes):
        self.raw_data = data
        self.sections: Dict[int, bytes] = {}
        self.entries: List[Dict[str, Any]] = []
        self.context_map: Dict[Tuple[str, str], List[str]] = {}
        self._parse()

    def _parse(self):
        if len(self.raw_data) < 16:
            raise ValueError(f"QM data too short: {len(self.raw_data)} bytes")
        if self.raw_data[:4] != self.QM_MAGIC_PREFIX:
            raise ValueError(f"Invalid QM magic prefix: {self.raw_data[:4].hex()}")

        pos = 16
        while pos < len(self.raw_data):
            tag = self.raw_data[pos]
            pos += 1
            if pos + 4 > len(self.raw_data):
                break
            length = struct.unpack('>I', self.raw_data[pos:pos+4])[0]
            pos += 4
            self.sections[tag] = self.raw_data[pos:pos+length]
            pos += length
            if tag == 0:
                break

        # Parse section 0x69 (Message stream)
        msg_data = self.sections.get(0x69, b'')
        p = 0
        curr: Dict[str, Any] = {'translations': []}
        while p < len(msg_data):
            tag = msg_data[p]
            p += 1
            if tag == self.TAG_END:
                self.entries.append(curr)
                ctx = curr.get('context', '')
                src = curr.get('source', '')
                self.context_map[(ctx, src)] = curr.get('translations', [])
                curr = {'translations': []}
            elif tag in (self.TAG_SOURCETEXT, self.TAG_CONTEXT, self.TAG_COMMENT, self.TAG_ID):
                if p + 4 > len(msg_data):
                    break
                l = struct.unpack('>I', msg_data[p:p+4])[0]
                p += 4
                s = msg_data[p:p+l].decode('utf-8', errors='replace')
                p += l
                if tag == self.TAG_SOURCETEXT:
                    curr['source'] = s
                elif tag == self.TAG_CONTEXT:
                    curr['context'] = s
                elif tag == self.TAG_COMMENT:
                    curr['comment'] = s
                elif tag == self.TAG_ID:
                    curr['id'] = s
            elif tag in (self.TAG_SOURCETEXT16, self.TAG_CONTEXT16):
                if p + 4 > len(msg_data):
                    break
                l = struct.unpack('>I', msg_data[p:p+4])[0]
                p += 4
                s = msg_data[p:p+l].decode('utf-16be', errors='replace')
                p += l
                if tag == self.TAG_SOURCETEXT16:
                    curr['source'] = s
                elif tag == self.TAG_CONTEXT16:
                    curr['context'] = s
            elif tag == self.TAG_TRANSLATION:
                if p + 4 > len(msg_data):
                    break
                l = struct.unpack('>I', msg_data[p:p+4])[0]
                p += 4
                s = msg_data[p:p+l].decode('utf-16be', errors='replace')
                p += l
                curr['translations'].append(s)
            else:
                break

    @property
    def hash_entry_count(self) -> int:
        """Returns number of 8-byte entries in Section 0x42."""
        return len(self.sections.get(0x42, b'')) // 8

    @property
    def total_entries(self) -> int:
        """Returns total parsed translation entries."""
        return len(self.entries)

    def get_translation(self, source: str, context: Optional[str] = None) -> Optional[List[str]]:
        """Find translation for source text, optionally within a specific context."""
        if context is not None:
            return self.context_map.get((context, source))
        for (ctx, src), trans in self.context_map.items():
            if src == source:
                return trans
        return None

    def find_entries_by_source_substring(self, sub: str) -> List[Dict[str, Any]]:
        """Return all entries whose source text contains the given substring."""
        return [e for e in self.entries if sub in e.get('source', '')]

    def find_entries_by_context(self, context: str) -> List[Dict[str, Any]]:
        """Return all entries belonging to the specified context."""
        return [e for e in self.entries if e.get('context') == context]


# ============================================================================
# 2. Qt RCC Version 2 Binary Archive Parser
# ============================================================================

def qt_hash(name: str) -> int:
    """Exact Qt hash algorithm for resource name lookup."""
    h = 0
    for ch in name:
        h = (h << 4) + ord(ch)
        g = h & 0xF0000000
        if g:
            h ^= (g >> 23)
        h &= ~g
    return h & 0xFFFFFFFF


class RccV2Parser:
    """
    Parser for Qt RCC Version 2 binary resource files (.rcc).
    
    Structure:
      - 20-byte Header:
          magic:        b'qres' (4 bytes)
          version:      0x00000002 (4 bytes big-endian)
          tree_offset:  uint32 big-endian
          data_offset:  0x00000014 (20 bytes, start of payload data)
          names_offset: uint32 big-endian
      - Data Payload: raw or zlib-deflate compressed chunks
      - Names Section: length (uint16) + hash (uint32) + UTF-16BE bytes
      - Resource Tree Index: 22-byte fixed-size nodes
    """

    NODE_SIZE = 22

    def __init__(self, data: bytes):
        self.raw_data = data
        self.total_size: int = len(data)
        self.header_magic: bytes = data[:4]
        if len(data) < 20:
            raise ValueError(f"RCC data too short: {len(data)} bytes")
        magic, self.version, self.tree_off, self.data_off, self.names_off = struct.unpack('>4sIIII', data[:20])
        if magic != b'qres':
            raise ValueError(f"Invalid RCC magic: {magic!r}")
        if self.version != 2:
            raise ValueError(f"Unsupported RCC version: {self.version} (expected 2)")

        self.entries: Dict[str, bytes] = {} # virtual_path -> raw payload
        self.is_compressed_map: Dict[str, bool] = {}
        self.node_count: int = 0
        self.max_node_offset: int = 0
        self._parse()
        # Release the raw archive buffer after parsing so memory is freed immediately
        self.raw_data = b""

    def _get_name(self, off: int) -> str:
        pos = self.names_off + off
        if pos + 6 > self.total_size:
            return ""
        nlen, nhash = struct.unpack('>HI', self.raw_data[pos:pos+6])
        end_pos = pos + 6 + nlen * 2
        if end_pos > self.total_size:
            return ""
        name = self.raw_data[pos+6 : end_pos].decode('utf-16be', errors='replace')
        return name

    def _parse(self):
        # Iterative DFS stack eliminates recursive closure reference cycles
        stack: List[Tuple[int, str, int]] = [(0, "", 0)]
        max_depth = 256

        while stack:
            node_idx, parent_path, depth = stack.pop()
            if depth > max_depth:
                raise RecursionError(f"RCC directory recursion depth exceeded ({max_depth})")

            self.node_count += 1
            node_pos = self.tree_off + node_idx * self.NODE_SIZE
            if node_pos + self.NODE_SIZE > self.total_size:
                continue
            if node_pos + self.NODE_SIZE > self.max_node_offset:
                self.max_node_offset = node_pos + self.NODE_SIZE

            node_bytes = self.raw_data[node_pos : node_pos + self.NODE_SIZE]
            name_off, flags = struct.unpack('>IH', node_bytes[:6])
            name = self._get_name(name_off) if (node_idx > 0 and name_off != 0xFFFFFFFF) else ""
            cur_path = f"{parent_path}/{name}" if parent_path else name

            if flags & 2: # Directory
                child_count, child_idx, _ = struct.unpack('>IIQ', node_bytes[6:22])
                for c in range(child_count - 1, -1, -1):
                    stack.append((child_idx + c, cur_path, depth + 1))
            else: # File
                country, lang, f_data_off, ts = struct.unpack('>HHIQ', node_bytes[6:22])
                dpos = self.data_off + f_data_off
                if dpos + 4 > self.total_size:
                    continue
                dlen = struct.unpack('>I', self.raw_data[dpos:dpos+4])[0]
                raw_payload = self.raw_data[dpos+4 : dpos+4+dlen]
                is_comp = bool(flags & 1)
                self.is_compressed_map[cur_path] = is_comp
                if is_comp and len(raw_payload) >= 4:
                    uncompressed_len = struct.unpack('>I', raw_payload[:4])[0]
                    try:
                        decompressed = zlib.decompress(raw_payload[4:])
                        if len(decompressed) != uncompressed_len:
                            self.entries[cur_path] = decompressed
                        else:
                            self.entries[cur_path] = decompressed
                    except Exception:
                        self.entries[cur_path] = raw_payload
                else:
                    self.entries[cur_path] = raw_payload

    def validate_offsets(self) -> Tuple[bool, str]:
        """Validate that all section offsets fall within file boundaries."""
        total_len = self.total_size
        if self.tree_off >= total_len:
            return False, f"tree_offset {self.tree_off} >= total length {total_len}"
        if self.data_off >= total_len:
            return False, f"data_offset {self.data_off} >= total length {total_len}"
        if self.names_off >= total_len:
            return False, f"names_offset {self.names_off} >= total length {total_len}"
        if self.max_node_offset > total_len:
            return False, f"max_node_offset {self.max_node_offset} > total length {total_len}"
        return True, "Offsets valid"

    def has_file(self, path: str) -> bool:
        """Check whether virtual path exists (ignoring leading slash)."""
        clean_path = path.lstrip('/')
        return clean_path in self.entries

    def read_bytes(self, path: str) -> bytes:
        """Get file contents as bytes."""
        clean_path = path.lstrip('/')
        if clean_path not in self.entries:
            raise KeyError(f"File not found in RCC: {path}")
        return self.entries[clean_path]

    def read_text(self, path: str, encoding: str = 'utf-8') -> str:
        """Get file contents decoded as text."""
        return self.read_bytes(path).decode(encoding, errors='replace')

    def read_json(self, path: str) -> Any:
        """Get and parse JSON file contents."""
        return json.loads(self.read_text(path))

    def list_paths(self, prefix: str = "") -> List[str]:
        """List all virtual file paths matching prefix."""
        clean_prefix = prefix.lstrip('/')
        return [p for p in self.entries if p.startswith(clean_prefix)]


# ============================================================================
# 3. Ogg Vorbis Binary Container & Codec Parser
# ============================================================================

class OggVorbisParser:
    """
    Parser for Ogg Vorbis audio files.
    
    Structure:
      - Ogg Page Header:
          capture_pattern:  b'OggS' (4 bytes)
          version:          0x00 (1 byte)
          header_type:      flags (1 byte, 0x02=BOS, 0x04=EOS)
          granule_position: uint64 little-endian (PCM sample position)
          serial_number:    uint32 little-endian
          sequence_number:  uint32 little-endian
          checksum:         uint32 little-endian
          page_segments:    uint8 (N)
          segment_table:    N bytes
      - Vorbis Identification Packet (first packet on first page):
          magic:            b'\\x01vorbis' (7 bytes)
          vorbis_version:   uint32 little-endian (0)
          audio_channels:   uint8 (1 = mono, 2 = stereo)
          audio_sample_rate:uint32 little-endian (e.g. 44100)
          bitrate_maximum:  int32 little-endian
          bitrate_nominal:  int32 little-endian
          bitrate_minimum:  int32 little-endian
    """

    def __init__(self, data: bytes):
        self.raw_data = data
        self.channels: int = 0
        self.sample_rate: int = 0
        self.bitrate_nominal: int = 0
        self.total_samples: int = 0
        self.duration_seconds: float = 0.0
        self._parse()

    def _parse(self):
        if len(self.raw_data) < 58:
            raise ValueError(f"Ogg data too short: {len(self.raw_data)} bytes")
        if self.raw_data[:4] != b'OggS':
            raise ValueError(f"Invalid Ogg capture pattern: {self.raw_data[:4]!r}")

        # Parse first page (Identification header)
        num_segs = self.raw_data[26]
        segs = self.raw_data[27 : 27 + num_segs]
        payload_offset = 27 + num_segs
        payload_len = sum(segs)
        id_packet = self.raw_data[payload_offset : payload_offset + payload_len]

        if not id_packet.startswith(b'\x01vorbis'):
            raise ValueError("First page payload is not a Vorbis identification header")

        (v_ver, self.channels, self.sample_rate,
         max_br, self.bitrate_nominal, min_br) = struct.unpack('<IBIiii', id_packet[7:28])

        if self.sample_rate <= 0:
            raise ValueError(f"Invalid Vorbis sample rate: {self.sample_rate}")

        # Locate last valid OggS page with non-(-1) granule position
        search_end = len(self.raw_data)
        total_samples: Optional[int] = None
        while search_end >= 14:
            pos = self.raw_data.rfind(b'OggS', 0, search_end)
            if pos == -1:
                break
            if pos + 14 <= len(self.raw_data):
                granule = struct.unpack('<Q', self.raw_data[pos+6 : pos+14])[0]
                if granule != 0xFFFFFFFFFFFFFFFF:
                    total_samples = granule
                    break
            search_end = pos

        if total_samples is None:
            raise ValueError("Could not find terminating Ogg page with valid granule position")

        self.total_samples = total_samples
        self.duration_seconds = self.total_samples / float(self.sample_rate)

    def is_likely_silent(self, ffmpeg_exe: Optional[str] = None, min_pcm_peak: int = 32) -> bool:
        """
        Detect silent Ogg Vorbis audio via decoded PCM peak when ffmpeg is available,
        falling back to payload byte entropy check if ffmpeg is absent.
        """
        if self.total_samples == 0 or len(self.raw_data) < 256:
            return True

        exe = ffmpeg_exe or _get_ffmpeg_exe()
        if exe:
            try:
                proc = subprocess.run(
                    [
                        exe,
                        "-v", "error",
                        "-f", "ogg",
                        "-i", "pipe:0",
                        "-f", "s16le",
                        "-ac", "1",
                        "-ar", str(self.sample_rate),
                        "pipe:1",
                    ],
                    input=self.raw_data,
                    capture_output=True,
                    timeout=30,
                )
                if proc.returncode == 0 and proc.stdout:
                    even_len = len(proc.stdout) - (len(proc.stdout) % 2)
                    if even_len == 0:
                        return True
                    samples = array.array("h")
                    samples.frombytes(proc.stdout[:even_len])
                    if sys.byteorder != "little":
                        samples.byteswap()
                    peak = max(abs(min(samples)), abs(max(samples)))
                    return peak < min_pcm_peak
            except Exception:
                pass

        data_sample = self.raw_data[100:min(len(self.raw_data), 2000)]
        unique_bytes = len(set(data_sample))
        return unique_bytes < 10


# ============================================================================
# 4. APK Zip Alignment & Android Signing Block Parser
# ============================================================================

class ApkZipInspector:
    """
    Inspector for APK / ZIP archive alignment and Android APK Signing Block.
    """

    SIGNING_BLOCK_MAGIC = b'APK Sig Block 42'
    ID_V2_SIGNING = 0x7109871A
    ID_V3_SIGNING = 0xF05368C0
    ID_V3_1_SIGNING = 0x1B93AD61
    ID_SOURCE_STAMP = 0x42726577

    @staticmethod
    def verify_zip_alignment(file_path: str, alignment: int = 4) -> Dict[str, Any]:
        """
        Verify that all stored (uncompressed, method 0) entries in the ZIP archive
        start on byte boundaries divisible by alignment (mod alignment == 0).
        Page-aligned shared libraries (.so) can also be verified for 4096-byte alignment.
        """
        import zipfile
        results = {
            'is_aligned': True,
            'total_entries': 0,
            'stored_entries': 0,
            'misaligned_entries': [],
            'entry_details': []
        }

        with open(file_path, 'rb') as f:
            zf = zipfile.ZipFile(f)
            infolist = zf.infolist()
            results['total_entries'] = len(infolist)

            for info in infolist:
                lho = info.header_offset
                f.seek(lho)
                fixed_header = f.read(30)
                if len(fixed_header) < 30:
                    raise ValueError(f"Truncated local header at {lho}")
                sig, ver, flag, method, time, date, crc, c_sz, u_sz, n_len, e_len = struct.unpack('<IHHHHHIIIHH', fixed_header)
                if sig != 0x04034b50:
                    raise ValueError(f"Bad local header signature 0x{sig:08x} at {lho}")

                data_offset = lho + 30 + n_len + e_len
                is_stored = (method == 0)
                target_align = alignment
                
                # Shared libraries (.so) if stored typically require 4096-byte page alignment
                if is_stored and info.filename.endswith('.so'):
                    target_align = 4096

                aligned = (data_offset % target_align == 0) if is_stored else True

                entry_info = {
                    'filename': info.filename,
                    'method': method,
                    'is_stored': is_stored,
                    'data_offset': data_offset,
                    'target_alignment': target_align,
                    'aligned': aligned
                }
                results['entry_details'].append(entry_info)

                if is_stored:
                    results['stored_entries'] += 1
                    if not aligned:
                        results['is_aligned'] = False
                        results['misaligned_entries'].append({
                            'filename': info.filename,
                            'offset': data_offset,
                            'target_align': target_align,
                            'mod': data_offset % target_align
                        })

        return results

    @staticmethod
    def parse_signing_block(file_path: str) -> Optional[Dict[str, Any]]:
        """
        Parse Android APK Signing Block located immediately preceding Central Directory.
        """
        with open(file_path, 'rb') as f:
            f.seek(0, 2)
            file_size = f.tell()
            search_len = min(65536, file_size)
            f.seek(file_size - search_len)
            tail = f.read(search_len)
            eocd_idx = tail.rfind(b'PK\x05\x06')
            if eocd_idx == -1:
                raise ValueError("ZIP End of Central Directory (EOCD) not found")

            eocd_pos = file_size - search_len + eocd_idx
            f.seek(eocd_pos)
            eocd_data = f.read(22)
            sig, disk, cd_disk, disk_entries, total_entries, cd_size, cd_offset, comment_len = struct.unpack('<IHHHHIIH', eocd_data)

            if cd_offset < 24:
                return None

            # Read trailing 24 bytes of APK Signing Block
            f.seek(cd_offset - 24)
            trailing = f.read(24)
            size2, magic = struct.unpack('<Q16s', trailing)

            if magic != ApkZipInspector.SIGNING_BLOCK_MAGIC:
                return None

            block_start = cd_offset - size2 - 8
            if block_start < 0:
                raise ValueError(f"Invalid APK Signing Block size: {size2} exceeds cd_offset {cd_offset}")

            f.seek(block_start)
            size1 = struct.unpack('<Q', f.read(8))[0]
            if size1 != size2:
                raise ValueError(f"APK Signing Block size header/footer mismatch: {size1} vs {size2}")

            pairs_data = f.read(size1 - 24)
            pos = 0
            pairs: Dict[int, bytes] = {}
            scheme_names: Dict[int, str] = {
                ApkZipInspector.ID_V2_SIGNING: "v2 (APK Signature Scheme v2)",
                ApkZipInspector.ID_V3_SIGNING: "v3 (APK Signature Scheme v3)",
                ApkZipInspector.ID_V3_1_SIGNING: "v3.1 (APK Signature Scheme v3.1)",
                ApkZipInspector.ID_SOURCE_STAMP: "Source Stamp Block"
            }

            while pos < len(pairs_data):
                pair_len = struct.unpack('<Q', pairs_data[pos:pos+8])[0]
                pos += 8
                pair_id = struct.unpack('<I', pairs_data[pos:pos+4])[0]
                pos += 4
                pair_val = pairs_data[pos : pos + pair_len - 4]
                pos += pair_len - 4
                pairs[pair_id] = pair_val

            return {
                'block_start_offset': block_start,
                'block_end_offset': cd_offset,
                'block_total_size': size1 + 8,
                'pairs_count': len(pairs),
                'has_v2_signature': ApkZipInspector.ID_V2_SIGNING in pairs,
                'has_v3_signature': ApkZipInspector.ID_V3_SIGNING in pairs,
                'has_v3_1_signature': ApkZipInspector.ID_V3_1_SIGNING in pairs,
                'has_source_stamp': ApkZipInspector.ID_SOURCE_STAMP in pairs,
                'schemes_found': [scheme_names.get(pid, f"Unknown ID 0x{pid:08x}") for pid in pairs.keys()],
                'raw_pairs': pairs
            }
