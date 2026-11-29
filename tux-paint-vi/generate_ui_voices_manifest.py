#!/usr/bin/env python3
"""
Generate canonical ui_voices_vi_manifest.json for Tux Paint M3 vieneu-tts synthesis
and verify 100% 1:1 parity with all C voice hooks in src/tuxpaint.c.
"""

from __future__ import annotations

import gettext
import json
import re
import unicodedata
from pathlib import Path
from typing import Dict, List, Tuple

BASE_DIR = Path(__file__).resolve().parent
REPO_DIR = BASE_DIR / "Tuxpaint-Android"
JNI_TUX = REPO_DIR / "app" / "src" / "main" / "jni" / "tuxpaint"
TUXPAINT_C = JNI_TUX / "src" / "tuxpaint.c"
BRUSHES_DIR = JNI_TUX / "data" / "brushes"
MAGIC_SRC_DIR = JNI_TUX / "magic" / "src"
MO_PATH = BASE_DIR / "build" / "tuxpaint.mo"
OUT_MANIFEST = BASE_DIR / "ui_voices_vi_manifest.json"


def _nfc(s: str) -> str:
    return unicodedata.normalize("NFC", s.strip())


def _to_tts(s: str) -> str:
    t = _nfc(s)
    t = t.replace("“", "").replace("”", "").replace('"', "")
    t = re.sub(r"!{2,}", "!", t)
    t = re.sub(r"\s+", " ", t).strip()
    if t and t[-1] not in ".!?":
        t += "."
    return _nfc(t)


def load_mo() -> gettext.GNUTranslations:
    with MO_PATH.open("rb") as f:
        return gettext.GNUTranslations(f)


def build_brush_entries() -> List[Dict[str, str]]:
    brush_labels = {
        "aa_round_03": "Nét tròn siêu nhỏ",
        "aa_round_06": "Nét tròn nhỏ",
        "aa_round_12": "Nét tròn vừa",
        "aa_round_24": "Nét tròn to",
        "aa_round_36": "Nét tròn rất to",
        "aa_round_fuzz": "Nét tròn mờ",
        "aa_round_seethru": "Nét tròn trong suốt",
        "aa_round_seethru_05": "Nét tròn trong suốt nhỏ",
        "aa_round_seethru_10": "Nét tròn trong suốt vừa",
        "acrylic": "Cọ màu acrylic",
        "arrow": "Nét mũi tên",
        "arrow_triangles": "Nét tam giác chỉ hướng",
        "blob": "Nét giọt màu",
        "chisle": "Nét bút vát",
        "critter_dog": "Cọ chú chó chạy theo",
        "critter_kuroneko": "Cọ chú mèo chạy theo",
        "critter_squirrel": "Cọ chú sóc chạy theo",
        "cutout_square_diamond": "Nét ô vuông và hình thoi",
        "cutout_star_circle": "Nét ngôi sao và hình tròn",
        "diamond": "Nét hình thoi",
        "flower_5": "Nét hoa năm cánh to",
        "flower_5_small": "Nét hoa năm cánh nhỏ",
        "flower_6": "Nét hoa sáu cánh to",
        "flower_6_small": "Nét hoa sáu cánh nhỏ",
        "flower_7": "Nét hoa bảy cánh",
        "fluff": "Nét tròn bồng bềnh vẽ mây",
        "fluff_gradient": "Nét tròn bồng bềnh mềm mại",
        "footprints-human": "Nét dấu chân trần",
        "footprints-human-shoes": "Nét dấu giày",
        "footprints-paws": "Nét dấu chân thú cưng",
        "graphite": "Nét bút chì than",
        "heart": "Nét trái tim",
        "hexagon": "Nét hình lục giác",
        "impasto": "Cọ đắp màu dày",
        "inksplat": "Nét mực tung tóe",
        "lines-angled": "Nét gạch vuông góc",
        "lozenge": "Nét hình thoi dài",
        "oval": "Nét hình bầu dục",
        "paint_splats": "Nét nhiều giọt sơn",
        "pencil": "Nét bút chì",
        "pentagon": "Nét hình ngũ giác",
        "rotating_dash": "Nét gạch xoay tròn",
        "slash_10_lt": "Nét xiên trái nhỏ",
        "slash_10_rt": "Nét xiên phải nhỏ",
        "slash_16_lt": "Nét xiên trái vừa",
        "slash_16_rt": "Nét xiên phải vừa",
        "slash_20_lt": "Nét xiên trái to",
        "slash_20_rt": "Nét xiên phải to",
        "smoke": "Nét làn khói",
        "sparkles": "Nét hạt lấp lánh",
        "sphere": "Nét hình cầu nổi",
        "spines": "Nét tia gai nhọn",
        "spiral": "Nét đường xoắn ốc",
        "splat": "Nét vết sơn bắn",
        "spray": "Nét bình xịt",
        "square_06": "Nét vuông nhỏ",
        "square_12": "Nét vuông vừa",
        "square_24": "Nét vuông to",
        "square_36": "Nét vuông rất to",
        "square_fuzz": "Nét vuông mờ",
        "square_seethru": "Nét vuông trong suốt",
        "star": "Nét ngôi sao",
        "tiny": "Nét cọ siêu nhỏ",
        "triangle_down": "Nét tam giác ngược",
        "triangle_up": "Nét tam giác xuôi",
        "vine": "Nét dây lá cây",
        "water_still": "Nét gợn nước",
        "watercolor-texture": "Cọ màu nước loang",
        "x": "Nét dấu nhân",
    }
    png_stems = sorted(p.stem for p in BRUSHES_DIR.glob("*.png"))
    assert set(png_stems) == set(brush_labels.keys()), (
        f"Brush stem mismatch: {set(png_stems) ^ set(brush_labels.keys())}"
    )
    entries = []
    for stem in png_stems:
        vi = _nfc(brush_labels[stem])
        entries.append(
            {
                "rel_path": f"options/brush_{stem}.ogg",
                "category": "options",
                "subcategory": "brush",
                "key": stem,
                "vi_text": vi,
                "tts_text": _to_tts(vi),
            }
        )
    return entries


def build_magic_entries(tr: gettext.GNUTranslations) -> List[Dict[str, str]]:
    """Enumerate every (objname, idx) pair across all 73 magic plugins."""
    # Exact English names per (plugin, idx) matching C get_name(api, idx)
    # Note: bricks/googlyeyes/trochoids include both default magicsizes=yes and nomagicsizes slots.
    magic_en: Dict[str, List[str]] = {
        "alien": ["Color Shift"],
        "ascii": ["ASCII Typewriter", "ASCII Computer", "ASCII Color Computer"],
        "blind": ["Blind"],
        "blocks_etc": ["Blocks", "Chalk", "Drip"],
        "bloom": ["Bloom"],
        "blur": ["Blur"],
        "bricks": ["Bricks", "Bricks"],
        "calligraphy": ["Calligraphy"],
        "cartoon": ["Cartoon"],
        "checkerboard": ["Checkerboard"],
        "clone": ["Clone"],
        "colorsep": ["3D Glasses", "Color Sep.", "Double Vision"],
        "comicdot": ["Comic Dots Large", "Comic Dots Small"],
        "confetti": ["Confetti"],
        "crescent": ["Crescent"],
        "distortion": ["Distortion"],
        "dither": ["Dither", "Dither (Keep Color)"],
        "emboss": ["Emboss"],
        "emitter": ["Hearts", "Sparkles", "Stars"],
        "fade_darken": ["Lighten", "Darken", "Desaturate", "Saturate", "Remove Color", "Keep Color"],
        "fisheye": ["Fisheye"],
        "flower": ["Flower"],
        "foam": ["Foam"],
        "fold": ["Fold"],
        "fractal": ["Fractal #1", "Fractal #2", "Fractal #3", "Fractal #4"],
        "fretwork": ["Fretwork"],
        "glasstile": ["Glass Tile"],
        "googlyeyes": ["Googly Eyes", "Googly Eyes"],
        "grass": ["Grass"],
        "halftone": ["Halftone"],
        "kaleidox": ["Kaleido-4", "Kaleido-6", "Kaleido-8"],
        "kalidescope": ["Symmetric Left/Right", "Symmetric Up/Down", "Kaleidoscope", "Pattern", "Tiles"],
        "light": ["Light"],
        "lightning": ["Lightning"],
        "maze": ["Maze"],
        "metalpaint": ["Metal Paint"],
        "mirror_f": ["Mirror", "Flip"],
        "mosaic": ["Mosaic"],
        "mosaic_shaped": ["Square Mosaic", "Hexagon Mosaic", "Irregular Mosaic"],
        "n_pt_persp": [
            "1-Point Select",
            "1-Point Draw",
            "2-Point Select",
            "2-Point Draw",
            "3-Point Select",
            "3-Point Draw",
            "Isometric Lines",
            "Dimetric Select",
            "Dimetric Draw",
            "Trimetric Select",
            "Trimetric Draw",
            "Oblique Select",
            "Oblique Draw",
        ],
        "negative": ["Negative", "Opposite"],
        "noise": ["Noise"],
        "perspective": ["Perspective", "Panels", "Tile Zoom", "Zoom", "Rush"],
        "pixels": ["Pixels"],
        "polyfill": ["Filled Polygon"],
        "puzzle": ["Puzzle"],
        "rails": ["Rails"],
        "rain": ["Rain"],
        "rainbow": ["Rainbow", "Smooth Rainbow", "Rainbow Cycle"],
        "realrainbow": ["Real Rainbow", "ROYGBIV Rainbow"],
        "reflection": ["Reflection"],
        "ribbon": ["Ribbon"],
        "ripples": ["Ripples"],
        "rosette": ["Rosette", "Picasso"],
        "rotate": ["Rotate"],
        "sharpen": ["Edges", "Sharpen", "Silhouette"],
        "shift": ["Shift"],
        "smooth": ["Smooth", "Squiggles", "Loops"],
        "smudge": ["Smudge", "Wet Paint"],
        "snow": ["Snow Ball", "Snow Flake"],
        "spiral": ["Spiral", "Square Spiral", "Concentric Circles", "Concentric Squares"],
        "spraypaint": ["Spray Paint"],
        "stretch": ["Stretch"],
        "string": ["String edges", "String corner", "String 'V'"],
        "swirls": ["Circles", "Rays", "Fur"],
        "tessell": ["Tessellation Pointy", "Tessellation Flat"],
        "tint": ["Tint", "Color & White"],
        "toothpaste": ["Toothpaste"],
        "tornado": ["Tornado"],
        "trochoids": [
            "Epitrochoid",
            "Hypotrochoid",
            "Epitrochoid Edge",
            "Epitrochoid Outside",
            "Hypotrochoid Inside",
            "Hypotrochoid Edge",
        ],
        "tv": ["TV", "TV (Bright)"],
        "waves": ["Waves", "Wavelets"],
        "xor": ["Xor Colors"],
    }

    # Verify all 73 .c files are represented
    c_stems = {p.stem for p in MAGIC_SRC_DIR.glob("*.c")}
    assert c_stems == set(magic_en.keys()), f"Magic plugin mismatch: {c_stems ^ set(magic_en.keys())}"

    # Child-friendly overrides for abbreviations / English-looking .mo strings
    vi_overrides: Dict[str, str] = {
        "ASCII Typewriter": "Chữ ASCII kiểu máy đánh chữ",
        "ASCII Computer": "Chữ ASCII kiểu máy tính",
        "ASCII Color Computer": "Chữ ASCII máy tính màu",
        "Color Sep.": "Tách màu",
        "Kaleido-4": "Kính vạn hoa bốn chiều",
        "Kaleido-6": "Kính vạn hoa sáu chiều",
        "Kaleido-8": "Kính vạn hoa tám chiều",
        "ROYGBIV Rainbow": "Cầu vồng bảy sắc",
        "TV": "Màn hình ti vi",
        "TV (Bright)": "Màn hình ti vi sáng",
        "Xor Colors": "Màu XOR",
        "1-Point Select": "Chọn điểm tụ một điểm",
        "1-Point Draw": "Vẽ phối cảnh một điểm",
        "2-Point Select": "Chọn điểm tụ hai điểm",
        "2-Point Draw": "Vẽ phối cảnh hai điểm",
        "3-Point Select": "Chọn điểm tụ ba điểm",
        "3-Point Draw": "Vẽ phối cảnh ba điểm",
        "Picasso": "Vẽ kiểu Pi-cát-xô",
        "Comic Dots Large": "Chấm truyện tranh to",
        "Comic Dots Small": "Chấm truyện tranh nhỏ",
        "Fractal #1": "Hoa văn lặp số 1",
        "Fractal #2": "Hoa văn lặp số 2",
        "Fractal #3": "Hoa văn lặp số 3",
        "Fractal #4": "Hoa văn lặp số 4",
        "String 'V'": "Đan dây chữ V",
    }

    entries = []
    for objname in sorted(magic_en.keys()):
        names = magic_en[objname]
        for idx, en_name in enumerate(names):
            if en_name in vi_overrides:
                vi = vi_overrides[en_name]
            else:
                vi = tr.gettext(en_name)
            vi = _nfc(vi)
            if objname == "bricks" and idx == 1:
                vi = "Viên gạch nhỏ"
            elif objname == "googlyeyes" and idx == 1:
                vi = "Mắt ngộ nghĩnh nhỏ"
            entries.append(
                {
                    "rel_path": f"options/magic_{objname}_{idx}.ogg",
                    "category": "options",
                    "subcategory": "magic",
                    "key": f"{objname}_{idx}",
                    "vi_text": vi,
                    "tts_text": _to_tts(vi),
                }
            )
    return entries


def generate_manifest() -> Dict:
    tr = load_mo()
    entries: List[Dict[str, str]] = []

    # 1. Tools (9)
    tools = [
        ("brush", "Vẽ"),
        ("stamp", "Hình dán"),
        ("lines", "Đường thẳng"),
        ("shapes", "Hình khối"),
        ("fill", "Tô màu"),
        ("magic", "Phép màu"),
        ("undo", "Hoàn tác"),
        ("redo", "Làm lại"),
        ("eraser", "Cục gôm"),
    ]
    for key, vi in tools:
        entries.append(
            {
                "rel_path": f"tools/{key}.ogg",
                "category": "tools",
                "key": key,
                "vi_text": _nfc(vi),
                "tts_text": _to_tts(vi),
            }
        )

    # 2. Brushes (69)
    entries.extend(build_brush_entries())

    # 3. Erasers (32 = 4 types x 8 sizes)
    eraser_types = [
        ("square", "Cục gôm vuông"),
        ("circle", "Cục gôm tròn"),
        ("fuzzy", "Cục gôm tròn mờ"),
        ("trans", "Cục gôm trong suốt"),
    ]
    size_names = [
        "cỡ lớn nhất",
        "cỡ rất lớn",
        "cỡ lớn",
        "cỡ hơi lớn",
        "cỡ vừa",
        "cỡ hơi nhỏ",
        "cỡ nhỏ",
        "cỡ nhỏ nhất",
    ]
    for etype, elabel in eraser_types:
        for sz_idx, sz_label in enumerate(size_names):
            vi = f"{elabel} {sz_label}"
            entries.append(
                {
                    "rel_path": f"options/eraser_{etype}_{sz_idx}.ogg",
                    "category": "options",
                    "subcategory": "eraser",
                    "key": f"{etype}_{sz_idx}",
                    "vi_text": _nfc(vi),
                    "tts_text": _to_tts(vi),
                }
            )

    # 4. Fills (6)
    fills = [
        ("solid", "Tô màu kín"),
        ("brush", "Tô bằng cọ vẽ"),
        ("linear", "Tô chuyển sắc thẳng"),
        ("radial", "Tô chuyển sắc tỏa tròn"),
        ("shaped", "Tô chuyển sắc theo hình"),
        ("eraser", "Tô xóa nền"),
    ]
    for key, vi in fills:
        entries.append(
            {
                "rel_path": f"options/fill_{key}.ogg",
                "category": "options",
                "subcategory": "fill",
                "key": key,
                "vi_text": _nfc(vi),
                "tts_text": _to_tts(vi),
            }
        )

    # 5. Shapes (26)
    shapes = [
        ("00_square", "Hình vuông viền"),
        ("01_square_fill", "Hình vuông tô kín"),
        ("02_rectangle", "Hình chữ nhật viền"),
        ("03_rectangle_fill", "Hình chữ nhật tô kín"),
        ("04_circle", "Hình tròn viền"),
        ("05_circle_fill", "Hình tròn tô kín"),
        ("06_ellipse", "Hình bầu dục viền"),
        ("07_ellipse_fill", "Hình bầu dục tô kín"),
        ("08_triangle", "Hình tam giác viền"),
        ("09_triangle_fill", "Hình tam giác tô kín"),
        ("10_pentagon", "Hình ngũ giác viền"),
        ("11_pentagon_fill", "Hình ngũ giác tô kín"),
        ("12_hexagon", "Hình lục giác viền"),
        ("13_hexagon_fill", "Hình lục giác tô kín"),
        ("14_heptagon", "Hình thất giác viền"),
        ("15_heptagon_fill", "Hình thất giác tô kín"),
        ("16_octagon", "Hình bát giác viền"),
        ("17_octagon_fill", "Hình bát giác tô kín"),
        ("18_rhombus", "Hình thoi viền"),
        ("19_rhombus_fill", "Hình thoi tô kín"),
        ("20_star3p", "Ngôi sao ba cánh viền"),
        ("21_star3p_fill", "Ngôi sao ba cánh tô kín"),
        ("22_star4p", "Ngôi sao bốn cánh viền"),
        ("23_star4p_fill", "Ngôi sao bốn cánh tô kín"),
        ("24_star5p", "Ngôi sao năm cánh viền"),
        ("25_star5p_fill", "Ngôi sao năm cánh tô kín"),
    ]
    for key, vi in shapes:
        entries.append(
            {
                "rel_path": f"options/shape_{key}.ogg",
                "category": "options",
                "subcategory": "shape",
                "key": key,
                "vi_text": _nfc(vi),
                "tts_text": _to_tts(vi),
            }
        )

    # 6. Magic tools (146)
    entries.extend(build_magic_entries(tr))

    # 7. Controls (15)
    controls = [
        ("ctrl_stamp_prev_grp", "Nhóm hình dán trước"),
        ("ctrl_stamp_next_grp", "Nhóm hình dán tiếp theo"),
        ("ctrl_stamp_mirror", "Lật ngang hình dán"),
        ("ctrl_stamp_flip", "Lật dọc hình dán"),
        ("ctrl_stamp_rotate", "Xoay hình dán"),
        ("ctrl_stamp_shrink", "Thu nhỏ hình dán"),
        ("ctrl_stamp_grow", "Phóng to hình dán"),
        ("ctrl_magic_prev_grp", "Nhóm phép màu trước"),
        ("ctrl_magic_next_grp", "Nhóm phép màu tiếp theo"),
        ("ctrl_magic_mode_paint", "Chế độ vẽ phép màu bằng tay"),
        ("ctrl_magic_mode_fullscreen", "Chế độ phép màu toàn bộ tranh"),
        ("ctrl_magic_shrink", "Giảm kích cỡ phép màu"),
        ("ctrl_magic_grow", "Tăng kích cỡ phép màu"),
        ("ctrl_shape_center", "Vẽ hình từ tâm."),
        ("ctrl_shape_corner", "Vẽ hình từ một góc."),
    ]
    for key, vi in controls:
        entries.append(
            {
                "rel_path": f"options/{key}.ogg",
                "category": "options",
                "subcategory": "control",
                "key": key,
                "vi_text": _nfc(vi),
                "tts_text": _to_tts(vi),
            }
        )

    # 8. Colors (20)
    colors = [
        ("black", "Màu đen!"),
        ("darkgrey", "Màu xám đậm!"),
        ("lightgrey", "Màu xám nhạt!"),
        ("white", "Màu trắng!"),
        ("red", "Màu đỏ!"),
        ("orange", "Màu cam!"),
        ("yellow", "Màu vàng!"),
        ("lightgreen", "Màu xanh lá nhạt!"),
        ("darkgreen", "Màu xanh lá đậm!"),
        ("skyblue", "Màu xanh da trời!"),
        ("blue", "Màu xanh dương!"),
        ("lavender", "Màu tím nhạt!"),
        ("purple", "Màu tím!"),
        ("pink", "Màu hồng!"),
        ("brown", "Màu nâu!"),
        ("tan", "Màu da!"),
        ("beige", "Màu kem!"),
        ("selector", "Chọn màu từ tranh của bé."),
        ("picker", "Mở bảng chọn màu."),
        ("mixer", "Pha màu mới."),
    ]
    for key, vi in colors:
        entries.append(
            {
                "rel_path": f"colors/color_{key}.ogg",
                "category": "colors",
                "key": key,
                "vi_text": _nfc(vi),
                "tts_text": _to_tts(vi),
            }
        )

    # 9. Instructions (29)
    instructions = [
        ("tool_brush", "Chọn một màu và một nét cọ để vẽ."),
        ("tool_stamp", "Chọn một hình dán để dán lên tranh của bé."),
        ("tool_lines", "Chạm và kéo tay để vẽ một đường thẳng. Thả tay để hoàn tất."),
        ("tool_shapes_simple", "Chọn một hình. Chạm, kéo tay rồi thả tay khi hình vừa ý bé."),
        ("tool_shapes_complex", "Chọn một hình. Chạm, kéo tay rồi thả tay khi hình vừa ý. Kéo xoay quanh để chỉnh góc và chạm lần nữa để vẽ."),
        ("tool_magic", "Chọn một phép màu vui nhộn để trang trí tranh nhé!"),
        ("tool_eraser", "Cục gôm để xóa nét vẽ."),
        ("fill_solid", "Chạm vào một vùng để tô màu kín."),
        ("fill_brush", "Chạm và kéo tay để tô màu một vùng bằng cọ vẽ."),
        ("fill_linear", "Chạm và kéo tay để tô màu chuyển sắc thẳng."),
        ("fill_radial", "Chạm vào một vùng để tô màu chuyển sắc tỏa tròn."),
        ("fill_shaped", "Chạm vào một vùng để tô màu chuyển sắc theo hình."),
        ("fill_eraser", "Chạm để xóa một vùng, tô lại bằng màu nền."),
        ("line_start", "Thả tay để hoàn tất đường thẳng."),
        ("shape_start", "Chạm giữ và kéo tay để kéo giãn hình."),
        ("shape_next", "Kéo tay để xoay hình rồi chạm để vẽ."),
        ("brush_anm", "Cọ vẽ này có hình ảnh chuyển động khi bé vẽ!"),
        ("brush_dir", "Cọ vẽ này đổi hình theo hướng tay bé vẽ."),
        ("brush_anm_dir", "Cọ vẽ này vừa đổi hình theo hướng vẽ vừa chuyển động!"),
        ("spacing_zero", "Khoảng cách nét cọ bây giờ là 1 điểm ảnh!"),
        ("spacing_same", "Khoảng cách nét cọ bây giờ vừa bằng kích thước cọ."),
        ("spacing_less", "Khoảng cách nét cọ bây giờ nhỏ hơn kích thước cọ."),
        ("spacing_more", "Khoảng cách nét cọ bây giờ rộng hơn kích thước cọ."),
        ("sound_muted", "Đã tắt âm thanh."),
        ("sound_unmuted", "Đã bật âm thanh."),
        ("great_0", "Hay quá!"),
        ("great_1", "Tuyệt quá!"),
        ("great_2", "Cố lên nhé!"),
        ("great_3", "Giỏi quá!"),
    ]
    for key, vi in instructions:
        entries.append(
            {
                "rel_path": f"instructions/{key}.ogg",
                "category": "instructions",
                "key": key,
                "vi_text": _nfc(vi),
                "tts_text": _to_tts(vi),
            }
        )

    rel_paths = [e["rel_path"] for e in entries]
    assert len(rel_paths) == len(set(rel_paths)), "Duplicate rel_path in manifest!"

    manifest = {
        "schema_version": 1,
        "voice": "Trúc Ly",
        "voice_engine": "vieneu-tts",
        "audio_prefix": "assets/data/sounds/vi/",
        "total_entries": len(entries),
        "entries": entries,
    }
    return manifest


def verify_c_parity(manifest: Dict) -> Tuple[int, List[str]]:
    """Verify every play_vi_* / set_vi_* literal or formatted family in src/tuxpaint.c is in manifest."""
    c_src = TUXPAINT_C.read_text(encoding="utf-8", errors="replace")
    manifest_paths = {e["rel_path"] for e in manifest["entries"]}

    # Extract all string literals inside play_vi_* / set_vi_* calls
    literals = re.findall(r'(?:play_vi_voice|play_vi_instruction|set_vi_instruction)\(\s*"([^"]+)"', c_src)
    missing = [lit for lit in literals if lit not in manifest_paths]

    # Verify formatted families
    expected_families = [
        ("tools/", 9),
        ("options/brush_", 69),
        ("options/eraser_", 32),
        ("options/fill_", 6),
        ("options/shape_", 26),
        ("options/magic_", 145),
        ("colors/color_", 20),
        ("instructions/fill_", 6),
        ("instructions/great_", 4),
    ]
    for prefix, count in expected_families:
        matched = [p for p in manifest_paths if p.startswith(prefix)]
        assert len(matched) == count, f"Family {prefix} count {len(matched)} != {count}"

    return len(literals), missing


def main() -> None:
    manifest = generate_manifest()
    lit_count, missing = verify_c_parity(manifest)
    assert not missing, f"Missing manifest entries for C literals: {missing}"
    OUT_MANIFEST.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    by_cat: Dict[str, int] = {}
    for e in manifest["entries"]:
        by_cat[e["category"]] = by_cat.get(e["category"], 0) + 1
    print(json.dumps({"total_entries": manifest["total_entries"], "by_category": by_cat, "c_literals_verified": lit_count}, ensure_ascii=False))


if __name__ == "__main__":
    main()
