#!/usr/bin/env python3
"""
tools/rcc_packer.py
Pure Python Qt 6 RCC Version 2 Builder, Validator, and Extractor.

Features:
  - Generates binary-compliant Qt Resource Collection archives (RCC version 2, b'qres')
  - Uses exact Qt 6 string hash algorithm (qt_hash)
  - Enforces child node sorting by (qt_hash(name), name) for logarithmic binary search
  - Supports uncompressed payload (flags = 0x0000) for zero-latency audio (.ogg)
  - Supports zlib-deflate payload (flags = 0x0001) for text/qml/json resources
  - Supports custom virtual root prefixes (e.g., /gcompris/data/voices-ogg/vi/)
  - Standalone validator verifying magic, version, section offsets, hashes, and payload integrity
  - Standalone extractor for inspecting and unpacking existing RCC archives
"""

import argparse
import os
import struct
import sys
import zlib
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple


def qt_hash(name: str) -> int:
    """
    Computes Qt 6 string hash using PJW variant (ELF hash with 23-bit shift).
    Matches _Z7qt_hash11QStringViewj in libQt6Core.
    """
    h = 0
    for ch in name:
        h = (h << 4) + ord(ch)
        g = h & 0xF0000000
        if g:
            h ^= (g >> 23)
        h &= ~g
    return h & 0xFFFFFFFF


class RCCNode:
    """Represents a node in the RCC resource hierarchy."""

    def __init__(self, name: str, is_dir: bool = False):
        self.name: str = name
        self.is_dir: bool = is_dir
        self.data: bytes = b""
        self.compressed: bool = False
        self.children: Dict[str, RCCNode] = {}
        self.name_offset: int = 0
        self.data_offset: int = 0
        self.child_idx: int = 0
        self.child_count: int = 0


class RCCBuilder:
    """Builds Qt RCC Version 2 binary archives."""

    def __init__(self):
        self.root = RCCNode("", is_dir=True)
        self.names_registry: Dict[str, int] = {} # name -> byte offset in names section
        self.names_data = bytearray()
        self.data_payload = bytearray()

    def add_file(self, virtual_path: str, data: bytes, compress: Optional[bool] = None) -> None:
        """
        Adds a file to the virtual tree.
        If compress is None:
          - Automatically True for compressible text/json/qml
          - Automatically False for audio (.ogg, .wav, .mp3)
        """
        clean_path = virtual_path.strip("/")
        parts = clean_path.split("/")
        filename = parts[-1]
        dir_parts = parts[:-1]

        # Determine compression
        if compress is None:
            ext = os.path.splitext(filename)[1].lower()
            if ext in (".ogg", ".mp3", ".wav", ".png", ".jpg", ".jpeg"):
                compress = False
            else:
                compress = True

        # Traverse / create directory hierarchy
        curr = self.root
        for part in dir_parts:
            if part not in curr.children:
                curr.children[part] = RCCNode(part, is_dir=True)
            curr = curr.children[part]

        file_node = RCCNode(filename, is_dir=False)
        file_node.data = data
        file_node.compressed = compress
        curr.children[filename] = file_node

    def add_directory_tree(
        self,
        fs_dir: Path,
        virtual_prefix: str = "",
        compress_audio: bool = False,
    ) -> int:
        """
        Recursively ingests a local filesystem directory tree into the RCC virtual tree.
        Returns the total number of files added.
        """
        count = 0
        fs_dir = Path(fs_dir)
        for root, _, files in os.walk(fs_dir):
            for file in files:
                full_path = Path(root) / file
                rel_path = full_path.relative_to(fs_dir)
                v_path = (
                    f"{virtual_prefix.strip('/')}/{rel_path.as_posix()}"
                    if virtual_prefix
                    else rel_path.as_posix()
                )
                with open(full_path, "rb") as f:
                    content = f.read()

                ext = full_path.suffix.lower()
                if ext in (".ogg", ".wav", ".mp3") and not compress_audio:
                    comp = False
                else:
                    comp = None # auto-detect

                self.add_file(v_path, content, compress=comp)
                count += 1
        return count

    def _intern_name(self, name: str) -> int:
        """Interns a string into the Names Registry section."""
        if name in self.names_registry:
            return self.names_registry[name]

        offset = len(self.names_data)
        n_utf16 = name.encode("utf-16be")
        n_len = len(name)
        n_hash = qt_hash(name)
        record = struct.pack(">HI", n_len, n_hash) + n_utf16
        self.names_data.extend(record)
        self.names_registry[name] = offset
        return offset

    def build(self) -> bytes:
        """Serializes the entire RCC archive into Qt RCC Version 2 binary bytes."""
        # 1. Intern empty name for root
        self._intern_name("")

        # 2. Build Names Registry & Data Section
        # Pre-intern all unique names across tree
        def collect_names(node: RCCNode):
            if node.name:
                self._intern_name(node.name)
            for child in node.children.values():
                collect_names(child)

        collect_names(self.root)

        # 3. Serialize Data Section and assign data_offsets
        def serialize_data(node: RCCNode):
            if not node.is_dir:
                node.data_offset = len(self.data_payload)
                if node.compressed:
                    comp = zlib.compress(node.data)
                    # Length header: 4 (uncompressed_len) + len(comp)
                    # Followed by uncompressed_len, followed by compressed bytes
                    block = struct.pack(">II", 4 + len(comp), len(node.data)) + comp
                else:
                    # Uncompressed: 4-byte payload length, followed by raw bytes
                    block = struct.pack(">I", len(node.data)) + node.data
                self.data_payload.extend(block)
            else:
                for child in node.children.values():
                    serialize_data(child)

        serialize_data(self.root)

        # 4. BFS Level-Order Traversal to serialize contiguous, sorted Tree Nodes
        all_nodes: List[RCCNode] = [self.root]
        queue: List[RCCNode] = [self.root]

        while queue:
            curr = queue.pop(0)
            if curr.is_dir and curr.children:
                # Sort child nodes strictly by (qt_hash(name), name)
                sorted_children = sorted(
                    curr.children.values(),
                    key=lambda c: (qt_hash(c.name), c.name),
                )
                curr.child_idx = len(all_nodes)
                curr.child_count = len(sorted_children)
                all_nodes.extend(sorted_children)
                for child in sorted_children:
                    if child.is_dir:
                        queue.append(child)
            else:
                curr.child_idx = 0
                curr.child_count = 0

        # 5. Serialize 22-byte Tree Nodes
        tree_bytes = bytearray()
        for idx, node in enumerate(all_nodes):
            name_off = self.names_registry[node.name] if node.name else 0
            if node.is_dir:
                flags = 0x0002
                node_bytes = struct.pack(
                    ">IHIIQ",
                    name_off,
                    flags,
                    node.child_count,
                    node.child_idx,
                    0,  # timestamp / reserved
                )
            else:
                flags = 0x0001 if node.compressed else 0x0000
                country = 0  # Any country
                language = 1  # QLocale::C (default)
                node_bytes = struct.pack(
                    ">IHHHIQ",
                    name_off,
                    flags,
                    country,
                    language,
                    node.data_offset,
                    0,  # timestamp / reserved
                )
            tree_bytes.extend(node_bytes)

        # 6. Compute Offsets and Build 20-byte Header
        data_offset = 20
        names_offset = data_offset + len(self.data_payload)
        tree_offset = names_offset + len(self.names_data)

        header = struct.pack(
            ">4sIIII",
            b"qres",
            2,  # RCC version 2
            tree_offset,
            data_offset,
            names_offset,
        )

        return bytes(header + self.data_payload + self.names_data + tree_bytes)


class RCCValidator:
    """Validates Qt RCC Version 2 binary archives."""

    NODE_SIZE = 22

    def __init__(self, data: bytes):
        self.raw = data
        self.total_size = len(data)
        if self.total_size < 20:
            raise ValueError(f"RCC file too small ({self.total_size} bytes)")
        (
            magic,
            self.version,
            self.tree_off,
            self.data_off,
            self.names_off,
        ) = struct.unpack(">4sIIII", data[:20])

        if magic != b"qres":
            raise ValueError(f"Invalid RCC magic: {magic!r}")
        if self.version != 2:
            raise ValueError(f"Unsupported RCC version: {self.version} (expected 2)")

        self.names: Dict[int, Tuple[str, int]] = {}  # name_off -> (name_str, hash)
        self.files: Dict[str, Dict[str, Any]] = {}
        self.dirs: Set[str] = set()

    def parse_name(self, name_off: int) -> Tuple[str, int]:
        pos = self.names_off + name_off
        if pos + 6 > self.total_size:
            return "", 0
        nlen, nhash = struct.unpack(">HI", self.raw[pos : pos + 6])
        end_pos = pos + 6 + nlen * 2
        name = self.raw[pos + 6 : end_pos].decode("utf-16be", errors="replace")
        return name, nhash

    def validate(self) -> Dict[str, Any]:
        """Performs comprehensive validation of the RCC archive."""
        stats = {
            "version": self.version,
            "total_size": self.total_size,
            "data_offset": self.data_off,
            "names_offset": self.names_off,
            "tree_offset": self.tree_off,
            "node_count": (self.total_size - self.tree_off) // self.NODE_SIZE,
            "files_count": 0,
            "dirs_count": 0,
            "compressed_files": 0,
            "uncompressed_files": 0,
            "hash_mismatches": 0,
            "sorting_violations": 0,
            "errors": [],
        }

        # 1. Validate section offsets
        if self.data_off != 20:
            stats["errors"].append(f"data_offset is {self.data_off}, expected 20")
        if self.names_off < self.data_off or self.names_off > self.total_size:
            stats["errors"].append(f"Invalid names_offset: {self.names_off}")
        if self.tree_off < self.names_off or self.tree_off > self.total_size:
            stats["errors"].append(f"Invalid tree_offset: {self.tree_off}")

        node_count = stats["node_count"]

        # Recursive tree traversal and verification
        def walk(node_idx: int, parent_path: str):
            node_pos = self.tree_off + node_idx * self.NODE_SIZE
            if node_pos + self.NODE_SIZE > self.total_size:
                stats["errors"].append(f"Node {node_idx} out of bounds")
                return

            name_off, flags = struct.unpack(">IH", self.raw[node_pos : node_pos + 6])
            name, nhash = self.parse_name(name_off) if node_idx > 0 else ("", 0)

            # Validate name hash
            if name:
                calc_hash = qt_hash(name)
                if calc_hash != nhash:
                    stats["hash_mismatches"] += 1
                    stats["errors"].append(
                        f"Hash mismatch for '{name}': calculated 0x{calc_hash:08x} != stored 0x{nhash:08x}"
                    )

            cur_path = f"{parent_path}/{name}" if parent_path else name

            if flags & 0x0002:  # Directory
                stats["dirs_count"] += 1
                self.dirs.add(cur_path)
                child_count, child_idx, _ = struct.unpack(
                    ">IIQ", self.raw[node_pos + 6 : node_pos + 22]
                )

                # Validate children sorting
                children_keys = []
                for c in range(child_count):
                    c_idx = child_idx + c
                    if c_idx >= node_count:
                        stats["errors"].append(f"Child index {c_idx} out of range")
                        continue
                    c_pos = self.tree_off + c_idx * self.NODE_SIZE
                    c_name_off = struct.unpack(">I", self.raw[c_pos : c_pos + 4])[0]
                    c_name, _ = self.parse_name(c_name_off)
                    children_keys.append((qt_hash(c_name), c_name))

                # Check strict sorting
                sorted_keys = sorted(children_keys)
                if children_keys != sorted_keys:
                    stats["sorting_violations"] += 1
                    stats["errors"].append(
                        f"Child sorting violation in directory '{cur_path}'"
                    )

                for c in range(child_count):
                    walk(child_idx + c, cur_path)

            else:  # File
                stats["files_count"] += 1
                country, lang, f_data_off, _ = struct.unpack(
                    ">HHIQ", self.raw[node_pos + 6 : node_pos + 22]
                )
                dpos = self.data_off + f_data_off
                if dpos + 4 > self.names_off:
                    stats["errors"].append(
                        f"Data offset {f_data_off} out of data section for file '{cur_path}'"
                    )
                    return

                dlen = struct.unpack(">I", self.raw[dpos : dpos + 4])[0]
                is_comp = bool(flags & 0x0001)

                if is_comp:
                    stats["compressed_files"] += 1
                    uncomp_len = struct.unpack(">I", self.raw[dpos + 4 : dpos + 8])[0]
                    comp_payload = self.raw[dpos + 8 : dpos + 4 + dlen]
                    try:
                        decomp = zlib.decompress(comp_payload)
                        payload_bytes = decomp
                    except Exception as e:
                        stats["errors"].append(f"Failed decompressing '{cur_path}': {e}")
                        payload_bytes = comp_payload
                else:
                    stats["uncompressed_files"] += 1
                    payload_bytes = self.raw[dpos + 4 : dpos + 4 + dlen]

                self.files[cur_path] = {
                    "size": len(payload_bytes),
                    "compressed": is_comp,
                    "data": payload_bytes,
                }

        walk(0, "")
        return stats


def extract_rcc(rcc_path: Path, output_dir: Path) -> int:
    """Extracts all virtual files from an RCC archive to disk."""
    with open(rcc_path, "rb") as f:
        data = f.read()
    validator = RCCValidator(data)
    validator.validate()

    count = 0
    for vpath, info in validator.files.items():
        out_file = output_dir / vpath
        out_file.parent.mkdir(parents=True, exist_ok=True)
        with open(out_file, "wb") as f:
            f.write(info["data"])
        count += 1
    return count


def main() -> None:
    parser = argparse.ArgumentParser(description="Qt 6 RCC Version 2 Builder & Validator")
    subparsers = parser.add_subparsers(dest="command", required=True)

    # Subcommand: pack
    pack_p = subparsers.add_parser("pack", help="Pack directory into RCC v2 archive")
    pack_p.add_argument("source_dir", type=Path, help="Input directory on filesystem")
    pack_p.add_argument("output_rcc", type=Path, help="Output .rcc archive file")
    pack_p.add_argument(
        "--prefix",
        type=str,
        default="",
        help="Virtual directory prefix (e.g. gcompris/data/voices-ogg/vi)",
    )
    pack_p.add_argument(
        "--compress-audio",
        action="store_true",
        help="Compress audio files with zlib (default: False, raw payloads)",
    )

    # Subcommand: validate
    val_p = subparsers.add_parser("validate", help="Validate an existing RCC v2 archive")
    val_p.add_argument("rcc_file", type=Path, help="Path to .rcc archive")

    # Subcommand: list
    list_p = subparsers.add_parser("list", help="List virtual paths inside RCC archive")
    list_p.add_argument("rcc_file", type=Path, help="Path to .rcc archive")
    list_p.add_argument("--prefix", type=str, default="", help="Filter by prefix")

    # Subcommand: unpack
    unpack_p = subparsers.add_parser("unpack", help="Unpack RCC archive to filesystem")
    unpack_p.add_argument("rcc_file", type=Path, help="Input .rcc file")
    unpack_p.add_argument("output_dir", type=Path, help="Target output directory")

    args = parser.parse_args()

    if args.command == "pack":
        builder = RCCBuilder()
        added = builder.add_directory_tree(
            args.source_dir,
            virtual_prefix=args.prefix,
            compress_audio=args.compress_audio,
        )
        rcc_data = builder.build()
        args.output_rcc.parent.mkdir(parents=True, exist_ok=True)
        with open(args.output_rcc, "wb") as f:
            f.write(rcc_data)
        print(f"[PACK] Built {args.output_rcc} ({len(rcc_data)} bytes) with {added} files.")

        # Self-validate output
        validator = RCCValidator(rcc_data)
        stats = validator.validate()
        if stats["errors"]:
            print(f"[ERROR] Self-validation failed with {len(stats['errors'])} errors:")
            for err in stats["errors"]:
                print(f"  - {err}")
            sys.exit(1)
        else:
            print(f"[OK] Self-validation passed: {stats['files_count']} files, {stats['dirs_count']} dirs.")

    elif args.command == "validate":
        with open(args.rcc_file, "rb") as f:
            data = f.read()
        validator = RCCValidator(data)
        stats = validator.validate()
        print(f"Validation Report for {args.rcc_file}:")
        print(f"  Version: {stats['version']}")
        print(f"  Total Size: {stats['total_size']} bytes")
        print(f"  Tree Nodes: {stats['node_count']}")
        print(f"  Directories: {stats['dirs_count']}")
        print(f"  Files: {stats['files_count']} (uncompressed: {stats['uncompressed_files']}, compressed: {stats['compressed_files']})")
        print(f"  Hash Mismatches: {stats['hash_mismatches']}")
        print(f"  Sorting Violations: {stats['sorting_violations']}")
        if stats["errors"]:
            print(f"  ERRORS ({len(stats['errors'])}):")
            for err in stats["errors"][:10]:
                print(f"    - {err}")
            sys.exit(1)
        else:
            print("  Status: 100% VALID RCC v2 archive!")

    elif args.command == "list":
        with open(args.rcc_file, "rb") as f:
            data = f.read()
        validator = RCCValidator(data)
        validator.validate()
        prefix = args.prefix.strip("/")
        matching = [p for p in validator.files if not prefix or p.startswith(prefix)]
        print(f"Found {len(matching)} entries matching '{prefix}':")
        for p in sorted(matching):
            info = validator.files[p]
            flag = "COMP" if info["compressed"] else "RAW"
            print(f"  [{flag}] {p} ({info['size']} bytes)")

    elif args.command == "unpack":
        extracted = extract_rcc(args.rcc_file, args.output_dir)
        print(f"[UNPACK] Extracted {extracted} files to {args.output_dir}")


if __name__ == "__main__":
    main()


# ============================================================================
# Functional In-Memory Manipulation API for Existing RCC Archives
# ============================================================================

calc_qt_hash = qt_hash


def extract_rcc_files(rcc_data: bytes) -> Dict[Tuple[str, ...], Dict[str, Any]]:
    """
    Extracts all files from RCC v2 binary data into a dictionary mapping path tuple
    to entry metadata and raw/uncompressed payloads.
    """
    if len(rcc_data) < 20:
        raise ValueError(f"RCC data too short: {len(rcc_data)} bytes")

    magic, ver, tree_off, data_off, names_off = struct.unpack('>4sIIII', rcc_data[:20])
    if magic != b'qres':
        raise ValueError(f"Invalid RCC magic: {magic!r}")
    if ver != 2:
        raise ValueError(f"Unsupported RCC version: {ver} (expected 2)")

    def get_name(off: int) -> str:
        if off == 0xffffffff:
            return ""
        pos = names_off + off
        if pos + 6 > len(rcc_data):
            return ""
        nlen, nhash = struct.unpack('>HI', rcc_data[pos:pos+6])
        end = pos + 6 + nlen * 2
        return rcc_data[pos+6 : end].decode('utf-16be', errors='replace')

    files: Dict[Tuple[str, ...], Dict[str, Any]] = {}

    def walk(node_idx: int, parent_path: Tuple[str, ...]):
        p = tree_off + node_idx * 22
        if p + 22 > len(rcc_data):
            return
        name_off, flags = struct.unpack('>IH', rcc_data[p:p+6])
        name = get_name(name_off)
        is_dir = bool(flags & 2)
        cur_path = parent_path + (name,) if node_idx > 0 else ()

        if is_dir:
            count, child_start, ts = struct.unpack('>IIQ', rcc_data[p+6:p+22])
            for c in range(child_start, child_start + count):
                walk(c, cur_path)
        else:
            country, lang, f_data_off, ts = struct.unpack('>HHIQ', rcc_data[p+6:p+22])
            d_pos = data_off + f_data_off
            d_len = struct.unpack('>I', rcc_data[d_pos:d_pos+4])[0]
            raw_payload = rcc_data[d_pos+4 : d_pos+4+d_len]
            
            is_comp = bool(flags & 1)
            if is_comp and len(raw_payload) >= 4:
                try:
                    uncomp = zlib.decompress(raw_payload[4:])
                except Exception:
                    uncomp = raw_payload
            else:
                uncomp = raw_payload

            files[cur_path] = {
                'flags': flags,
                'country': country,
                'lang': lang,
                'ts': ts,
                'raw_payload': raw_payload,
                'uncompressed_data': uncomp
            }

    walk(0, ())
    return files


def build_rcc(files_dict: Dict[Tuple[str, ...], Dict[str, Any]]) -> bytes:
    """
    Builds a valid Qt RCC Version 2 binary from a files dictionary preserving raw payloads.
    """
    root: Dict[str, Any] = {'name': '', 'is_dir': True, 'children': {}}
    for path_tuple, finfo in files_dict.items():
        cur = root
        for seg in path_tuple[:-1]:
            if seg not in cur['children']:
                cur['children'][seg] = {'name': seg, 'is_dir': True, 'children': {}}
            cur = cur['children'][seg]
        leaf = path_tuple[-1]
        cur['children'][leaf] = {
            'name': leaf,
            'is_dir': False,
            'finfo': finfo,
            'path_tuple': path_tuple
        }

    data_blobs = bytearray()
    file_data_offsets: Dict[Tuple[str, ...], int] = {}
    normalized_finfo: Dict[Tuple[str, ...], Dict[str, Any]] = {}

    for path_tuple, finfo in sorted(files_dict.items()):
        off = len(data_blobs)
        if 'raw_payload' in finfo and 'flags' in finfo:
            raw = finfo['raw_payload']
            flags = finfo['flags']
            country = finfo.get('country', 0)
            lang = finfo.get('lang', 1)
            ts = finfo.get('ts', 0)
        else:
            data = finfo.get('data', b'')
            country = finfo.get('country', 0)
            lang = finfo.get('lang', 1)
            ts = finfo.get('ts', 0)
            if len(data) > 64:
                comp = zlib.compress(data, level=9)
                raw = struct.pack('>I', len(data)) + comp
                flags = 0x0001
            else:
                raw = data
                flags = 0x0000

        data_blobs.extend(struct.pack('>I', len(raw)) + raw)
        file_data_offsets[path_tuple] = off
        normalized_finfo[path_tuple] = {
            'flags': flags,
            'country': country,
            'lang': lang,
            'ts': ts
        }

    import collections
    def sort_key(item):
        name = item[0]
        return (qt_hash(name), name)

    stack = collections.deque()
    root_info = {'node': root, 'path_tuple': (), 'idx': 0, 'child_indices': []}
    all_nodes = [root_info]
    stack.append(root_info)

    while stack:
        cur_info = stack.pop()
        cur_node = cur_info['node']
        if cur_node['is_dir']:
            sorted_children = sorted(cur_node['children'].items(), key=sort_key)
            dirs_to_add = []
            for cname, cnode in sorted_children:
                cpath = cur_info['path_tuple'] + (cname,)
                cinfo = {'node': cnode, 'path_tuple': cpath, 'idx': len(all_nodes), 'child_indices': []}
                all_nodes.append(cinfo)
                cur_info['child_indices'].append(cinfo['idx'])
                if cnode['is_dir']:
                    dirs_to_add.append(cinfo)
            for d in dirs_to_add:
                stack.append(d)

    names_data = bytearray()
    name_offsets: Dict[str, int] = {}

    def intern_name(s: str) -> int:
        if s == '':
            return 0
        if s in name_offsets:
            return name_offsets[s]
        off = len(names_data)
        u16 = s.encode('utf-16-be')
        h = qt_hash(s)
        names_data.extend(struct.pack('>HI', len(s), h))
        names_data.extend(u16)
        name_offsets[s] = off
        return off

    for info in all_nodes:
        n = info['node']
        if n['name']:
            intern_name(n['name'])

    tree_data = bytearray()
    for info in all_nodes:
        n = info['node']
        name_off = intern_name(n['name']) if n['name'] else 0
        if n['is_dir']:
            flags = 0x0002
            child_count = len(info['child_indices'])
            child_start = info['child_indices'][0] if child_count > 0 else 0
            ts = 0
            tree_data.extend(struct.pack('>IHIIQ', name_off, flags, child_count, child_start, ts))
        else:
            p_tuple = info['path_tuple']
            f_norm = normalized_finfo[p_tuple]
            d_off = file_data_offsets[p_tuple]
            tree_data.extend(struct.pack('>IHHHIQ', name_off, f_norm['flags'], f_norm['country'], f_norm['lang'], d_off, f_norm['ts']))

    data_off = 20
    names_off = data_off + len(data_blobs)
    tree_off = names_off + len(names_data)
    header = struct.pack('>4sIIII', b'qres', 2, tree_off, data_off, names_off)

    return bytes(header + data_blobs + names_data + tree_data)


def inject_file_into_rcc(input_rcc_bytes: bytes, virtual_path: str, new_content: bytes, compress: bool = True) -> bytes:
    """
    Injects or replaces a file in an RCC archive.
    """
    files = extract_rcc_files(input_rcc_bytes)
    parts = tuple(seg for seg in virtual_path.strip('/').split('/') if seg)

    if compress and len(new_content) > 64:
        comp = zlib.compress(new_content, level=9)
        raw_payload = struct.pack('>I', len(new_content)) + comp
        flags = 0x0001
    else:
        raw_payload = new_content
        flags = 0x0000

    files[parts] = {
        'flags': flags,
        'country': 0,
        'lang': 1,
        'ts': 0,
        'raw_payload': raw_payload,
        'uncompressed_data': new_content
    }

    return build_rcc(files)


def patch_file_in_rcc(input_rcc_bytes: bytes, virtual_path: str, patch_func) -> bytes:
    """
    Applies a transformation function to an existing file in an RCC archive.
    """
    files = extract_rcc_files(input_rcc_bytes)
    parts = tuple(seg for seg in virtual_path.strip('/').split('/') if seg)
    if parts not in files:
        raise KeyError(f"File not found in RCC: {virtual_path}")

    orig_content = files[parts]['uncompressed_data']
    new_content = patch_func(orig_content)

    if files[parts]['flags'] & 1:
        comp = zlib.compress(new_content, level=9)
        files[parts]['raw_payload'] = struct.pack('>I', len(new_content)) + comp
    else:
        files[parts]['raw_payload'] = new_content
    files[parts]['uncompressed_data'] = new_content

    return build_rcc(files)


def repack_core_with_vietnamese(input_rcc_bytes: bytes) -> bytes:
    """
    Patches LanguageList.qml inside core.rcc to include Tiếng Việt registration.
    """
    def patch_language_list(raw_bytes: bytes) -> bytes:
        text = raw_bytes.decode('utf-8')
        target_marker = '{ "text": "Українська", "locale": "uk_UA.UTF-8" },'
        vietnamese_entry = '\n            { "text": "Tiếng Việt", "locale": "vi_VN.UTF-8" },'
        if '{ "text": "Tiếng Việt", "locale": "vi_VN.UTF-8" }' in text:
            return raw_bytes
        if target_marker not in text:
            raise ValueError("Target marker uk_UA.UTF-8 not found in LanguageList.qml")
        patched = text.replace(target_marker, target_marker + vietnamese_entry)
        return patched.encode('utf-8')

    return patch_file_in_rcc(input_rcc_bytes, "gcompris/src/core/LanguageList.qml", patch_language_list)
