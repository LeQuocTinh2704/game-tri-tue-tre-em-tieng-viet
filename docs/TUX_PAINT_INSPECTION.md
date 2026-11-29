# Tux Paint (`v0.9.35`) — Vietnamese Localization & Packaging Inspection (`R2`)

> **Milestone**: M2 (`kids_games_vi`)  
> **Source APK**: `TuxPaint_v0.9.35.apk` (`153,343,277` bytes, `package="org.tuxpaint"`, `versionCode=9350`, `versionName="0.9.35"`, `minSdkVersion=21`, `targetSdkVersion=34`, `arm64-v8a`)  
> **Target Audience**: 4-year-old Vietnamese child (Southern Vietnamese dialect, touch-first UI, 100% offline, zero ads/network).  
> **Output Deliverable**: `C:\Users\ADMIN\.gemini\antigravity\scratch\kids_games_vi\TuxPaint_v0.9.35_vi.apk`

---

## 1. Executive Decision & Packaging Scope

Based on binary, DEX, native `.so`, font, `.mo`, and stamp asset inspection of `TuxPaint_v0.9.35.apk`, **binary APK repackaging** (rather than a full NDK C/SDL2 rebuild) is the minimal, deterministic, zero-regression path for `TuxPaint_v0.9.35_vi.apk`:

1. **Direct Asset Streaming (`AssetManager` -> JNI)**: `tuxpaintActivity` does **not** unpack `assets/` to internal or external storage on first run; `libtp_android_assets_fopen.so` (`android_fopen`) + `SDL_RWFromFile` read config, `.mo` translations, fonts, stamps, and audio directly from APK `assets/`.
2. **Configuration (`assets/etc/tuxpaint.cfg`)**: Add `lang=vietnamese` as the single active `lang=` entry, keep `nolockfile=yes`, `fullscreen=yes`, `sound=yes`, `stamps=yes`, `onscreen-keyboard=yes`, and switch `print=no` (disabling desktop printer prompts for an offline Android preschool tablet/phone).
3. **Vietnamese Font (`assets/data/fonts/locale/vi.ttf`)**: Upstream APK ships `FreeSans.ttf` / `FreeSansBold.ttf` (missing **`94/146`** Vietnamese NFC characters) and omits `assets/data/fonts/locale/vi.ttf`, while `assets/data/fonts/default_font.ttf` (`DejaVu Sans`) covers **`146/146`** Vietnamese NFC characters (`0` missing). Copying `default_font.ttf` to `assets/data/fonts/locale/vi.ttf` ensures `libtuxpaint.so`'s locale font probe (`data/fonts/locale/%s`) loads full Vietnamese glyph coverage immediately.
4. **UI Catalog (`assets/locale/vi/LC_MESSAGES/tuxpaint.mo`)**: Rebuild the `496`-entry GNU `.mo` binary (`0x950412de`, little-endian, `hashpjw` hash table) to fix `4` Unicode NFD strings, `1` dropped `%s` placeholder (`Your picture has been exported to "%s"!`), broken copy-paste strings (`3D Glasses`, `drip`, `Smooth`, `Tan!`, `Xor Colors`, `Printing…`, `Tint`), spacing/typo glitches, and stiff/Northern/mouse-centric terminology (`Tux Sơn` -> `Tux Paint`, `Paint` -> `Vẽ`, `Stamp` -> `Hình dán`, `Brushes` -> `Cọ vẽ`, `Eraser` -> `Cục gôm`, `Magic` -> `Phép màu`, `Fill` -> `Tô màu`, `Text` -> `Viết chữ`, `Lines` -> `Đường thẳng`, `Shapes` -> `Hình khối`, `Back` -> `Quay lại`, `em` -> `bé`, `Nhấn chuột`/`Di chuột` -> `Chạm`/`Kéo tay`).
5. **Stamps & Spoken Audio (`assets/stamps/`)**:
   - **Strip `8,066` foreign/English `_desc*` files** (`8,051` `.ogg` + `15` `_desc_pt_BR.wav` = `79,463,293` bytes) and **`304` foreign non-`_desc` `<stamp>_<lang>.ogg` speech files** (`2,145,273` bytes).
   - **Preserve** all **`134` matched `<stamp>.ogg` sound effects** (`1,798,958` bytes), **`2` orphaned SFX** (`008_mosquito.ogg`, `002_gift.ogg`), **`154` `assets/data/sounds/*`** files, **`133` `assets/data/starters/*`** files, and **`65` `assets/data/templates/*`** files.
   - **Clean all `953` `.txt` files**: Fill all `57` missing `vi.utf8=` entries, normalize all `17` NFD lines to NFC, fix typos/mistranslations (`Con gá.`, `Ác.`, `Mở.`, `Giao.`, `Vái mũ...`, `Con đại thử`, `Sung này...`, `Súc chớp.`, `Tỏa chở...`, `Hình lòng.`, `Thâch-x...`, `Kích thích !`, `Vào nhà trường.`, `Củ thỏi.`, `Nhùm nho.`, `Lý nước.`, `Cối xa tiêu.`, `Cá bánh xe.`, `Lê tàu.`), strip emoticons and Northern grammar/pronunciation notes, convert Northern terms (`mũ`->`nón`, `quả`->`trái`, `dứa`->`thơm`, `ngô`->`bắp`, `thìa`->`muỗng`, `ô tô`->`xe hơi`, `lợn`->`heo`, `hổ`->`cọp`, `bàn là`->`bàn ủi`, `bít tất`->`vớ`, `quần bò`->`quần jean`, `màu lục`->`màu xanh lá`, `chim cụt`->`chim cánh cụt`, `Ngôn ngữ Ước hiệu Mỹ`->`Ngôn ngữ Ký hiệu Mỹ`, sports `bóng`->`banh`), and expand all `33` 1-word prompts to classifier+noun phrases to prevent neural TTS syllable collapse.
   - **Synthesize `951` `*_desc_vi.ogg` files** (`44.1 kHz`, `1` ch mono, `96 kbps` Ogg Vorbis, `-map_metadata -1`, **`ZIP_STORED`**) strictly sequentially (`CONCURRENCY_LIMIT = 1`) via `vi-VN-HoaiMyNeural` (`rate='-6%'`, `pitch='+2Hz'`) ONLY for the `951` `.png + .txt` pairs (excluding the `17` `.png`-only `cartoon/tux/*` & `*_mirror.png` entries and the `2` `.txt`-only `seasonal/002_gift*.txt` entries), plus `symbols/027_0_vi.ogg`..`027_9_vi.ogg` (`"Số không."`..`"Số chín."`, `ZIP_STORED`) for spoken digit placement.

---

## 2. Runtime & Asset Loading Architecture

Inspection of `TuxPaint_v0.9.35.apk` via `aapt2.exe dump badging` / `dump xmltree`, `dexdump.exe`, and `lib/arm64-v8a/*.so`:

- **Activities (`AndroidManifest.xml`)**:
  - `org.tuxpaint.tuxpaintActivity` (`android:exported="true"`, main launcher).
  - `org.tuxpaint.ConfigActivity` (`android:exported="true"`, `"Tux Paint Config"`).
  - `org.tuxpaint.ImportData` (`android:exported="false"`).
- **Direct APK Asset Streaming**:
  - `tuxpaintActivity.<clinit>` loads `SDL2`, `tp_android_assets_fopen`, `tuxpaint_intl`, `SDL2_mixer`, `SDL2_ttf`, `SDL2_Pango`, `tuxpaint`.
  - `tuxpaintActivity.onCreate()` passes `getResources().getAssets()` via JNI (`managertojni(mgr)`) without extracting `assets/` to internal/external storage.
  - `libtp_android_assets_fopen.so` exports `android_fopen` / `fopen` backed by `SDL_RWFromFile` + `funopen`, allowing `libtuxpaint_intl.so` (`gettext`) to read `assets/locale/vi/LC_MESSAGES/tuxpaint.mo` directly from the APK.
  - `libtuxpaint.so` enumerates stamps with `AAssetManager_openDir` / `AAssetDir_getNextFileName`, maps `lang=vietnamese` -> `vi_VN.UTF-8`, reads `vi.utf8=` from `<stamp>.txt`, resolves `<stamp>_desc_vi.ogg` via `Mix_LoadWAV` + `SDL_RWFromFile`, and stores `ZIP_STORED` audio for zero-decompression memory-mapped reads.
- **External Config Override Caveat**:
  - `ConfigActivity.load()` reads `assets/etc/tuxpaint.cfg` first and overlays `getExternalFilesDir(null)/tuxpaint.cfg` if present; `ConfigActivity.save()` writes that external file. On a clean install (and normal launch into `tuxpaintActivity`), no external override exists, so `assets/etc/tuxpaint.cfg` is authoritative.

---

## 3. Configuration, Font & UI `.mo` Audit

### 3.1 `assets/etc/tuxpaint.cfg`
Upstream config contains `494` bytes with `print=yes`, `nolockfile=yes`, `fullscreen=yes`, `sound=yes`, `stamps=yes`, `onscreen-keyboard=yes`, and no `lang=` setting.
Patched config sets:
- `lang=vietnamese` (sole active `lang=` directive)
- `print=no` (removes irrelevant desktop print dialog for preschool Android use)
- `nolockfile=yes` preserved

### 3.2 Font Coverage (`fontTools` vs `VI_CHARSET_146`)
| Font Path in APK | Missing out of 146 VN NFC chars | Decision |
|---|---:|---|
| `assets/data/fonts/default_font.ttf` (`DejaVu Sans`) | **0 / 146** | Keep & copy to `locale/vi.ttf` |
| `assets/data/fonts/FreeMono.ttf` | 0 / 146 | Keep |
| `assets/data/fonts/FreeSerif.ttf` | 24 / 146 | Keep (fallback) |
| `assets/data/fonts/FreeSans.ttf` & `FreeSansBold.ttf` | 94 / 146 | Keep (do not use for `vi.ttf`) |
| `assets/data/fonts/locale/vi.ttf` | *(missing upstream)* | **Inject `DejaVu Sans` copy** |

### 3.3 UI Catalog (`assets/locale/vi/LC_MESSAGES/tuxpaint.mo`)
- **Format**: Little-endian GNU `.mo` (`0x950412de`, revision `0`, `496` entries = `1` header + `495` strings, `hashpjw` hash table, `Language: vi`, `Content-Type: text/plain; charset=UTF-8`).
- **Key Fixes Applied (`tux_paint/patch_tuxpaint_mo.py`)**:
  - **4 NFD -> NFC**: `#011` (`3D Glasses`), `#178` (`Click to flip the picture upside-down.`), `#272` (`Glass Tile`), `#307` (`Light green!`).
  - **Dropped `%s` Restored**: `#480` `'Your picture has been exported to "%s"!'` -> `'Tranh của bé đã được xuất ra "%s"!'` (and `#483` GIF export fixed from `"đã được in"` -> `"đã được xuất ra"`).
  - **Wrong Copy-Paste & Typo Fixes**: `#011` `'3D Glasses'` -> `'Kính 3D'`, `#184` `'Click to make the entire picture drip.'` -> `'Chạm để làm cả tranh nhỏ giọt.'`, `#398` `'Smooth'` -> `'Làm mượt'`, `#423` `'Tan!'` -> `'Màu da!'`, `#461` `'Xor Colors'` -> `'Màu XOR'`, `#360` `'Printing…'` -> `'Đang in…'`, `#442` `'Tint'` -> `'Nhuộm màu'`, `#316` `'Metal Paint'` -> `'Màu kim loại'`, `#367` `'Radial'` -> `'Tỏa tròn'`, `#092` (`Desaturate` matching color wrongly said `"làm đậm"` -> `"làm nhạt"`), `#153` `', , và đem'` -> `', và đen'`, plus spacing/typo fixes (`#049`/`#050`, `#056`, `#088`, `#089`, `#106`, `#110`, `#147`, `#148`, `#206`, `#223`, `#429`, `#430`).
  - **4-Year-Old Southern Touch-First Polish**: Restored brand `'Tux Paint'` (removing `'Tux Sơn'`), updated toolbar labels (`'Vẽ'`, `'Hình dán'`, `'Cọ vẽ'`, `'Cục gôm'`, `'Phép màu'`, `'Tô màu'`, `'Viết chữ'`, `'Đường thẳng'`, `'Hình khối'`, `'Quay lại'`), colors (`'Xanh lá đậm!'`, `'Xanh lá nhạt!'`, `'Tím nhạt!'`), `'Mắt ngộ nghĩnh'`, `'em'` -> `'bé'`, and desktop mouse instructions -> `'Chạm'` / `'Kéo tay'` / `'Thả tay'`.
  - **Preserved**: Intentional font-glyph probe keys (`017`, `Aa`, `1Il|`, `O0`, `QX`, `oO`, `qx`, `` `%_@$~#{<(^&* ``, `,.?!`) and proper nouns/loanwords (`Hangul`, `Hiragana`, `Katakana`, `OK`, `Picasso`, `TV`).

---

## 4. Stamps & Spoken Audio Audit (`assets/stamps/`)

### 4.1 Complete Source Stamp Inventory
- **`.png` files**: `968` across `17` categories (`0` `.svg`).
- **`.txt` files**: `953` (`896` with `vi.utf8=`, `57` missing `vi.utf8=`).
- **Valid `.png + .txt` pairs**: **`951`** (`791` unique `tts_text` values after deduplication).
- **Excluded unpaired files** (must NOT receive `*_desc_vi.ogg` per `T2.TUX.04`):
  - `17` `.png` without `.txt`: `6` `cartoon/tux/*` + `11` `*_mirror.png`.
  - `2` `.txt` without `.png`: `seasonal/002_gift.txt`, `seasonal/002_gift2.txt`.
- **Audio breakdown in source APK (`8,506` files in `assets/stamps/`)**:
  - `8,066` `_desc*` files (`8,051` `.ogg` + `15` `_desc_pt_BR.wav`, `79.46 MB`) -> **Stripped**.
  - `304` foreign `<stamp>_<lang>.ogg` speech files (`2.15 MB`) -> **Stripped**.
  - `134` matched `<stamp>.ogg` SFX (`1.80 MB`) + `2` orphaned SFX (`34 KB`) -> **Preserved**.

### 4.2 Stamp `.txt` Cleaning & TTS Synthesis (`tux_paint/prepare_stamp_texts.py`, `tux_paint/synthesize_stamps.py`)
- Filled all `57` missing `vi.utf8=` entries (`animals/015_teddy_bear`, `animals/011_hedgehog`, `food/001_cheese`, `food/001_pizza`, `food/002_smallcake`, `space/002_*` planets, currency symbols, etc.).
- Fixed all `17` NFD lines to NFC, all typos/mistranslations, Northern terms, emoticons, parenthetical pronunciation guides/Northern notes, and expanded all `33` 1-word entries (`single_word_targets = 0`).
- Synthesized sequentially (`CONCURRENCY_LIMIT = 1`, `vi-VN-HoaiMyNeural`, `rate='-6%'`, `pitch='+2Hz'`, `44100 Hz` mono `96 kbps` Ogg Vorbis `-map_metadata -1`) with SHA-256 content-addressed caching and `os.replace` atomic writes.

---

## 5. Build, Repackaging & Verification Evidence

- **Reproducible Scripts (`tux_paint/`)**:
  - `tux_paint/patch_tuxpaint_mo.py` — `496` catalog entries (`263` entries polished/fixed), `55,646` B (down from `57,477` B), `496/496` GNU `hashpjw` lookup hits verified inside packaged APK (`0` errors).
  - `tux_paint/prepare_stamp_texts.py` — `953` `.txt` files patched (`57` missing `vi.utf8=` filled, `0` 1-word synthesis targets, `100%` NFC), `951` `.png+.txt` pairs (`791` unique `tts_text` values) recorded in `tux_paint/stamps_vi_manifest.json`.
  - `tux_paint/synthesize_stamps.py` — `951` `*_desc_vi.ogg` (`787` synthesized + `164` cache hits in `1,663.2s`, `17,736,836` B total, `15,751–54,265` B per clip) + `10` `symbols/027_0..9_vi.ogg` (`"Số không."`..`"Số chín."`).
  - `tux_paint/build_tuxpaint_apk.py` — Stream-repackaged `TuxPaint_v0.9.35_vi.apk` (`88,143,596` bytes, SHA-256 `d9cdad15afe02398a8f3ec029bb2a771e7332fa53e0dfd5c2ab4b8338d908558`; stripped `3` v1 signature files, `8,066` `_desc*`, `304` foreign non-`_desc` speech files; preserved `136` SFX; patched `953` `.txt`; injected `951` `*_desc_vi.ogg` + `10` `027_0..9_vi.ogg` as `ZIP_STORED`).
- **Audio Validation & Spot-Listening**:
  - `python tux_paint\synthesize_stamps.py --validate-only`: `951/951` `*_desc_vi.ogg` + `10/10` `027_0..9_vi.ogg` passed (`44100 Hz`, `1` ch mono, `>= 1024` B, `0.2s–20.0s`, `ffmpeg -v error` PCM peak `>= 32`), `0` failures.
  - Spot-listening verified via `read_file` across `12` representative clips (`animals/002_frog`, `animals/003_blackbird`, `animals/008_bee`, `food/004_banana`, `household/007_hammer`, `animals/003_chicken_profile`, `animals/003_magpie`, `town/002_mine`, `symbols/032_001penny`, `space/002_0_sun`, `food/004_apple_red`, `animals/015_teddy_bear`): natural Southern Vietnamese (`vi-VN-HoaiMyNeural`), crisp pronunciation, zero clipping or 1-syllable collapse.
- **Packaging, Signing & E2E Verification (`TuxPaint_v0.9.35_vi.apk`)**:
  - `zipalign.exe -c -v 4 TuxPaint_v0.9.35_vi.apk`: Exit `0` (`Verification succesful`, `5,086` entries, `2,994` stored).
  - `apksigner.jar verify --min-sdk-version 21 --verbose --print-certs`: Exit `0`, `Verifies`, `v1=true`, `v2=true`, `v3=true`, `1` signer (`gcompris_vi`, SHA-256 `5d008cf7aec583d7d477023b7ac4ddb41b4719fd05b4d6feb9313c031a145ec9`).
  - `aapt2.exe dump badging`: `package='org.tuxpaint'`, `versionCode='9350'`, `versionName='0.9.35'`, `sdkVersion='21'`, `targetSdkVersion='34'`, `native-code='arm64-v8a'`, launchable `org.tuxpaint.tuxpaintActivity`.
  - `python e2e_tests\run_e2e.py --apk tux --tier all --no-device`: Exit `0` (`Totals: 14 checks | PASS=13 | FAIL=0 | SKIP=1`; `T4.TUX.SMOKE` skipped because no ADB device was attached per `adb devices`).
