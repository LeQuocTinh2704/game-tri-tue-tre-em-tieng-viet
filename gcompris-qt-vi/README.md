# GCompris Tiếng Việt (v26.2)

Bản GCompris dành cho Android ARM64 được Việt hóa và đóng gói tài nguyên để hoạt động ngoại tuyến. Phần hướng dẫn tiếng Việt gồm 3.753 chuỗi dịch và 271 tệp OGG giọng đọc Trúc Ly, tạo bằng VieNeu-TTS (fp32).

## Nội dung

- **Giọng đọc:** chữ cái, số, màu sắc, từ vựng, lời chào và hướng dẫn hoạt động; âm thanh 44.1 kHz mono Ogg Vorbis. Danh sách và dấu kiểm nội dung nằm trong `build/audio/manifest.json`.
- **Dữ liệu:** các bộ chữ cái, từ vựng và ngôn ngữ được cập nhật trong `build/datasets/`.
- **Bản dịch:** tệp Qt `.qm` đã biên dịch trong `assets/share/GCompris/`; catalog và các shard nguồn trong `build/translations/`.
- **Công cụ:** `tools/` đóng gói RCC, biên dịch dữ liệu và build APK; `tests/` kiểm tra cấu trúc, nội dung, âm thanh và tính ngoại tuyến.

## Build và kiểm tra

Cần cung cấp APK ARM64 nền từ nguồn GCompris, bộ công cụ Android/JDK và keystore cục bộ. Đặt `GCOMPRIS_BASE_APK`, `ANDROID_SDK_MINI`, `ANDROID_KEYSTORE` và `ANDROID_KEYSTORE_PASS` theo [`../docs/BUILD_FROM_SOURCE.md`](../docs/BUILD_FROM_SOURCE.md), sau đó chạy trong thư mục này:

```powershell
python tools/build_datasets.py
python tools/pack_offline_voices_and_rccs.py
python tools/build_apk.py
python tests/run_e2e_tests.py --strict-apk --no-color
```

Bộ kiểm tra GCompris đã đạt **93/93**. Kiểm tra trên thiết bị ADB cần cấu hình thiết bị riêng; chu kỳ phát hành này không cài APK lên điện thoại.
