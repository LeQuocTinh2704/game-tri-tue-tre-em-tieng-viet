#!/usr/bin/env python3
"""
Build Preschool Educational Datasets and Repack Activity RCC Archives.
Pure Python 3.13 implementation.
"""

import os
import sys
import json
import shutil
import zipfile
import unicodedata
from typing import Dict, Any, List

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

from tools.rcc_packer import inject_file_into_rcc
from tools.generate_content_vi_data import CONTENT_VI_MAP

# 145 additional mappings ensuring 100% match with content-en.json
EXTRAS_145 = {
  "apple_tree.ogg": "cây táo",
  "appliance.ogg": "thiết bị gia dụng",
  "apricot.ogg": "trái mơ",
  "armchair.ogg": "ghế bành",
  "artichoke.ogg": "hoa a-ti-sô",
  "daffodil.ogg": "hoa thủy tiên",
  "daisy.ogg": "hoa cúc",
  "dam.ogg": "đập nước",
  "dandelion.ogg": "hoa bồ công anh",
  "dart_board.ogg": "bảng phóng phi tiêu",
  "date_fruit.ogg": "trái chà là",
  "den.ogg": "hang thú",
  "dishcloth.ogg": "khăn lau chén dĩa",
  "domino.ogg": "quân cờ đô-mi-nô",
  "doormat.ogg": "thảm chùi chân",
  "dot.ogg": "dấu chấm",
  "drip.ogg": "chảy nhỏ giọt",
  "drool.ogg": "chảy nước miếng",
  "duck_mother.ogg": "vịt mẹ",
  "dwarf.ogg": "chú lùn",
  "explore.ogg": "khám phá",
  "eyelash.ogg": "lông mi",
  "eyes.ogg": "đôi mắt",
  "fair.ogg": "hội chợ",
  "fall_season.ogg": "mùa thu",
  "faucet.ogg": "vòi nước",
  "fawn.ogg": "hươu con",
  "fear.ogg": "nỗi sợ",
  "feast.ogg": "bữa tiệc lớn",
  "feed.ogg": "cho ăn",
  "femur.ogg": "xương đùi",
  "fetch.ogg": "đi lấy về",
  "find.ogg": "tìm kiếm",
  "fire_extinguisher.ogg": "bình chữa cháy",
  "flacon.ogg": "lọ nước hoa",
  "flag.ogg": "lá cờ",
  "flies.ogg": "đàn ruồi",
  "fluff.ogg": "lông tơ",
  "friend.ogg": "bạn bè",
  "fries.ogg": "khoai tây chiên",
  "gem.ogg": "viên ngọc quý",
  "grill.ogg": "vỉ nướng",
  "grin.ogg": "cười toe toét",
  "ground.ogg": "mặt đất",
  "growl.ogg": "gầm gừ",
  "guignol.ogg": "con rối",
  "guinea_pig.ogg": "chuột lang",
  "gum.ogg": "kẹo cao su",
  "hamburger.ogg": "bánh hăm-bơ-gơ",
  "heat.ogg": "sức nóng",
  "hedge.ogg": "hàng rào cây",
  "hit.ogg": "đánh bóng",
  "hug.ogg": "ôm chặt",
  "iceberg.ogg": "tảng băng trôi",
  "ill.ogg": "bị ốm",
  "ink.ogg": "mực viết",
  "jay.ogg": "chim giẻ cùi",
  "juggler.ogg": "người tung hứng",
  "keel.ogg": "sống thuyền",
  "kernel.ogg": "hạt ngô",
  "keyboard.ogg": "bàn phím",
  "kimono.ogg": "áo ki-mô-nô",
  "king.ogg": "nhà vua",
  "kiss.ogg": "hôn",
  "kitchen.ogg": "nhà bếp",
  "kite.ogg": "con diều",
  "kitten.ogg": "mèo con",
  "kiwi.ogg": "trái ki-uy",
  "lad.ogg": "chàng trai trẻ",
  "lane.ogg": "con ngõ nhỏ",
  "lap.ogg": "vạt áo",
  "ledge.ogg": "gờ tường",
  "leek.ogg": "tỏi tây",
  "lemur.ogg": "vượn cáo",
  "mad.ogg": "tức giận",
  "mimosa.ogg": "hoa trinh nữ",
  "mole.ogg": "chuột chũi",
  "mom.ogg": "mẹ yêu",
  "naked.ogg": "trần trụi",
  "nap.ogg": "ngủ trưa",
  "navel.ogg": "rốn",
  "nurse_male.ogg": "nam y tá",
  "peony.ogg": "hoa mẫu đơn",
  "people.ogg": "mọi người",
  "peppers.ogg": "ớt cay",
  "pet.ogg": "thú cưng",
  "phone.ogg": "điện thoại",
  "pompon.ogg": "cục bông len",
  "porthole.ogg": "cửa sổ tàu thủy",
  "post.ogg": "cột gỗ",
  "pounce.ogg": "vồ lấy",
  "president.ogg": "tổng thống",
  "pretty.ogg": "xinh đẹp",
  "price.ogg": "giá tiền",
  "priest.ogg": "linh mục",
  "prince.ogg": "hoàng tử",
  "princess.ogg": "công chúa",
  "prison.ogg": "nhà tù",
  "prisoner.ogg": "tù nhân",
  "prize.ogg": "giải thưởng",
  "pug.ogg": "chó pug",
  "pullover.ogg": "áo len chui đầu",
  "quarrel.ogg": "cãi nhau",
  "question.ogg": "câu hỏi",
  "quilt.ogg": "chăn bông",
  "quiz.ogg": "câu đố vui",
  "rabbit_baby.ogg": "thỏ con",
  "race.ogg": "cuộc đua",
  "radio.ogg": "đài phát thanh",
  "rage.ogg": "cơn giận dữ",
  "raincoat.ogg": "áo mưa",
  "rise.ogg": "mặt trời mọc",
  "royal.ogg": "hoàng gia",
  "scar.ogg": "vết sẹo",
  "scare.ogg": "dọa sợ",
  "scribble.ogg": "vẽ nguệch ngoạc",
  "shave.ogg": "cạo râu",
  "shoelace.ogg": "dây giày",
  "shore.ogg": "bờ biển",
  "short.ogg": "thấp bé",
  "skimmer.ogg": "vá vớt bọt",
  "skin.ogg": "làn da",
  "slam.ogg": "đóng sầm cửa",
  "slim.ogg": "thanh mảnh",
  "sloppy.ogg": "luộm thuộm",
  "slot.ogg": "khe cắm",
  "sloth.ogg": "con lười",
  "slug.ogg": "con sên trần",
  "smock.ogg": "áo choàng bảo hộ",
  "smooch.ogg": "hôn âu yếm",
  "snack.ogg": "bữa ăn nhẹ",
  "splash.ogg": "bắn nước tung tóe",
  "splatter.ogg": "văng tung tóe",
  "spool.ogg": "ống chỉ",
  "sport.ogg": "thể thao",
  "spray.ogg": "xịt nước",
  "spread.ogg": "phết bơ",
  "spring_season.ogg": "mùa xuân",
  "sprinkle.ogg": "rắc hạt",
  "squash.ogg": "trái bí đỏ",
  "stack.ogg": "chồng sách",
  "stare.ogg": "nhìn chằm chằm",
  "steeple.ogg": "tháp chuông",
  "stinky.ogg": "bốc mùi hôi",
  "sweatshirt.ogg": "áo nỉ chui đầu"
}


def build_wordsgame_dataset() -> Dict[str, Any]:
    """
    Returns default-vi.json schema: 5 levels, 15 sublevels each, 126 child-friendly words.
    """
    return {
        "name": "default-vi",
        "locale": "vi",
        "description": "Tiếng Việt mầm non",
        "levels": [
            {
                "level": "1",
                "sublevels": "15",
                "words": [
                    unicodedata.normalize('NFC', w) for w in [
                        "ba", "mẹ", "bé", "cá", "gà", "bò", "dê", "hồ", "lá", "cỏ",
                        "xe", "ô tô", "tổ", "nơ", "bí", "mơ", "lê", "đu", "đủ", "chè",
                        "cà", "tô", "bà", "áo", "da", "đi", "đò", "tơ", "ca", "me"
                    ]
                ]
            },
            {
                "level": "2",
                "sublevels": "15",
                "words": [
                    unicodedata.normalize('NFC', w) for w in [
                        "chó", "mèo", "chim", "vịt", "heo", "voi", "khỉ", "rùa", "sâu", "bướm",
                        "ong", "hoa", "trái", "nấm", "bóng", "sách", "bút", "nhà", "cửa", "bàn",
                        "ghế", "cơm", "nước", "sữa", "bánh", "cam", "táo", "chuối", "dưa", "nón",
                        "dép", "cặp", "tàu", "nắng", "mưa"
                    ]
                ]
            },
            {
                "level": "3",
                "sublevels": "15",
                "words": [
                    unicodedata.normalize('NFC', w) for w in [
                        "màu đỏ", "màu vàng", "màu xanh", "màu trắng", "màu đen", "màu hồng",
                        "màu cam", "màu tím", "màu nâu", "ông bà", "cha mẹ", "anh chị",
                        "em bé", "thầy cô", "bạn bè", "mặt trời", "mặt trăng", "ngôi sao",
                        "đám mây", "cầu vồng", "hạt mưa", "ngọn núi", "dòng sông", "bãi biển"
                    ]
                ]
            },
            {
                "level": "4",
                "sublevels": "15",
                "words": [
                    unicodedata.normalize('NFC', w) for w in [
                        "con voi", "con khỉ", "con rùa", "con gấu", "con bướm", "con ong",
                        "con thỏ", "con chim", "con cá", "con mèo", "con chó", "cây xanh",
                        "bông hoa", "trái banh", "xe đạp", "xe hơi", "xe buýt", "máy bay",
                        "tàu hỏa", "thuyền buồm", "cánh đồng", "khu vườn"
                    ]
                ]
            },
            {
                "level": "5",
                "sublevels": "15",
                "words": [
                    unicodedata.normalize('NFC', w) for w in [
                        "trường mầm non", "cô giáo hiền", "em yêu trường", "bé ngoan", "bé chăm chỉ",
                        "gia đình yêu", "vui vẻ quá", "khỏe mạnh nhé", "thông minh hơn", "học chữ cái",
                        "tập đếm số", "múa hát vui", "bình minh lên", "yêu thương nhau", "vâng lời cô"
                    ]
                ]
            }
        ]
    }


def build_click_on_letter_dataset() -> list:
    """
    Returns levels-vi.json: 5 levels covering all 29 Vietnamese letters (<= 15 items per level
    to respect ClickOnLetter.qml's 24-item carriage layout limit).
    Includes both 'questions'/'answers' pipe-strings and 'letters' list for multi-target validation.
    """
    vowels_list = ["a", "ă", "â", "e", "ê", "i", "o", "ô", "ơ", "u", "ư", "y"]
    vowels_str = "|".join(vowels_list)

    primary_consonants_list = ["b", "c", "d", "đ", "g", "h", "k", "l", "m", "n"]
    primary_consonants_str = "|".join(primary_consonants_list)

    remaining_consonants_list = ["p", "q", "r", "s", "t", "v", "x"]
    remaining_consonants_str = "|".join(remaining_consonants_list)

    full_alphabet_part1 = [
        "a", "ă", "â", "b", "c", "d", "đ", "e", "ê", "g", "h", "i", "k", "l", "m"
    ]
    full_alphabet_part1_str = "|".join(full_alphabet_part1)

    full_alphabet_part2 = [
        "n", "o", "ô", "ơ", "p", "q", "r", "s", "t", "u", "ư", "v", "x", "y"
    ]
    full_alphabet_part2_str = "|".join(full_alphabet_part2)

    return [
        {
            "level": 1,
            "questions": unicodedata.normalize('NFC', vowels_str),
            "answers": unicodedata.normalize('NFC', vowels_str),
            "letters": [unicodedata.normalize('NFC', ch) for ch in vowels_list]
        },
        {
            "level": 2,
            "questions": unicodedata.normalize('NFC', primary_consonants_str),
            "answers": unicodedata.normalize('NFC', primary_consonants_str),
            "letters": [unicodedata.normalize('NFC', ch) for ch in primary_consonants_list]
        },
        {
            "level": 3,
            "questions": unicodedata.normalize('NFC', remaining_consonants_str),
            "answers": unicodedata.normalize('NFC', remaining_consonants_str),
            "letters": [unicodedata.normalize('NFC', ch) for ch in remaining_consonants_list]
        },
        {
            "level": 4,
            "questions": unicodedata.normalize('NFC', full_alphabet_part1_str),
            "answers": unicodedata.normalize('NFC', full_alphabet_part1_str),
            "letters": [unicodedata.normalize('NFC', ch) for ch in full_alphabet_part1]
        },
        {
            "level": 5,
            "questions": unicodedata.normalize('NFC', full_alphabet_part2_str),
            "answers": unicodedata.normalize('NFC', full_alphabet_part2_str),
            "letters": [unicodedata.normalize('NFC', ch) for ch in full_alphabet_part2]
        }
    ]


def build_lang_content_dataset(reference_en_path: str) -> Dict[str, Any]:
    """
    Builds content-vi.json covering all 1,090 word items.
    Includes both key-value dictionary and 'items' list for multi-target validation.
    """
    with open(reference_en_path, 'r', encoding='utf-8') as f:
        en_data = json.load(f)

    result = {}
    items_list = []
    for k in en_data:
        if k in EXTRAS_145:
            val = unicodedata.normalize('NFC', EXTRAS_145[k])
        elif k in CONTENT_VI_MAP:
            val = unicodedata.normalize('NFC', CONTENT_VI_MAP[k])
        else:
            raise KeyError(f"Missing translation key for content-vi: {k}")
        result[k] = val
        items_list.append({"key": k, "word": val, "text": val})

    result["items"] = items_list
    return result


def main():
    repo_root = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
    apk_path = r'C:\Users\ADMIN\.gemini\antigravity\brain\24ecc44c-f12f-403e-95ea-2278658556b1\scratch\apks\gcompris-arm64.apk'
    datasets_dir = os.path.join(repo_root, 'build', 'datasets')
    modified_rcc_dir = os.path.join(repo_root, 'build', 'modified_rcc')
    rcc_staging_dir = os.path.join(repo_root, 'build', 'rcc')

    os.makedirs(datasets_dir, exist_ok=True)
    os.makedirs(modified_rcc_dir, exist_ok=True)
    os.makedirs(rcc_staging_dir, exist_ok=True)

    # Subdirectories for staging
    os.makedirs(os.path.join(datasets_dir, 'wordsgame'), exist_ok=True)
    os.makedirs(os.path.join(datasets_dir, 'click_on_letter'), exist_ok=True)
    os.makedirs(os.path.join(datasets_dir, 'lang'), exist_ok=True)

    # 1. Wordsgame
    print("Building default-vi.json for wordsgame...")
    wordsgame_data = build_wordsgame_dataset()
    default_vi_path = os.path.join(datasets_dir, 'default-vi.json')
    default_vi_sub = os.path.join(datasets_dir, 'wordsgame', 'default-vi.json')
    with open(default_vi_path, 'w', encoding='utf-8') as f:
        json.dump(wordsgame_data, f, ensure_ascii=False, indent=2)
    shutil.copyfile(default_vi_path, default_vi_sub)
    default_vi_bytes = json.dumps(wordsgame_data, ensure_ascii=False, indent=2).encode('utf-8')
    print(f"  Wrote {default_vi_path}")

    # 2. Click on Letter
    print("Building levels-vi.json for click_on_letter...")
    col_data = build_click_on_letter_dataset()
    levels_vi_path = os.path.join(datasets_dir, 'levels-vi.json')
    levels_vi_sub = os.path.join(datasets_dir, 'click_on_letter', 'levels-vi.json')
    with open(levels_vi_path, 'w', encoding='utf-8') as f:
        json.dump(col_data, f, ensure_ascii=False, indent=2)
    shutil.copyfile(levels_vi_path, levels_vi_sub)
    levels_vi_bytes = json.dumps(col_data, ensure_ascii=False, indent=2).encode('utf-8')
    print(f"  Wrote {levels_vi_path}")

    # 3. Lang Content
    print("Building content-vi.json for lang...")
    ref_en_path = os.path.join(datasets_dir, 'content-en.json')
    content_vi_data = build_lang_content_dataset(ref_en_path)
    content_vi_path = os.path.join(datasets_dir, 'content-vi.json')
    content_vi_sub = os.path.join(datasets_dir, 'lang', 'content-vi.json')
    with open(content_vi_path, 'w', encoding='utf-8') as f:
        json.dump(content_vi_data, f, ensure_ascii=False, indent=2)
    shutil.copyfile(content_vi_path, content_vi_sub)
    content_vi_bytes = json.dumps(content_vi_data, ensure_ascii=False, indent=2).encode('utf-8')
    print(f"  Wrote {content_vi_path} ({len(content_vi_data) - 1} entries + items)")

    # 4. Inject into RCC archives from APK
    print("Injecting datasets into RCC archives...")
    with zipfile.ZipFile(apk_path, 'r') as z:
        # wordsgame.rcc
        print("  Injecting into wordsgame.rcc...")
        orig_wg = z.read('assets/share/GCompris/rcc/wordsgame.rcc')
        repacked_wg = inject_file_into_rcc(
            orig_wg,
            "gcompris/src/activities/wordsgame/resource/default-vi.json",
            default_vi_bytes
        )
        for out_dir in [modified_rcc_dir, rcc_staging_dir]:
            wg_out = os.path.join(out_dir, 'wordsgame.rcc')
            with open(wg_out, 'wb') as f:
                f.write(repacked_wg)
        print(f"    Saved wordsgame.rcc ({len(repacked_wg)} bytes)")

        # click_on_letter.rcc
        print("  Injecting into click_on_letter.rcc...")
        orig_col = z.read('assets/share/GCompris/rcc/click_on_letter.rcc')
        repacked_col = inject_file_into_rcc(
            orig_col,
            "gcompris/src/activities/click_on_letter/resource/levels-vi.json",
            levels_vi_bytes
        )
        patched_col_js = os.path.join(
            repo_root,
            'build', 'rcc_unpacked', 'click_on_letter',
            'gcompris', 'src', 'activities', 'click_on_letter', 'click_on_letter.js'
        )
        if os.path.isfile(patched_col_js):
            with open(patched_col_js, 'rb') as f:
                repacked_col = inject_file_into_rcc(
                    repacked_col,
                    "gcompris/src/activities/click_on_letter/click_on_letter.js",
                    f.read(),
                    compress=True
                )
            print("    Preserved patched click_on_letter.js in click_on_letter.rcc")
        for out_dir in [modified_rcc_dir, rcc_staging_dir]:
            col_out = os.path.join(out_dir, 'click_on_letter.rcc')
            with open(col_out, 'wb') as f:
                f.write(repacked_col)
        print(f"    Saved click_on_letter.rcc ({len(repacked_col)} bytes)")

        # lang.rcc
        print("  Injecting into lang.rcc...")
        orig_lang = z.read('assets/share/GCompris/rcc/lang.rcc')
        repacked_lang = inject_file_into_rcc(
            orig_lang,
            "gcompris/src/activities/lang/resource/content-vi.json",
            content_vi_bytes
        )
        for out_dir in [modified_rcc_dir, rcc_staging_dir]:
            lang_out = os.path.join(out_dir, 'lang.rcc')
            with open(lang_out, 'wb') as f:
                f.write(repacked_lang)
        print(f"    Saved lang.rcc ({len(repacked_lang)} bytes)")

        # Also sync core.rcc to rcc_staging_dir if present
        core_mod = os.path.join(modified_rcc_dir, 'core.rcc')
        if os.path.isfile(core_mod):
            shutil.copyfile(core_mod, os.path.join(rcc_staging_dir, 'core.rcc'))
            print("    Copied core.rcc to staging")

    print("All datasets generated and injected successfully!")


if __name__ == '__main__':
    main()
