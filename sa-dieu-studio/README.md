# Sa Điêu Studio — bản tích hợp Android

Mục tiêu: biến FunnyAnimationAssitant Community Edition thành lõi biên tập Sa Điêu, sau đó gắn runtime rigging OpenBone theo adapter. Đây là app web/PWA chạy trong Chrome Android; không phải APK native.

## Cài lõi ứng dụng

Trong Codespaces, mở terminal tại thư mục gốc repo rồi chạy:

```bash
bash sa-dieu-studio/install.sh
```

Script tải mã nguồn Apache-2.0 của FunnyAnimationAssitant vào `sa-dieu-studio/app`, thêm lớp responsive/PWA và cài dependencies. Không sửa nhánh main.

## Chạy

```bash
cd sa-dieu-studio/app
npm run dev -- --host 0.0.0.0
```

Mở tab **Ports**, đặt cổng 5173 thành **Public** nếu cần, rồi mở URL được Codespaces cấp trên điện thoại.

## Trạng thái trung thực

- Đã chọn FunnyAnimationAssitant làm lõi vì nó đã có project, scene, screenplay, asset stores, PixiJS animation và export.
- Lớp mobile/PWA ở đây là bước tích hợp đầu tiên, không phải cam kết mọi màn hình desktop đã tối ưu.
- OpenBone chưa được nhúng vào runtime của app. Việc này cần adapter và kiểm tra build tương thích.
- Chưa xác nhận build hoặc chạy thử trên Android trong phiên này.
- TTS cloud không được bật mặc định. Muốn có giọng đọc miễn phí, trước mắt dùng SpeechSynthesis của trình duyệt; chất lượng/giọng tùy Android.

## Nguồn và giấy phép

- FunnyAnimationAssitant Community Edition: https://github.com/wormsun/FunnyAnimationAssitant — Apache-2.0.
- OpenBone (dự kiến tích hợp runtime sau): https://github.com/UXCentury/open-bone — MIT.
- MyMotionStudio chỉ là nguồn tham khảo cho composition/export; không kéo toàn bộ editor vào để tránh trùng engine.

Kiểm tra LICENSE và NOTICE của từng nguồn, nhất là font, hình mẫu, âm thanh và asset; giấy phép code không tự cấp quyền cho mọi tài nguyên đi kèm.


CI build workflow: `.github/workflows/sa-dieu-studio-build.yml` sẽ kiểm tra type và production build sau mỗi cập nhật thư mục này.
