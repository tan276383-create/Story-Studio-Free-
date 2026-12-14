# Story Studio Free — Android / Codespaces

Bản triển khai riêng cho tài khoản này. Không sửa VideoAgents và không thay đổi repository gốc `konlu/story-studio`.

## Mục tiêu
- Chạy môi trường trên GitHub Codespaces bằng trình duyệt Android.
- Giữ Story Studio gốc trong thư mục riêng `.agents/skills/story-studio`.
- Ưu tiên không cần API trả phí: viết kịch bản và tạo storyboard/prompt trước; dùng giọng đọc tự cung cấp hoặc TTS cục bộ; dựng video MP4 bằng FFmpeg thay cho Jianying desktop.
- Dịch vụ sinh ảnh/video trực tuyến có thể có hạn mức miễn phí nhưng không có cam kết lượt dùng vĩnh viễn. Không tự gọi dịch vụ tính phí.

## Khởi động
1. Mở repository này trên GitHub.
2. Chọn **Code → Codespaces → Create codespace on main**.
3. Chờ môi trường cài dependencies và tải Story Studio gốc.
4. Mở Terminal và chạy:
   ```bash
   bash scripts/check.sh
   ```
5. Đọc `.agents/skills/story-studio/SKILL.md` để dùng các quy trình viết và phân cảnh. Lưu ý đây là Agent Skill, không phải web app có giao diện chat tích hợp.

## Giới hạn đã biết
- Codespaces có quota miễn phí giới hạn; dừng Codespace khi không dùng.
- Không thể đảm bảo Antigravity/Gemini CLI hoặc bất kỳ Agent nào có quyền miễn phí vô hạn. Cần đăng nhập riêng và tuân thủ hạn mức nhà cung cấp.
- Story Studio gốc thiết kế chủ yếu cho tiếng Trung, nội dung lịch sử/nhân vật, Doubao TTS và Jianying Pro. Bản này không tuyên bố các tích hợp đó miễn phí.
- Coli có thể cần model tải thêm và tài nguyên CPU/RAM. Kiểm tra trước khi dùng.
- Tạo ảnh/video AI chất lượng cao không có giải pháp miễn phí không giới hạn đáng tin cậy. Trước mắt có thể xuất video từ ảnh tĩnh, lời đọc, phụ đề và hiệu ứng chuyển động bằng FFmpeg.
- Mã nguồn upstream dùng giấy phép CC BY-NC-SA 4.0 theo LICENSE của tác giả. Không dùng bản phái sinh cho mục đích thương mại nếu chưa có quyền phù hợp; xác minh giấy phép trước khi phát hành thương mại.

## Cấu trúc
- `.devcontainer/`: cấu hình Codespaces.
- `scripts/install.sh`: tải skill upstream vào workspace riêng.
- `scripts/check.sh`: kiểm tra runtime và công cụ.
- `FREE_STACK.md`: kế hoạch thay thế các dịch vụ trả phí.

Nguồn: https://github.com/konlu/story-studio

## Auto Production — video lịch sử tiếng Việt

Chạy chế độ mặc định để tự tìm chủ đề mới trên Wikipedia tiếng Việt, lấy phần giới thiệu nguồn, viết kịch bản tiếng Việt và tạo storyboard/prompt:

```bash
bash scripts/auto-production.sh
```

Chạy ngoại tuyến chỉ tạo bản nháp từ catalog đã cài; bản nháp không có nguồn truy xuất sẽ được đánh dấu **CHƯA KIỂM CHỨNG**, không được xem là kịch bản lịch sử hoàn chỉnh:

```bash
bash scripts/auto-production.sh --offline
```

Mặc định hệ thống dựng MP4 dọc 9:16 bằng FFmpeg sau khi hoàn tất ảnh minh họa AI. Khi có Gemini API, quy trình bắt buộc là:

1. Gửi toàn bộ kịch bản, phân cảnh và nguồn tham khảo cho Gemini để rà soát nội dung, ghi rõ dữ kiện đã xác nhận và điểm còn nghi vấn.
2. Tạo `visual_bible.json` và `VISUAL_BIBLE.md`: phong cách hình ảnh thống nhất, bảng màu, ánh sáng, thiết kế nhân vật, bối cảnh và hành động từng cảnh.
3. Sinh ảnh tham chiếu nhân vật và bối cảnh vào `assets/references/` trước.
4. Đính kèm các ảnh tham chiếu đó khi sinh ảnh riêng cho từng cảnh vào `assets/scenes/`, giữ nhất quán khuôn mặt, trang phục, đạo cụ và mỹ thuật.
5. Chỉ khi đủ ảnh cho toàn bộ cảnh mới chuyển sang dựng MP4. Nếu API lỗi hoặc hết quota, quy trình dừng và giữ lại các ảnh đã hoàn tất; chạy lại sau để tiếp tục. Không thay ảnh Gemini bằng ảnh stock hoặc thẻ chữ.

Cấu hình Gemini bằng Codespaces Secret `GEMINI_API_KEY` (không ghi key vào Git hoặc gửi trong chat). Mặc định model đọc/kiểm chứng kịch bản là `gemini-3.5-flash-lite` (thay cho `gemini-2.5-flash` đã ngừng hỗ trợ cho project mới). Model tạo ảnh vẫn giữ cấu hình riêng `gemini-3.1-flash-lite-image`. Có thể chọn `GEMINI_TEXT_MODEL` và `GEMINI_IMAGE_MODEL` qua biến môi trường. Pipeline dùng đúng key và model bạn cấu hình trong Google AI Studio; không tự chuyển sang nhà cung cấp/model trả phí khác. Khi Gemini trả về lỗi quota hoặc giới hạn tốc độ, pipeline dừng an toàn, giữ ảnh đã tạo và có thể chạy lại để tiếp tục khi quota được cấp lại. Chi phí/quota thực tế do Google áp dụng cho project gắn với API key.

Các ảnh tham chiếu và ảnh cảnh được lưu riêng trong dự án; `IMAGE_CREDITS.md` ghi nguồn tạo ảnh. Không cấu hình Gemini thì pipeline sẽ báo thiếu cấu hình và dừng, không quay lại Wikimedia/Openverse.

Giọng đọc mặc định dùng Edge TTS tiếng Việt (Nam Minh), có thể đổi sang Hoài Mỹ bằng `--voice vi-VN-HoaiMyNeural`. Đây là dịch vụ tổng hợp giọng trực tuyến của Microsoft thông qua thư viện Edge TTS: không cần API key và không tích hợp thanh toán trong mã nguồn, nhưng cần internet và không thể cam kết dịch vụ miễn phí/không giới hạn vĩnh viễn. Nếu dịch vụ lỗi, pipeline vẫn dựng video không tiếng và báo trong `render.json`. Dùng `--no-voice` để chủ động tắt giọng đọc. Khi có audio, thời lượng các cảnh và SRT được co giãn theo thời lượng giọng đọc, MP4 được ghép tiếng.
 
Không gọi API trả phí và không tự bật thanh toán. Kết quả nằm trong `projects/auto-production/<ngày>-<topic>/`, gồm kịch bản, storyboard, SRT, prompt ảnh, nguồn và trạng thái kiểm chứng. Wikipedia chỉ là điểm khởi đầu; trước khi đăng cần đối chiếu thêm tài liệu đáng tin cậy độc lập.
