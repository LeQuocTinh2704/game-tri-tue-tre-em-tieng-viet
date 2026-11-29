> **Cập nhật v1.1.0:** Đây là ghi chép của pipeline Edge-TTS ban đầu. Bộ âm thanh hiện tại sử dụng VieNeu-TTS Trúc Ly; xem [`../../docs/VIENEU_VOICE_SELECTION.md`](../../docs/VIENEU_VOICE_SELECTION.md) và [`../../docs/AUDIO_QUALITY_JUDGE_REPORT.md`](../../docs/AUDIO_QUALITY_JUDGE_REPORT.md).

# GCompris-qt-vi Localization, Audio Tuning & Low-RAM Packaging Playbook

> **Purpose**: Practical end-to-end engineering playbook documenting the localization, Southern Vietnamese TTS tuning, Qt 6 binary packaging, low-memory (`< 150 MB RAM`) verification, and root-cause fixes implemented in `GCompris-qt-vi`. Designed for direct reuse when localizing and packaging the next 1–2 preschool Android games.

---

## 1. Executive Overview & Target Profile

| Dimension | Verified Specification |
|---|---|
| **Base Application** | GCompris `v26.2` (`versionCode=260201`, `package="net.gcompris.full"`, `arm64-v8a`, `sdkVersion=28`, `targetSdkVersion=36`, launchable `net.gcompris.GComprisActivity`) |
| **Target Audience** | 4-year-old Vietnamese preschool child (pre-reader, touch-first UI, warm Southern Vietnamese guidance) |
| **Voice Profile** | Southern Vietnamese (`vi-VN-HoaiMyNeural` via Edge-TTS), transcoded to `44.1 kHz`, `1` ch (mono), `96 kbps` Ogg Vorbis (`libvorbis`, stripped metadata) |
| **Build & Test Host** | Windows PC, Intel Core i3-6100 (2 cores / 4 threads), `7.7 GB` usable RAM — **strictly sequential execution, `< 150 MB RAM` per command** |
| **Final Deliverable** | `dist/GCompris-TiengViet-FullVoice.apk` (`113,605,574` bytes) |
| **Final APK SHA-256** | `2FBFB764F6494156B0078CE5DA6878723769D2AB4A3AD7D2B21146CB65E9AE96` |
| **Signing Keystore** | `dist/gcompris-vi.keystore` (`2,834` bytes, alias `gcompris_vi`, RSA 2048-bit, 10,950-day validity, Android v1 + v2 + v3 schemes) |
| **Final Verification** | `93/93` E2E tests PASS (`--strict-apk`: `88 PASS + 5 STG_OK` with ADB device offline); `PeakWorkingSet64`: `<= 54.60 MB` Python, `<= 91.35 MB` `apksigner` child |

---

## 2. End-to-End Pipeline Architecture (6 Stages)

The `GCompris-qt-vi` build runs **without Qt SDK / Qt Linguist / `rcc.exe` installed**, relying on deterministic, pure-Python binary compilers and sequential subprocesses:

```text
[1] .jsonl Shards (out_00..18, 3,753 strings)
       │  tools/merge_and_verify_translations.py + tools/qm_compiler.py
       ▼  gcompris_qt_vi.qm + gcompris_qt_vi_VN.qm (814,149 B, SHA-256 4cbc8f49...)
[2] Preschool Datasets (generate_content_vi_data.py + build_datasets.py)
       │  lang/content-vi.json (1,090) | wordsgame/default-vi.json (126) | click_on_letter/levels-vi.json (5 tiers)
       ▼  build/modified_rcc/{lang,wordsgame,click_on_letter}.rcc
[3] Sequential Southern Edge-TTS (tts_generator.py + generate_intro_voices.py)
       │  vi-VN-HoaiMyNeural (CONCURRENCY_LIMIT=1) -> imageio_ffmpeg 44.1kHz mono 96k Vorbis
       ▼  271 .ogg files in build/audio/vi/{alphabet,colors,misc,words,intro}/
[4] 3-Layer Offline Voice & RCC v2 Packing (pack_offline_voices_and_rccs.py + rcc_packer.py)
       │  voices-vi.rcc (5,727,151 B, MD5 d7de0171...) + data3/voices-ogg/Contents
       │  core.rcc (8,229,594 B, 424 files incl. 271 .ogg + main.qml + LanguageList.qml)
       ▼  menu.rcc (168,729 B) + click_on_letter.rcc (57,491 B)
[5] Streaming APK Assembly, Alignment & Signing (tools/build_apk.py)
       │  Stream base APK -> strip META-INF/* -> inject 10 artifacts (voices-vi.rcc ZIP_STORED)
       ▼  zipalign -p -f 4 -> java -Xmx48m -XX:+UseSerialGC apksigner.jar sign (v1+v2+v3)
[6] Sequential Low-RAM Verification (tests/ + Android SDK tools)
          verify_m1_deliverables.py -> test_m2_voice_audio.py -> run_e2e_tests.py --strict-apk
          -> verify_challenger_e2e.py -> zipalign -c -v 4 -> apksigner verify -Xmx64m -> aapt2
```

### Stage-by-Stage Artifacts & Tools
1. **UI Translation (`tools/merge_and_verify_translations.py`, `tools/qm_compiler.py`)**:
   - Merges 19 shards (`build/translations/shards/out_00.jsonl`..`out_18.jsonl`) against `build/translations/reference_catalog_3753.json` (`3,753` entries), normalizes every string to Unicode **NFC** (`merge_and_verify_translations.py:50`), validates `%1`/`%2`/`%n` placeholders (`PLACEHOLDER_RE`, `lines 23, 76–82`), and flags raw English markers (`lines 98–103`) or suspicious `>= 3` ASCII word overlaps (`lines 116–144`).
   - Compiles `build/translations/vi_catalog_3753.json` into identical `814,149`-byte `.qm` binaries (`SHA-256: 4cbc8f495cf249f3cb0e0097be8a0f3261cc8bb3a1476977037c83429ff29294`) across `build/translations/` and `assets/share/GCompris/{gcompris_qt_vi,gcompris_qt_vi_VN}.qm`, verifying `3,753/3,753` binary-search lookups (`verify_qm_binary_search()`, `qm_compiler.py:118–208`).
2. **Dataset Builders (`tools/generate_content_vi_data.py`, `tools/build_datasets.py`)**:
   - `CONTENT_VI_MAP` (`generate_content_vi_data.py:11–1164`) + `EXTRAS_145` (`build_datasets.py:21–167`) produce `1,090` items in `build/datasets/lang/content-vi.json` (`build_datasets.py:300–321`, including `"text": val` at `line 318`).
   - `build_wordsgame_dataset()` (`build_datasets.py:170–238`) builds `5` levels × `15` sublevels (`126` unique words).
   - `build_click_on_letter_dataset()` (`build_datasets.py:241–297`) builds `5` levels (`[12, 10, 7, 15, 14]` letters covering all 29 Vietnamese letters).
   - Updates `build/modified_rcc/{wordsgame,click_on_letter,lang}.rcc` and `build/rcc/`, while explicitly preserving patched `click_on_letter.js` (`build_datasets.py:399–412`).
3. **Sequential Southern Vietnamese TTS (`tools/tts_generator.py`, `tools/generate_intro_voices.py`)**:
   - Synthesizes `271` tracked `.ogg` files: `alphabet/` `54` (29 VN letters + 4 ASCII fallback letters `f/j/w/z` + digits `0–9` + numbers `10–20`), `colors/` `11`, `misc/` `12`, `words/` `134` (8 shapes + 40 core words + 86 `LANG_WORDS_SAMPLE_KEYS`), and `intro/` `60`.
   - Enforces `DEFAULT_VOICE = "vi-VN-HoaiMyNeural"`, `CONCURRENCY_LIMIT = 1` (`tts_generator.py:43–44`, `generate_intro_voices.py:124, 204`), exponential backoff (`MAX_RETRIES = 7`, `INITIAL_BACKOFF = 1.5`), and FFmpeg transcoding (`-y -i <mp3> -vn -acodec libvorbis -ar 44100 -ac 1 -b:a 96k -map_metadata -1`).
4. **3-Layer Offline RCC v2 Packaging (`tools/pack_offline_voices_and_rccs.py`, `tools/rcc_packer.py`)**:
   - Builds `voices-vi.rcc` (`5,727,151` B, MD5 `d7de01712f173f97aae046921379311f`), writes `assets/data3/voices-ogg/Contents` + copy of `voices-vi.rcc`, embeds all 271 `.ogg`s + patched `LanguageList.qml` + `main.qml` into `core.rcc` (`8,229,594` B, `424` files), and injects `ConfigurationItem.qml` into `menu.rcc` (`168,729` B) and `click_on_letter.js` into `click_on_letter.rcc` (`57,491` B).
5. **Streaming APK Assembly (`tools/build_apk.py`)**:
   - Streams `gcompris-arm64.apk`, strips old `META-INF/` signatures (`lines 110–114`), replaces/injects all 10 artifacts (`voices-vi.rcc` as `ZIP_STORED` for 4-byte aligned mmap, `.qm` as `ZIP_DEFLATED`, `line 142`), runs `zipalign -p -f 4`, signs with `java -Xmx48m -XX:+UseSerialGC -jar apksigner.jar sign` (v1+v2+v3), deletes intermediates + `.idsig`, and runs `zipalign -c 4`, `apksigner verify`, and `aapt2 dump badging`.
6. **Verification (`tests/`)**:
   - Sequential validation via `verify_m1_deliverables.py`, `test_m2_voice_audio.py`, `run_e2e_tests.py --no-color --strict-apk --verbose`, and `verify_challenger_e2e.py`.

---

## 3. Architecture & Root Causes Solved

### 3.1 3-Layer Offline Voice Mounting & Anti-CDN Guards

GCompris Android normally downloads voice packs from KDE's CDN (`DownloadManager`) at runtime because `vi` is not shipped in the upstream APK. A single injection point proved insufficient due to C++ initialization ordering and QML update checks. We solved this with **three complementary mounting layers** plus **four QML/JS anti-CDN guards**:

1. **Layer 1 — Embedded Voices in `core.rcc` (C++ Startup Mount)**:
   - `ActivityInfoTree::registerResources()` mounts `core.rcc` at C++ startup *before* `main.qml` even executes (`pack_offline_voices_and_rccs.py:9–11`).
   - Embedding all 271 `.ogg` files uncompressed (`flags=0x0000`) under `gcompris/data/voices-ogg/vi/` inside `build/modified_rcc/core.rcc` (`424` files total, `8,229,594` B) guarantees `:/gcompris/data/voices-ogg/vi/**` resolves immediately from the very first millisecond of boot.
2. **Layer 2 — Native `assets/data3/voices-ogg/` Registration**:
   - `pack_offline_voices_and_rccs.py:7–8, 65–72` writes `assets/data3/voices-ogg/voices-vi.rcc` alongside `assets/data3/voices-ogg/Contents`:
     ```text
     d7de01712f173f97aae046921379311f  voices-vi.rcc
     ```
   - Native `DownloadManager::initializeAssets()` reads `Contents` so C++ `getVoicesResourceForLocale("vi")` and `haveLocalResource(...)` return `true` without network access.
3. **Layer 3 — Uncompressed `assets/share/GCompris/rcc/voices-vi.rcc` (`ZIP_STORED`) + QML Fallback**:
   - `tools/build_apk.py:142` stores `voices-vi.rcc` with `zipfile.ZIP_STORED` (uncompressed, 4-byte aligned at offsets `102067228` and `107794560` per `zipalign -c -v 4`) for direct Android asset memory mapping.
   - `build/rcc_unpacked/core/gcompris/src/core/main.qml:364–366` explicitly calls `DownloadManager.registerResource("rcc/voices-vi.rcc")` if `!DownloadManager.areVoicesRegistered("vi_VN.UTF-8")`.

**QML / JS Language Registration & Anti-CDN Guards:**
- **`LanguageList.qml:87`** (`core.rcc`): Inserts `{ "text": "Tiếng Việt", "locale": "vi_VN.UTF-8" }` directly after `uk_UA.UTF-8` so `"Tiếng Việt"` appears cleanly in Configuration.
- **`main.qml:227–232`** (`checkVoices()`): Short-circuits `if(viLocaleShort === "vi" || DownloadManager.areVoicesRegistered(ApplicationSettings.locale)) { voicesDownloaded = true; return; }`.
- **`main.qml:243–272`** (`initialAssetsDownload()`): Sets `var isBuiltInVi = (curVoiceLocale === "vi");` to omit the `"Voices for your language"` prompt line and skip `DownloadManager.downloadResource(GCompris.VOICES, ...)` on first boot.
- **`main.qml:404–407`** (subsequent boots): Guards `DownloadManager.updateResource(GCompris.VOICES, {"locale": curVoiceLocale})` with `if (curVoiceLocale !== "vi")`.
- **`ConfigurationItem.qml:154, 590–600`** (`menu.rcc`): Line `:154` guards `voicesButton.visible` (`!== "vi"`) so the manual Download/Check for updates button stays hidden for Vietnamese, while lines `:590–600` guard both `parentActivity.newVoicesSignal()` and `DownloadManager.updateResource(GCompris.VOICES, ...)` with `newVoiceLocale !== "vi"` when switching languages in settings.
- **`click_on_letter.js:40–43`** (`click_on_letter.rcc`): Guards `GCompris.DownloadManager.updateResource(GCompris.GCompris.VOICES, {"locale": locale})` with `if (locale !== "vi")`.

### 3.2 Pure-Python Qt Binary Formats (Zero Qt SDK Required)

Building `.qm` and `.rcc` files in pure Python avoids installing several gigabytes of Qt 6 SDK / MinGW / CMake on a constrained Windows host—**provided hash shifts, byte order, and tree sorting match Qt's C++ internals bit-for-bit**:

| Property | `tools/qm_compiler.py` (Qt `.qm`) | `tools/rcc_packer.py` (Qt 6 RCC v2 `qres`) |
|---|---|---|
| **Magic Header** | 16-byte `QM_MAGIC` (`0x3C, 0xB8, 0x64, 0x18...`, `lines 26–29`) | 20-byte `qres` header: `>4sIIII` (`magic=b'qres'`, `version=2`, `tree_offset`, `data_offset=20`, `names_offset`) |
| **Hash Algorithm** | `elf_hash` (`lines 38–46`): UTF-8 bytes, **`g >> 24`** shift (`h = (h ^ (g >> 24)) & ~g`) | `qt_hash` (`lines 26–38`): UTF-16 codepoints (`ord(ch)`), **23-bit** shift (`h ^= (g >> 23); h &= ~g`) |
| **Sections / Layout** | `0xA7` (`'vi'` lang code), `0x42` sorted `(elf_hash, offset)` lookup table, `0x69` TLV stream (`0x03` UTF-16BE translation, `0x08` comment, `0x06` UTF-8 source, `0x07` UTF-8 context, `0x01` end) | Data section (`>u32 len + payload`), Names section (interned UTF-16BE with `>HI` `(len, qt_hash)`), 22-byte Tree nodes (`>IH` `name_off, flags` + `16B` dir/file metadata) |
| **Sorting & Lookup** | Sorted by `elf_hash` for Qt `QTranslator` binary search; verified 100% (`3,753/3,753`) by `verify_qm_binary_search()` | Directory children **must** be sorted strictly by `(qt_hash(name), name)` for Qt's logarithmic binary search |
| **Compression Flags** | Uncompressed TLV stream | **`flags=0x0000` raw/uncompressed** for `.ogg` audio (zero-latency playback); **`flags=0x0001` zlib-deflate** (`>u32 uncompressed_len + zlib.compress(...)`, default `level=6` in `RCCBuilder.build()` `:165`, `level=9` in `build_rcc()`/`inject_file_into_rcc()`/`patch_file_in_rcc()` `:632, 727, 759`) for QML/JSON |

> **Critical Gotcha**: Never confuse `.qm`'s `g >> 24` shift with Qt 6 RCC's `g >> 23` shift! A 1-bit hash mismatch silently breaks Qt resource lookups at runtime even though the file magic and offsets look valid. Always run `RCCValidator` and `RccV2Parser.validate_offsets()` after modifying any `.rcc`.

### 3.3 4-Year-Old UX & Dataset Pitfalls Solved

1. **Train Carriage Hard Cap (`<= 24` items) in `ClickOnLetter.qml:253–255`**:
   - `ClickOnLetter.qml` hardcodes `Core.fitItems(wholeTrainArea.width, wholeTrainArea.height, 24, 1)`.
   - English has 26 letters, so a 29-letter Vietnamese Level 4 (`levels-vi.json`) overflowed the 24-carriage visual layout!
   - **Fix (`tools/build_datasets.py:241–297`)**: Split Level 4 into Level 4 (`15` letters: `a..m`) and Level 5 (`14` letters: `n..y`), yielding 5 progressive tiers of `[12, 10, 7, 15, 14]` letters (all `<= 15 <= 24`).
2. **Manifest & Dataset Drift Reconciliation**:
   - **90 untracked `.ogg` files**: `f/j/w/z` (4 ASCII fallback letters) + `86` `LANG_WORDS_SAMPLE_KEYS` were on disk without manifest tracking in `PROMPTS_MANIFEST`, and `60` `INTRO_PROMPTS` were separate. `tools/tts_generator.py` now tracks all `271/271` prompts (`211` `PROMPTS_MANIFEST` + `60` lazy-imported `INTRO_PROMPTS`, `lines 249–267`) and provides `--validate-only` and `--refresh-manifest`.
   - **Temp path leak in `build/audio/manifest.json`**: `process_prompt_item()` previously called `validate_ogg(temp_ogg)` before moving to `target_ogg`, leaking `AppData\Local\Temp\...` paths into `manifest.json`. Fixed by moving `temp_ogg.replace(target_ogg)` *before* `validate_ogg(target_ogg)`.
   - **6 `words/*.ogg` vs `lang/content-vi.json` mismatches**: Reconciled `star` (`"ngôi sao"`), `diamond` (`"kim cương"`), `round` (`"tròn xoe"`), `car` (`"xe hơi"`), `pen` (`"cây bút mực"`), and `milk` (`"sữa tươi"`).
   - **`wordsgame` L1/L2/L4 fixes (`tools/build_datasets.py`)**: Replaced truncated `"ô"` -> `"ô tô"` (`line 185`), Northern `"mũ"` -> `"bà"` (`line 186`), `"quả"` -> `"trái"` (`line 196`), and `"quả bóng"` -> `"trái banh"` (`line 221`).
   - **Stale `.rcc` / `.idsig` / root scratch cleanup**: Stale `4,249,173`-byte `121`-file `voices-vi.rcc` copies, outdated `core.rcc` (`2,502,305` B), leftover `.idsig` files, and stray root test files (`test_single.py`, `test_ô.mp3`, `test_chữ ô.mp3`) were removed/re-synced so staging, `build/rcc/`, `assets/`, and APK entries are 100% byte-identical.

---

## 4. Southern Vietnamese Edge-TTS (`vi-VN-HoaiMyNeural`) Tuning & Dialect Playbook

### 4.1 Why Bare 1-Syllable Prompts Collapse & Exact Verified Fixes

Neural TTS models (`vi-VN-HoaiMyNeural`) rely on surrounding prosodic context. Bare 1-syllable Vietnamese letter/vowel prompts frequently collapse into different phonemes or clipped noise—even when altering punctuation or speaking rate.

**Rule of Thumb**: Never guess phonetic spellings blindly. Probe tricky 1-syllable or loanword prompts in `$env:TEMP`, transcode to `.ogg`, and **listen directly** with `read_file` against a concrete clarity rubric before committing to `PROMPTS_MANIFEST`.

#### Verified Alphabet & Misc Fixes (M1.2 — `10` files + `6` `intro/` files = `16` regenerated)

| File | Item | Broken Prompt -> Collapse Symptom | Verified Replacement Prompt | Rate / Pitch | Source Line |
|---|---|---|---|---|---|
| `alphabet/U0078.ogg` | `x` | `"xờ"` -> collapsed to `"a"` / `"à"` | **`"ích xì"`** | `-8%` / `+2Hz` | `tts_generator.py:82` |
| `alphabet/U0073.ogg` | `s` | `"sờ"` -> collapsed to `"ra"` / `"rà"` | **`"ét sì"`** | `-8%` / `+2Hz` | `tts_generator.py:77` |
| `alphabet/U0068.ogg` | `h` | `"hờ"` -> clipped to `"hặc"` | **`"hát"`** | `-8%` / `+2Hz` | `tts_generator.py:65` |
| `alphabet/U0070.ogg` | `p` | `"pờ"` -> collapsed to `"tờ"` | **`"pê"`** | `-8%` / `+2Hz` | `tts_generator.py:74` |
| `alphabet/U006F.ogg` | `o` | `"o"` -> collapsed to `"a"` | **`"chữ o"`** | `-8%` / `+2Hz` | `tts_generator.py:71` |
| `alphabet/U00EA.ogg` | `ê` | `"ê"` -> collapsed to `"e"` | **`"chữ ê"`** | `-8%` / `+2Hz` | `tts_generator.py:63` |
| `alphabet/U00E2.ogg` | `â` | `"ớ"` -> flattened to `"ơ"` | **`"chữ ớ"`** | `-8%` / `+2Hz` | `tts_generator.py:57` |
| `alphabet/U007A.ogg` | `z` | `"gét"` -> sounded like `"ghét"` | **`"dét"`** | `-8%` / `+2Hz` | `tts_generator.py:91` |
| `misc/welcome.ogg` | greeting | `"Gi-Com-pri!"` -> `"di com ri"` | **`"Chào mừng bé đến với Gờ-Com-Pờ-Ri!"`** | `-5%` / `+2Hz` | `tts_generator.py:140` |
| `misc/click_on_letter.ogg` | prompt | `"Nhấp vào chữ cái"` (mouse verb) | **`"Chạm vào chữ cái"`** | `-6%` / `+2Hz` | `tts_generator.py:141` |

*(Note: `alphabet/U0103.ogg` (`ă`) uses `"á"` at `tts_generator.py:56` and was verified crisp and unambiguous via listening, so it was kept untouched.)*

**6 Regenerated `intro/*.ogg` Prompts (`tools/generate_intro_voices.py`, `-6%`, `+2Hz`):**
- `intro/reversecount.ogg` (`line 66`): Fixed typo `"chú cá cánh cụt"` -> `"Bé hãy đếm số ô băng để giúp chú chim cánh cụt nhảy tới chỗ chú cá nhé!"`
- `intro/smallnumbers.ogg` (`line 62`): `"bấm số tương ứng"` -> `"Bé hãy đếm số chấm trên xúc xắc rồi chạm vào số tương ứng nhé!"`
- `intro/enumerate.ogg` (`line 64`): Mixed `"trái cây ... quả"` -> `"Bé hãy đếm xem mỗi loại trái cây có bao nhiêu trái rồi chọn số đúng nhé!"`
- `intro/learn_quantities.ogg` (`line 68`): Northern `"quả cam"` -> `"Bé hãy chọn đúng số lượng trái cam theo con số được yêu cầu nhé!"`
- `intro/magic-hat-plus.ogg` (`line 71`): Awkward `"chui vào dưới"` -> `"Bé hãy quan sát xem có bao nhiêu ngôi sao bay vào dưới chiếc nón phép thuật nhé!"`
- `intro/categorization.ogg` (`line 91`): Adult `"nhóm đúng quy định"` -> `"Bé hãy xếp các hình ảnh vào nhóm đúng hoặc nhóm còn lại nhé!"`

#### Verified Word Fixes (M1.3 — `18` `words/*.ogg` regenerated at `-6%` / `+2Hz` + `10` text syncs)
- **6 M1.1 Audio-Dataset Mismatches Regenerated**: `star.ogg` (`"ngôi sao"`), `diamond.ogg` (`"kim cương"`), `round.ogg` (`"tròn xoe"`), `car.ogg` (`"xe hơi"`), `pen.ogg` (`"cây bút mực"`), `milk.ogg` (`"sữa tươi"`).
- **12 Southern `"trái ..."` & Loanword/Prefix Fixes Regenerated**:
  - `apple.ogg` (`"trái táo"`), `apricot.ogg` (`"trái mơ"`), `ball.ogg` (`"trái banh"`, synced in `wordsgame` L4 `build_datasets.py:221`), `coconut.ogg` (`"trái dừa"`), `kiwi.ogg` (`"trái ki-uy"` replacing mispronounced `"quả ki-oai"`), `lemon.ogg` (`"trái chanh vàng"`), `orange.ogg` (`"trái cam"`), `peach.ogg` (`"trái đào"` removing stray `"đây là "` prefix + `"quả"`), `pear.ogg` (`"trái lê"`), `plum.ogg` (`"trái mận"`), `raspberry.ogg` (`"trái mâm xôi"`), `strawberry.ogg` (`"trái dâu tây"`).
- **10 Clean-Audio Text Syncs (`tools/generate_content_vi_data.py`)**: Updated `content-vi.json` labels without re-synthesizing already-crisp audio: `animal` (`"con vật"`), `back` (`"cái lưng"`), `boy` (`"bé trai"`), `brother` (`"anh trai"`), `sister` (`"chị gái"`), `camel` (`"con lạc đà"`), `grandmother` (`"bà ngoại"`), `leg` (`"cái chân"`), `mauve` (`"màu tím nhạt"`), `neck` (`"cái cổ"`). (`dad.ogg` was verified already speaking `"ba"`.)

### 4.2 Canonical Northern -> Southern 4yo Dialect & Touch-UX Table

Enforced across all `271` audio files, `content-vi.json`, `wordsgame/default-vi.json`, and `74` UI translation shard edits (`41` in M1.1 + `33` in M1 remediation):

| Concept | Northern / Rejected Term | Canonical Southern 4yo Term | Applied Scope |
|---|---|---|---|
| **Fruit classifier** | `"quả"` | **`"trái"`** (`"trái táo"`, `"trái cam"`, `"trái banh"`, `"trái bắp"`, `"dưa leo"`) | 12 `words/*.ogg`, `content-vi.json`, `wordsgame` L2, `intro/` (`enumerate`, `learn_quantities`), UI shards |
| **Ball** | `"quả bóng"` | **`"trái banh"`** | `words/ball.ogg`, `wordsgame` L4 (`build_datasets.py:221`), `CONTENT_VI_MAP:67`, UI shards |
| **Hat / Helmet** | `"mũ"` / `"chiếc mũ"` | **`"nón"`** / **`"cái nón"`** / **`"nón bảo hiểm"`** | `CONTENT_VI_MAP:451, 174, 460`, `wordsgame` L2 (`:197`), `intro/magic-hat-plus`, UI shards |
| **Father / Parents** | `"Bố"` / `"bố mẹ"` | **`"Ba"`** / **`"ba mẹ"`** | `CONTENT_VI_MAP:286`, `wordsgame` L1 (`:184`), `words/dad.ogg`, UI shards |
| **Car** | `"xe ô tô"` | **`"xe hơi"`** *(exception: `wordsgame` L1 retains `"ô tô"` at `build_datasets.py:185` as a short 2-word typing target)* | `words/car.ogg`, `CONTENT_VI_MAP:176`, `wordsgame` L4 (`:221`), UI shards |
| **Spoon** | `"thìa"` | **`"muỗng"`** (`"cái muỗng"`) | `CONTENT_VI_MAP:951` |
| **Bowls & dishes** | `"bát đĩa"` / `"bát"` | **`"chén dĩa"`** / **`"chén"`** | `EXTRAS_145:34` (`"khăn lau chén dĩa"`), UI shards (`"chén cơm"`) |
| **Cup / Mug** | `"cốc"` | **`"ly"`** (`"ly có quai"`, `"cái ly"`) | `CONTENT_VI_MAP:418, 638`, UI shards |
| **Touch interaction** | `"nhấp"` / `"kích"` | **`"chạm"`** (touchscreen tap); **`"bấm"`** / **`"nhấn"`** reserved for keyboard keys or dialog buttons | `misc/click_on_letter.ogg`, `intro/smallnumbers.ogg`, UI shards |
| **Dialog confirm button** | `"nút Đồng ý"` | **`"nút OK"`** | `17` UI shard entries |
| **Unicode encoding** | Mixed NFD / NFC | **Strict Unicode NFC** (`unicodedata.normalize('NFC', ...)`) | `.jsonl` -> `.qm`, `build_datasets.py`, `tts_generator.py` |

### 4.3 Audio Listening & Rubric Workflow

1. **Single-Item `$env:TEMP` Probe**: Test candidate prompt phrasing in `$env:TEMP` (never in workspace root) and clean up temp folders immediately after.
2. **Audio Listening Check**: Inspect generated `.ogg` files directly via `read_file` (audio playback/listening) against 4 criteria:
   - **Intelligibility**: Unambiguous phoneme/word distinction (checked explicitly against confusable pairs: `a/ă/â/ơ`, `e/ê`, `o/ô/ơ`, `d/đ/z/j/g`, `s/x`, `c/k/q`, `i/y`, `p/t/b`, `4/14`, `5/15`).
   - **Accent & Tone**: Natural Southern Vietnamese (`vi-VN-HoaiMyNeural`) without robotic cuts or trailing noise.
   - **4yo Warmth & Pacing**: Gentle rate (`-8%` letters/digits, `-6%` words/intros, `-5%` misc, `+2Hz` pitch).
   - **Binary Hygiene**: `OggS` header, `44100 Hz`, `1` ch mono, `>= 1024` B, `0.1–15.0s` (`0.5–15.0s` intros), `0` `ffmpeg -v error` decode errors, `0` duplicate SHA-256 hashes.
3. **Strict Sequential Execution**: `CONCURRENCY_LIMIT = 1` / `asyncio.Semaphore(1)` + `tempfile.TemporaryDirectory()` prevents parallel Edge-TTS/FFmpeg RAM spikes and temp leaks.

---

## 5. Low-RAM (`< 150 MB`) Build & Verification Engineering

Before the M2 memory refactor, running the full E2E verification suite on a `7.7 GB` RAM i3-6100 Windows host spiked to **`470.32 MB` (`470.3164 MB`)** in `build/challenger_2_summary.json:92` (with `--feature f2` alone hitting `210.41 MB` and total runtime exceeding `30s`, per M2 Explorer 2's pre-fix diagnosis). After applying five targeted low-memory fixes, `build/challenger_2_summary.json:92` dropped to **`41.32 MB` (`41.3242 MB`)**, `--strict-apk --verbose` peaked at **`54.60 MB`** Python (`75.23 MB` max `java` child), and standalone `apksigner verify -Xmx64m` peaked at **`91.35 MB`**.

### Five Engineering Fixes That Cut RAM from `470.32 MB` to `<= 91.35 MB`

1. **Eliminated Recursive Closure Reference Cycles in `RccV2Parser` (`tests/binary_parsers.py:209–287`)**:
   - *Cause*: Nested recursive `def walk(...)` captured `self` and itself, creating a 6-object reference cycle per parsed `.rcc` that pinned `8.2 MB` raw buffers + decompressed payloads until Gen-2 GC.
   - *Fix*: Replaced `walk()` with an iterative DFS `stack` (`max_depth = 256`), cached `self.total_size` and `self.header_magic`, and cleared `self.raw_data = b""` immediately after `_parse()`. Post-fix peak across all 7 RCCs: **`37.88 MB`**, `gc.garbage` length `0`.
2. **Single-Slot Eviction Caches & 1 MB Chunked Hashing (`tests/run_e2e_tests.py`)**:
   - *Cause*: `ArtifactResolver` had no cache (re-parsing `core.rcc` 15x, `voices-vi.rcc` 16x, `.qm` 13x), while `T1.F8.05` and `T3.08` each read the entire `113.6 MB` APK into RAM at once (`open(apk, 'rb').read()`).
   - *Fix*: Hold at most **one** parsed `.qm` (`_qm_cache_val`) and **one** parsed `.rcc` (`_rcc_cache_val`), evicting the old archive + calling `gc.collect()` and `del data` before loading the next; stream APK SHA-256 in `1 MB` (`1024 * 1024`) chunks; cache `check_device_online()` so offline ADB checks run once instead of 5x.
3. **Bypassed `apksigner.bat`'s Hardcoded `-Xmx1024M` (`apksigner.bat:73`)**:
   - *Cause*: Android SDK's `apksigner.bat` hardcodes `set defaultXmx=-Xmx1024M` and launches via `cmd.exe`.
   - *Fix*: Invoke `java.exe` directly with tight heap caps: **`-Xmx48m -XX:+UseSerialGC`** for `sign` (`tools/build_apk.py:178–193`), **`-Xmx64m -XX:+UseSerialGC`** for standalone `verify` (`build_apk.py:217`, empirical peak `91.35 MB`), and **`-Xmx96m`** (without `-XX:+UseSerialGC`) for E2E `T2.F8.03` (`tests/run_e2e_tests.py:1409`, max child `75.23 MB`).
4. **Streaming Entry-by-Entry APK Assembly (`tools/build_apk.py:106–150, 198–205`)**:
   - Copies entries one-by-one from `gcompris-arm64.apk` into `UNALIGNED_APK`, deletes `payload` (`del payload`) after every `writestr()`, and immediately deletes `UNALIGNED_APK`, `ALIGNED_UNSIGNED_APK`, and `.idsig` after signing.
5. **Separated `--strict-apk` from `--strict` (`tests/run_e2e_tests.py`)**:
   - Preserved `--strict` returning exit code `1` when ADB device `<device serial>` is offline (as asserted by `verify_challenger_e2e.py`), while adding `--strict-apk` to forbid stale `tests/fixtures/` fallbacks and enforce full production APK + RCC + `.qm` + `data3` parity even when no Android phone is plugged in (`88 PASS + 5 STG_OK = 93/93`).

### Empirical Post-Fix Memory & Runtime Benchmarks (`reviewer_m2` / `challenger_2_summary.json`)

| Sequential Command | Exit | `PeakWorkingSet64` | Max Child Peak | Duration / Key Metric |
|---|---:|---:|---:|---|
| `python tests/verify_m1_deliverables.py` | `0` | `38.48 MB` (max `45.23 MB`) | — | `3753/3753` QM, `424` `core.rcc` files, `1090` `lang` items |
| `python tests/test_m2_voice_audio.py` | `0` | `14.09 MB` | — | `271/271` `.ogg` + `voices-vi.rcc` + `core.rcc` parity |
| `python tests/run_e2e_tests.py --no-color --strict-apk --verbose` | `0` | `54.60 MB` | `75.23 MB` (`java`) | `93/93` (`88 PASS + 5 STG_OK`), `6.539s` |
| `python tests/verify_challenger_e2e.py` | `0` | `49.57 MB` (internal `41.32 MB`) | `54.70 MB` (`python`) | Mean `5.331s` (`< 30.0s`), `APPROVE` |
| `zipalign.exe -c -v 4 dist\GCompris-TiengViet-FullVoice.apk` | `0` | `3.98 MB` | — | `435` entries aligned |
| `java.exe -Xmx64m -XX:+UseSerialGC -jar ...apksigner.jar verify ...` | `0` | `91.35 MB` | — | `v1: true`, `v2: true`, `v3: true` |
| `aapt2.exe dump badging dist\GCompris-TiengViet-FullVoice.apk` | `0` | `8.32 MB` | — | `net.gcompris.full` `v26.2` `arm64-v8a` |

---

## 6. Reusable Step-by-Step Playbook & Verification Checklist (Next 1–2 Games)

Use this phase-by-phase workflow directly for the next games (e.g., `FeedTheMonsterJS` or `Lalumo` / `Tux Paint`; see `docs/OPEN_SOURCE_KIDS_GAMES_REPORT.md`):

### Phase 0: Pre-Flight & Glossary Lock
1. Confirm target child age (`~4yo` pre-reader) and lock the **Southern Vietnamese glossary** (§4.2) before translating a single string or synthesizing audio.
2. Enforce **Unicode NFC** (`unicodedata.normalize("NFC", s)`) on all text ingestion/export scripts.
3. Audit target engine constraints upfront:
   - *Data/UI layout limits*: Check max items per screen (like `ClickOnLetter.qml`'s 24-carriage cap -> keep `<= 15`).
   - *Offline asset loading*: Identify every remote CDN URL (`ftm_vietnamese.json` HTTPS audio links, Qt `DownloadManager`, WebView fetch) and replace with local bundled paths + startup registration.
   - *Low-RAM build rules*: Always run Python/TTS with `CONCURRENCY_LIMIT = 1`, Gradle with `--no-daemon --max-workers=1 -Xmx1536m`, and `apksigner.jar` directly via `java.exe -Xmx48m/-Xmx64m -XX:+UseSerialGC`.

### Phase 1: UI Strings & Dataset Localization
1. Translate UI catalogs (`shards/*.jsonl` -> `.qm`, `locales/*.json`, or Android `strings.xml`), validating 100% placeholder preservation (`%1`, `%2`, `%n`) and zero English marker leaks.
2. Sync dataset labels 1:1 with voice prompt keys (preventing `star`/`car`/`pen` style drift) and verify level/difficulty progression fits 4-year-olds.
3. Rebuild translations & datasets:
   ```powershell
   python tools/merge_and_verify_translations.py
   python tools/build_datasets.py
   ```

### Phase 2: Southern Vietnamese TTS Synthesis & Listening Audit
1. Probe any 1-syllable letter, phoneme, or loanword in `$env:TEMP` first (`"ích xì"`, `"ét sì"`, `"chữ ớ"`, `"trái ki-uy"`).
2. Synthesize sequentially (`CONCURRENCY_LIMIT = 1`) via `vi-VN-HoaiMyNeural` and transcode with `imageio_ffmpeg`:
   - *Ogg Vorbis targets (GCompris / SDL2 / Sugarizer)*: `-vn -acodec libvorbis -ar 44100 -ac 1 -b:a 96k -map_metadata -1`
   - *MP3 targets (FeedTheMonsterJS / WebView / Capacitor)*: `44.1 kHz` mono MP3 (`-ar 44100 -ac 1 -b:a 96k -map_metadata -1`)
3. Validate manifest & listen via `read_file` on problematic/confusable items:
   ```powershell
   python tools/tts_generator.py --refresh-manifest
   python tools/tts_generator.py --validate-only
   ```
   Confirm `0` Temp paths, `0` untracked files, `0` dataset prompt mismatches, and valid audio headers.

### Phase 3: Offline Resource Packing & APK Assembly
1. Repack game asset containers (for `GCompris`: `pack_offline_voices_and_rccs.py`; for Capacitor/JS games: `npm run build && npx cap sync android` + local `lang/` bundling).
2. Store uncompressed audio archives (`voices-vi.rcc`) as `ZIP_STORED` and align/sign sequentially:
   ```powershell
   python tools/pack_offline_voices_and_rccs.py
   python tools/build_apk.py
   ```
   *(For Gradle-based Capacitor/Native games: `./gradlew assembleRelease --no-daemon --max-workers=1`, then `zipalign -p -f 4` + `java -Xmx48m -XX:+UseSerialGC -jar apksigner.jar sign`.)*
3. Remove stale intermediate `.apk`, `.idsig`, and outdated `.rcc` copies from `dist/` and `build/`.

### Phase 4: Sequential Low-RAM Verification Checklist (`< 150 MB RAM`)

Run these commands **one at a time** (never in parallel) from `<local-workspace>\scratch\GCompris-qt-vi`:

```powershell
# 1. M1 deliverable & dataset/QM integrity (~38–45 MB)
python tests/verify_m1_deliverables.py

# 2. Voice audio & core/voices-vi RCC parity (~14 MB)
python tests/test_m2_voice_audio.py

# 3. Full 93-test E2E suite without fixture fallback (~55 MB Python / ~75 MB java)
python tests/run_e2e_tests.py --no-color --strict-apk --verbose

# 4. Challenger benchmark, JSON purity, exit-code & memory check (~50 MB)
python tests/verify_challenger_e2e.py

# 5–7. SDK paths below ($sdk) are workstation-specific; substitute your local Android SDK build-tools & JDK 17 paths on another PC
$sdk = '<local-workspace>\brain\24ecc44c-f12f-403e-95ea-2278658556b1\scratch\android-sdk-mini'

# 5. Zip alignment check (~4 MB)
& "$sdk\android-14\zipalign.exe" -c -v 4 dist\GCompris-TiengViet-FullVoice.apk

# 6. Cryptographic v1+v2+v3 signature verification (~91 MB)
& "$sdk\jdk-17.0.21.0.2+1\bin\java.exe" -Xmx64m -XX:+UseSerialGC -jar "$sdk\android-14\lib\apksigner.jar" verify --min-sdk-version 21 --verbose dist\GCompris-TiengViet-FullVoice.apk

# 7. AndroidManifest & ABI badging check (~8 MB)
& "$sdk\android-14\aapt2.exe" dump badging dist\GCompris-TiengViet-FullVoice.apk
```

### Phase 5: Physical Device / ADB Smoke-Test Checklist

Because ADB device `<device serial>` was offline during M2 (`5` ADB tests reported `STG_OK`), execute this manual smoke check whenever an Android device is connected (Airplane Mode / Wi-Fi OFF to prove 100% offline operation):

- [ ] Install cleanly: `adb install -r dist\GCompris-TiengViet-FullVoice.apk` (verify `Success`).
- [ ] Enable **Airplane Mode** (no internet) and launch `net.gcompris.full`.
- [ ] First-boot prompt: Confirm `"Voices for your language"` download prompt does **not** appear and no CDN network error pops up.
- [ ] Welcome & Menu: Confirm `misc/welcome.ogg` plays crisp Southern Vietnamese `"Chào mừng bé đến với Gờ-Com-Pờ-Ri!"` and Settings lists `"Tiếng Việt"` (`vi_VN.UTF-8`).
- [ ] `click_on_letter` (lowercase `x`, `s`, `â`) & `click_on_letter_up` (uppercase `X`, `S`, `Â`) — both read `levels-vi.json` and the same `U0078`/`U0073`/`U00E2.ogg` files (Levels 1–5): Verify `x`/`X` plays `"ích xì"`, `s`/`S` plays `"ét sì"`, `â`/`Â` plays `"chữ ớ"`, and Levels 4–5 (`15` + `14` letters) fit cleanly on the train without clipping.
- [ ] `wordsgame` & `lang`: Verify `"trái táo"`, `"trái banh"`, `"xe hơi"`, `"kim cương"`, `"trái ki-uy"`, and `"trái đào"` match both displayed text and Southern voice audio.
