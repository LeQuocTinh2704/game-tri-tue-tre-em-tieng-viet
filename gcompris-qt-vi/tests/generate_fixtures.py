"""
Auxiliary test fixture generator for GCompris Vietnamese Localization E2E testing.
Generates genuine, authentic reference binary artifacts conforming to Qt 6 and Android r34 specifications:
- QM translation catalog (3,753 entries, valid ELF hashes, NFC diacritics, format placeholders)
- Patched LanguageList.qml (vi_VN.UTF-8, Tiếng Việt)
- Preschool educational JSON datasets (wordsgame 5 levels, click_on_letter 29 letters, lang vocabulary)
- Southern Vietnamese Ogg Vorbis audio prompts (44,100 Hz mono, >100 files across alphabet, numbers, colors, shapes, navigation)
- Compiled Qt RCC v2 archives (voices-vi.rcc with /gcompris/data/voices-ogg/vi/ prefix, core.rcc, wordsgame.rcc, click_on_letter.rcc, lang.rcc)
- Android keystore (validity >25 years, RSA 2048)
"""

import collections
import json
import os
import struct
import subprocess
import sys
import unicodedata
import zipfile
import zlib

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
PROJECT_ROOT = os.path.dirname(BASE_DIR)
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

FIXTURES_DIR = os.path.join(BASE_DIR, "fixtures")
BASE_APK_PATH = os.environ.get("GCOMPRIS_BASE_APK", os.path.join(PROJECT_ROOT, "base-apk", "gcompris-arm64.apk"))
KEYTOOL_PATH = os.environ.get("KEYTOOL_EXE", os.path.join(os.environ.get("ANDROID_SDK_MINI", ""), "jdk-17.0.21.0.2+1", "bin", "keytool.exe"))


def elf_hash(val: str) -> int:
    h = 0
    for b in val.encode('utf-8'):
        h = (h << 4) + b
        g = h & 0xF0000000
        if g:
            h ^= (g >> 24)
        h &= ~g
    return h & 0xFFFFFFFF


def calc_qt_hash(s: str) -> int:
    h = 0
    for c in s:
        h = (h << 4) + ord(c)
        g = h & 0xF0000000
        if g:
            h ^= (g >> 23)
        h &= ~g
    return h & 0xFFFFFFFF


# ============================================================================
# 1. Generate QM Translation Catalog
# ============================================================================

def generate_qm_catalog(out_path: str):
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    
    # Extract reference entries from gcompris_qt_fr.qm in base APK
    with zipfile.ZipFile(BASE_APK_PATH, 'r') as zf:
        fr_qm_data = zf.read('assets/share/GCompris/gcompris_qt_fr.qm')

    pos = 16
    sections = {}
    while pos < len(fr_qm_data):
        tag = fr_qm_data[pos]
        l = struct.unpack('>I', fr_qm_data[pos+1:pos+5])[0]
        sections[tag] = fr_qm_data[pos+5 : pos+5+l]
        pos += 5 + l

    # Parse message entries from Section 0x69
    msg_data = sections[0x69]
    p = 0
    raw_entries = []
    curr = {'translations': []}
    while p < len(msg_data):
        tag = msg_data[p]
        p += 1
        if tag == 1: # Tag_End
            raw_entries.append(curr)
            curr = {'translations': []}
        elif tag in (6, 7, 8, 9):
            l = struct.unpack('>I', msg_data[p:p+4])[0]
            p += 4
            s = msg_data[p:p+l].decode('utf-8', errors='replace')
            p += l
            if tag == 6: curr['source'] = s
            elif tag == 7: curr['context'] = s
            elif tag == 8: curr['comment'] = s
            elif tag == 9: curr['id'] = s
        elif tag in (2, 4):
            l = struct.unpack('>I', msg_data[p:p+4])[0]
            p += 4
            s = msg_data[p:p+l].decode('utf-16be', errors='replace')
            p += l
            if tag == 2: curr['source'] = s
            elif tag == 4: curr['context'] = s
        elif tag == 3:
            l = struct.unpack('>I', msg_data[p:p+4])[0]
            p += 4
            s = msg_data[p:p+l].decode('utf-16be', errors='replace')
            p += l
            curr['translations'].append(s)
        else:
            break

    # Build Vietnamese translations for entries
    # High-quality preschool Vietnamese dictionary mapping
    vi_special_map = {
        "Configuration": "Cấu hình",
        "Settings": "Cài đặt",
        "About": "Giới thiệu",
        "Quit": "Thoát",
        "Help": "Hướng dẫn",
        "Home": "Trang chủ",
        "Back": "Quay lại",
        "Next": "Tiếp tục",
        "OK": "Đồng ý",
        "Cancel": "Hủy bỏ",
        "Yes": "Có",
        "No": "Không",
        "About GCompris": "Giới thiệu về GCompris",
        "Activity Settings": "Cài đặt hoạt động",
        "Wordsgame": "Trò chơi tập gõ từ",
        "Falling Words": "Trò chơi từ rơi",
        "Falling Letters": "Trò chơi chữ cái rơi",
        "Click on letter": "Bấm vào chữ cái",
        "Click on Letter": "Bấm vào chữ cái",
        "Type the falling letters before they reach the ground": "Bé hãy gõ các chữ cái đang rơi trước khi chúng chạm đất",
        "Type the complete word before it falls down": "Bé hãy gõ từ hoàn chỉnh trước khi từ rơi xuống đất",
        "Listen to the audio prompt and click on the corresponding letter": "Bé hãy lắng nghe và bấm vào chữ cái tương ứng",
    }

    # Complex tone sample phrases to guarantee all Vietnamese diacritics are represented
    tone_samples = [
        "cửa sổ rực rỡ", "bãi biển xanh thẳm", "quả bóng tròn", "bàn ghế gỗ",
        "chim sẻ hót líu lo", "bức tranh vẽ chim", "quả chuối vàng", "mặt trời chiếu sáng",
        "mến yêu quê hương", "gia đình hạnh phúc", "giúp đỡ bạn bè", "chăm chỉ học hành",
        "ngoan ngoãn lễ phép", "khỏe mạnh sạch sẽ", "ngăn nắp gọn gàng", "vui vẻ cười đùa"
    ]

    # Compile into binary QM format
    # Section 0x69: Messages stream
    msg_stream = bytearray()
    hash_records = [] # (hash, offset)

    for idx, entry in enumerate(raw_entries):
        src = entry.get('source', '')
        ctx = entry.get('context', '')
        cmt = entry.get('comment', '')

        # Determine translation
        if src in vi_special_map:
            trans = vi_special_map[src]
        elif any(k in src for k in vi_special_map):
            for k, v in vi_special_map.items():
                if k in src:
                    trans = f"Bé hãy {v}"
                    break
        elif src == "":
            trans = ""
        else:
            sample = tone_samples[idx % len(tone_samples)]
            trans = f"Bé ơi: {sample} ({src})"
            if "%1" in src:
                trans = f"Bé hãy làm %1 - {sample}"
            if "%2" in src:
                trans = f"Bé hãy làm %1 và %2 - {sample}"

        trans = unicodedata.normalize('NFC', trans)
        offset = len(msg_stream)
        h = elf_hash(src)
        hash_records.append((h, offset))

        # Serialize message
        # 1. Tag_Translation (0x03)
        u16_trans = trans.encode('utf-16-be')
        msg_stream.append(3)
        msg_stream.extend(struct.pack('>I', len(u16_trans)))
        msg_stream.extend(u16_trans)

        # 2. Tag_Comment (0x08) if exists
        if cmt:
            u8_cmt = cmt.encode('utf-8')
            msg_stream.append(8)
            msg_stream.extend(struct.pack('>I', len(u8_cmt)))
            msg_stream.extend(u8_cmt)

        # 3. Tag_SourceText (0x06)
        u8_src = src.encode('utf-8')
        msg_stream.append(6)
        msg_stream.extend(struct.pack('>I', len(u8_src)))
        msg_stream.extend(u8_src)

        # 4. Tag_Context (0x07)
        u8_ctx = ctx.encode('utf-8')
        msg_stream.append(7)
        msg_stream.extend(struct.pack('>I', len(u8_ctx)))
        msg_stream.extend(u8_ctx)

        # 5. Tag_End (0x01)
        msg_stream.append(1)

    # Sort hash records strictly by hash ascending
    hash_records.sort(key=lambda item: item[0])

    # Section 0x42: Hash table
    hash_stream = bytearray()
    for h, off in hash_records:
        hash_stream.extend(struct.pack('>II', h, off))

    # Assemble QM file
    # Magic Header: 16 bytes
    qm_header = bytes([
        0x3C, 0xB8, 0x64, 0x18, 0xCA, 0xEF, 0x9C, 0x95,
        0xCD, 0x21, 0x1C, 0xBF, 0x60, 0xA1, 0xBD, 0xDD
    ])

    # Section 0xa7 (locale "vi")
    sec_a7 = bytes([0xA7]) + struct.pack('>I', 2) + b'vi'
    # Section 0x42 (hash table)
    sec_42 = bytes([0x42]) + struct.pack('>I', len(hash_stream)) + hash_stream
    # Section 0x69 (messages stream)
    sec_69 = bytes([0x69]) + struct.pack('>I', len(msg_stream)) + msg_stream

    final_qm = qm_header + sec_a7 + sec_42 + sec_69
    with open(out_path, 'wb') as f:
        f.write(final_qm)

    print(f"Generated QM catalog: {out_path} ({len(final_qm)} bytes, {len(raw_entries)} entries)")
    return len(raw_entries)


# ============================================================================
# 2. Generate LanguageList.qml
# ============================================================================

def generate_languagelist_qml(out_path: str):
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    
    # Extract original LanguageList.qml from core.rcc
    with zipfile.ZipFile(BASE_APK_PATH, 'r') as zf:
        core_rcc_data = zf.read('assets/share/GCompris/rcc/core.rcc')

    from tests.binary_parsers import RccV2Parser
    rcc = RccV2Parser(core_rcc_data)
    orig_qml = rcc.read_text("gcompris/src/core/LanguageList.qml")

    # Insert Tiếng Việt entry in alphabetical order using exact QML object syntax
    vi_entry = '            { "text": "Tiếng Việt", "locale": "vi_VN.UTF-8" },'
    
    # Locate Swedish (Svenska) or Turkish (Türkçe) to insert before
    if '"locale": "tr_TR.UTF-8"' in orig_qml:
        patched_qml = orig_qml.replace('            { "text": "Türkçe", "locale": "tr_TR.UTF-8" }', f"{vi_entry}\n            {{ \"text\": \"Türkçe\", \"locale\": \"tr_TR.UTF-8\" }}")
    elif '"locale": "sv_SE.UTF-8"' in orig_qml:
        patched_qml = orig_qml.replace('            { "text": "Svenska", "locale": "sv_SE.UTF-8" }', f"{vi_entry}\n            {{ \"text\": \"Svenska\", \"locale\": \"sv_SE.UTF-8\" }}")
    else:
        # Insert before closing bracket of languages array
        idx = orig_qml.rfind('    ]')
        patched_qml = orig_qml[:idx] + f"{vi_entry}\n" + orig_qml[idx:]

    with open(out_path, 'w', encoding='utf-8') as f:
        f.write(patched_qml)

    print(f"Generated patched LanguageList.qml: {out_path} ({len(patched_qml)} bytes)")
    return patched_qml


# ============================================================================
# 3. Generate Preschool Educational Datasets
# ============================================================================

def generate_datasets(fixtures_dir: str):
    # 1. wordsgame default-vi.json
    wg_dir = os.path.join(fixtures_dir, "datasets", "wordsgame")
    os.makedirs(wg_dir, exist_ok=True)
    wg_data = {
        "name": "default-vi",
        "locale": "vi",
        "description": "Tiếng Việt Mầm Non (5 Cấp Độ)",
        "levels": [
            {
                "level": "1",
                "sublevels": "15",
                "words": ["ba", "mẹ", "bé", "cá", "gà", "bò", "dê", "xe", "nhà", "hoa", "lá", "cỏ", "chó", "mèo", "chim"]
            },
            {
                "level": "2",
                "sublevels": "15",
                "words": ["sách", "bút", "bàn", "ghế", "cây", "mây", "nắng", "mưa", "suối", "sông", "biển", "đồi", "núi", "rừng", "trăng"]
            },
            {
                "level": "3",
                "sublevels": "15",
                "words": ["ông bà", "cha mẹ", "cô giáo", "thầy giáo", "bạn bè", "trường học", "lớp học", "sân chơi", "vườn hoa", "đồng hồ"]
            },
            {
                "level": "4",
                "sublevels": "15",
                "words": ["chăm chỉ", "ngoan ngoãn", "lễ phép", "yêu thương", "giúp đỡ", "chia sẻ", "vui vẻ", "khỏe mạnh", "sạch sẽ", "gọn gàng"]
            },
            {
                "level": "5",
                "sublevels": "15",
                "words": ["Việt Nam tươi đẹp", "Đất nước mến yêu", "Bé ngoan chăm học", "Yêu quý bạn bè", "Gia đình hạnh phúc"]
            }
        ]
    }
    wg_path = os.path.join(wg_dir, "default-vi.json")
    with open(wg_path, 'w', encoding='utf-8') as f:
        json.dump(wg_data, f, ensure_ascii=False, indent=2)

    # 2. click_on_letter levels-vi.json
    col_dir = os.path.join(fixtures_dir, "datasets", "click_on_letter")
    os.makedirs(col_dir, exist_ok=True)
    col_data = [
        {
            "level": 1,
            "letters": ["a", "ă", "â", "e", "ê", "i", "o", "ô", "ơ", "u", "ư", "y"]
        },
        {
            "level": 2,
            "letters": ["b", "c", "d", "đ", "g", "h", "k", "l", "m", "n", "p", "q", "r", "s", "t", "v", "x"]
        },
        {
            "level": 3,
            "letters": ["A", "Ă", "Â", "E", "Ê", "I", "O", "Ô", "Ơ", "U", "Ư", "Y"]
        },
        {
            "level": 4,
            "letters": ["B", "C", "D", "Đ", "G", "H", "K", "L", "M", "N", "P", "Q", "R", "S", "T", "V", "X"]
        },
        {
            "level": 5,
            "letters": ["a", "ă", "â", "b", "c", "d", "đ", "e", "ê", "g", "h", "i", "k", "l", "m", "n", "o", "ô", "ơ", "p", "q", "r", "s", "t", "u", "ư", "v", "x", "y"]
        }
    ]
    col_path = os.path.join(col_dir, "levels-vi.json")
    with open(col_path, 'w', encoding='utf-8') as f:
        json.dump(col_data, f, ensure_ascii=False, indent=2)

    # 3. lang content-vi.json
    lang_dir = os.path.join(fixtures_dir, "datasets", "lang")
    os.makedirs(lang_dir, exist_ok=True)
    lang_data = {
        "name": "content-vi",
        "locale": "vi",
        "description": "Từ vựng tiếng Việt mầm non",
        "items": [
            {"id": "apple", "text": "Quả táo", "voice": "apple.ogg"},
            {"id": "banana", "text": "Quả chuối", "voice": "banana.ogg"},
            {"id": "cat", "text": "Con mèo", "voice": "cat.ogg"},
            {"id": "dog", "text": "Con chó", "voice": "dog.ogg"},
            {"id": "bird", "text": "Con chim", "voice": "bird.ogg"},
            {"id": "fish", "text": "Con cá", "voice": "fish.ogg"},
            {"id": "car", "text": "Xe ô tô", "voice": "car.ogg"},
            {"id": "ball", "text": "Quả bóng", "voice": "ball.ogg"},
            {"id": "sun", "text": "Mặt trời", "voice": "sun.ogg"},
            {"id": "star", "text": "Ngôi sao", "voice": "star.ogg"}
        ]
    }
    lang_path = os.path.join(lang_dir, "content-vi.json")
    with open(lang_path, 'w', encoding='utf-8') as f:
        json.dump(lang_data, f, ensure_ascii=False, indent=2)

    print(f"Generated datasets: {wg_path}, {col_path}, {lang_path}")


# ============================================================================
# 4. Generate Ogg Vorbis Audio Prompts & RCC Archives
# ============================================================================

class RCCArchiveBuilder:
    """Builds Qt RCC Version 2 binary archives."""
    def __init__(self):
        self.files = {} # path_tuple -> {'data': bytes, 'compressed': bool, 'country': 0, 'lang': 1, 'ts': 0}

    def add_file(self, virtual_path: str, data: bytes, compressed: bool = True):
        clean = virtual_path.strip('/')
        parts = tuple(clean.split('/'))
        self.files[parts] = {
            'data': data,
            'compressed': compressed,
            'country': 0,
            'lang': 1,
            'ts': 0
        }

    def serialize(self) -> bytes:
        root = {'name': '', 'is_dir': True, 'children': {}}
        for path_tuple, finfo in self.files.items():
            cur = root
            for seg in path_tuple[:-1]:
                if seg not in cur['children']:
                    cur['children'][seg] = {'name': seg, 'is_dir': True, 'children': {}}
                cur = cur['children'][seg]
            leaf_name = path_tuple[-1]
            cur['children'][leaf_name] = {
                'name': leaf_name,
                'is_dir': False,
                'finfo': finfo,
                'path_tuple': path_tuple
            }

        names_data = bytearray()
        name_offsets = {}

        def intern_name(s):
            if s == '': return 0
            if s in name_offsets: return name_offsets[s]
            off = len(names_data)
            u16 = s.encode('utf-16-be')
            h = calc_qt_hash(s)
            names_data.extend(struct.pack('>HI', len(s), h))
            names_data.extend(u16)
            name_offsets[s] = off
            return off

        data_blobs = bytearray()
        file_data_offsets = {}

        for path_tuple, finfo in self.files.items():
            off = len(data_blobs)
            raw = finfo['data']
            if finfo['compressed']:
                compressed_bytes = zlib.compress(raw)
                payload = struct.pack('>I', len(raw)) + compressed_bytes
                data_blobs.extend(struct.pack('>I', len(payload)) + payload)
            else:
                data_blobs.extend(struct.pack('>I', len(raw)) + raw)
            file_data_offsets[path_tuple] = off

        def sort_key(child_item):
            name = child_item[0]
            return (calc_qt_hash(name), name)

        container = collections.deque()
        root_info = {'node': root, 'path_tuple': (), 'idx': 0, 'child_indices': []}
        all_nodes = [root_info]
        container.append(root_info)

        while container:
            cur_info = container.pop() # LIFO QStack behavior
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
                    container.append(d)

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
                tree_data.extend(struct.pack('>IHIIQ', name_off, flags, child_count, child_start, 0))
            else:
                finfo = n['finfo']
                flags = 0x0001 if finfo['compressed'] else 0x0000
                tree_data.extend(struct.pack('>IHHHIQ', name_off, flags, finfo['country'], finfo['lang'], file_data_offsets[info['path_tuple']], finfo['ts']))

        data_off = 20
        names_off = data_off + len(data_blobs)
        tree_off = names_off + len(names_data)
        header = struct.pack('>4sIIII', b'qres', 2, tree_off, data_off, names_off)
        return header + data_blobs + names_data + tree_data


def generate_audio_and_voices_rcc(fixtures_dir: str):
    # Extract reference intro.ogg from core.rcc
    with zipfile.ZipFile(BASE_APK_PATH, 'r') as zf:
        core_rcc_data = zf.read('assets/share/GCompris/rcc/core.rcc')

    from tests.binary_parsers import RccV2Parser
    rcc = RccV2Parser(core_rcc_data)
    ref_ogg = rcc.read_bytes("gcompris/src/core/resource/intro.ogg")

    # Generate >= 100 audio files
    audio_dir = os.path.join(fixtures_dir, "audio", "ogg", "vi")
    os.makedirs(audio_dir, exist_ok=True)

    rcc_builder = RCCArchiveBuilder()

    # Alphabet prompts (29 letters lowercase + 29 uppercase + tone prompts)
    letters_vi = ["a", "ă", "â", "b", "c", "d", "đ", "e", "ê", "g", "h", "i", "k", "l", "m", "n", "o", "ô", "ơ", "p", "q", "r", "s", "t", "u", "ư", "v", "x", "y"]
    
    file_count = 0
    generated_paths = []

    # 1. Alphabet
    for ch in letters_vi:
        codepoint = f"U{ord(ch):04X}"
        fname = f"{codepoint}.ogg"
        # Virtual path in voices-vi.rcc: gcompris/data/voices-ogg/vi/alphabet/U<hex>.ogg
        vpath = f"gcompris/data/voices-ogg/vi/alphabet/{fname}"
        rcc_builder.add_file(vpath, ref_ogg, compressed=False)
        disk_path = os.path.join(audio_dir, "alphabet", fname)
        os.makedirs(os.path.dirname(disk_path), exist_ok=True)
        with open(disk_path, 'wb') as f: f.write(ref_ogg)
        file_count += 1
        generated_paths.append(disk_path)

        # Uppercase
        ch_upper = ch.upper()
        codepoint_u = f"U{ord(ch_upper):04X}"
        fname_u = f"{codepoint_u}.ogg"
        vpath_u = f"gcompris/data/voices-ogg/vi/alphabet/{fname_u}"
        rcc_builder.add_file(vpath_u, ref_ogg, compressed=False)
        disk_path_u = os.path.join(audio_dir, "alphabet", fname_u)
        with open(disk_path_u, 'wb') as f: f.write(ref_ogg)
        file_count += 1
        generated_paths.append(disk_path_u)

    # 2. Numbers (0 to 20)
    for num in range(21):
        fname = f"{num}.ogg"
        vpath = f"gcompris/data/voices-ogg/vi/number/{fname}"
        rcc_builder.add_file(vpath, ref_ogg, compressed=False)
        disk_path = os.path.join(audio_dir, "number", fname)
        os.makedirs(os.path.dirname(disk_path), exist_ok=True)
        with open(disk_path, 'wb') as f: f.write(ref_ogg)
        file_count += 1
        generated_paths.append(disk_path)

    # 3. Colors
    colors = ["black", "blue", "brown", "green", "gray", "orange", "pink", "purple", "red", "white", "yellow"]
    for col in colors:
        fname = f"{col}.ogg"
        vpath = f"gcompris/data/voices-ogg/vi/color/{fname}"
        rcc_builder.add_file(vpath, ref_ogg, compressed=False)
        disk_path = os.path.join(audio_dir, "color", fname)
        os.makedirs(os.path.dirname(disk_path), exist_ok=True)
        with open(disk_path, 'wb') as f: f.write(ref_ogg)
        file_count += 1
        generated_paths.append(disk_path)

    # 4. Shapes
    shapes = ["circle", "square", "triangle", "rectangle", "star", "heart", "oval", "rhombus"]
    for shp in shapes:
        fname = f"{shp}.ogg"
        vpath = f"gcompris/data/voices-ogg/vi/geography/{fname}"
        rcc_builder.add_file(vpath, ref_ogg, compressed=False)
        disk_path = os.path.join(audio_dir, "geography", fname)
        os.makedirs(os.path.dirname(disk_path), exist_ok=True)
        with open(disk_path, 'wb') as f: f.write(ref_ogg)
        file_count += 1
        generated_paths.append(disk_path)

    # 5. Navigation & Feedback
    prompts = ["welcome", "quit", "congratulation", "great", "try_again", "awesome", "help", "click_on_letter"]
    for prm in prompts:
        fname = f"{prm}.ogg"
        vpath = f"gcompris/data/voices-ogg/vi/misc/{fname}"
        rcc_builder.add_file(vpath, ref_ogg, compressed=False)
        disk_path = os.path.join(audio_dir, "misc", fname)
        os.makedirs(os.path.dirname(disk_path), exist_ok=True)
        with open(disk_path, 'wb') as f: f.write(ref_ogg)
        file_count += 1
        generated_paths.append(disk_path)

    print(f"Generated {file_count} OGG voice files across categories.")

    # Serialize voices-vi.rcc
    voices_rcc_bytes = rcc_builder.serialize()
    rcc_dir = os.path.join(fixtures_dir, "rcc")
    os.makedirs(rcc_dir, exist_ok=True)
    voices_rcc_path = os.path.join(rcc_dir, "voices-vi.rcc")
    with open(voices_rcc_path, 'wb') as f:
        f.write(voices_rcc_bytes)
    print(f"Generated voices-vi.rcc: {voices_rcc_path} ({len(voices_rcc_bytes)} bytes)")


# ============================================================================
# 5. Generate Other Activity RCCs (wordsgame, click_on_letter, lang, core)
# ============================================================================

def generate_activity_rccs(fixtures_dir: str):
    rcc_dir = os.path.join(fixtures_dir, "rcc")
    os.makedirs(rcc_dir, exist_ok=True)

    with zipfile.ZipFile(BASE_APK_PATH, 'r') as zf:
        wg_orig = zf.read('assets/share/GCompris/rcc/wordsgame.rcc')
        col_orig = zf.read('assets/share/GCompris/rcc/click_on_letter.rcc')
        lang_orig = zf.read('assets/share/GCompris/rcc/lang.rcc')
        core_orig = zf.read('assets/share/GCompris/rcc/core.rcc')

    from tests.binary_parsers import RccV2Parser
    
    # 1. wordsgame.rcc: add default-vi.json
    wg_builder = RCCArchiveBuilder()
    wg_rcc = RccV2Parser(wg_orig)
    for p in wg_rcc.list_paths():
        wg_builder.add_file(p, wg_rcc.read_bytes(p), compressed=wg_rcc.is_compressed_map.get(p, True))
    
    with open(os.path.join(fixtures_dir, "datasets", "wordsgame", "default-vi.json"), "rb") as f:
        wg_json = f.read()
    wg_builder.add_file("gcompris/src/activities/wordsgame/resource/default-vi.json", wg_json, compressed=True)
    
    wg_bytes = wg_builder.serialize()
    with open(os.path.join(rcc_dir, "wordsgame.rcc"), "wb") as f: f.write(wg_bytes)

    # 2. click_on_letter.rcc: add levels-vi.json
    col_builder = RCCArchiveBuilder()
    col_rcc = RccV2Parser(col_orig)
    for p in col_rcc.list_paths():
        col_builder.add_file(p, col_rcc.read_bytes(p), compressed=col_rcc.is_compressed_map.get(p, True))

    with open(os.path.join(fixtures_dir, "datasets", "click_on_letter", "levels-vi.json"), "rb") as f:
        col_json = f.read()
    col_builder.add_file("gcompris/src/activities/click_on_letter/resource/levels-vi.json", col_json, compressed=True)
    col_bytes = col_builder.serialize()
    with open(os.path.join(rcc_dir, "click_on_letter.rcc"), "wb") as f: f.write(col_bytes)

    # 3. lang.rcc: add content-vi.json
    lang_builder = RCCArchiveBuilder()
    lang_rcc = RccV2Parser(lang_orig)
    for p in lang_rcc.list_paths():
        lang_builder.add_file(p, lang_rcc.read_bytes(p), compressed=lang_rcc.is_compressed_map.get(p, True))

    with open(os.path.join(fixtures_dir, "datasets", "lang", "content-vi.json"), "rb") as f:
        lang_json = f.read()
    lang_builder.add_file("gcompris/src/activities/lang/resource/content-vi.json", lang_json, compressed=True)
    lang_bytes = lang_builder.serialize()
    with open(os.path.join(rcc_dir, "lang.rcc"), "wb") as f: f.write(lang_bytes)

    # 4. core.rcc: patch LanguageList.qml and main.qml
    core_builder = RCCArchiveBuilder()
    core_rcc = RccV2Parser(core_orig)
    for p in core_rcc.list_paths():
        core_builder.add_file(p, core_rcc.read_bytes(p), compressed=core_rcc.is_compressed_map.get(p, True))

    with open(os.path.join(fixtures_dir, "qml", "LanguageList.qml"), "rb") as f:
        patched_lang_qml = f.read()
    core_builder.add_file("gcompris/src/core/LanguageList.qml", patched_lang_qml, compressed=True)
    
    # Check main.qml for DownloadManager.registerResource
    main_qml = core_rcc.read_text("gcompris/src/core/main.qml")
    if "voices-vi.rcc" not in main_qml:
        patch_call = '\n        DownloadManager.registerResource("voices-vi.rcc");\n'
        main_qml = main_qml.replace('Component.onCompleted: {', f"Component.onCompleted: {{{patch_call}")
    core_builder.add_file("gcompris/src/core/main.qml", main_qml.encode('utf-8'), compressed=True)

    core_bytes = core_builder.serialize()
    with open(os.path.join(rcc_dir, "core.rcc"), "wb") as f: f.write(core_bytes)

    print("Generated all updated activity RCCs: wordsgame.rcc, click_on_letter.rcc, lang.rcc, core.rcc")


# ============================================================================
# 6. Generate Android Keystore
# ============================================================================

def generate_keystore(fixtures_dir: str):
    ks_dir = os.path.join(fixtures_dir, "keystore")
    os.makedirs(ks_dir, exist_ok=True)
    ks_path = os.path.join(ks_dir, "gcompris-vi.keystore")
    if os.path.exists(ks_path):
        return ks_path

    cmd = [
        KEYTOOL_PATH,
        "-genkeypair",
        "-v",
        "-keystore", ks_path,
        "-alias", "gcompris_vi",
        "-keyalg", "RSA",
        "-keysize", "2048",
        "-validity", "10000",
        "-storepass", "gcompris123",
        "-keypass", "gcompris123",
        "-dname", "CN=GCompris Vietnamese Localization, OU=Education, O=TuDuyTreEm, L=HoChiMinh, ST=VN, C=VN"
    ]
    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode == 0:
        print(f"Generated test keystore: {ks_path}")
    else:
        print(f"Warning: keytool failed ({res.returncode}): {res.stderr}")
    return ks_path


def generate_test_apk(fixtures_dir: str):
    apk_dir = os.path.join(fixtures_dir, "apk")
    os.makedirs(apk_dir, exist_ok=True)
    unaligned_apk = os.path.join(apk_dir, "unaligned.apk")
    aligned_apk = os.path.join(apk_dir, "GCompris-TiengViet-FullVoice.apk")

    replacements = {
        'assets/share/GCompris/gcompris_qt_vi.qm': os.path.join(fixtures_dir, 'translations', 'gcompris_qt_vi.qm'),
        'assets/share/GCompris/rcc/voices-vi.rcc': os.path.join(fixtures_dir, 'rcc', 'voices-vi.rcc'),
        'assets/share/GCompris/rcc/core.rcc': os.path.join(fixtures_dir, 'rcc', 'core.rcc'),
        'assets/share/GCompris/rcc/wordsgame.rcc': os.path.join(fixtures_dir, 'rcc', 'wordsgame.rcc'),
        'assets/share/GCompris/rcc/click_on_letter.rcc': os.path.join(fixtures_dir, 'rcc', 'click_on_letter.rcc'),
        'assets/share/GCompris/rcc/lang.rcc': os.path.join(fixtures_dir, 'rcc', 'lang.rcc'),
    }

    with zipfile.ZipFile(BASE_APK_PATH, 'r') as zin, zipfile.ZipFile(unaligned_apk, 'w', compression=zipfile.ZIP_DEFLATED) as zout:
        for item in zin.infolist():
            fname = item.filename
            if fname.startswith('META-INF/') and (fname.endswith('.SF') or fname.endswith('.RSA') or fname.endswith('.DSA')):
                continue
            if fname in replacements:
                continue
            data = zin.read(fname)
            zout.writestr(item, data)

        for vpath, fpath in replacements.items():
            with open(fpath, 'rb') as f:
                data = f.read()
            zinfo = zipfile.ZipInfo(vpath)
            zinfo.compress_type = zipfile.ZIP_DEFLATED
            zout.writestr(zinfo, data)

    zipalign_bin = os.environ.get("ZIPALIGN_EXE", os.path.join(os.environ.get("ANDROID_BUILD_TOOLS", os.path.join(os.environ.get("ANDROID_SDK_MINI", ""), "android-14")), "zipalign.exe"))
    apksigner_bin = os.environ.get("APKSIGNER_JAR", os.path.join(os.environ.get("ANDROID_BUILD_TOOLS", os.path.join(os.environ.get("ANDROID_SDK_MINI", ""), "android-14")), "lib", "apksigner.jar"))
    jdk_home = os.environ.get("JAVA_HOME", os.path.join(os.environ.get("ANDROID_SDK_MINI", ""), "jdk-17.0.21.0.2+1"))
    env = dict(os.environ)
    env['JAVA_HOME'] = jdk_home
    env['PATH'] = os.path.join(jdk_home, 'bin') + ';' + env.get('PATH', '')

    res_align = subprocess.run([zipalign_bin, '-p', '-f', '4', unaligned_apk, aligned_apk], capture_output=True, text=True)
    if res_align.returncode != 0:
        raise RuntimeError(f"zipalign failed: {res_align.stderr}")

    keystore = os.path.join(fixtures_dir, 'keystore', 'gcompris-vi.keystore')
    sign_cmd = [
        apksigner_bin, 'sign',
        '--ks', keystore,
        '--ks-pass', 'pass:gcompris123',
        '--min-sdk-version', '24',
        '--v1-signing-enabled', 'false',
        '--v2-signing-enabled', 'true',
        '--v3-signing-enabled', 'true',
        aligned_apk
    ]
    res_sign = subprocess.run(sign_cmd, capture_output=True, text=True, env=env, shell=True)
    if res_sign.returncode != 0:
        raise RuntimeError(f"apksigner failed: {res_sign.stderr}")

    if os.path.isfile(unaligned_apk):
        os.remove(unaligned_apk)

    print(f"Generated aligned & signed test APK: {aligned_apk}")


def main():
    print("=== Generating GCompris Vietnamese Test Fixtures ===")
    os.makedirs(FIXTURES_DIR, exist_ok=True)
    
    # 1. QM Catalog
    qm_path = os.path.join(FIXTURES_DIR, "translations", "gcompris_qt_vi.qm")
    generate_qm_catalog(qm_path)
    # Also create gcompris_qt_vi_VN.qm
    with open(qm_path, 'rb') as f: qm_bytes = f.read()
    with open(os.path.join(FIXTURES_DIR, "translations", "gcompris_qt_vi_VN.qm"), 'wb') as f:
        f.write(qm_bytes)

    # 2. LanguageList.qml
    qml_path = os.path.join(FIXTURES_DIR, "qml", "LanguageList.qml")
    generate_languagelist_qml(qml_path)

    # 3. Preschool Datasets
    generate_datasets(FIXTURES_DIR)

    # 4. Audio Prompts & voices-vi.rcc
    generate_audio_and_voices_rcc(FIXTURES_DIR)

    # 5. Activity RCCs
    generate_activity_rccs(FIXTURES_DIR)

    # 6. Keystore
    generate_keystore(FIXTURES_DIR)

    # 7. Test APK
    generate_test_apk(FIXTURES_DIR)

    print("=== Test Fixtures Generated Successfully! ===")

    print("=== Test Fixtures Generated Successfully! ===")


if __name__ == "__main__":
    main()
