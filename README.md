# 4 trò chơi tư duy tiếng Việt cho trẻ mầm non

Bộ ứng dụng Android 64-bit dành cho trẻ nhỏ: giao diện và hướng dẫn tiếng Việt, chạy ngoại tuyến, không quảng cáo. APK phát hành đã ký số Android v1/v2/v3 và có `targetSdk` từ 33 trở lên.

## Tải bản phát hành v1.1.0

Tải từng APK tại [GitHub Releases v1.1.0](https://github.com/LeQuocTinh2704/game-tri-tue-tre-em-tieng-viet/releases/tag/v1.1.0). Kiểm tra tệp sau khi tải bằng [SHA256SUMS.txt](SHA256SUMS.txt).

| Ứng dụng | Dung lượng | APK |
|---|---:|---|
| GCompris Tiếng Việt (v26.2) | 103.7 MiB | [GCompris-TiengViet-FullVoice.apk](https://github.com/LeQuocTinh2704/game-tri-tue-tre-em-tieng-viet/releases/download/v1.1.0/GCompris-TiengViet-FullVoice.apk) |
| Feed The Monster (v1.8.0) | 23.8 MiB | [FeedTheMonster_v1.8.0_vi.apk](https://github.com/LeQuocTinh2704/game-tri-tue-tre-em-tieng-viet/releases/download/v1.1.0/FeedTheMonster_v1.8.0_vi.apk) |
| Tux Paint Tiếng Việt (v0.9.35) | 82.5 MiB | [TuxPaint_v0.9.35_vi.apk](https://github.com/LeQuocTinh2704/game-tri-tue-tre-em-tieng-viet/releases/download/v1.1.0/TuxPaint_v0.9.35_vi.apk) |
| Candy Memory Tiếng Việt (v1.7.0) | 2.7 MiB | [CandyMemory_v1.7.0_vi.apk](https://github.com/LeQuocTinh2704/game-tri-tue-tre-em-tieng-viet/releases/download/v1.1.0/CandyMemory_v1.7.0_vi.apk) |

Các APK hỗ trợ thiết bị Android ARM64. Yêu cầu phiên bản Android cụ thể tùy ứng dụng; Android 9 trở lên được khuyến nghị.

## Nội dung Việt hóa

- **GCompris:** giao diện Việt hóa với 3.753 chuỗi dịch; 271 tệp OGG giọng đọc tiếng Việt trong bộ tài nguyên ngoại tuyến; dữ liệu hoạt động được điều chỉnh cho trẻ nhỏ.
- **Tux Paint:** 9 công cụ vẽ chính; ẩn lối vào cấu hình; bỏ các nút và công cụ không cần cho trẻ như Mới, Mở, Lưu, In, Thoát và Văn bản. Có giọng đọc tiếng Việt cho công cụ, tùy chọn, màu sắc, hướng dẫn, 951 con dấu và 10 chữ số.
- **Candy Memory:** mặc định bắt đầu ở mức dễ, chơi tiếp sau khi thắng và tăng độ khó sau 3 ván thắng liên tiếp; có 13 câu hướng dẫn tiếng Việt theo tình huống.
- **Feed The Monster:** giữ nguyên APK và 103 bản ghi âm người thật đã có; các tài nguyên được đóng gói để chơi ngoại tuyến.

Các giọng mới trong Tux Paint, GCompris và Candy Memory được tổng hợp bằng VieNeu-TTS với giọng Trúc Ly (fp32). Feed The Monster không thay giọng.

## Cài đặt

1. Tải APK trên thiết bị Android từ trang [Releases](https://github.com/LeQuocTinh2704/game-tri-tue-tre-em-tieng-viet/releases/tag/v1.1.0).
2. Mở tệp APK và cho phép cài ứng dụng từ trình duyệt hoặc trình quản lý tệp nếu Android hỏi.
3. Mở ứng dụng. Có thể tắt Wi-Fi sau khi cài; ngôn ngữ và âm thanh cần thiết đã nằm trong APK.

## Kiểm tra

- E2E trên máy phát triển: **64 đạt, 0 lỗi**; 9 bước ADB/thiết bị được bỏ qua theo lựa chọn không cài ứng dụng lên điện thoại.
- Bộ tự kiểm tra E2E: **25/25 đạt**.
- GCompris: **93/93 đạt**; Candy Memory JVM: **6/6 đạt**.
- Kiểm tra APK xác nhận kiến trúc ARM64, chữ ký v1/v2/v3, `targetSdk` phù hợp, tài nguyên âm thanh hợp lệ và không có quyền quảng cáo/telemetry bị cấm.

Báo cáo và bộ kiểm tra nằm trong [`docs/`](docs/), [`e2e_tests/`](e2e_tests/) và thư mục từng dự án.

## Mã nguồn

- [GCompris Tiếng Việt](gcompris-qt-vi/)
- [Tux Paint Tiếng Việt](tux-paint-vi/)
- [Candy Memory](candy-memory-vi/)
- [Feed The Monster](feed-the-monster-vi/)

Các bước cấu hình môi trường build nằm trong [`docs/BUILD_FROM_SOURCE.md`](docs/BUILD_FROM_SOURCE.md). Không lưu APK phát hành, keystore hoặc mật khẩu ký trong Git; APK chỉ được đính kèm tại GitHub Release.

## Giấy phép và ghi công

Dự án giữ thông báo giấy phép của các dự án nguồn mở gốc. Xem [`LICENSE_NOTICE.md`](LICENSE_NOTICE.md) và tệp giấy phép trong từng thư mục dự án.
