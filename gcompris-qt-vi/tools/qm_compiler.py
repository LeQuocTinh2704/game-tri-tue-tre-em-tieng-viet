#!/usr/bin/env python3
"""
tools/qm_compiler.py
Pure Python Qt Binary QM Compiler for GCompris Vietnamese Localization.

Compiles message catalogs into compliant Qt .qm binary files without external Qt tools:
  - Magic Header: 16-byte standard Qt QM magic (0x3C, 0xB8, 0x64, 0x18 ...)
  - Section 0xa7: Language code ('vi')
  - Section 0x42: Sorted ELF hash table (elf_hash, offset)
  - Section 0x69: TLV message stream (Tags 0x03, 0x08, 0x06, 0x07, 0x01)
  - Verifies binary search lookup fidelity for 100% of entries.
"""

import os
import sys
import json
import struct
import shutil
import zipfile
import unicodedata
from typing import List, Dict, Any, Tuple, Optional

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))


QM_MAGIC = bytes([
    0x3C, 0xB8, 0x64, 0x18, 0xCA, 0xEF, 0x9C, 0x95,
    0xCD, 0x21, 0x1C, 0xBF, 0x60, 0xA1, 0xBD, 0xDD
])

TAG_END = 0x01
TAG_TRANSLATION = 0x03
TAG_SOURCETEXT = 0x06
TAG_CONTEXT = 0x07
TAG_COMMENT = 0x08


def elf_hash(val: str) -> int:
    """Exact Qt ELF hash algorithm matching qHash / elfHash in qtranslator.cpp."""
    h = 0
    for b in val.encode('utf-8'):
        h = (h << 4) + b
        g = h & 0xF0000000
        if g:
            h = (h ^ (g >> 24)) & ~g
    return h & 0xFFFFFFFF


def serialize_qm(catalog: List[Dict[str, Any]], lang_code: str = "vi") -> bytes:
    """
    Serializes a catalog list into Qt QM binary bytes.
    Each item in catalog: {'source': str, 'context': str, 'comment': str, 'translation': str}
    """
    # 1. Build Section 0x69 (Message stream) and record offsets
    msg_data = bytearray()
    hash_entries: List[Tuple[int, int, Dict[str, Any]]] = []

    for entry in catalog:
        offset = len(msg_data)
        src = entry.get('source', '')
        ctx = entry.get('context', '')
        com = entry.get('comment', '')
        trans = unicodedata.normalize('NFC', entry.get('translation', ''))

        # Tag 0x03: Translation (UTF-16BE)
        t_utf16 = trans.encode('utf-16be')
        msg_data.append(TAG_TRANSLATION)
        msg_data.extend(struct.pack('>I', len(t_utf16)))
        msg_data.extend(t_utf16)

        # Tag 0x08: Comment (UTF-8)
        if com:
            c_utf8 = com.encode('utf-8')
            msg_data.append(TAG_COMMENT)
            msg_data.extend(struct.pack('>I', len(c_utf8)))
            msg_data.extend(c_utf8)
        else:
            msg_data.append(TAG_COMMENT)
            msg_data.extend(struct.pack('>I', 0))

        # Tag 0x06: Source text (UTF-8)
        s_utf8 = src.encode('utf-8')
        msg_data.append(TAG_SOURCETEXT)
        msg_data.extend(struct.pack('>I', len(s_utf8)))
        msg_data.extend(s_utf8)

        # Tag 0x07: Context (UTF-8)
        ctx_utf8 = ctx.encode('utf-8')
        msg_data.append(TAG_CONTEXT)
        msg_data.extend(struct.pack('>I', len(ctx_utf8)))
        msg_data.extend(ctx_utf8)

        # Tag 0x01: End
        msg_data.append(TAG_END)

        h = elf_hash(src)
        hash_entries.append((h, offset, entry))

    # 2. Sort Hash Table strictly ascending by hash, then by offset for stability
    hash_entries.sort(key=lambda item: (item[0], item[1]))

    # 3. Build Section 0x42 (Hash table)
    h_data = bytearray()
    for h, offset, _ in hash_entries:
        h_data.extend(struct.pack('>II', h, offset))

    # 4. Build Section 0xa7 (Language code)
    lang_bytes = lang_code.encode('ascii')
    lang_section = bytes([0xa7]) + struct.pack('>I', len(lang_bytes)) + lang_bytes

    # 5. Assemble complete QM binary
    sec_42 = bytes([0x42]) + struct.pack('>I', len(h_data)) + bytes(h_data)
    sec_69 = bytes([0x69]) + struct.pack('>I', len(msg_data)) + bytes(msg_data)

    return QM_MAGIC + lang_section + sec_42 + sec_69


def verify_qm_binary_search(qm_bytes: bytes, catalog: List[Dict[str, Any]]) -> Tuple[bool, int, List[str]]:
    """
    Simulates Qt's binary search on Section 0x42 and validates message resolution for all entries.
    Returns (success, passed_count, error_list).
    """
    if len(qm_bytes) < 16 or qm_bytes[:16] != QM_MAGIC:
        return False, 0, ["Invalid QM magic header"]

    pos = 16
    sections: Dict[int, bytes] = {}
    while pos < len(qm_bytes):
        tag = qm_bytes[pos]
        if pos + 5 > len(qm_bytes):
            break
        length = struct.unpack('>I', qm_bytes[pos+1:pos+5])[0]
        sections[tag] = qm_bytes[pos+5 : pos+5+length]
        pos += 5 + length

    if 0x42 not in sections or 0x69 not in sections:
        return False, 0, ["Missing section 0x42 or 0x69"]

    h_table = sections[0x42]
    msg_stream = sections[0x69]
    entry_count = len(h_table) // 8

    # Unpack sorted hash table
    hashes = []
    offsets = []
    for i in range(entry_count):
        h, off = struct.unpack('>II', h_table[i*8 : (i+1)*8])
        hashes.append(h)
        offsets.append(off)

    def parse_msg_at(off: int) -> Dict[str, Any]:
        p = off
        res: Dict[str, Any] = {'translations': []}
        while p < len(msg_stream):
            t = msg_stream[p]
            p += 1
            if t == TAG_END:
                break
            if p + 4 > len(msg_stream):
                break
            l = struct.unpack('>I', msg_stream[p:p+4])[0]
            p += 4
            val = msg_stream[p:p+l]
            p += l
            if t == TAG_TRANSLATION:
                res['translations'].append(val.decode('utf-16be', errors='replace'))
            elif t == TAG_SOURCETEXT:
                res['source'] = val.decode('utf-8', errors='replace')
            elif t == TAG_CONTEXT:
                res['context'] = val.decode('utf-8', errors='replace')
            elif t == TAG_COMMENT:
                res['comment'] = val.decode('utf-8', errors='replace')
        return res

    import bisect

    passed = 0
    errors = []

    for entry in catalog:
        src = entry.get('source', '')
        ctx = entry.get('context', '')
        expected_trans = unicodedata.normalize('NFC', entry.get('translation', ''))

        h = elf_hash(src)
        # Binary search for hash range
        left = bisect.bisect_left(hashes, h)
        right = bisect.bisect_right(hashes, h)

        if left >= right:
            errors.append(f"Hash 0x{h:08x} for '{src}' not found in hash table")
            continue

        found = False
        for idx in range(left, right):
            off = offsets[idx]
            msg = parse_msg_at(off)
            if msg.get('source') == src and msg.get('context') == ctx:
                if msg.get('translations') and msg['translations'][0] == expected_trans:
                    found = True
                    break

        if found:
            passed += 1
        else:
            errors.append(f"Lookup failed for ({ctx}, '{src}')")

    return (len(errors) == 0, passed, errors)


def compile_qm(
    catalog_json_path: str,
    output_qm_path: str,
    output_vn_path: Optional[str] = None
) -> bytes:
    """
    Compiles catalog JSON into .qm files and duplicates to vi_VN.qm.
    """
    with open(catalog_json_path, 'r', encoding='utf-8') as f:
        catalog = json.load(f)

    qm_bytes = serialize_qm(catalog, lang_code="vi")

    # Verify binary search
    success, passed, errors = verify_qm_binary_search(qm_bytes, catalog)
    if not success:
        print(f"[ERROR] Binary search verification failed: {len(errors)} errors out of {len(catalog)}")
        for err in errors[:5]:
            print(f"  - {err}")
        raise ValueError("Binary search lookup verification failed!")
    else:
        print(f"[OK] Binary search lookup verified 100% ({passed}/{len(catalog)} entries matched)!")

    # Write output file
    os.makedirs(os.path.dirname(os.path.abspath(output_qm_path)), exist_ok=True)
    with open(output_qm_path, 'wb') as f:
        f.write(qm_bytes)
    print(f"[COMPILE] Generated {output_qm_path} ({len(qm_bytes)} bytes)")

    if output_vn_path:
        os.makedirs(os.path.dirname(os.path.abspath(output_vn_path)), exist_ok=True)
        shutil.copyfile(output_qm_path, output_vn_path)
        print(f"[COPY] Duplicated to {output_vn_path}")

    return qm_bytes


def main():
    repo_root = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
    translations_dir = os.path.join(repo_root, 'build', 'translations')
    catalog_path = os.path.join(translations_dir, 'vi_catalog_3753.json')
    output_vi = os.path.join(translations_dir, 'gcompris_qt_vi.qm')
    output_vi_vn = os.path.join(translations_dir, 'gcompris_qt_vi_VN.qm')

    if not os.path.exists(catalog_path):
        print(f"[INFO] Catalog {catalog_path} not found. Running translation pipeline...")
        from tools.translate_catalog import generate_vietnamese_catalog
        ref_path = os.path.join(translations_dir, 'reference_catalog_3753.json')
        generate_vietnamese_catalog(ref_path, catalog_path)

    compile_qm(catalog_path, output_vi, output_vi_vn)


if __name__ == '__main__':
    main()
