# Plan Phase 2.3: thêm chặng đua, đo lại mô hình

Spec: [2026-12-27-them-chang-dua-do-lai-mo-hinh.md](../specs/2026-12-27-them-chang-dua-do-lai-mo-hinh.md), người dùng duyệt 2026-12-27. Alex viết plan 2026-12-27, **người dùng duyệt 2026-12-27**. Spec là nguồn đúng; plan chỉ nói thứ tự.

| Bước | Ai | Việc | Xong khi |
|---|---|---|---|
| 1 | Cody | Lưu SHA-256 của 3 file trong `data/ml/v2/` vào thư mục tạm. Thêm 7 chặng vào `configs/events.yaml`, tải bằng `ingest.py <7 khóa> --skip-existing` | Mỗi chặng có dữ liệu, hoặc có lỗi được ghi lại sau khi đã chạy lại |
| 2 | Cody | Viết test trước, rồi `scripts/check_events.py` theo luật loại ở mục 3.3 | Mỗi ngưỡng có một test loại; script không tính sai số nào |
| 3 | Cody | Viết test trước, rồi sửa `src/apex/ml/model.py` và `scripts/evaluate_model.py`: chốt `hgb`, chỉ kết luận trên chặng phán quyết, 2 số phụ, tên file mới, khóa `*final_test*.json`, báo lỗi khi không có fold phán quyết | Tiêu chí 7, 8, 9, 10 đạt trên **dữ liệu giả**; toàn bộ test và ruff đạt |
| 4 | Cody | Chạy `check_events.py` cho 7 chặng, ghi bảng đạt/loại vào `docs/benchmark.md` | Bảng đủ 7 chặng, có lý do nếu loại |
| **Dừng A** | Remy | Tính lại bảng độc lập; review code bước 2 và 3 | Remy xác nhận cả hai. **Trước lúc này không ai chạy mô hình trên dữ liệu thật** |
| 5 | Cody | `ml_dataset.yaml` lên `v3` với các chặng đạt, tạo v3, so với v2 | Tiêu chí 3, 4 đạt |
| 6 | Cody | Chạy `evaluate_model.py` 2 lần, rồi chạy lại toàn bộ test và ruff | Tiêu chí 1, 2, 5, 6 đạt |
| 7 | Remy | Kiểm kết quả bằng code riêng; review phần còn lại | Ra cùng số |
| 8 | Benji | Viết kết quả 2.3 vào `docs/benchmark.md`: từng chặng, k/12, 2 số phụ, so với 2.2 | Số khớp JSON; thua thì ghi thua |
| 9 | Doku | Cập nhật các tài liệu ở mục 9 của spec | Phần 2.2 còn nguyên, link không hỏng |
| **Dừng B** | Người dùng | Đọc kết quả, quyết commit, rồi quyết có chấm Spa 2025 không | Đủ 6 điều kiện ở mục 8 của spec; người dùng tự chạy lệnh |

Bước 2 và 3 làm được ngay trong lúc bước 1 đang tải. Khi chạy test thì chia unit và integration song song.

## Dừng và báo Alex, không tự xử lý

- Dưới 4 chặng phán quyết đạt kiểm.
- Phải sửa `dataset.py`, `build.py` hoặc `normalize.py` thì mới chạy được.
- Dòng của 4 chặng cũ trong v3 khác v2, hoặc file v2 bị đổi.
- Số dòng hay số mốc ở Spa 2024, Imola 2025 không khớp tiêu chí 5.
- `huber` vẫn không hội tụ ở `max_iter=10000`, hoặc có cột trống hết trong train.

## Luật chung

- Không agent nào chạy `--run-final-test` trên dữ liệu thật, hay tính điểm mô hình trên `wec_2025_spa_race`.
- Đã thấy số của mô hình thì không đổi danh sách chặng, luật, đặc trưng hay mô hình.
- Không commit, không push khi người dùng chưa bảo. Không thêm thư viện.
