#!/usr/bin/env python3
"""
Read assets/stamps/*.txt from TuxPaint_v0.9.35.apk, fill all 57 missing vi.utf8=
entries, fix NFD, typos, Northern terms, emoticons, parenthetical pronunciation
notes, and 1-word entries, write patched .txt files to tux_paint/build/stamps_txt/,
and emit tux_paint/stamps_vi_manifest.json (951 .png+.txt synthesis targets).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import unicodedata
import zipfile
from pathlib import Path
from typing import Dict, List, Optional, Tuple

DEFAULT_SRC_APK = Path(
    r"C:\Users\ADMIN\.gemini\antigravity\brain\24ecc44c-f12f-403e-95ea-2278658556b1\scratch\apks\preview\TuxPaint_v0.9.35.apk"
)
BASE_DIR = Path(__file__).resolve().parent
DEFAULT_TXT_OUT_DIR = BASE_DIR / "build" / "stamps_txt"
DEFAULT_MANIFEST_OUT = BASE_DIR / "stamps_vi_manifest.json"

TTS_VOICE = "vi-VN-HoaiMyNeural"
TTS_RATE = "-6%"
TTS_PITCH = "+2Hz"

# All 57 stamps in TuxPaint_v0.9.35.apk that lack vi.utf8= (all 57 have .png)
MISSING_VI_TRANSLATIONS: Dict[str, str] = {
    "animals/004_penguin_with_spider.txt": "Chim cánh cụt và bạn nhện.",
    "animals/004_pengwin.txt": "Đàn chim cánh cụt vui mừng!",
    "animals/009_spider_computer.txt": "Con nhện đang chơi máy tính.",
    "animals/009_spider_fly.txt": "Con nhện đang nhảy múa với con ruồi.",
    "animals/009_spider_football.txt": "Con nhện đang chơi đá banh.",
    "animals/009_wings.txt": "Đôi cánh.",
    "animals/011_hedgehog.txt": "Con nhím nhỏ.",
    "animals/015_teddy_bear.txt": "Chú gấu bông.",
    "clothes/001_button.txt": "Cái nút áo.",
    "food/001_cheese.txt": "Miếng phô mai.",
    "food/001_pizza.txt": "Một miếng bánh pizza.",
    "food/002_smallcake.txt": "Bánh kem nhỏ.",
    "household/001_cylinder.txt": "Bình ga.",
    "household/007_cementmixer.txt": "Máy trộn xi măng.",
    "household/007_spade.txt": "Cái xẻng làm vườn.",
    "medical/001_tooth.txt": "Cái răng.",
    "naturalforces/001_lens_flare.txt": "Ánh nắng chói chang.",
    "people/003_mermaid.txt": "Nàng tiên cá.",
    "plants/002_adeenia.txt": "Hoa sứ.",
    "plants/002_anthoorium.txt": "Hoa hồng môn.",
    "plants/002_appooppanthady.txt": "Hoa bông trắng.",
    "plants/002_bolsom.txt": "Hoa bóng nước.",
    "plants/002_chemparathi.txt": "Hoa dâm bụt.",
    "plants/003_chuvanna_plastic_poo.txt": "Bông hoa nhựa màu đỏ.",
    "seasonal/002_Mince_Pie.txt": "Bánh nướng Giáng sinh.",
    "seasonal/002_Santa.txt": "Ông già Nô-en.",
    "seasonal/002_present.txt": "Hộp quà xinh xắn.",
    "seasonal/004_grave-e.txt": "Bia mộ.",
    "seasonal/005_dreydl-gimmel.txt": "Con quay chữ Gi-men.",
    "seasonal/005_dreydl-hay.txt": "Con quay chữ Hê.",
    "seasonal/005_dreydl-nun.txt": "Con quay chữ Nun.",
    "seasonal/005_dreydl-shin.txt": "Con quay chữ Sin.",
    "space/001_rocket1.txt": "Tên lửa.",
    "space/001_rocket2.txt": "Tên lửa.",
    "space/001_rocket3.txt": "Tên lửa.",
    "space/001_rocket4.txt": "Tên lửa.",
    "space/001_rocket5.txt": "Tên lửa.",
    "space/001_satellite.txt": "Vệ tinh ngoài không gian.",
    "space/002_0_sun.txt": "Ông Mặt Trời tỏa sáng ở giữa hệ Mặt Trời.",
    "space/002_1_mercury.txt": "Sao Thủy, hành tinh nhỏ nhất và gần Mặt Trời nhất.",
    "space/002_2_venus.txt": "Sao Kim, hành tinh thứ hai trong hệ Mặt Trời.",
    "space/002_4_mars.txt": "Sao Hỏa, hành tinh màu đỏ.",
    "space/002_5_jupiter.txt": "Sao Mộc, hành tinh lớn nhất trong hệ Mặt Trời.",
    "space/002_6_saturn.txt": "Sao Thổ, hành tinh có vành đai rất đẹp.",
    "space/002_7_uranus.txt": "Sao Thiên Vương, hành tinh băng giá nghiêng một bên.",
    "space/002_8_neptune.txt": "Sao Hải Vương, hành tinh băng giá màu xanh.",
    "space/002_9_pluto.txt": "Sao Diêm Vương và mặt trăng nhỏ.",
    "sports/001_football.txt": "Trái banh bầu dục.",
    "symbols/030_dollars_1_dollar.txt": "Ký hiệu tiền đô-la.",
    "symbols/030_dollars_2_cent.txt": "Ký hiệu tiền xu xen.",
    "symbols/030_euro_1_euro.txt": "Ký hiệu tiền Ơ-rô.",
    "symbols/030_euro_2_cent.txt": "Ký hiệu tiền xu Ơ-rô.",
    "symbols/030_gbp_1_pound.txt": "Ký hiệu tiền bảng Anh.",
    "symbols/030_gbp_2_penny.txt": "Ký hiệu tiền xu bảng Anh.",
    "symbols/030_yen_1_yen.txt": "Ký hiệu tiền yên Nhật.",
    "town/007_eiffel_tower.txt": "Tháp Ép-phen ở Pa-ri.",
    "vehicles/001_wheel_tractor.txt": "Bánh xe máy cày.",
}

# Exact curated overrides for typos, mistranslations, 1-word expansions,
# Northern -> Southern terms, coins, chess pieces, and child-friendly polish
EXACT_STAMP_OVERRIDES: Dict[str, str] = {
    "animals/003_chicken_profile.txt": "Con gà.",
    "animals/003_magpie.txt": "Con chim ác là.",
    "animals/003_little-penguin.txt": "Chim cánh cụt nhỏ.",
    "animals/003_magellanic_penguin.txt": "Chim cánh cụt Magellan.",
    "animals/003_penguin.txt": "Chim cánh cụt.",
    "animals/004_tux.txt": "Chim cánh cụt Tux.",
    "animals/006_dinosaurSings.txt": "Khủng long đang hát!",
    "animals/008_bee.txt": "Con ong.",
    "animals/008_xanthia.txt": "Con bướm Xan-ti-a.",
    "animals/011_badger.txt": "Con lửng.",
    "animals/011_hippopotamus.txt": "Con hà mã.",
    "animals/011_wildboar.txt": "Hai con heo rừng.",
    "animals/013_orca.txt": "Cá voi sát thủ.",
    "animals/014_bear.txt": "Con gấu.",
    "animals/017_yak.txt": "Bò Tây Tạng.",
    "animals/018_camel.txt": "Con lạc đà.",
    "animals/019_tiger.txt": "Con cọp.",
    "animals/019_tiger_sumatran.txt": "Con cọp Sumatra.",
    "animals/021_caribou.txt": "Tuần lộc Caribou.",
    "animals/023_horse.txt": "Con ngựa.",
    "animals/026_kangaroo.txt": "Con chuột túi màu đỏ.",
    "animals/027_kangaroo-silo.txt": "Con chuột túi.",
    "clothes/001_black_dress.txt": "Chiếc đầm màu đen.",
    "clothes/001_bluejeans1.txt": "Quần jean xanh có miếng vá.",
    "clothes/001_bluejeans2.txt": "Quần jean màu xanh.",
    "clothes/001_jacket.txt": "Cái áo len màu xám.",
    "clothes/001_t_jacket.txt": "Áo len.",
    "clothes/001_t-shirt_01.txt": "Áo thun.",
    "clothes/001_t_tshirt.txt": "Áo thun.",
    "clothes/001_t_pants.txt": "Cái quần.",
    "clothes/001_t_sock.txt": "Chiếc vớ.",
    "clothes/004_crown1.txt": "Vương miện.",
    "clothes/004_crown2.txt": "Vương miện.",
    "clothes/004_elfhat.txt": "Cái nón màu xanh lá.",
    "clothes/004_green_fedora.txt": "Cái nón phớt màu xanh lá.",
    "clothes/004_greenhat.txt": "Cái nón màu xanh lá.",
    "clothes/004_hardhat.txt": "Cái nón bảo hộ màu vàng.",
    "clothes/004_sombrero.txt": "Cái nón rộng vành.",
    "food/004_avocado.txt": "Trái bơ.",
    "food/004_banana.txt": "Trái chuối.",
    "food/005_banana.txt": "Trái chuối.",
    "food/004_grapes.txt": "Chùm nho.",
    "food/005_grapes.txt": "Chùm nho.",
    "food/004_kiwi.txt": "Trái ki-uy.",
    "food/004_mandarine.txt": "Trái quýt.",
    "food/004_pineapple.txt": "Trái thơm.",
    "food/005_pineapple.txt": "Trái thơm.",
    "food/005_apple_core.txt": "Lõi trái táo.",
    "food/005_apple_core_01.txt": "Lõi trái táo.",
    "food/005_peach.txt": "Trái đào.",
    "food/008_chilepepper.txt": "Trái ớt.",
    "food/008_corn.txt": "Trái bắp ngọt màu vàng.",
    "food/008_garlic.txt": "Củ tỏi.",
    "food/008_garlics.txt": "Chùm củ tỏi.",
    "food/008_lettuce.txt": "Bắp cải xà lách.",
    "food/008_redlettuce.txt": "Bắp cải xà lách màu đỏ.",
    "food/008_mushroom.txt": "Cây nấm.",
    "food/008_pattypan_squash.txt": "Trái bí đĩa.",
    "food/008_pepper.txt": "Trái ớt chuông màu xanh lá.",
    "food/008_yellowpepper.txt": "Trái ớt chuông màu vàng.",
    "food/008_pumpkin_small.txt": "Trái bí đỏ nhỏ xíu.",
    "hobbies/001_knitting.txt": "Đan len tạo ra đồ rất đẹp và ấm áp.",
    "hobbies/005_cello.txt": "Đàn xen-lô.",
    "household/001_clothes_iron.txt": "Cái bàn ủi quần áo.",
    "household/001_key.txt": "Chìa khóa.",
    "household/001_toilet.txt": "Nhớ giật nước và rửa tay bằng xà bông nhé!",
    "household/003_bottle.txt": "Cái chai.",
    "household/003_glass.txt": "Ly nước.",
    "household/003_mug.txt": "Cái ca.",
    "household/003_spoon.txt": "Cái muỗng.",
    "household/004_spoon.txt": "Cái muỗng.",
    "household/004_pasta_pot.txt": "Cái nồi lớn để nấu mì và canh.",
    "household/005_nutcracker.txt": "Cái kẹp hạt.",
    "household/005_pepper_grinder.txt": "Cối xay tiêu.",
    "household/006_calculator.txt": "Máy tính bỏ túi.",
    "household/006_inkjet_printer.txt": "Máy in phun màu.",
    "household/006_laser_printer.txt": "Máy in la-de.",
    "household/006_monitor.txt": "Màn hình máy tính. Bé có thấy gì không?",
    "household/007_hammer.txt": "Cái búa.",
    "household/007_hammer2.txt": "Cái búa.",
    "household/007_paintbrush_large.txt": "Cọ sơn lớn.",
    "medical/001_digitalthermometer.txt": "Nhiệt kế điện tử để đo thân nhiệt cho bé.",
    "military/002_bullet.txt": "Viên đạn.",
    "military/003_mustang.txt": "Máy bay Mát-xtăng.",
    "military/003_ww2_german_gun.txt": "Khẩu súng cổ từ Thế chiến thứ hai.",
    "naturalforces/001_fire.txt": "Ngọn lửa!",
    "naturalforces/001_lightningbolt.txt": "Tia chớp.",
    "people/002_eye_green_left.txt": "Con mắt màu xanh lá.",
    "people/002_head_female.txt": "Cái đầu.",
    "people/002_wig.txt": "Mái tóc.",
    "people/002_wig2.txt": "Mái tóc.",
    "people/002_wig3.txt": "Mái tóc.",
    "people/003_man_in_suit.txt": "Chú mặc đồ vest.",
    "people/003_woman_dancing.txt": "Cô gái đang nhảy múa trong chiếc đầm dạ hội.",
    "plants/001_eggplant.txt": "Cây cà tím.",
    "plants/001_lettuce_bolted.txt": "Cây xà lách.",
    "plants/002_daffodil.txt": "Hoa thủy tiên.",
    "plants/002_flower10.txt": "Hoa dâm bụt.",
    "plants/002_iris.txt": "Hoa diên vĩ.",
    "seasonal/001_balloon.txt": "Bong bóng!",
    "seasonal/002_elfhat.txt": "Cái nón chú lùn.",
    "seasonal/002_star.txt": "Ngôi sao.",
    "seasonal/002_stocking.txt": "Chiếc vớ Giáng sinh.",
    "seasonal/002_xmas_tp_bulb.txt": "Trái châu trang trí.",
    "seasonal/003_daffodil.txt": "Hoa thủy tiên.",
    "seasonal/004_bat_left.txt": "Con dơi.",
    "seasonal/004_ghost.txt": "Con ma.",
    "seasonal/005_dreydl.txt": "Con quay mặt tư.",
    "seasonal/005_menorah.txt": "Chân đèn Me-no-ra.",
    "space/001_voyager2.txt": "Tàu thám hiểm vũ trụ Voyager 2.",
    "sports/001_australian_rules_football.txt": "Trái banh bầu dục Úc.",
    "sports/001_basketball.txt": "Trái banh rổ.",
    "sports/001_cricketball.txt": "Trái banh crikê.",
    "sports/001_soccer.txt": "Trái banh đá.",
    "sports/001_tennis_ball.txt": "Trái banh quần vợt.",
    "sports/002_volleyball.txt": "Trái banh chuyền.",
    "sports/001_trophy_cup.txt": "Cúp vô địch.",
    "symbols/001_recycle.txt": "Ký hiệu tái chế.",
    "symbols/006_f_filled.txt": "Chữ thường f.",
    "symbols/006_j_filled.txt": "Chữ thường j.",
    "symbols/006_w_filled.txt": "Chữ thường w.",
    "symbols/006_z_filled.txt": "Chữ thường z.",
    "symbols/007_F_filled.txt": "Chữ hoa F.",
    "symbols/007_J_filled.txt": "Chữ hoa J.",
    "symbols/007_W_filled.txt": "Chữ hoa W.",
    "symbols/007_Z_filled.txt": "Chữ hoa Z.",
    "symbols/009_f_outline.txt": "Chữ thường f.",
    "symbols/009_j_outline.txt": "Chữ thường j.",
    "symbols/009_w_outline.txt": "Chữ thường w.",
    "symbols/009_z_outline.txt": "Chữ thường z.",
    "symbols/010_F_outline.txt": "Chữ hoa F.",
    "symbols/010_J_outline.txt": "Chữ hoa J.",
    "symbols/010_W_outline.txt": "Chữ hoa W.",
    "symbols/010_Z_outline.txt": "Chữ hoa Z.",
    "symbols/020_n_with_tilda_filled.txt": "Chữ tiếng Tây Ban Nha n thường có dấu ngã.",
    "symbols/021_N_with_tilda_filled.txt": "Chữ tiếng Tây Ban Nha N hoa có dấu ngã.",
    "symbols/023_n_with_tilda_outline.txt": "Chữ tiếng Tây Ban Nha n thường có dấu ngã.",
    "symbols/024_N_with_tilda_outline.txt": "Chữ tiếng Tây Ban Nha N hoa có dấu ngã.",
    "symbols/025_b_1_king.txt": "Quân vua trong cờ vua.",
    "symbols/025_b_2_queen.txt": "Quân hậu trong cờ vua.",
    "symbols/025_b_3_bishop.txt": "Quân tượng trong cờ vua.",
    "symbols/025_b_4_knight.txt": "Quân mã hình con ngựa trong cờ vua.",
    "symbols/025_b_5_rook.txt": "Quân xe trong cờ vua.",
    "symbols/025_b_6_pawn.txt": "Quân tốt trong cờ vua.",
    "symbols/025_w_1_king.txt": "Quân vua trong cờ vua.",
    "symbols/025_w_2_queen.txt": "Quân hậu trong cờ vua.",
    "symbols/025_w_3_bishop.txt": "Quân tượng trong cờ vua.",
    "symbols/025_w_4_knight.txt": "Quân mã hình con ngựa trong cờ vua.",
    "symbols/025_w_5_rook.txt": "Quân xe trong cờ vua.",
    "symbols/025_w_6_pawn.txt": "Quân tốt trong cờ vua.",
    "symbols/026_excited.txt": "Hào hứng quá!",
    "symbols/026_mad.txt": "Giận dữ.",
    "symbols/026_sad.txt": "Buồn quá.",
    "symbols/032_001penny.txt": "Đồng xu một xen Ca-na-đa.",
    "symbols/032_005nickel.txt": "Đồng xu năm xen Ca-na-đa.",
    "symbols/032_010dime.txt": "Đồng xu mười xen Ca-na-đa.",
    "symbols/032_025quarter.txt": "Đồng xu hai mươi lăm xen Ca-na-đa.",
    "symbols/032_100loonie.txt": "Đồng xu một đô-la Ca-na-đa.",
    "symbols/032_200toonie.txt": "Đồng xu hai đô-la Ca-na-đa.",
    "symbols/034_001.txt": "Đồng xu một xen Âu.",
    "symbols/034_002.txt": "Đồng xu hai xen Âu.",
    "symbols/034_005.txt": "Đồng xu năm xen Âu.",
    "symbols/034_010.txt": "Đồng xu mười xen Âu.",
    "symbols/034_020.txt": "Đồng xu hai mươi xen Âu.",
    "symbols/034_050.txt": "Đồng xu năm mươi xen Âu.",
    "symbols/034_100.txt": "Đồng xu một ơ-rô.",
    "symbols/034_200.txt": "Đồng xu hai ơ-rô.",
    "symbols/037_001penny.txt": "Đồng xu một xen Mỹ.",
    "symbols/037_005nickel.txt": "Đồng xu năm xen Mỹ.",
    "symbols/037_010dime.txt": "Đồng xu mười xen Mỹ.",
    "symbols/037_025quarter.txt": "Đồng xu hai mươi lăm xen Mỹ.",
    "symbols/037_050kennedy-halfdollar.txt": "Đồng xu năm mươi xen Mỹ.",
    "symbols/037_100sacagawea.txt": "Đồng xu một đô-la Mỹ.",
    "symbols/039_heart.txt": "Hình trái tim.",
    "symbols/039_star.txt": "Ngôi sao.",
    "town/001_uk_post_box.txt": "Thùng thư màu đỏ.",
    "town/002_gate.txt": "Cái cổng.",
    "town/002_mine.txt": "Hầm mỏ.",
    "town/005_cave_entrance.txt": "Cửa hang động.",
    "town/005_stables.txt": "Chuồng ngựa.",
    "town/005_tavern.txt": "Quán ăn.",
    "town/005_tent.txt": "Cái lều.",
    "town/006_inukshuk-outline.txt": "Cột đá I-núc-súc.",
    "town/006_inukshuk-photo.txt": "Cột đá I-núc-súc.",
    "town/008_crossroads.txt": "Ngã tư đường.",
    "town/008_roundabout.txt": "Sắp đến vòng xoay! Bé rẽ hướng nào?",
    "town/008_stop.txt": "Biển báo Dừng lại.",
    "town/008_stoplight_01_red.txt": "Đèn đỏ là phải dừng lại.",
    "town/008_stoplight_02_yellow.txt": "Đèn vàng là chạy chậm và dừng lại.",
    "town/008_stoplight_03_green.txt": "Đèn xanh lá là được đi tiếp.",
    "town/008_toilets.txt": "Nhà vệ sinh.",
    "town/008_xing_ped.txt": "Lối qua đường cho người đi bộ.",
    "vehicles/001_7spoke256.txt": "Cái bánh xe.",
    "vehicles/002_beetle.txt": "Xe hơi con bọ.",
    "vehicles/002_sedan.txt": "Xe hơi.",
    "vehicles/009_tux_tractor.txt": "Chim cánh cụt Tux lái máy cày!",
    "vehicles/013_plane.txt": "Máy bay của Tux!",
    "vehicles/015_tanker.txt": "Toa tàu chở dầu.",
    "vehicles/018_indycar.txt": "Xe đua.",
    "vehicles/020_bathyscape.txt": "Tàu ngầm thám hiểm Chim Cánh Cụt.",
}

SYSTEMATIC_SUBS: List[Tuple[str, str]] = [
    ("Ngôn ngữ Ước hiệu Mỹ", "Ngôn ngữ Ký hiệu Mỹ"),
    ("Chim cụt", "Chim cánh cụt"),
    ("chim cụt", "chim cánh cụt"),
    ("màu lục", "màu xanh lá"),
    ("Cái mũ", "Cái nón"),
    ("cái mũ", "cái nón"),
    ("Mũ ", "Nón "),
    (" mũ ", " nón "),
    ("Quả ", "Trái "),
    (" quả ", " trái "),
    ("Bít tất", "Vớ"),
    ("bít tất", "vớ"),
    ("Cái thìa", "Cái muỗng"),
    ("cái thìa", "cái muỗng"),
    ("Xe ô tô", "Xe hơi"),
    ("xe ô tô", "xe hơi"),
    ("quả dứa", "trái thơm"),
    ("lợn", "heo"),
    ("cháu", "bé"),
    ("Cháu", "Bé"),
    ("bạn nên", "bé nên"),
    (" !", "!"),
    (" ?", "?"),
    (" :", ":"),
    (" :)", ""),
    (" :(", ""),
    (" ;)", ""),
    (":)", ""),
    (":(", ""),
    (";)", ""),
]


def clean_vi_text(rel_txt: str, orig_vi: Optional[str]) -> str:
    if rel_txt in EXACT_STAMP_OVERRIDES:
        text = EXACT_STAMP_OVERRIDES[rel_txt]
    elif rel_txt in MISSING_VI_TRANSLATIONS:
        text = MISSING_VI_TRANSLATIONS[rel_txt]
    elif orig_vi is not None:
        text = unicodedata.normalize("NFC", orig_vi)
        for old, new in SYSTEMATIC_SUBS:
            text = text.replace(old, new)
        text = re.sub(r"  +", " ", text).strip()
        if text and text[-1] not in ".!?":
            text += "."
    else:
        raise ValueError(f"No Vietnamese translation available for {rel_txt}")

    text = unicodedata.normalize("NFC", text.strip())
    assert text, f"Empty cleaned text for {rel_txt}"
    assert "Con gá." not in text
    return text


def to_tts_text(rel_txt: str, vi_text: str) -> str:
    """Convert display vi.utf8 text into clean spoken Vietnamese TTS input."""
    t = vi_text
    # Remove decorative guillemets/quotes that don't affect speech
    t = t.replace("« ", "").replace(" »", "").replace("«", "").replace("»", "")
    t = t.replace("“", "").replace("”", "").replace('"', "")
    # Collapse repeated !!! to single !
    t = re.sub(r"!{2,}", "!", t)
    # Clarify bare single ASCII letters in ASL/filled/outline so HoaiMyNeural speaks clearly
    # e.g. "Chữ hoa A (không phải Ă hay Â)." -> pause slightly cleanly
    t = re.sub(r"\s*\(([^)]+)\)", r", \1", t)
    t = re.sub(r"\s+,", ",", t)
    t = re.sub(r"  +", " ", t).strip()
    if t and t[-1] not in ".!?":
        t += "."
    return unicodedata.normalize("NFC", t)


def patch_txt_content(raw_text: str, new_vi: str) -> str:
    lines = raw_text.splitlines()
    out_lines: List[str] = []
    replaced = False
    inserted = False
    for ln in lines:
        if ln.startswith("vi.utf8="):
            out_lines.append(f"vi.utf8={new_vi}")
            replaced = True
        else:
            if not replaced and not inserted and ln.startswith("zh_"):
                out_lines.append(f"vi.utf8={new_vi}")
                inserted = True
            out_lines.append(ln)
    if not replaced and not inserted:
        out_lines.append(f"vi.utf8={new_vi}")
    return "\n".join(out_lines) + "\n"


def tts_cache_key(tts_text: str) -> str:
    sig = f"{TTS_VOICE}|{TTS_RATE}|{TTS_PITCH}|{tts_text}"
    return hashlib.sha256(sig.encode("utf-8")).hexdigest()[:24]


def prepare_all(src_apk: Path, txt_out_dir: Path, manifest_out: Path) -> Dict[str, int]:
    txt_out_dir.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(src_apk, "r") as zf:
        names = set(zf.namelist())
        txt_entries = sorted(n for n in names if n.startswith("assets/stamps/") and n.endswith(".txt"))

        manifest_entries = []
        missing_filled = 0
        single_word_count = 0
        paired_count = 0
        unique_keys = set()

        for entry in txt_entries:
            rel_txt = entry[len("assets/stamps/") :]
            rel_base = rel_txt[: -len(".txt")]
            png_entry = f"assets/stamps/{rel_base}.png"
            has_png = png_entry in names

            raw_txt = zf.read(entry).decode("utf-8")
            lines = raw_txt.splitlines()
            en_text = lines[0].strip() if lines else ""
            orig_vi = None
            for ln in lines:
                if ln.startswith("vi.utf8="):
                    orig_vi = ln[len("vi.utf8=") :]
                    break
            if orig_vi is None:
                missing_filled += 1

            cleaned_vi = clean_vi_text(rel_txt, orig_vi)
            patched_txt = patch_txt_content(raw_txt, cleaned_vi)

            out_file = txt_out_dir / rel_txt
            out_file.parent.mkdir(parents=True, exist_ok=True)
            out_file.write_bytes(patched_txt.encode("utf-8"))

            tts_text = to_tts_text(rel_txt, cleaned_vi)
            ckey = tts_cache_key(tts_text)
            words = re.findall(r"[^\W\d_]+|\d+", tts_text, flags=re.UNICODE)
            if has_png and len(words) <= 1:
                single_word_count += 1

            if has_png:
                paired_count += 1
                unique_keys.add(ckey)

            manifest_entries.append(
                {
                    "txt_entry": entry,
                    "rel_base": rel_base,
                    "category": rel_base.split("/")[0],
                    "has_png": has_png,
                    "synthesize": has_png,
                    "ogg_entry": f"assets/stamps/{rel_base}_desc_vi.ogg" if has_png else None,
                    "en_text": en_text,
                    "orig_vi_text": orig_vi,
                    "vi_text": cleaned_vi,
                    "tts_text": tts_text,
                    "cache_key": ckey,
                }
            )

    manifest = {
        "voice": TTS_VOICE,
        "rate": TTS_RATE,
        "pitch": TTS_PITCH,
        "total_txt": len(txt_entries),
        "synthesis_targets": paired_count,
        "unique_tts_clips": len(unique_keys),
        "missing_vi_filled": missing_filled,
        "entries": manifest_entries,
    }
    manifest_out.parent.mkdir(parents=True, exist_ok=True)
    manifest_out.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")

    return {
        "total_txt": len(txt_entries),
        "synthesis_targets": paired_count,
        "unique_tts_clips": len(unique_keys),
        "missing_vi_filled": missing_filled,
        "single_word_targets": single_word_count,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Prepare patched Tux Paint stamp .txt files & manifest")
    parser.add_argument("--apk", type=Path, default=DEFAULT_SRC_APK)
    parser.add_argument("--txt-dir", type=Path, default=DEFAULT_TXT_OUT_DIR)
    parser.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST_OUT)
    args = parser.parse_args()

    stats = prepare_all(args.apk, args.txt_dir, args.manifest)
    print(json.dumps(stats, ensure_ascii=False))


if __name__ == "__main__":
    main()
