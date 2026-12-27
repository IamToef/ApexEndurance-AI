# Spec Phase 2.2: mô hình dự đoán thời gian vòng kế tiếp

Ngày 2026-12-27. Người viết: Spencer. Trạng thái: Remy đã review 2026-12-27, Addie duyệt thay người dùng 2026-12-27, đã code xong. Chỗ ghi **(đề xuất)** là do người viết tự chọn.

## 1. Mục tiêu

Lúc xe cán vạch xong vòng n-1, dự đoán `target_lap_time_s` của vòng n, **với điều kiện vòng n là vòng xanh bình thường**. Trả lời bằng số đo được: mô hình có thắng cách đoán đơn giản không. "Không thắng" là kết quả hợp lệ, ghi đúng như vậy.

Sản phẩm để người xem GitHub tự chạy lại được: 1 lệnh, 1 file số liệu.

## 2. Không làm

- Không thêm tab dashboard, không đưa lên mạng, không thêm chặng, không thêm database, không vẽ biểu đồ.
- Không dò siêu tham số, không ghép mô hình, không lưu file mô hình, không ghi dự đoán từng vòng ra đĩa **(đề xuất)**.
- **Không chạy chặng test `wec_2025_spa_race` trong đợt này.**
- Không thêm thư viện nào ngoài `scikit-learn` (khai trực tiếp trong `pyproject.toml`; các gói nó kéo theo như `scipy` đi theo lock).
- README do Doku viết sau khi Benji đo, không thuộc spec này.

## 3. Đầu vào

`data/ml/v2/`: `samples.parquet`, `manifest.json`, `splits.json`. `content_sha256` hiện tại: `38fa721ad5dd080ec8e367f067a410b0df85d24326312ad575c38e5dd2ae79d3`.

**Kiểm schema (finding #4)** **(đề xuất)**: so tên và thứ tự cột với `COLUMNS + ["split"]`, một dòng ở mỗi nơi:

- `verify_existing` trong `src/apex/ml/build.py`: so trên bảng nó đã đọc sẵn để tính hash, sai thì thêm 1 dòng vào `problems` (đóng finding #4 tại gốc);
- phần đọc dữ liệu của mô hình: sai là dừng, báo tên cột. Cũng dừng nếu `manifest["features"]` khác `FEATURE_COLUMNS`.

Không kiểm kiểu dữ liệu riêng: đã thử, `content_hash` đổi khi cột bị đổi kiểu số nguyên/số thực/chuỗi; chỉ đổi tên cột và bool thành 0/1 là hash không thấy.

Giới hạn: phần đọc của mô hình không phát hiện giá trị bị sửa. Muốn kiểm giá trị thì chạy `scripts/build_ml_dataset.py` (nó đã so hash). Mô hình không tự hash lại vì làm vậy phải đọc cả dòng test.

**Lưu ý khi thêm thư viện:** `pyproject.toml`, `uv.lock` và `build.py` nằm trong `SOURCE_FILES`, nên manifest của v2 sẽ lệch. Sửa xong cả 3 file thì chạy `build_ml_dataset.py --overwrite`; sau đó còn sửa file nào trong 3 file này (ví dụ lúc review) thì chạy lại. `content_sha256` phải giữ nguyên. Nếu đổi thì dừng và tìm nguyên nhân.

## 4. Khóa chặng test

**(đề xuất)**

- Mặc định, script chỉ nạp các chặng thuộc `train` và `validation` trong `splits.json`, lọc ngay lúc đọc (`pd.read_parquet(..., filters=...)`, danh sách cho phép). Dòng test không vào DataFrame.
- Cờ `--run-final-test` là cách duy nhất nạp và chấm chặng test. Script từ chối nếu `docs/results/phase_2_2_final_test.json` đã tồn tại.
- Chỉ **người dùng** quyết khi nào chạy cờ này, sau khi: code đã review, số của 2 fold đã ghi và commit. Chạy xong thì không đổi mô hình, đặc trưng, hay luật nữa.
- Đợt này không ai (kể cả Cody, Benji) chạy cờ đó trên dữ liệu thật. Hàm đứng sau cờ nhận thư mục dữ liệu và thư mục kết quả làm tham số bắt buộc, không có mặc định; test tự động truyền dữ liệu giả và nơi ghi trong `tmp_path`, không bao giờ trỏ vào `data/` hay `docs/results/` thật.

## 5. Fold, dòng dùng, giá trị trống

Lấy `replay_folds` trong `splits.json`:

| Fold | Train | Chấm | Dòng chấm |
|---|---|---|---|
| 1 | Imola 2024 | Spa 2024 | 1.449 |
| 2 | Imola 2024 + Spa 2024 | Imola 2025 | 2.696 |

Một tập dòng chung cho mọi cách đoán **(đề xuất)**: `eval_eligible = true` **và** `green_last5_median_s` không trống. Áp cho cả train lẫn chấm.

- Dòng không có `green_last5_median_s` là xe chưa chạy vòng xanh nào (18 dòng mỗi chặng): không có mốc nên bỏ khỏi cả mốc lẫn mô hình, và ghi số dòng đã bỏ.
- Mốc phụ trống `green_stint_median_s` (vòng xanh đầu của stint) thì dùng `green_last5_median_s`.
- Ô trống còn lại ở đầu vào: mô hình tự xử lý (mục 7), chỉ fit trên train. Không bỏ thêm dòng nào.

## 6. Đầu vào mô hình

**(đề xuất)** Mô hình học **phần chênh** `target_lap_time_s - a`, với `a = green_last5_median_s`; dự đoán = `a + phần chênh`. Lý do: Imola khoảng 106 s, Spa khoảng 148 s, học thời gian tuyệt đối thì fold 1 phải ngoại suy.

Mọi đầu vào suy ra từ `FEATURE_COLUMNS` của chính dòng đó:

| Loại | Cột |
|---|---|
| Trừ đi `a` | `last_lap_s`, `green_last3_median_s`, `green_last3_mean_s`, `green_last5_mean_s`, `green_car_median_s`, `green_driver_median_s`, `green_stint_median_s`, `green_stint_best_s` |
| Giữ nguyên (đếm) | `lap_in_stint`, `stint_number`, `green_laps_so_far`, `green_driver_laps`, `green_stint_laps`, `caution_laps_so_far`, `laps_since_caution` |
| Phân loại | `last_lap_type`: `OneHotEncoder(handle_unknown="ignore", sparse_output=False)` cho cả 2 ứng viên (cả hai đều báo lỗi nếu nhận chuỗi) |
| Bỏ | `driver_key`, `driver_id` (định danh; `driver_id` trống cả chặng Spa 2024), `prediction_elapsed_s`, `prediction_time_of_day_s` (dễ học thuộc diễn biến của riêng 1 chặng), `last_track_status` (luôn là `green` trên dòng `eval_eligible`: vòng sau cờ vàng là `after_caution`, không được chấm) |

`a` chỉ dùng làm mốc, không làm đầu vào (nó là thời gian tuyệt đối).

## 7. Mốc, ứng viên, luật chọn

Mốc (cách đoán đơn giản):

1. **Chính:** `green_last5_median_s`.
2. **Phụ:** `green_stint_median_s` (trống thì dùng mốc chính).

Đã đo ngày 2026-12-27 trên tập dòng ở mục 5 (không gồm test), bằng pandas trên `samples.parquet`:

| Fold (chấm) | Mốc | MAE (s) | Sai số tuyệt đối trung vị (s) | MAE bỏ vòng chậm (s) |
|---|---|---|---|---|
| 1 (Spa 2024) | chính | 2,860 | 0,757 | 1,249 |
| 1 (Spa 2024) | phụ | 2,754 | 0,814 | 1,129 |
| 2 (Imola 2025) | chính | 1,013 | 0,377 | 0,578 |
| 2 (Imola 2025) | phụ | 1,012 | 0,385 | 0,589 |

(Số đo trước đó trên 6.231 dòng khác chút vì khác tập dòng; từ đây dùng bảng này.)

Ứng viên: 2 cái, siêu tham số cố định trước **(đề xuất)**. Mỗi ứng viên là 1 `Pipeline` gồm cả tiền xử lý, fit mới trên train của từng fold:

| Tên | Cấu hình | Ô trống |
|---|---|---|
| `huber` | `HuberRegressor(max_iter=1000)`, còn lại mặc định; cột số được chuẩn hóa | `SimpleImputer(strategy="median", add_indicator=True)` |
| `hgb` | `HistGradientBoostingRegressor(loss="absolute_error", learning_rate=0.05, max_iter=300, max_depth=3, min_samples_leaf=50, early_stopping=False, random_state=42)` | xử lý sẵn |

Hai điểm về ô trống, đã thử với `scikit-learn` 1.9.1 trên dữ liệu giả:

- Cột trống **toàn bộ** trong train làm `hgb` báo lỗi, còn `huber` lặng lẽ bỏ cột. Hai fold thật không có cột nào như vậy; phần fit phải dừng và báo tên cột nếu gặp. Dữ liệu giả trong test phải có vòng cờ vàng để `laps_since_caution` không trống hết.
- `laps_since_caution` không trống dòng nào ở train của fold 1 nhưng trống 137 dòng chấm ở Spa 2024: `huber` điền trung vị của Imola và không có cột báo trống. Chấp nhận, ghi số dòng này vào kết quả.

**Luật chọn, định trước khi xem kết quả** **(đề xuất)**: điểm = trung bình qua 2 fold của `MAE mô hình / MAE mốc chính`. Điểm thấp hơn thắng; chênh dưới 0,01 thì chọn `huber` (đơn giản hơn). Kết quả của cả 2 ứng viên đều được ghi. Không thêm ứng viên hay đổi cấu hình sau khi đã xem số; chỉ được đổi khi code báo lỗi không chạy được (gồm `HuberRegressor` không hội tụ: thư viện chỉ cảnh báo `ConvergenceWarning`, code phải coi là lỗi và dừng), không bao giờ vì số xấu, và phải ghi rõ trong kết quả.

## 8. Cách đo

**Chỉ số chính:** MAE (giây). **Phụ:** sai số tuyệt đối trung vị; MAE bỏ vòng `target_slow_retrospective = true` (chỉ để chẩn đoán vì nhãn này biết sau, không dùng để chọn hay kết luận). Báo từng fold, không gộp 2 đường đua thành một số MAE.

**Độ chắc** **(đề xuất)**, tính cho mỗi ứng viên so với từng mốc, từng fold:

- Khoảng 95% của `MAE mốc - MAE mô hình` (dương là mô hình tốt hơn), bootstrap **theo xe**: mỗi lần rút có hoàn lại đúng số xe của chặng (18), gộp mọi dòng của các xe rút được rồi tính MAE; 2.000 lần, `numpy`, seed 42, lấy phân vị 2,5 và 97,5.

**Kết luận** của mô hình được chọn, xét cả 2 mốc trên cả 2 fold:

| Điều kiện | Ghi |
|---|---|
| MAE thấp hơn ở cả 4 so sánh và cả 4 khoảng đều nằm trên 0 | "Thắng mốc trên các chặng đã chấm" |
| MAE thấp hơn ở cả 4 nhưng có khoảng chứa 0 | "Nhỉnh hơn, chưa chắc" |
| Còn lại | "Không thắng mốc" |

Cách nói kèm theo, bắt buộc: chỉ có 2 chặng chấm; khoảng tin cậy chỉ phản ánh khác biệt giữa các xe trong một chặng, không phản ánh khác biệt giữa các chặng, và có thể hẹp hơn thực tế vì các xe cùng chịu một diễn biến đường đua. Không dùng chữ "có ý nghĩa thống kê" hay "tổng quát được".

Khi chạy `--run-final-test`: chọn mô hình từ 2 fold như trên, train trên `final_test.train`, chấm đúng mô hình đó và 2 mốc trên chặng test, cùng chỉ số, cùng cách kết luận (1 chặng nên còn 2 so sánh thay vì 4).

## 9. Đầu ra

**(đề xuất)**

| File | Nội dung |
|---|---|
| `src/apex/ml/model.py` | đọc dữ liệu, đầu vào, 2 ứng viên, đo, luật chọn |
| `scripts/evaluate_model.py` | chạy 2 fold, in bảng, ghi JSON; cờ `--run-final-test` |
| `tests/unit/test_ml_model.py` | test cho mục 10, dữ liệu giả |
| `src/apex/ml/build.py`, `tests/integration/test_ml_pipeline.py` | kiểm tên cột; thêm trường hợp đổi tên cột vào test `damage` đang có |
| `docs/results/phase_2_2_metrics.json` | phiên bản dữ liệu, `content_sha256` (lấy từ manifest), seed, phiên bản `scikit-learn`, danh sách đầu vào, từng fold (số dòng train/chấm/bỏ, số ô trống mỗi cột ở phần chấm, mọi chỉ số ở mục 8), điểm chọn, mô hình được chọn, kết luận |
| `docs/results/phase_2_2_final_test.json` | chỉ sinh khi người dùng chạy cờ |

Seed: 42 cho mô hình và bootstrap. JSON không có thời điểm chạy, để chạy lại so được. Chỉ ghi số tổng hợp, không ghi dữ liệu từng vòng.

Lệnh: `uv run python scripts/evaluate_model.py`.

## 10. Tiêu chí nghiệm thu

1. `uv run pytest` và `uv run ruff check .` đạt.
2. `pyproject.toml` thêm đúng `scikit-learn`; sau `--overwrite`, `content_sha256` vẫn như mục 3.
3. Đổi tên 1 cột trong bản sao `samples.parquet`: cả `build` (không `--overwrite` thì báo lỗi) lẫn phần đọc của mô hình đều từ chối.
4. Chạy lệnh mặc định: số của 2 mốc khớp bảng mục 7 (3 chữ số thập phân), dòng chấm 1.449 và 2.696; không sinh file final test.
5. Chạy 2 lần, file JSON giống nhau từng byte (cùng máy).
6. Test: mặc định không nạp dòng nào của chặng test; `--run-final-test` trên dữ liệu giả ghi file, chạy lần 2 bị từ chối.
7. Test: đổi mọi cột `target_*`, `eval_eligible`, `replay_seq` của dòng chấm (giữ nguyên tập dòng) thì dự đoán không đổi; dự đoán một phần dòng chấm khớp với dự đoán cả fold (sai khác dưới 1e-9; `huber` lệch cỡ 1e-16 do phép cộng số thực).
8. Test: hàm kết luận trả đúng 3 trường hợp ở mục 8.

## 11. Rủi ro và giới hạn

- MAE bị vài vòng rất chậm chi phối; dữ liệu không có thời tiết, lốp, nhiên liệu, giao thông nên mô hình khó đoán được chúng. Mức cải thiện có thể rất nhỏ hoặc không có.
- Fold 1 chỉ train trên 1 chặng, mà Imola 2024 có nhiều vòng chậm bất thường (13,5% dòng `eval_eligible` bị gắn `target_slow_retrospective`, so với 2,5% ở Spa 2024). Nguyên nhân không có trong dữ liệu.
- Chọn mô hình và báo số trên cùng 2 fold nên số hơi lạc quan; chỉ chặng test (chưa đụng) mới là số sạch.
- "Vòng n có phải vòng xanh không" chỉ biết sau; kết quả không nói được gì cho vòng vào pit hay cờ vàng, và không đủ để ra quyết định chiến thuật.
- Điều khoản OpenWEC chưa kiểm: repo chỉ chứa số tổng hợp, không chứa dữ liệu.
