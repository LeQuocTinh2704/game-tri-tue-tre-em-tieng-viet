# GCompris Tiếng Việt (v26.2 Qt 6 Android) — Bản Việt Hóa & Giọng Đọc Cô Giáo Miền Nam Cho Bé 4 Tuổi

Kho mã nguồn và bộ công cụ đóng gói bản Việt hóa toàn diện cho bộ trò chơi giáo dục tư duy **GCompris** (`v26.2`, kiến trúc `arm64-v8a`), thiết kế riêng cho **bé 4 tuổi** với **giọng đọc cô giáo miền Nam** (`vi-VN-HoaiMyNeural`) hoạt động **100% ngoại tuyến (Offline)**.

## Điểm nổi bật

1. **Việt hóa 100% giao diện & hướng dẫn (3.753 chuỗi)**:
   - Biên dịch nhị phân chuẩn Qt 6 (`.qm` với bảng băm ELF phân vùng `0x42` và luồng thông điệp UTF-16BE `0x69`): `assets/share/GCompris/gcompris_qt_vi.qm` & `gcompris_qt_vi_VN.qm`.
   - Ngôn ngữ tự nhiên, ấm áp, dễ hiểu cho bé mầm non 4 tuổi; kích hoạt trực tiếp mục **Tiếng Việt (`vi_VN.UTF-8`)** trong trình đơn cài đặt (`LanguageList.qml` trong `core.rcc`).
2. **Bộ dữ liệu chữ cái & từ vựng tiếng Việt mầm non**:
   - `click_on_letter.rcc` (`levels-vi.json`): Đầy đủ 29 chữ cái tiếng Việt chia theo bậc nhận diện từ nguyên âm đến phụ âm ghép.
   - `wordsgame.rcc` (`default-vi.json`): 5 cấp độ từ vựng tiếng Việt gần gũi với trẻ 4 tuổi (`ba`, `mẹ`, `bé`, `cá`, `gà`...).
   - `lang.rcc` (`content-vi.json`): 1.090 mục từ vựng hình ảnh tiếng Việt chuẩn NFC.
3. **Gói giọng đọc cô giáo miền Nam ngoại tuyến (`271` tệp `.ogg` trong `voices-vi.rcc` & `core.rcc`)**:
   - Tổng hợp tuần tự bằng `vi-VN-HoaiMyNeural` (`CONCURRENCY_LIMIT = 1`), chuẩn hóa âm thanh `44.1 kHz Mono Ogg Vorbis` (`flags=0x0000` không nén thứ cấp để phát tức thì trên di động).
   - Đầy đủ **271 tệp âm thanh**: `54` chữ cái & số (`alphabet/`, gồm 29 chữ cái tiếng Việt, 4 chữ ASCII dự phòng `f/j/w/z` và số `0–20`), `11` màu sắc (`colors/`), `12` lời chào & thông báo chung (`misc/`), `134` từ vựng/hình khối (`words/`) và **60 lời hướng dẫn đầu trò chơi (`intro/*.ogg`)**.
   - Gắn kết ngoại tuyến 3 lớp (`core.rcc`, `assets/data3/voices-ogg/`, và `DownloadManager.registerResource("rcc/voices-vi.rcc")` trong `main.qml`), đảm bảo 0 tải mạng ngoài.

## Cấu trúc thư mục & tài liệu

- `tools/merge_and_verify_translations.py`: Hợp nhất 19 phân mảnh dịch thuật (`build/translations/shards/`), chuẩn hóa NFC, kiểm định placeholder `%1`/`%2`/`%n` và biên dịch `.qm`.
- `tools/qm_compiler.py`: Trình biên dịch nhị phân Qt `.qm` thuần Python kèm kiểm thử tìm kiếm nhị phân 100% mục từ (`3.753/3.753`).
- `tools/generate_content_vi_data.py` & `tools/build_datasets.py`: Xây dựng dữ liệu tiếng Việt chuẩn NFC (`lang`, `wordsgame`, `click_on_letter` 5 cấp độ `<= 15` chữ/chuyến tàu) và cập nhật `lang.rcc`, `wordsgame.rcc`, `click_on_letter.rcc`.
- `tools/rcc_packer.py`: Trình đóng gói và xác thực định dạng nhị phân Qt 6 RCC v2 (`qres`).
- `tools/tts_generator.py` & `tools/generate_intro_voices.py`: Công cụ tổng hợp 271 tệp giọng đọc miền Nam (`--validate-only` kiểm định `271/271`; dùng `--no-pack` cho `generate_intro_voices.py` trước bước đóng gói thống nhất).
- `tools/pack_offline_voices_and_rccs.py`: Đóng gói `voices-vi.rcc`, tạo `assets/data3/voices-ogg/Contents`, nhúng 271 `.ogg` + bản vá QML vào `core.rcc`, và vá `menu.rcc` / `click_on_letter.rcc`.
- `tools/build_apk.py`: Công cụ lắp ráp APK luồng tuần tự tiết kiệm bộ nhớ (`< 150 MB RAM`), căn chỉnh trang 4KB (`zipalign -p -f 4`) và ký số v1/v2/v3 (`apksigner`).
- `tests/verify_m1_deliverables.py` & `tests/test_m2_voice_audio.py`: Bộ kiểm định tính toàn vẹn chuỗi `.qm`, bộ dữ liệu M1, 271 tệp `.ogg` và `voices-vi.rcc`/`core.rcc`.
- `tests/run_e2e_tests.py`: Bộ kiểm thử tự động E2E 4 tầng (93 bài kiểm thử; `--strict-apk` kiểm định ngoại tuyến đầy đủ APK/RCC/QM/`data3`, `--strict` yêu cầu thêm thiết bị ADB `d233b37a` đang kết nối).
- `docs/LOCALIZATION_PLAYBOOK.md`: Sổ tay quy trình kỹ thuật Việt hóa, tinh chỉnh Edge-TTS miền Nam và đóng gói APK RAM thấp.
- `docs/OPEN_SOURCE_KIDS_GAMES_REPORT.md`: Báo cáo khảo sát và lựa chọn 1–2 trò chơi giáo dục mã nguồn mở tiếp theo cho bé 4 tuổi.

## Cách đóng gói lại & kiểm thử APK (chạy tuần tự)

```powershell
python tools/merge_and_verify_translations.py
python tools/build_datasets.py
python tools/tts_generator.py
python tools/generate_intro_voices.py --no-pack
python tools/pack_offline_voices_and_rccs.py
python tools/build_apk.py
python tests/verify_m1_deliverables.py
python tests/test_m2_voice_audio.py
python tests/run_e2e_tests.py --strict-apk --no-color
```

> **Lưu ý kiểm thử ADB**: Cờ `--strict-apk` kiểm định toàn diện gói `dist/GCompris-TiengViet-FullVoice.apk`, `.rcc`, `.qm` và `data3` ngoại tuyến (`93/93` bài kiểm thử, cho phép `STG_OK` khi không cắm điện thoại). Chỉ dùng `--strict` khi thiết bị ADB `d233b37a` đang kết nối trực tiếp.
