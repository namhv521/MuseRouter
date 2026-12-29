# Hướng dẫn cho agent trong MuseRouter

Repo đích là [namhv521/MuseRouter](https://github.com/namhv521/MuseRouter). Kiểm tra URL trước khi push để không gửi thay đổi sang repo nguồn.

## Quy trình bắt buộc cho mọi nhiệm vụ

Áp dụng cho cả agent chính và agent phụ. Điều chỉnh độ chi tiết theo độ khó của công việc.

### 1. Nghiên cứu và phân tích trước khi làm

- Kiểm tra plugin, skill và hướng dẫn áp dụng. Xác định mục tiêu, phạm vi, ràng buộc và tiêu chí nghiệm thu. Đọc mã nguồn, tài liệu và kiểm thử liên quan. Với lỗi, cố gắng tái hiện trước khi sửa.
- Trong Git, kiểm tra trạng thái, nhánh, remote và nhánh đích. Bảo toàn thay đổi chưa commit của người dùng.

### 2. Chia thành các subtask

- Trước khi triển khai, đưa ra checklist ngắn theo thứ tự phụ thuộc. Mỗi subtask nêu kết quả cần đạt, phạm vi, phụ thuộc và cách kiểm tra. Việc nhỏ có thể chỉ cần một subtask.
- Chia theo kết quả có thể kiểm tra và review độc lập. Gộp kiểm thử và tài liệu liên quan vào cùng subtask. Cập nhật checklist khi phạm vi thay đổi.

### 3. Mỗi subtask có thay đổi trong repo GitHub phải có PR riêng

1. Xác minh đúng repo GitHub của người dùng, fetch nhánh đích và tạo nhánh riêng cho subtask. Nếu phụ thuộc vào PR chưa merge, tạo nhánh từ nhánh phụ thuộc, mở PR vào nhánh đó và ghi rõ thứ tự merge.
2. Triển khai đúng phạm vi, chạy kiểm thử liên quan và đối chiếu tiêu chí nghiệm thu. Xem lại diff, chỉ stage phần thuộc subtask. Không đưa bí mật, khóa API, cookie, dữ liệu cá nhân hoặc cấu hình riêng của máy vào Git.
3. Kiểm tra `git diff --cached` và `git diff --cached --check`. Commit với thông điệp rõ ràng, push nhánh lên GitHub và mở một PR riêng ngay khi subtask đạt yêu cầu. Không đợi hoàn thành tất cả rồi gộp thành một PR.
4. Trong PR, nêu mục tiêu, thay đổi, cách kiểm tra, kết quả, hạn chế và phụ thuộc. Xác minh SHA trên GitHub trùng commit local, PR đã mở đúng repo, nhánh nguồn và nhánh đích. Kiểm tra CI. Nếu cần sửa, cập nhật chính nhánh và PR đó.
5. Chỉ đánh dấu hoàn tất khi đã kiểm tra kết quả, commit, push và xác minh PR. Nếu bị chặn, giữ lại công việc, ghi rõ bước còn thiếu và tiếp tục các việc độc lập. Không tự merge, force-push hoặc push trực tiếp lên nhánh đích khi người dùng chưa yêu cầu.

Với yêu cầu chỉ đọc, tư vấn hoặc công việc ngoài repo, báo kết quả kiểm tra thực tế. Không tạo commit rỗng, PR giả hoặc tự công khai tệp ngoài repo.

### 4. Multi-agent cho nhiệm vụ khó

- Có thể chia việc cho nhiều agent nếu các phần độc lập và chạy song song giúp tiết kiệm thời gian hoặc nâng chất lượng. Làm tuần tự với các phần phụ thuộc.
- Giao rõ phạm vi tệp, đầu ra, tiêu chí nghiệm thu và cách kiểm tra cho từng agent. Dùng nhánh và worktree riêng khi chỉnh sửa song song. Tránh sửa chồng chéo.
- Mỗi subtask có một người chịu trách nhiệm commit, push và mở PR. Agent chính rà soát diff, xử lý phụ thuộc, kiểm thử tích hợp và xác minh từng PR.

### 5. Báo cáo

Báo ngắn gọn theo từng subtask, gồm kết quả kiểm tra, commit, link PR, trạng thái CI và phần còn vướng. Phân biệt PR đã mở với PR đã merge, CI đang chạy với CI đã đạt.
