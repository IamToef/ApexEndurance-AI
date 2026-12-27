# Plan Phase 2.2: mô hình dự đoán thời gian vòng

Spec: [2026-12-27-mo-hinh-du-doan-vong.md](../specs/2026-12-27-mo-hinh-du-doan-vong.md). Addie viết và duyệt thay người dùng, 2026-12-27. Spec là nguồn đúng; plan chỉ nói thứ tự.

| Bước | Việc | Xong khi |
|---|---|---|
| 1 | Test đổi tên cột trong `tests/integration/test_ml_pipeline.py` (phải fail trước), rồi sửa `verify_existing` trong `build.py` | Test đạt, 4 trường hợp hỏng cũ vẫn đạt |
| 2 | `uv add scikit-learn`, chạy `build_ml_dataset.py --overwrite` | `content_sha256` giữ nguyên `38fa721a…` |
| 3 | `src/apex/ml/model.py` và `tests/unit/test_ml_model.py`: đọc dữ liệu có khóa test, đầu vào, mốc, 2 ứng viên, đo, luật chọn, kết luận. Test viết trước | Tiêu chí 6, 7, 8 đạt trên dữ liệu giả |
| 4 | `scripts/evaluate_model.py` | Số 2 mốc khớp bảng mục 7, 2 lần chạy ra JSON giống từng byte |
| 5 | Chạy toàn bộ test (chia unit và integration song song) và ruff | Đạt hết |

Sau đó: Remy review code -> Benji đo và viết `docs/benchmark.md` -> Doku cập nhật tài liệu.

Dừng và báo Addie, không tự xử lý, nếu: `content_sha256` đổi; Huber không hội tụ trên dữ liệu thật; số mốc không khớp bảng.

Không ai chạy `--run-final-test` trên dữ liệu thật. Không commit.
