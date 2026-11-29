#!/usr/bin/env python3
"""
Extract assets/locale/vi/LC_MESSAGES/tuxpaint.mo from TuxPaint_v0.9.35.apk,
fix NFD, dropped %s, copy-paste/typo errors, and polish strings for a
4-year-old Southern Vietnamese touch-first user, then compile a standard
little-endian GNU .mo with verified hashpjw table.
"""

from __future__ import annotations

import argparse
import gettext
import io
import json
import re
import struct
import unicodedata
import zipfile
from pathlib import Path
from typing import Dict, List, Tuple

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_SRC_APK = Path(
    r"C:\Users\ADMIN\.gemini\antigravity\brain\24ecc44c-f12f-403e-95ea-2278658556b1\scratch\apks\preview\TuxPaint_v0.9.35.apk"
)
DEFAULT_OUT_MO = Path(__file__).resolve().parent / "build" / "tuxpaint.mo"
DEFAULT_AUDIT_JSON = Path(__file__).resolve().parent / "build" / "tuxpaint_mo_diff.json"
MO_ZIP_ENTRY = "assets/locale/vi/LC_MESSAGES/tuxpaint.mo"

_PRINTF_RE = re.compile(
    r"%(?:(\d+)\$)?[-+ #0]*(?:\d+|\*)?(?:\.(?:\d+|\*))?(?:hh|h|l|ll|j|z|t|L)?([diuoxXfFeEgGaAcspn%])"
)

# Exact intentional glyph/symbol test strings that must remain untouched
PRESERVE_MSGIDS = {
    "",
    ",.?!",
    "017",
    "1Il|",
    "Aa",
    "Hangul",
    "Hiragana",
    "Katakana",
    "OK",
    "O0",
    "Picasso",
    "QX",
    "TV",
    "oO",
    "qx",
    "`%_@$~#{<(^&*",
}

# Curated exact overrides (fixing broken translations, copy-paste bugs,
# dropped placeholders, typos, and core 4yo Southern toolbar/color terms)
EXACT_OVERRIDES: Dict[str, str] = {
    # Broken / copy-paste / typo / printf fixes
    "3D Glasses": "Kính 3D",
    "Click to make the entire picture drip.": "Chạm để làm cả tranh nhỏ giọt.",
    "Smooth": "Làm mượt",
    "Tan!": "Màu da!",
    "Xor Colors": "Màu XOR",
    "Printing…": "Đang in…",
    "Tint": "Nhuộm màu",
    'Your picture has been exported to "%s"!': 'Tranh của bé đã được xuất ra "%s"!',
    'Your slideshow GIF has been exported to "%s"!': 'Ảnh GIF của bé đã được xuất ra "%s"!',
    "Click to flip the picture upside-down.": "Chạm để lật ngược bức tranh.",
    "Click and drag around your picture to look through it with a kaleidoscope!": (
        "Chạm và kéo tay để nhìn tranh qua kính vạn hoa!"
    ),
    "Click and drag the mouse to entirely desaturate parts of your picture that match the chosen color.": (
        "Chạm và kéo tay để làm nhạt phần màu giống với màu đã chọn."
    ),
    "Click and drag to draw bricks.": "Chạm và kéo tay để vẽ những viên gạch.",
    "Click and drag to fill an area by hand, using a brush.": (
        "Chạm và kéo tay để tô màu một vùng bằng cọ vẽ."
    ),
    "Click the primary colors (red, yellow, and blue), white (to tint), grey (to tone), and black (to shade), to mix together a new color.": (
        "Chạm các màu cơ bản (đỏ, vàng, xanh), trắng (làm sáng), xám (làm dịu) và đen (làm tối) để pha thành màu mới."
    ),
    "Metal Paint": "Màu kim loại",
    "Radial": "Tỏa tròn",
    "Transparent Erasers.": "Cục gôm trong suốt.",
    "Sorry! Your picture could not turned into a template!": (
        "Xin lỗi! Không thể chuyển tranh của bé thành mẫu!"
    ),
    "Remember to use the left mouse button!": "Bé hãy chạm nhẹ lên màn hình nhé!",
    # Brand name (never "Tux Sơn")
    "About Tux Paint": "Về Tux Paint",
    "Hide Tux Paint": "Ẩn Tux Paint",
    "Quit Tux Paint": "Thoát Tux Paint",
    "Tux Paint": "Tux Paint",
    "Tux Paint (Fullscreen)": "Tux Paint (Toàn màn hình)",
    "Tux Paint comes with numerous pre-drawn coloring-book style images": (
        "Tux Paint có sẵn nhiều tranh vẽ nét để bé tập tô màu"
    ),
    "Tux Paint is a free, award-winning drawing program for children ages 3 to 12. Tux Paint is used in schools around the world as a computer literacy drawing activity. It combines an easy-to-use interface, fun sound effects, and an encouraging cartoon mascot who guides children as they use the program.": (
        "Tux Paint là phần mềm tập vẽ miễn phí dành cho các bé. Giao diện dễ chạm, âm thanh vui nhộn cùng chú chim cánh cụt Tux dễ thương sẽ đồng hành với bé khi vẽ tranh."
    ),
    # Core toolbar & actions (4yo Southern VN)
    "Paint": "Vẽ",
    "Stamp": "Hình dán",
    "Stamps": "Hình dán",
    "Brushes": "Cọ vẽ",
    "Eraser": "Cục gôm",
    "Eraser!": "Cục gôm!",
    "Erasers": "Cục gôm",
    "Erase": "Xóa",
    "Magic": "Phép màu",
    "Fill": "Tô màu",
    "Text": "Viết chữ",
    "Lines": "Đường thẳng",
    "Shapes": "Hình khối",
    "Back": "Quay lại",
    "New": "Mới",
    "Open": "Mở",
    "Open…": "Mở…",
    "Save": "Lưu",
    "Print": "In",
    "Quit": "Thoát",
    "Undo": "Hoàn tác",
    "Undo!": "Hoàn tác!",
    "Redo": "Làm lại",
    "Redo!": "Làm lại!",
    "Clear": "Xóa màu",
    # Child-friendly colors & magic names
    "Dark green!": "Xanh lá đậm!",
    "Light green!": "Xanh lá nhạt!",
    "Lavender!": "Tím nhạt!",
    "Googly Eyes": "Mắt ngộ nghĩnh",
    "Good job!": "Giỏi quá!",
    "Cool!": "Tuyệt quá!",
    "Great!": "Hay quá!",
    "Keep it up!": "Cố lên nhé!",
    "You can draw just like Picasso!": "Giờ bé có thể vẽ như Picasso!",
    "You can draw in rainbow colors!": "Bé có thể vẽ bằng các màu cầu vồng!",
    "A drawing program for children": "Phần mềm tập vẽ cho bé",
    "The Paint Brush tool lets you draw freehand, using various brushes and colors": (
        "Công cụ cọ vẽ giúp bé vẽ tự do với nhiều nét cọ và màu sắc khác nhau"
    ),
    "The Stamp tool is like a set of rubber stamps or stickers": (
        "Công cụ hình dán giúp bé chọn hình dễ thương để dán lên tranh"
    ),
    "Pick a magical effect to use on your drawing!": "Chọn một phép màu vui nhộn để trang trí tranh nhé!",
    "Pick a picture to stamp around your drawing.": "Chọn một hình dán để dán lên tranh của bé.",
    "Pick a color and a brush shape to draw with.": "Chọn một màu và một nét cọ để vẽ.",
    "Pick a color or picture with which to start a new drawing.": (
        "Bé hãy chọn một màu nền hoặc tranh mẫu để bắt đầu vẽ nhé."
    ),
    "Yes, I’m done!": "Có, bé xong rồi!",
    "No, take me back!": "Không, cho bé quay lại!",
    "Do you really want to quit?": "Bé có muốn thoát không?",
    "If you quit, you’ll lose your picture! Save it?": (
        "Nếu thoát thì tranh của bé sẽ bị mất! Bé có muốn lưu không?"
    ),
    "Save your picture first?": "Bé có muốn lưu tranh trước không?",
    "Replace the picture with your changes?": "Bé có muốn lưu đè lên tranh cũ không?",
    "Your image has been saved!": "Tranh của bé đã được lưu rồi!",
    "Your picture has been printed!": "Tranh của bé đã được in rồi!",
    "You can’t print yet!": "Bé chưa in được đâu!",
    "You already turned this picture into a template. Look for it in the “New“ dialog!": (
        "Bé đã chuyển tranh này thành mẫu rồi. Tìm mẫu trong mục “Mới” nhé!"
    ),
    "Your picture is now available as a template in the “New“ dialog!": (
        "Tranh của bé đã thành mẫu trong mục “Mới” rồi!"
    ),
    "Choose a picture and then click “Open”, “Export”, or “Erase”. Click “Slides” to create a slideshow animation or “Back“ to return to your current picture.": (
        "Chọn một tranh rồi chạm “Mở”, “Xuất” hoặc “Xóa”. Chạm “Trình chiếu” để xem ảnh động hoặc “Quay lại” để về tranh của bé."
    ),
    "Choose a picture and then click “Open”, “Export”, “Template“, or “Erase”. Click “Slides” to create a slideshow animation or “Back“ to return to your current picture.": (
        "Chọn một tranh rồi chạm “Mở”, “Xuất”, “Mẫu” hoặc “Xóa”. Chạm “Trình chiếu” để xem ảnh động hoặc “Quay lại” để về tranh của bé."
    ),
    "Choose the pictures you want, then click “Play”.": (
        "Chọn những tranh bé muốn, rồi chạm nút “Chạy”."
    ),
    "Click and drag the mouse around to draw in freehand; it will be smoothed when you let go.": (
        "Chạm và kéo tay để vẽ tự do; khi bé thả tay, nét vẽ sẽ mượt hơn."
    ),
    "Click to start drawing a line. Let go to complete it.": (
        "Chạm và kéo tay để vẽ một đường thẳng. Thả tay để hoàn tất."
    ),
    "Let go of the button to complete the line.": "Thả tay để hoàn tất đường thẳng.",
    "Let go of the button to complete the line. (Your line’s angle is %.0f degrees.)": (
        "Thả tay để hoàn tất đường thẳng. (Góc của đường thẳng là %.0f độ.)"
    ),
    "Click and drag to draw a flower stalk. Let go to finish the flower.": (
        "Chạm và kéo tay để vẽ thân hoa. Thả tay để hoa nở nhé."
    ),
    "Click and drag to draw lines with an isometric projection.": (
        "Chạm và kéo tay để vẽ đường thẳng theo phép chiếu isometric."
    ),
    "Choose a style of text. Click on your drawing and you can start typing. Press [Enter] or [Tab] to complete the text.": (
        "Chọn kiểu chữ rồi chạm vào tranh để viết chữ. Nhấn [Enter] hoặc [Tab] khi viết xong."
    ),
    "Choose a style of text. Click on your drawing and you can start typing. Press [Enter] or [Tab] to complete the text. By using the selector button and clicking an existing label, you can move it, edit it, and change its text style.": (
        "Chọn kiểu chữ rồi chạm vào tranh để viết chữ. Nhấn [Enter] hoặc [Tab] khi viết xong. Bé cũng có thể chạm vào nhãn chữ có sẵn để kéo, sửa chữ hoặc đổi kiểu chữ."
    ),
    'The font is "%1$s (%2$s)", %3$d pixels tall. Click on your drawing and you can start typing. Press [Enter] or [Tab] to complete the text.': (
        'Phông chữ này là "%1$s (%2$s)", cao %3$d điểm ảnh. Chạm vào tranh để viết chữ rồi nhấn [Enter] hoặc [Tab] khi xong.'
    ),
    'The font is "%1$s (%2$s)", %3$d pixels tall. Click on your drawing and you can start typing. Press [Enter] or [Tab] to complete the text. By using the selector button and clicking an existing label, you can move it, edit it, and change its text style.': (
        'Phông chữ này là "%1$s (%2$s)", cao %3$d điểm ảnh. Chạm vào tranh để viết chữ rồi nhấn [Enter] hoặc [Tab] khi xong. Bé cũng có thể chạm vào nhãn chữ có sẵn để kéo, sửa chữ hoặc đổi kiểu chữ.'
    ),
    "Click in your picture if you wish to reposition this label, type to change the text, and use the options to change its text style. Press [Enter] or [Tab] when you're finished.": (
        "Chạm vào tranh để dời nhãn chữ này, gõ để đổi chữ và dùng các nút để đổi kiểu chữ. Nhấn [Enter] hoặc [Tab] để hoàn tất."
    ),
    "Clicking an existing label (or press [Tab] to cycle through them and [Enter] to choose). Then, you can move it, edit it, and change its text style.": (
        "Chọn một nhãn chữ có sẵn (hoặc nhấn [Tab] để đổi nhãn và [Enter] để chọn). Sau đó, bé có thể di chuyển, sửa chữ và đổi kiểu chữ."
    ),
    "Click multiple times in your picture to create a filled polygon. You may drag points to alter the shape. Drag adjacent points together to merge them. Connect the first and last points to complete the shape.": (
        "Chạm vào tranh nhiều lần để tạo hình đa giác tô màu. Bé có thể kéo các điểm để chỉnh hình, kéo hai điểm gần nhau để gộp lại, và nối điểm đầu với điểm cuối để hoàn thành."
    ),
    "Click to throw confetti!": "Chạm để tung hoa giấy!",
    "Pick a shape. Click to start drawing, drag, and let go when it is the size and shape you want.": (
        "Chọn một hình. Chạm, kéo tay rồi thả tay khi hình vừa ý bé."
    ),
    "Pick a shape. Click to start drawing, drag, and let go when it is the size and shape you want. Move around to rotate it, and click again to draw it.": (
        "Chọn một hình. Chạm, kéo tay rồi thả tay khi hình vừa ý. Kéo xoay quanh để chỉnh góc và chạm lần nữa để vẽ."
    ),
    "Hold the button to stretch the shape.": "Chạm giữ và kéo tay để kéo giãn hình.",
    'Hold the button to stretch the shape. (It has an aspect ratio of "%.2g:1".)': (
        'Chạm giữ và kéo tay để kéo giãn hình. (Tỉ lệ là "%.2g:1".)'
    ),
    "Move the mouse to rotate the shape. Click to draw it.": (
        "Kéo tay để xoay hình rồi chạm để vẽ."
    ),
    "Move the mouse to rotate the shape. Click to draw it. (It is rotated %d degrees.)": (
        "Kéo tay để xoay hình rồi chạm để vẽ. (Đang xoay %d độ.)"
    ),
    "Drag the mouse to rotate the stamp. Click to draw it. (It is rotated %d degrees.)": (
        "Kéo tay để xoay hình dán rồi chạm để dán. (Đang xoay %d độ.)"
    ),
    "Click and drag to turn parts of your picture into white and a color you choose.": (
        "Chạm và kéo tay để đổi phần tranh sang màu trắng và màu bé chọn."
    ),
    "Click and drag the mouse to draw with two brushes that are symmetric across the left and right of your picture.": (
        "Chạm và kéo tay để vẽ bằng hai cọ đối xứng trái và phải."
    ),
    "Click and drag the mouse to draw with two brushes that are symmetric across the top and bottom of your picture.": (
        "Chạm và kéo tay để vẽ bằng hai cọ đối xứng trên và dưới."
    ),
    "Click and drag left and right to separate your picture's red and cyan, to make anaglyphs you can view with 3D glasses!": (
        "Chạm và kéo sang trái và phải để tách màu xanh đỏ xem bằng kính 3D!"
    ),
    "Click and drag left and right to separate your picture's red and cyan, to make anaglyphs you can view with 3D glasses! Use the size option to choose different types.": (
        "Chạm và kéo sang trái và phải để tách màu xanh đỏ xem bằng kính 3D! Dùng cỡ cọ để chọn nhiều kiểu khác nhau."
    ),
    "Click and drag to fill an area with a linear gradient (from the chosen color to transparent). (Your gradient’s angle is %.0f degrees.)": (
        "Chạm và kéo tay để tô dải màu thẳng (từ màu đã chọn đến trong suốt). (Góc dải màu của bé là %.0f độ.)"
    ),
    "Kids are presented with a blank canvas and a variety of drawing tools to help them be creative.": (
        "Các bé sẽ có trang giấy trắng cùng nhiều công cụ tập vẽ để thỏa sức sáng tạo."
    ),
}

# Ordered regex/substring polish rules for remaining non-exact strings
POLISH_SUBS: List[Tuple[str, str]] = [
    (r"\bTux Sơn\b", "Tux Paint"),
    (r"\bNhấn và kéo chuột xung quanh\b", "Chạm và kéo tay"),
    (r"\bNhấn và kéo chuột\b", "Chạm và kéo tay"),
    (r"\bNhấn chuột và di chuyển nó\b", "Chạm và kéo tay"),
    (r"\bNhấn chuột gần\b", "Chạm gần"),
    (r"\bNhấn chuột\b", "Chạm"),
    (r"\bnhấn chuột\b", "chạm"),
    (r"\bDi chuột\b", "Kéo tay"),
    (r"\bdi chuột\b", "kéo tay"),
    (r"\b[Tt]hả nút chuột\b", "thả tay"),
    (r"\b[Bb]uông nút chuột\b", "thả tay"),
    (r"\bBuông chuột\b", "Thả tay"),
    (r"\bthả nút\b", "thả tay"),
    (r"\bNhấn giữ nút chuột\b", "Chạm giữ"),
    (r"\bNhấn lần đầu\b", "Chạm lần đầu"),
    (r"\bNhấn lần nữa\b", "Chạm lần nữa"),
    (r"\bNhấn vào\b", "Chạm vào"),
    (r"\bNhấn để\b", "Chạm để"),
    (r"\bNhấn tranh\b", "Chạm vào tranh"),
    (r"\bNhấn các\b", "Chạm các"),
    (r"\bcủa em\b", "của bé"),
    (r"\bmà em\b", "mà bé"),
    (r"\bnếu em\b", "nếu bé"),
    (r"\bkhi em\b", "khi bé"),
    (r"\bnhững tranh em muốn\b", "những tranh bé muốn"),
    (r"\bmàu em đã chọn\b", "màu bé đã chọn"),
    (r"\bEm có\b", "Bé có"),
    (r"\bEm đã\b", "Bé đã"),
    (r"\bEm chưa\b", "Bé chưa"),
    (r"\bcông cụ chổi\b", "công cụ cọ vẽ"),
    (r"\bcác bút đối xứng\b", "các cọ đối xứng"),
    (r"\bkiểu chổi\b", "kiểu cọ"),
    (r"\bKiểu chổi\b", "Kiểu cọ"),
    (r"\bcủa chổi\b", "của cọ vẽ"),
    (r"\bchổi\b", "cọ vẽ"),
    (r"\bcon mắt ngốc nghếch\b", "mắt ngộ nghĩnh"),
    (r"\bquả trứng\b", "trái trứng"),
    (r"\bhoa giấy !", "hoa giấy!"),
    (r"  +", " "),
]


def _extract_printf_specs(text: str) -> List[tuple]:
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


def gnu_hashpjw(key_bytes: bytes) -> int:
    """Standard GNU gettext hashpjw over UTF-8 C string bytes."""
    hval = 0
    for b in key_bytes:
        hval = ((hval << 4) + b) & 0xFFFFFFFF
        g = hval & 0xF0000000
        if g != 0:
            hval ^= g >> 24
            hval ^= g
    return hval & 0xFFFFFFFF


def _is_prime(n: int) -> bool:
    if n < 2:
        return False
    if n in (2, 3):
        return True
    if n % 2 == 0 or n % 3 == 0:
        return False
    i = 5
    while i * i <= n:
        if n % i == 0 or n % (i + 2) == 0:
            return False
        i += 6
    return True


def _next_prime(n: int) -> int:
    c = n | 1
    while not _is_prime(c):
        c += 2
    return c


def compile_gnu_mo(catalog: Dict[str, str]) -> bytes:
    """Compile little-endian GNU .mo with sorted msgid table and hashpjw hash table."""
    items = sorted(
        ((k.encode("utf-8"), v.encode("utf-8")) for k, v in catalog.items()),
        key=lambda kv: kv[0],
    )
    n = len(items)
    hash_size = _next_prime(max(7, int(n * 1.33) + 1))

    header_size = 28
    orig_table_off = header_size
    trans_table_off = orig_table_off + n * 8
    hash_table_off = trans_table_off + n * 8
    strings_off = hash_table_off + hash_size * 4

    orig_entries: List[Tuple[int, int]] = []
    trans_entries: List[Tuple[int, int]] = []
    ids_buf = bytearray()
    strs_buf = bytearray()

    cur_id_off = strings_off
    for k_bytes, _ in items:
        orig_entries.append((len(k_bytes), cur_id_off))
        ids_buf.extend(k_bytes)
        ids_buf.append(0)
        cur_id_off += len(k_bytes) + 1

    cur_str_off = strings_off + len(ids_buf)
    for _, v_bytes in items:
        trans_entries.append((len(v_bytes), cur_str_off))
        strs_buf.extend(v_bytes)
        strs_buf.append(0)
        cur_str_off += len(v_bytes) + 1

    hash_table = [0] * hash_size
    for idx, (k_bytes, _) in enumerate(items):
        hv = gnu_hashpjw(k_bytes)
        slot = hv % hash_size
        incr = 1 + (hv % (hash_size - 2))
        while hash_table[slot] != 0:
            slot = (slot + incr) % hash_size
        hash_table[slot] = idx + 1  # 1-based index into sorted tables

    out = bytearray()
    out.extend(
        struct.pack(
            "<IIIIIII",
            0x950412DE,
            0,
            n,
            orig_table_off,
            trans_table_off,
            hash_size,
            hash_table_off,
        )
    )
    for length, offset in orig_entries:
        out.extend(struct.pack("<II", length, offset))
    for length, offset in trans_entries:
        out.extend(struct.pack("<II", length, offset))
    for hval in hash_table:
        out.extend(struct.pack("<I", hval))
    out.extend(ids_buf)
    out.extend(strs_buf)
    return bytes(out)


def verify_mo_hashpjw(mo_bytes: bytes, expected_catalog: Dict[str, str]) -> Tuple[int, List[str]]:
    """Independently verify binary .mo header, sorted table, and hashpjw lookup."""
    magic, rev, n, orig_off, trans_off, hash_sz, hash_off = struct.unpack_from("<IIIIIII", mo_bytes, 0)
    assert magic == 0x950412DE, f"Bad magic: {magic:#x}"
    assert rev == 0, f"Unexpected revision: {rev}"
    assert n == len(expected_catalog), f"Count mismatch: {n} != {len(expected_catalog)}"

    hits = 0
    errors: List[str] = []
    for k, expected_v in expected_catalog.items():
        k_bytes = k.encode("utf-8")
        hv = gnu_hashpjw(k_bytes)
        slot = hv % hash_sz
        incr = 1 + (hv % (hash_sz - 2))
        found = None
        for _ in range(hash_sz):
            idx1 = struct.unpack_from("<I", mo_bytes, hash_off + slot * 4)[0]
            if idx1 == 0:
                break
            idx0 = idx1 - 1
            o_len, o_off = struct.unpack_from("<II", mo_bytes, orig_off + idx0 * 8)
            cand_k = mo_bytes[o_off : o_off + o_len]
            if cand_k == k_bytes:
                t_len, t_off = struct.unpack_from("<II", mo_bytes, trans_off + idx0 * 8)
                found = mo_bytes[t_off : t_off + t_len].decode("utf-8")
                break
            slot = (slot + incr) % hash_sz
        if found == expected_v:
            hits += 1
        else:
            errors.append(f"{k!r}: got {found!r}, expected {expected_v!r}")
    return hits, errors


def patch_msgstr(msgid: str, orig: str) -> str:
    if msgid == "":
        # Keep valid GNU gettext header with Language: vi and UTF-8
        val = orig
        if "Language: vi" not in val:
            val += "\nLanguage: vi\n"
        return unicodedata.normalize("NFC", val)
    if msgid in PRESERVE_MSGIDS:
        return unicodedata.normalize("NFC", orig)
    if msgid in EXACT_OVERRIDES:
        return unicodedata.normalize("NFC", EXACT_OVERRIDES[msgid])

    s = orig
    for pat, rep in POLISH_SUBS:
        s = re.sub(pat, rep, s)
    s = s.strip()
    return unicodedata.normalize("NFC", s)


def build_patched_mo(src_apk: Path, out_mo: Path, audit_json: Path | None = None) -> Dict[str, int]:
    with zipfile.ZipFile(src_apk, "r") as zf:
        orig_bytes = zf.read(MO_ZIP_ENTRY)

    orig_tr = gettext.GNUTranslations(io.BytesIO(orig_bytes))
    orig_cat: Dict[str, str] = {
        (k[0] if isinstance(k, tuple) else str(k)): str(v)
        for k, v in orig_tr._catalog.items()
    }

    patched_cat: Dict[str, str] = {}
    diffs = []
    for k, v in sorted(orig_cat.items(), key=lambda kv: kv[0]):
        new_v = patch_msgstr(k, v)
        patched_cat[k] = new_v
        if new_v != v:
            diffs.append({"msgid": k, "old": v, "new": new_v})

    mo_bytes = compile_gnu_mo(patched_cat)

    # Verification 1: gettext.GNUTranslations
    parsed = gettext.GNUTranslations(io.BytesIO(mo_bytes))
    cat = parsed._catalog
    assert len(cat) >= 488, f"Expected >= 488 entries, got {len(cat)}"
    header = cat.get("", "")
    assert "Language: vi" in header, "Missing Language: vi"
    assert "charset=UTF-8" in header or "charset=utf-8" in header, "Missing charset=UTF-8"
    for k, v in cat.items():
        if k == "":
            continue
        src = k[0] if isinstance(k, tuple) else str(k)
        assert v, f"Empty translation for {src!r}"
        assert unicodedata.normalize("NFC", v) == v, f"NFD translation for {src!r}: {v!r}"
        assert _printf_compatible(src, v), f"Printf mismatch for {src!r} -> {v!r}"

    # Verification 2: GNU hashpjw binary table lookup
    hits, errors = verify_mo_hashpjw(mo_bytes, patched_cat)
    assert hits == len(patched_cat) and not errors, f"hashpjw failures: {errors[:5]}"

    out_mo.parent.mkdir(parents=True, exist_ok=True)
    out_mo.write_bytes(mo_bytes)
    if audit_json is not None:
        audit_json.parent.mkdir(parents=True, exist_ok=True)
        audit_json.write_text(json.dumps(diffs, ensure_ascii=False, indent=2), encoding="utf-8")

    return {
        "total_entries": len(patched_cat),
        "changed_entries": len(diffs),
        "hashpjw_hits": hits,
        "orig_bytes": len(orig_bytes),
        "new_bytes": len(mo_bytes),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Patch and compile Tux Paint Vietnamese .mo")
    parser.add_argument("--apk", type=Path, default=DEFAULT_SRC_APK)
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT_MO)
    parser.add_argument("--diff-out", type=Path, default=DEFAULT_AUDIT_JSON)
    args = parser.parse_args()

    stats = build_patched_mo(args.apk, args.out, args.diff_out)
    print(json.dumps(stats, ensure_ascii=False))


if __name__ == "__main__":
    main()
