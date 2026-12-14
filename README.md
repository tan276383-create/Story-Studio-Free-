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

## Chế độ Auto Production

Chế độ mới chạy hoàn toàn nội bộ hoặc bằng các nguồn miễn phí công khai:

```bash
bash scripts/auto-production.sh --offline
bash scripts/auto-production.sh --render
```

- `--offline`: không truy cập Wikipedia để kiểm tra; vẫn chọn và viết từ kho tư liệu/metadata hiện có.
- `--render`: tạo MP4 9:16 bằng FFmpeg từ thẻ chữ cục bộ. Không tạo ảnh AI, giọng đọc hoặc video động từ dịch vụ trả phí.
- Kết quả lưu tại `projects/auto-production/<ngày>-<topic>/`, gồm `state.json`, kịch bản, storyboard, nguồn và ảnh thẻ.

Auto Production không tự gọi API trả phí, không lưu API Key và không giả định một công cụ miễn phí còn khả dụng. Các giai đoạn còn thiếu công cụ được ghi rõ trong `state.json` và `render.json`.
