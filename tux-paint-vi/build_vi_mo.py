#!/usr/bin/env python3
"""
Compile Tuxpaint-Android/app/src/main/jni/tuxpaint/src/po/vi.po into
GNU little-endian tuxpaint.mo with patch_tuxpaint_mo.py child-friendly
4yo Southern touch-first polish, hashpjw verification, and zero
untranslated/fuzzy runtime entry assertion.
"""

from __future__ import annotations

import argparse
import gettext
import io
import json
import re
import unicodedata
from pathlib import Path
from typing import Dict, List, Tuple

from patch_tuxpaint_mo import (
    _printf_compatible,
    compile_gnu_mo,
    patch_msgstr,
    verify_mo_hashpjw,
)

BASE_DIR = Path(__file__).resolve().parent
DEFAULT_PO = (
    BASE_DIR
    / "Tuxpaint-Android"
    / "app"
    / "src"
    / "main"
    / "jni"
    / "tuxpaint"
    / "src"
    / "po"
    / "vi.po"
)
DEFAULT_OUT_ASSETS_MO = (
    BASE_DIR
    / "Tuxpaint-Android"
    / "app"
    / "src"
    / "main"
    / "assets"
    / "locale"
    / "vi"
    / "LC_MESSAGES"
    / "tuxpaint.mo"
)
DEFAULT_OUT_BUILD_MO = BASE_DIR / "build" / "tuxpaint.mo"


def _unquote_po(lines: List[str]) -> str:
    out: List[str] = []
    for ln in lines:
        s = ln.strip()
        if s.startswith('"') and s.endswith('"'):
            val = s[1:-1]
            val = val.replace('\\"', '"').replace("\\n", "\n").replace("\\t", "\t").replace("\\\\", "\\")
            out.append(val)
    return "".join(out)


def parse_vi_po(po_path: Path) -> Tuple[Dict[str, str], List[str]]:
    raw = po_path.read_text(encoding="utf-8")
    blocks = re.split(r"\n\n+", raw.strip())
    catalog: Dict[str, str] = {}
    runtime_gaps: List[str] = []

    for b in blocks:
        if b.lstrip().startswith("#~"):
            continue
        is_fuzzy = any(ln.startswith("#,") and "fuzzy" in ln for ln in b.splitlines())
        refs = [ln for ln in b.splitlines() if ln.startswith("#:")]
        is_desktop = bool(refs) and all(
            (".desktop.in" in r or ".appdata.xml.in" in r) for r in refs
        )

        # Support standard msgid/msgstr (no plural forms in vi.po, or handle msgid_plural if any)
        m_id = re.search(r"(?ms)^msgid\s+(.*?)(?=^msgstr\s+)", b)
        m_str = re.search(r"(?ms)^msgstr\s+(.*)\Z", b)
        if not m_id or not m_str:
            continue

        msgid = _unquote_po(m_id.group(1).splitlines())
        msgstr = _unquote_po(m_str.group(1).splitlines())

        if msgid == "":
            catalog[""] = msgstr
            continue

        if is_desktop:
            continue

        if is_fuzzy or not msgstr:
            runtime_gaps.append(msgid)
            continue

        catalog[msgid] = msgstr

    return catalog, runtime_gaps


def build_mo_from_po(po_path: Path, out_paths: List[Path]) -> Dict[str, int]:
    orig_cat, runtime_gaps = parse_vi_po(po_path)
    assert not runtime_gaps, f"Found {len(runtime_gaps)} untranslated/fuzzy runtime entries: {runtime_gaps[:5]}"

    patched_cat: Dict[str, str] = {}
    for k, v in sorted(orig_cat.items(), key=lambda kv: kv[0]):
        patched_cat[k] = patch_msgstr(k, v)

    mo_bytes = compile_gnu_mo(patched_cat)

    # Verify via Python gettext.GNUTranslations
    parsed = gettext.GNUTranslations(io.BytesIO(mo_bytes))
    cat = parsed._catalog
    header = cat.get("", "")
    assert "Language: vi" in header, "Missing Language: vi in .mo header"
    assert "charset=UTF-8" in header or "charset=utf-8" in header, "Missing UTF-8 charset in .mo header"

    for k, v in cat.items():
        if k == "":
            continue
        src = k[0] if isinstance(k, tuple) else str(k)
        assert v, f"Empty translation in .mo for {src!r}"
        assert unicodedata.normalize("NFC", v) == v, f"NFD string in .mo for {src!r}: {v!r}"
        assert _printf_compatible(src, v), f"Printf mismatch for {src!r} -> {v!r}"

    hits, errors = verify_mo_hashpjw(mo_bytes, patched_cat)
    assert hits == len(patched_cat) and not errors, f"hashpjw failures: {errors[:5]}"

    for out_p in out_paths:
        out_p.parent.mkdir(parents=True, exist_ok=True)
        out_p.write_bytes(mo_bytes)

    return {
        "total_entries": len(patched_cat),
        "runtime_gaps": len(runtime_gaps),
        "hashpjw_hits": hits,
        "mo_bytes": len(mo_bytes),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Compile vi.po to verified GNU tuxpaint.mo")
    parser.add_argument("--po", type=Path, default=DEFAULT_PO)
    parser.add_argument("--out", type=Path, action="append", default=None)
    args = parser.parse_args()

    out_paths = args.out if args.out else [DEFAULT_OUT_ASSETS_MO, DEFAULT_OUT_BUILD_MO]
    stats = build_mo_from_po(args.po, out_paths)
    print(json.dumps(stats, ensure_ascii=False))


if __name__ == "__main__":
    main()
