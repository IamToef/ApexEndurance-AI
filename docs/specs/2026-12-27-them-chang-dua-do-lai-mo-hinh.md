# Spec Phase 2.3: thêm chặng đua, đo lại mô hình, rồi mới chấm chặng test

Ngày 2026-12-27. Người viết: Spencer. Người dùng đã duyệt hướng này 2026-12-27; spec đã được Remy review và **người dùng duyệt 2026-12-27** (kèm 3 lựa chọn ở mục 12). Chỗ ghi **(đề xuất)** là do người viết tự chọn. Phần không nhắc tới thì giữ như [spec 2.2](2026-12-27-mo-hinh-du-doan-vong.md).

## 1. Mục tiêu

1. Thêm chặng để train, đo lại đúng mô hình của 2.2 trên các chặng chưa từng bị chấm: có thắng cách đoán đơn giản không?
2. Sau đó **người dùng** chấm `wec_2025_spa_race` đúng 1 lần.

Vẫn thua thì ghi là thua. "Thiếu dữ liệu" mới là giả thuyết, đợt này kiểm nó, không mặc định nó đúng.

## 2. Không làm

- Không đổi mô hình, đặc trưng, siêu tham số, mốc; không dò tham số, không đặt trọng số theo chặng.
- Không dùng chặng nào diễn ra sau 2025-05-10.
- Không thêm thư viện, tab dashboard, database, biểu đồ; không đưa lên mạng; không đăng lại dữ liệu OpenWEC.
- Không sửa `src/apex/ml/dataset.py`, `src/apex/ml/build.py`, `src/apex/processing/normalize.py`. Nếu chặng mới làm lộ lỗi buộc phải sửa thì dừng, báo người dùng.
- Không agent nào chạy `--run-final-test` trên dữ liệu thật.

## 3. Thêm chặng nào

### 3.1 Thứ tự thời gian

Chặng test diễn ra 2025-05-10.

| Lựa chọn | Được | Mất |
|---|---|---|
| **A (đề xuất):** chỉ chặng trước 2025-05-10 | Lần chấm cuối vẫn là "đoán một chặng tương lai"; giữ luật trong `make_splits`; 13 chặng sau đó còn nguyên để làm chặng test cho đợt sau | Ít dữ liệu hơn |
| B: dùng cả 23 chặng không phải test | Nhiều dữ liệu hơn | Mô hình biết thông tin sau ngày test (xe, BoP, tay lái, đường đua); chỉ còn nói được "đoán một chặng chưa thấy"; phải sửa `make_splits` (đang báo lỗi nếu không đúng thứ tự) |

### 3.2 Bảy chặng thêm (theo A)

Thêm vào `configs/events.yaml`, `session: Race`, `classes: [LMGT3]`, `focus` như 4 chặng cũ. Tên khóa là **(đề xuất)**.

| Khóa | `event` trên OpenWEC | Ngày | Dài (giờ) | Xe LMGT3 | Vòng LMGT3 |
|---|---|---|---|---|---|
| `wec_2024_losail_race` | LOSAIL | 2024-03-02 | 9,9 | 18 | 5.103 |
| `wec_2024_le_mans_race` | LE MANS | 2024-06-15 | 24,0 | 23 | 5.530 |
| `wec_2024_sao_paulo_race` | SAO PAULO | 2024-07-14 | 6,0 | 17 | 3.422 |
| `wec_2024_cota_race` | CIRCUIT OF THE AMERICAS | 2024-09-01 | 6,0 | 18 | 2.692 |
| `wec_2024_fuji_race` | FUJI SPEEDWAY | 2024-09-15 | 6,0 | 18 | 3.454 |
| `wec_2024_bahrain_race` | BAHRAIN INTERNATIONAL CIRCUIT | 2024-11-02 | 8,0 | 18 | 3.533 |
| `wec_2025_losail_race` | LOSAIL | 2025-02-28 | 10,0 | 18 | 4.152 |

Số lấy từ API 2026-12-27 (danh sách chặng và `results`: giờ của xe thắng, tổng `laps_completed`). Dữ liệu từng vòng: Remy đã tải thử Losail 2024 và Le Mans vào thư mục tạm, cả 2 đạt luật 3.3 (điều 4: 0% và 0,04%; đủ vòng; điều 5 đều 0%); **5 chặng kia chưa kiểm**. Nếu cả 7 đạt, số vòng ở các chặng trước ngày test tăng từ 8.344 lên 36.230 (chưa phải số dòng dùng được).

Lấy hết chặng trước ngày test, không chọn theo đường đua hay độ dài **(đề xuất)**. Le Mans và các chặng 8-10 giờ được giữ: chọn theo hình thức chặng là thêm một chỗ để chỉnh theo ý. Le Mans chiếm khoảng 15% số vòng.

### 3.3 Luật loại chặng (chốt trước khi chạy mô hình)

**(đề xuất)** Chỉ áp cho 7 chặng mới, tính từ bảng Phase 1 của từng chặng. Loại nếu dính **một** điều:

| # | Điều kiện loại |
|---|---|
| 1 | Tải hoặc chuẩn hóa vẫn lỗi sau khi chạy lại, hoặc `validate_samples` báo lỗi khi chạy trên `build_samples` của **riêng chặng đó** (`build` chỉ kiểm sau khi gộp, một chặng lỗi làm hỏng cả lần tạo v3) |
| 2 | Hơn 2 xe có dòng `severity = "error"` trong `quality` (không tính `no_focus_cars`) |
| 3 | Số dòng `laps` dưới 95% tổng `laps_completed` của các xe LMGT3 trong `results` |
| 4 | Hơn 5% vòng (xe, vòng) có dòng `warning` hoặc `error` trong `quality` (chỉ tính dòng có `lap_number`) |
| 5 | Hơn 5% vòng có `lap_type = "unknown_context"`, hoặc trống `flag_at_fl`, hoặc trống `lap_time_s` (xét riêng từng cái) |

**Không** phải lý do loại: cờ đỏ, nhiều cờ vàng, nhiều vòng chậm, độ dài chặng, không có Corvette của TF Sport, thiếu danh sách tay lái (`drivers_unavailable`), `pit_time_unreliable`.

Đo 2026-12-27 trên 3 chặng cũ không phải test: đủ 18 xe, đủ 100% vòng, điều 4 cao nhất 0,7% (Spa 2024), điều 5 đều 0%.

Bảng kết quả kiểm (chặng, từng tỷ lệ, đạt/loại, lý do) ghi vào `docs/benchmark.md` **trước** lần chạy mô hình đầu tiên. Lúc kiểm không tính sai số của mô hình lẫn mốc. Đã thấy điểm mô hình thì không thêm, bớt chặng nữa. Nếu trong 6 chặng phán quyết (mục 5) còn dưới 4 chặng đạt thì dừng, hỏi người dùng. Còn 4 hoặc 5 thì chạy tiếp, số so sánh ở mục 7 là 2 × số chặng phán quyết đạt.

## 4. Bộ dữ liệu mới

- `configs/ml_dataset.yaml`: `version: v3`; chặng mới đạt kiểm ghi `train`; 4 chặng cũ giữ nguyên nhãn.
- Tải: `uv run python scripts/ingest.py <7 khóa> --skip-existing`. Không `--refresh` chặng cũ.
- Tạo: `uv run python scripts/build_ml_dataset.py`, ra `data/ml/v3/`. `data/ml/v2/` và `docs/results/phase_2_2_metrics.json` giữ nguyên.
- Dòng của 4 chặng cũ trong v3 phải giống v2 ở mọi cột. Với chặng test chỉ so giống/khác, không in giá trị.

## 5. Fold

`make_splits` tự sinh fold theo thời gian, không sửa. Khi cả 7 chặng đạt:

| Fold | Chấm | Số chặng train | Vai trò |
|---|---|---|---|
| 1 | Imola 2024 | 1 | chỉ báo |
| 2 | Spa 2024 | 2 | chỉ báo, so với 2.2 |
| 3-8 | Le Mans, São Paulo, COTA, Fuji, Bahrain 2024, Losail 2025 | 3 đến 8 | **phán quyết** |
| 9 | Imola 2025 | 9 | chỉ báo, so với 2.2 |

Có n chặng mới đạt thì có n + 2 fold. Losail 2024 là chặng đầu tiên nên chỉ để train; nếu nó bị loại thì Imola 2024 thành chặng chỉ để train và fold Spa 2024 giống hệt 2.2.

**(đề xuất)** Kết luận chỉ tính trên fold có chặng chấm **mới thêm**. Spa 2024 và Imola 2025 đã bị nhìn điểm ở 2.2, Imola 2024 đã bị xem dữ liệu; cả 3 vẫn đo và ghi nhưng không vào kết luận.

**Tách tác dụng của dữ liệu:** ở Spa 2024 và Imola 2025, dòng chấm và 2 mốc giống hệt 2.2, chỉ khác dữ liệu train. Ghi cạnh nhau `hgb` cũ (2,765 và 0,989 s) và mới. Đây là chẩn đoán trên 2 chặng, không phải bằng chứng chung.

## 6. Mô hình: giữ nguyên

- Đầu vào, `huber`, `hgb`, siêu tham số, cách fit theo fold, tập dòng (`eval_eligible` và `green_last5_median_s` không trống): y như 2.2.
- **Chốt `hgb` là mô hình được chọn, không chọn lại** **(đề xuất)**. Nó được chọn ở 2.2 trước khi 6 chặng phán quyết được dùng, nên số trên 6 chặng này không bị lạc quan do chọn mô hình. Chỉ xét riêng Spa 2024 (diễn ra trước cả 6 chặng) thì luật 2.2 vẫn chọn `hgb`: tỷ lệ 0,967 so với 1,144. `huber` vẫn đo và ghi để so, không ảnh hưởng kết luận.
- Code chỉ được đổi khi không chạy được, không vì số xấu, và ghi rõ. `huber` không hội tụ: chỉ tăng `max_iter` lên 10000 **(đề xuất)**, vẫn không được thì dừng, báo người dùng. Lỗi "cột trống toàn bộ trong train": dừng, báo người dùng, không tự bỏ cột.

## 7. Cách đo và luật kết luận

- Mốc chính: `green_last5_median_s`. Mốc phụ: `green_stint_median_s` (trống thì dùng mốc chính).
- Chỉ số chính: MAE (giây). Phụ: sai số tuyệt đối trung vị; MAE bỏ vòng `target_slow_retrospective` (chỉ chẩn đoán). Báo từng chặng, không gộp.
- Khoảng 95% của `MAE mốc - MAE mô hình`: bootstrap theo xe, 2.000 lần, seed 42.

Kết luận dùng đúng 3 mức của 2.2, áp cho 6 chặng phán quyết × 2 mốc = 12 so sánh (ít hơn nếu có chặng bị loại) **(đề xuất, xem câu hỏi 2)**:

| Điều kiện | Ghi |
|---|---|
| MAE thấp hơn ở cả 12 và cả 12 khoảng nằm trên 0 | "Thắng mốc trên các chặng đã chấm" |
| Thấp hơn ở cả 12 nhưng có khoảng chứa 0 | "Nhỉnh hơn, chưa chắc" |
| Còn lại | "Không thắng mốc" |

**Hai số phụ** (chốt 2026-12-27 trước khi đo, chỉ để đọc thêm, **không đổi nhãn kết luận**), tính trên các chặng phán quyết với `hgb`:

- (a) Trung bình qua các chặng của tỷ lệ MAE mô hình / MAE mốc, riêng cho từng mốc; mỗi chặng tính ngang nhau. Dưới 1 là tốt hơn mốc.
- (b) Số chặng mà MAE mô hình thấp hơn **cả hai** mốc.

Kèm theo: số so sánh tốt hơn mốc (k/12), và số cùng tên các chặng phán quyết (câu `caveats` hiện ghi "Chỉ có N chặng chấm", sẽ sai vì có 9 chặng được chấm mà chỉ 6 vào kết luận). Không có fold phán quyết nào thì code phải dừng: `conclude([])` hiện trả về "Thắng mốc". Câu chữ: không dùng "có ý nghĩa thống kê", "tổng quát được".

## 8. Khi nào được chấm chặng test

Spec này **không cho phép** ai chạy. **Người dùng** tự quyết và tự chạy `uv run python scripts/evaluate_model.py --run-final-test`, khi đủ cả:

1. Remy review code đạt; `uv run pytest`, `uv run ruff check .` đạt.
2. Bảng kiểm chặng (mục 3.3) đã ghi trước lần chạy mô hình.
3. `phase_2_3_metrics.json` đã sinh, chạy 2 lần giống nhau, đã ghi vào `docs/benchmark.md` và commit (người dùng bảo commit).
4. Sau khi thấy số của fold, không đổi mô hình, đặc trưng, luật, danh sách chặng.
5. `docs/results/` chưa có file kết quả chặng test nào.
6. Ngay trước khi chấm, `uv run python scripts/build_ml_dataset.py` (không `--overwrite`) chấp nhận v3 đang có: phần đọc của mô hình không tự phát hiện dữ liệu cũ hay bị sửa.

Lúc chấm: `hgb` train trên mọi chặng không phải test trong v3, chấm chặng test với 2 mốc; 3 mức kết luận như mục 7, trên 2 so sánh. Kết quả nào cũng ghi và công bố như nhau, kể cả khi trái với 6 chặng phán quyết. Chấm xong thì Spa 2025 không còn là chặng sạch. File kết quả phải được commit ngay và không được xóa: khóa chỉ nhìn file trong thư mục, xóa file là chấm lại được.

## 9. Đầu ra

| File | Thay đổi |
|---|---|
| `configs/events.yaml` | thêm 7 chặng |
| `configs/ml_dataset.yaml` | `v3`, thêm chặng đạt kiểm |
| `scripts/check_events.py` **(đề xuất)** | mới, chỉ đọc: in bảng mục 3.3 cho các khóa được truyền vào; không chạy mô hình, không tính sai số của mốc |
| `src/apex/ml/model.py` | tên file kết quả `phase_2_3_*`; bỏ `choose` và `selection_scores`, chốt `hgb`; kết luận chỉ lấy fold phán quyết (loại 3 chặng cũ không phải test), ghi danh sách chặng phán quyết, k/12 và 2 số phụ (mục 7) vào JSON; khóa test: từ chối nếu thư mục kết quả có **bất kỳ** file `*final_test*.json` (đổi tên file không được mở lại lượt chấm) |
| `scripts/evaluate_model.py` | sửa dòng mô tả "Phase 2.2" và "2 replay folds"; bỏ dòng in `selection_scores` (không bỏ thì script lỗi `KeyError`); in k/12, 2 số phụ và chặng phán quyết |
| `tests/unit/test_ml_model.py` | đổi tên file JSON; bỏ test của `choose` và chỗ so `selection_scores`; thêm test mục 10 |
| `tests/unit/test_check_events.py` | mới, dữ liệu giả, mỗi ngưỡng một trường hợp loại; nạp script bằng `runpy` vì `scripts/` không nằm trong `pythonpath` và `pyproject.toml` không được đổi |
| `docs/results/phase_2_3_metrics.json` | mới |
| `docs/results/phase_2_3_final_test.json` | chỉ sinh khi người dùng chấm |
| `docs/benchmark.md` (Benji); `README.md`, `docs/ARCHITECTURE.md`, `docs/ML_DATA_DICTIONARY.md`, `docs/ML_DATA_AVAILABILITY.md` (Doku) | thêm 2.3, v3, giữ phần 2.2; ghi rõ muốn chạy lại số 2.2 thì dùng commit `03c92be`; sửa câu "chỉ mới kiểm 4 chặng" |

## 10. Tiêu chí nghiệm thu

1. `uv run pytest` và `uv run ruff check .` đạt.
2. `git diff 03c92be --` trống ở `pyproject.toml`, `uv.lock`, `docs/results/phase_2_2_metrics.json`, 3 file nguồn ở mục 2.
3. Dòng 4 chặng cũ của v3 bằng v2; SHA-256 của 3 file trong `data/ml/v2/` trước và sau giống nhau. Kiểm bằng script tạm, ghi kết quả vào `docs/benchmark.md`.
4. `ml_dataset.yaml` gồm đúng 4 chặng cũ và các chặng đạt trong bảng kiểm.
5. Chạy mặc định: fold chấm Spa 2024 và Imola 2025 có 1.449 và 2.696 dòng, mốc đúng 2,860 / 2,754 và 1,013 / 1,012 s; số fold đúng như mục 5 (cả 7 đạt: 9 fold, 6 fold phán quyết); không sinh file final test.
6. Chạy 2 lần, JSON giống nhau từng byte (cùng máy).
7. Test: chặng cũ không ảnh hưởng kết luận của lần chạy fold; không có fold phán quyết thì báo lỗi; kết luận chặng test chỉ dựa trên 2 so sánh của chặng test.
8. Test: có sẵn `phase_2_2_final_test.json` hoặc `phase_2_3_final_test.json` giả thì bị từ chối.
9. Các test khóa chặng test và chống rò rỉ đang có vẫn đạt.
10. Test: 2 số phụ khớp số tính tay trên dữ liệu giả, và đổi chúng không làm đổi nhãn kết luận.

## 11. Rủi ro và giới hạn

- Thêm dữ liệu có thể không giúp gì: dữ liệu vẫn không có nhiên liệu, lốp, thời tiết, giao thông.
- Luật 12 so sánh rất khắt khe: thua 1 so sánh là "Không thắng mốc". Đọc kèm k/12 và từng chặng.
- Chặng mới có thể bị loại nhiều; Le Mans và chặng đêm có thể lộ hạn chế của ngưỡng 1,05 hay vùng chạy chậm không có cờ ở vạch.
- Le Mans 2024: 1.242 trên 3.492 vòng xanh (36%) bị gắn `slow_unexplained`, 17% vòng có cờ `Other`. MAE ở chặng này sẽ do các vòng chậm chi phối; theo mục 3.3 đó không phải lý do loại.
- Fold đầu train rất ít; khoảng tin cậy chỉ phản ánh khác biệt giữa các xe, không phải giữa các chặng.
- Chặng test chỉ có 1: thắng hay thua đều là bằng chứng yếu.
- Dashboard liệt kê mọi chặng đã xử lý, nên danh sách dài thêm và chặng mặc định đổi (không sửa code).
- Số đo trên Python 3.11 + scikit-learn 1.9.1; môi trường khác có thể ra số khác.
- Điều khoản OpenWEC chưa kiểm: repo chỉ chứa số tổng hợp.

## 12. Người dùng đã chốt (2026-12-27)

1. Để riêng 13 chặng sau 2025-05-10, không dùng để train (lựa chọn A).
2. Giữ ngưỡng thắng của 2.2: thua 1 so sánh là "Không thắng mốc".
3. Báo thêm 2 số phụ ở mục 7, không đổi nhãn kết luận.
