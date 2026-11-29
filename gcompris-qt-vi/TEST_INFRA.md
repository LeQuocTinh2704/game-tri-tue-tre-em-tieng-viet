# E2E Test Infra: GCompris Vietnamese Localization (Qt 6 Android)

## Test Philosophy
- **Opaque-box and requirement-driven**: Tests derive strictly from user requirements in `ORIGINAL_REQUEST.md` and feature contracts in `PROJECT.md`, without coupling to internal implementation logic or volatile refactorings.
- **Progressive testability**: Test verification mechanisms do not rely on features more complex than what is being tested. Earliest milestone artifacts (QM translations, RCC datasets) are testable before APK assembly or device pushing.
- **Methodology**: Strict adherence to the 4-tier model:
  * **Tier 1 (Category-Partition / Equivalence Class Representative)**: >= 5 test cases per feature covering happy-path and core functionality in isolation.
  * **Tier 2 (Boundary Value Analysis & Fault Injection)**: >= 5 test cases per feature covering boundaries, encoding extremes (NFC/NFD diacritics), malformed data, and edge cases.
  * **Tier 3 (Pairwise Combinatorial Testing)**: Cross-feature interactions and state coupling (e.g. language menu switch + offline voice registration).
  * **Tier 4 (Real-World Workload Testing)**: Realistic 4-year-old child user journeys across GCompris activities (boot -> select Tiếng Việt -> play gletters -> play wordsgame -> play click_on_letter).

---

## Feature Inventory & Test Coverage Requirements
| # | Feature Key | Feature Name | Source | Tier 1 Target | Tier 2 Target | Tier 3 Target | Tier 4 Target |
|---|-------------|--------------|--------|:-------------:|:-------------:|:-------------:|:-------------:|
| F1 | `ui_translation` | Vietnamese UI Translation Catalog (`gcompris_qt_vi.qm`) | ORIGINAL_REQUEST § R1, PROJECT #1 | ≥ 5 | ≥ 5 | Pairwise | Child Journey |
| F2 | `lang_menu` | In-App Language Selection Registration (`LanguageList.qml`) | ORIGINAL_REQUEST § R1, PROJECT #2 | ≥ 5 | ≥ 5 | Pairwise | Child Journey |
| F3 | `preschool_datasets` | Preschool Activity Datasets (`wordsgame`, `click_on_letter`, `lang`) | ORIGINAL_REQUEST § R1, PROJECT #3-5 | ≥ 5 | ≥ 5 | Pairwise | Child Journey |
| F4 | `voice_audio` | Southern Vietnamese Voice Prompts (`vi-VN-HoaiMyNeural` OGG) | ORIGINAL_REQUEST § R2, PROJECT #6-7 | ≥ 5 | ≥ 5 | Pairwise | Child Journey |
| F5 | `offline_voice_rcc` | Offline RCC Audio Archive Mounting (`voices-vi.rcc` in `main.qml`) | ORIGINAL_REQUEST § R2, PROJECT #8-9 | ≥ 5 | ≥ 5 | Pairwise | Child Journey |
| F6 | `apk_assembly` | APK Archive Repackaging & File Injection | ORIGINAL_REQUEST § R3, PROJECT #10 | ≥ 5 | ≥ 5 | Pairwise | Child Journey |
| F7 | `zip_align` | 4-Byte Zip Alignment (`zipalign`) | ORIGINAL_REQUEST § R3, PROJECT #11 | ≥ 5 | ≥ 5 | Pairwise | Child Journey |
| F8 | `signing_deploy` | Android v2/v3 Signing & ADB Device Deployment | ORIGINAL_REQUEST § R3, PROJECT #12-13 | ≥ 5 | ≥ 5 | Pairwise | Child Journey |

### Test Count Thresholds (N = 8 features)
- **Tier 1 (Feature Coverage)**: 8 × 5 = 40 test cases minimum.
- **Tier 2 (Boundary & Corner)**: 8 × 5 = 40 test cases minimum.
- **Tier 3 (Cross-Feature Combinations)**: ≥ 8 test cases covering pairwise subsystem interactions.
- **Tier 4 (Real-World Application Scenarios)**: max(5, 8 / 2) = 5 scenarios minimum.
- **Total Minimum Threshold**: 11 × N + max(5, N/2) = (11 × 8) + 5 = **93 test cases**.

---

## Detailed Test Case Design by Tier

### Tier 1: Feature Coverage (≥5 per feature = 40 tests)
1. **F1: UI Translation Catalog**
   - `test_t1_f1_qm_magic_header`: Verify QM binary header magic (`0x3C, 0xB8, 0x64, 0x18`).
   - `test_t1_f1_qm_section_structure`: Verify QM file contains Hash Section (`0x42`) and Message Section (`0x69`).
   - `test_t1_f1_qm_minimum_string_count`: Verify catalog contains >= 3,000 translated message entries.
   - `test_t1_f1_qm_core_menu_translations`: Verify presence of key UI strings ("Settings", "Configuration", "About", "Quit", "Help").
   - `test_t1_f1_qm_activity_instruction_strings`: Verify presence of translations for preschool activities (`gletters`, `wordsgame`, `click_on_letter`).
2. **F2: Language Selection Registration**
   - `test_t1_f2_languagelist_qml_exists`: Verify `LanguageList.qml` exists in unpacked/compiled `core.rcc`.
   - `test_t1_f2_tieng_viet_entry_present`: Verify `text: "Tiếng Việt"` entry exists in `LanguageList.qml`.
   - `test_t1_f2_locale_vi_vn_utf8`: Verify `locale: "vi_VN.UTF-8"` correctly bound in `LanguageList.qml`.
   - `test_t1_f2_language_list_alphabetical_order`: Verify entry placement preserves QML syntax and list integrity.
   - `test_t1_f2_core_rcc_valid_version`: Verify `core.rcc` is valid Qt RCC Version 2 binary format.
3. **F3: Preschool Educational Datasets**
   - `test_t1_f3_wordsgame_json_exists`: Verify `default-vi.json` exists in `wordsgame.rcc`.
   - `test_t1_f3_wordsgame_5_levels`: Verify `default-vi.json` defines exactly 5 increasing preschool levels.
   - `test_t1_f3_click_on_letter_levels_exists`: Verify `levels-vi.json` exists in `click_on_letter.rcc`.
   - `test_t1_f3_click_on_letter_tiers`: Verify progression includes vowels, simple consonants, and complex consonants.
   - `test_t1_f3_lang_content_vi_json`: Verify `content-vi.json` exists in `lang.rcc` with Vietnamese item labels.
4. **F4: Southern Vietnamese Voice Prompts**
   - `test_t1_f4_hoaimy_voice_files_generated`: Verify at least 100 `.ogg` voice files synthesized.
   - `test_t1_f4_audio_format_ogg_vorbis`: Verify all audio files have Ogg Vorbis container header (`OggS`).
   - `test_t1_f4_sample_rate_44100`: Verify Vorbis sample rate is exactly 44,100 Hz.
   - `test_t1_f4_channels_mono`: Verify Vorbis audio channel count is 1 (mono).
   - `test_t1_f4_core_voice_categories_covered`: Verify voice prompts exist for alphabet, numbers, colors, shapes, navigation.
5. **F5: Offline RCC Audio Archive Mounting**
   - `test_t1_f5_voices_vi_rcc_exists`: Verify `voices-vi.rcc` file exists and is non-empty.
   - `test_t1_f5_voices_rcc_header_magic`: Verify `voices-vi.rcc` has Qt RCC magic `qres`.
   - `test_t1_f5_voices_rcc_internal_prefix`: Verify internal virtual prefix `/gcompris/data/voices-ogg/vi/`.
   - `test_t1_f5_main_qml_register_resource`: Verify `main.qml` calls `DownloadManager.registerResource("voices-vi.rcc")`.
   - `test_t1_f5_offline_no_network_dependence`: Verify `areVoicesRegistered("vi")` path operates without remote network URL.
6. **F6: APK Repackaging & File Injection**
   - `test_t1_f6_apk_file_exists`: Verify `GCompris-TiengViet-FullVoice.apk` exists in dist/workspace.
   - `test_t1_f6_apk_zip_structure_valid`: Verify APK is a valid uncorrupted ZIP archive.
   - `test_t1_f6_apk_contains_qm_translations`: Verify `assets/share/GCompris/gcompris_qt_vi.qm` present inside APK.
   - `test_t1_f6_apk_contains_voices_vi_rcc`: Verify `assets/share/GCompris/rcc/voices-vi.rcc` present inside APK.
   - `test_t1_f6_apk_contains_all_preschool_rccs`: Verify `core.rcc`, `wordsgame.rcc`, `click_on_letter.rcc`, `lang.rcc` present.
7. **F7: 4-Byte Zip Alignment (`zipalign`)**
   - `test_t1_f7_zipalign_tool_available`: Verify `zipalign.exe` is executable in build tools.
   - `test_t1_f7_zipalign_check_4byte`: Verify `zipalign -c -v 4 GCompris-TiengViet-FullVoice.apk` returns exit code 0.
   - `test_t1_f7_uncompressed_so_alignment`: Verify `.so` native libraries start on 4096-byte page boundaries.
   - `test_t1_f7_asset_alignment`: Verify uncompressed assets inside APK start at 4-byte boundaries.
   - `test_t1_f7_no_misaligned_entries`: Verify 0 misaligned files reported in `zipalign -c`.
8. **F8: APK Signing & ADB Device Deployment**
   - `test_t1_f8_apksigner_tool_available`: Verify `apksigner.bat` is available in build tools.
   - `test_t1_f8_apksigner_verify_v2`: Verify APK signature includes valid Android v2 Scheme signature.
   - `test_t1_f8_apksigner_verify_v3`: Verify APK signature includes valid Android v3 Scheme signature.
   - `test_t1_f8_adb_tool_available`: Verify `adb.exe` executable and responsive.
   - `test_t1_f8_device_push_target_path`: Verify target path `/sdcard/Download/TuDuyTreEm/` exists and APK successfully pushed.

---

### Tier 2: Boundary & Corner Cases (≥5 per feature = 40 tests)
1. **F1: UI Translation Boundaries**
   - `test_t2_f1_diacritics_unicode_nfc`: Verify all Vietnamese text uses standard Unicode NFC normalization.
   - `test_t2_f1_diacritics_tone_marks`: Verify vowels with complex tone marks (`ả, ã, ạ, ắ, ặ, ẳ, ẵ, ế, ề, ể, ễ, ệ, ổ, ỗ, ộ, ử, ữ, ự`).
   - `test_t2_f1_empty_string_handling`: Verify translation catalog does not crash or corrupt on empty context strings.
   - `test_t2_f1_format_specifiers_preserved`: Verify `%1`, `%2`, `%n`, `%s` printf-style placeholders preserved exactly.
   - `test_t2_f1_extremely_long_string_overflow`: Verify long activity descriptions (>500 chars) parse cleanly without buffer truncation.
2. **F2: Language Menu Boundaries**
   - `test_t2_f2_case_sensitive_locale_code`: Verify exact casing `vi_VN.UTF-8` (not `vi_vn` or lowercase UTF).
   - `test_t2_f2_qml_syntax_bracket_balance`: Verify balanced curly braces and array brackets in patched `LanguageList.qml`.
   - `test_t2_f2_no_duplicate_vi_entries`: Verify exactly one Vietnamese entry in language selection list.
   - `test_t2_f2_fallback_locale_on_invalid`: Verify graceful fallback to English `en_US` if locale code unparseable.
   - `test_t2_f2_rcc_tree_offset_boundaries`: Verify RCC directory and name hash table offsets do not exceed payload size.
3. **F3: Dataset Schema Boundaries**
   - `test_t2_f3_wordsgame_utf8_bom_free`: Verify `default-vi.json` has no UTF-8 BOM (`\xef\xbb\xbf`).
   - `test_t2_f3_preschool_word_length_range`: Verify words in level 1 have 2-4 letters (e.g. `ba`, `mẹ`, `bé`, `cá`, `gà`).
   - `test_t2_f3_click_on_letter_all_29_alphabet`: Verify all 29 Vietnamese letters (including `ă, â, đ, ê, ô, ơ, ư`) present.
   - `test_t2_f3_special_characters_handling`: Verify no invalid control characters (`\x00` - `\x1f`) in dataset strings.
   - `test_t2_f3_empty_level_rejection`: Verify each level contains at least 5 words/letters; no empty level arrays.
4. **F4: Voice Audio Audio Conformity Boundaries**
   - `test_t2_f4_no_zero_byte_ogg_files`: Verify no generated `.ogg` file has zero length or corrupted header.
   - `test_t2_f4_min_audio_duration`: Verify all voice prompts have duration > 0.25 seconds.
   - `test_t2_f4_max_audio_duration_cap`: Verify single letter/word prompts do not exceed 5.0 seconds.
   - `test_t2_f4_vorbis_bitrate_conformity`: Verify nominal bitrate is within acceptable bounds (64 kbps to 128 kbps).
   - `test_t2_f4_silence_detection_trimming`: Verify audio does not consist of pure digital silence (RMS energy > threshold).
5. **F5: Offline Voice RCC Mounting Boundaries**
   - `test_t2_f5_missing_voice_fallback_graceful`: Verify missing voice item returns silence rather than crashing GCompris.
   - `test_t2_f5_duplicate_voice_id_integrity`: Verify no duplicate filenames or virtual path collisions in `voices-vi.rcc`.
   - `test_t2_f5_rcc_payload_alignment`: Verify chunk payloads in `voices-vi.rcc` align on 4-byte boundaries.
   - `test_t2_f5_max_rcc_file_size_sanity`: Verify `voices-vi.rcc` size is between 2 MB and 50 MB (sane audio archive).
   - `test_t2_f5_qml_signal_slot_safety`: Verify `DownloadManager.registerResource()` invocation wraps in safe condition check.
6. **F6: APK File Injection Boundaries**
   - `test_t2_f6_no_leftover_original_signatures`: Verify `META-INF/*.SF`, `META-INF/*.RSA` from original APK stripped.
   - `test_t2_f6_clean_directory_traversal`: Verify no zip slip or path traversal entries (`../`) inside repackaged APK.
   - `test_t2_f6_android_manifest_unmodified`: Verify `AndroidManifest.xml` remains intact with package `org.kde.gcompris`.
   - `test_t2_f6_compression_method_stored`: Verify `.so` and `.rcc` files stored with method 0 (STORED) if required for mmap.
   - `test_t2_f6_duplicate_zip_entries_absent`: Verify zero duplicate entry names in Central Directory.
7. **F7: Zip Alignment Boundaries**
   - `test_t2_f7_odd_file_sizes_padded`: Verify files with odd byte lengths correctly padded with null bytes.
   - `test_t2_f7_central_directory_end_record`: Verify EOCD record is clean and points to valid Central Directory offset.
   - `test_t2_f7_zip64_not_triggered`: Verify entry count and archive size do not require Zip64 extensions (< 2 GB, < 65535 entries).
   - `test_t2_f7_extra_field_alignment_padding`: Verify local file header extra fields pad data offset to 4 bytes.
   - `test_t2_f7_realign_idempotence`: Verify running `zipalign` on an already aligned APK produces no changes.
8. **F8: Signing & Deployment Boundaries**
   - `test_t2_f8_keystore_validity_dates`: Verify keystore certificate validity extends at least 25 years into future.
   - `test_t2_f8_rsa_key_length`: Verify RSA key size is >= 2048 bits (or EC >= 256 bits).
   - `test_t2_f8_apksigner_warnings_zero`: Verify zero fatal errors or signature block warnings during verification.
   - `test_t2_f8_adb_device_online_check`: Verify device `<device serial>` is authorized and not in `unauthorized` or `offline` state.
   - `test_t2_f8_destination_sdcard_space`: Verify target device `/sdcard/` has at least 500 MB free space.

---

### Tier 3: Cross-Feature Combinations (Pairwise = 8 tests)
- `test_t3_pair_lang_menu_and_offline_voice`: When "Tiếng Việt" (`vi_VN.UTF-8`) is activated in `LanguageList.qml`, verify `main.qml` mounts `voices-vi.rcc` and `ApplicationSettings.locale` resolves voice directory `/gcompris/data/voices-ogg/vi/`.
- `test_t3_pair_wordsgame_dataset_and_ui_strings`: Verify words from `default-vi.json` use characters defined in the Vietnamese alphabet catalog and match activity prompt strings.
- `test_t3_pair_click_on_letter_and_voice_prompts`: Verify every letter in `click_on_letter.rcc` levels has a matching phonetic audio file in `voices-vi.rcc` (`/gcompris/data/voices-ogg/vi/alphabet/<letter>.ogg`).
- `test_t3_pair_lang_content_and_intro_audio`: Verify picture vocabulary labels in `lang.rcc` have corresponding spoken audio prompts in `voices-vi.rcc`.
- `test_t3_pair_qm_catalog_and_rcc_qml_strings`: Verify QML string keys (`qsTr(...)`) in `core.rcc` match message entries in `gcompris_qt_vi.qm`.
- `test_t3_pair_zip_alignment_and_v2_v3_signatures`: Verify APK is signed AFTER alignment so that Android v2/v3 Merkle tree block hashes match the exact file byte offsets.
- `test_t3_pair_apk_assets_and_manifest_application`: Verify injected assets are accessible under standard Android asset path `assets/share/GCompris/` declared in application package.
- `test_t3_pair_signing_and_adb_device_verification`: Verify signed APK deployed to POCO X3 NFC passes SHA-256 integrity match against local file on disk.

---

### Tier 4: Real-World Application Scenarios (Preschool User Journey = 5 scenarios)
1. **Scenario 1: Cold Boot & Language Selection (`test_t4_scen1_boot_and_select_vietnamese`)**
   - Child launches GCompris -> opens Settings -> scrolls to Language -> taps "Tiếng Việt".
   - Verification: UI immediately updates to Vietnamese, activity titles display in Vietnamese, `core.rcc` triggers voice resource loading.
2. **Scenario 2: Falling Letters Activity (`test_t4_scen2_play_gletters`)**
   - Child starts `gletters` activity.
   - Verification: Letters fall with Vietnamese alphabet characters (`A, Ă, Â, B, C, D, Đ, E, Ê...`), typing or clicking triggers natural audio reward sounds.
3. **Scenario 3: Falling Words Preschool Activity (`test_t4_scen3_play_wordsgame`)**
   - Child starts `wordsgame` activity at Level 1.
   - Verification: Words presented are simple Vietnamese words (`ba, mẹ, bé, cá, gà`), instructions are in natural Southern Vietnamese, no missing character boxes (tofu / ).
4. **Scenario 4: Letter Listening & Identification (`test_t4_scen4_play_click_on_letter`)**
   - Child starts `click_on_letter` activity.
   - Verification: Prompt requests "Hãy bấm vào chữ [chữ cái]", HoaiMy Southern teacher voice plays clearly offline, child selects target letter, voice prompt acknowledges correct answer.
5. **Scenario 5: End-to-End Package Delivery & Device Validation (`test_t4_scen5_full_device_package_readiness`)**
   - Verifies complete delivery chain: signed APK file is present on target device `/sdcard/Download/TuDuyTreEm/GCompris-TiengViet-FullVoice.apk`, file size > 50MB, package manager can parse package metadata, and device is ready for child usage.

---

## Test Runner Architecture & Execution
- **Location**: `tests/run_e2e_tests.py`
- **Interpreter**: Python 3.13 (`C:\Users\ADMIN\AppData\Local\Programs\Python\Python313\python.exe`)
- **Invocation**:
  ```powershell
  & "C:\Users\ADMIN\AppData\Local\Programs\Python\Python313\python.exe" tests\run_e2e_tests.py
  ```
- **Exit Semantics**:
  * `0`: All tests passed (100% pass rate across all tiers).
  * `1`: Test assertion failure or missing requirement.
  * `2`: Environment or configuration error (missing tools, bad paths).
- **Execution Output**:
  * Per-tier summary table with test counts, passed, failed, skipped.
  * Detailed failure diagnostics with file paths, expected vs actual values.
  * Final verdict: `PASSED` or `FAILED`.
