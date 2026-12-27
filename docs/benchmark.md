# Benchmark: dự đoán thời gian vòng kế tiếp (Phase 2.2 và 2.3)

Kết quả mới nhất ở mục [Phase 2.3](#phase-23-thêm-chặng-đua-đo-lại-mô-hình); phần ngay dưới là Phase 2.2. Code hiện tại cho ra số 2.3; muốn chạy lại số 2.2 thì dùng commit `03c92be`.

Ngày đo: 2026-12-27. Người đo: Benji. Thiết kế: [spec](specs/2026-12-27-mo-hinh-du-doan-vong.md). Số gốc: [phase_2_2_metrics.json](results/phase_2_2_metrics.json).

## Kết luận

**Không thắng mốc**

- Chỉ có 2 chặng chấm. Khoảng tin cậy chỉ phản ánh khác biệt giữa các xe trong một chặng, không phản ánh khác biệt giữa các chặng, và có thể hẹp hơn thực tế vì các xe cùng chịu một diễn biến đường đua.
- Mô hình được chọn (`hgb`) thua mốc phụ ở fold 1, và ở fold 2 khoảng 95% so với cả 2 mốc đều chứa 0.
- Chọn mô hình và báo số trên cùng 2 fold nên số hơi lạc quan. Chặng test chưa đụng.
- Chỉ đúng cho vòng xanh bình thường; không nói được gì cho vòng vào pit hay cờ vàng, không đủ để ra quyết định chiến thuật.

## Đo cái gì

Lúc xe xong vòng n-1, đoán thời gian vòng n. Mô hình có sai ít hơn (giây/vòng) 2 cách đoán đơn giản không, trên đúng cùng các dòng?

- Mốc chính: trung vị 5 vòng xanh gần nhất (`green_last5_median_s`).
- Mốc phụ: trung vị vòng xanh của stint (`green_stint_median_s`, trống thì dùng mốc chính).

## Môi trường và lệnh

| Mục | Giá trị |
|---|---|
| Máy | Intel Core i5-12600K (16 luồng), 48 GB RAM, Windows 11 Pro (build 26200) |
| Python | 3.11.18 |
| scikit-learn | 1.9.1 |
| numpy / pandas / pyarrow | 2.4.6 / 3.1.0 / 26.0.1 |
| Dữ liệu | ML v2 |
| content_sha256 (lấy từ manifest) | `38fa721ad5dd080ec8e367f067a410b0df85d24326312ad575c38e5dd2ae79d3` |
| Seed | 42 (mô hình và bootstrap; bootstrap theo xe, 2.000 lần) |

`uv.lock` dùng scikit-learn 1.9.1 cho Python dưới 3.12 và 1.10.0 cho 3.12 trở lên. **Các số dưới đây đo trên Python 3.11 + scikit-learn 1.9.1.**

```
uv run --no-sync python scripts/evaluate_model.py
```

Chạy 3 lần: 2,26 s, 2,27 s, 2,22 s (cả lệnh, gồm khởi động Python; đã import thư viện trước đó nên không phải lần chạy nguội). File JSON sau mỗi lần giống hệt từng byte bản có trước (SHA-256 `82baacdb9988f002028e2e34aacfe4280951cb5982972ab21a753837c7b00341`).

## Số dòng, số xe

| Fold | Train | Chấm | Dòng train | Dòng chấm | Bỏ (train / chấm) | Xe chấm |
|---|---|---|---|---|---|---|
| 1 | Imola 2024 | Spa 2024 | 2.434 | 1.449 | 18 / 18 | 18 |
| 2 | Imola 2024 + Spa 2024 | Imola 2025 | 3.883 | 2.696 | 36 / 18 | 18 |

Dòng bỏ là dòng chưa có mốc chính. Mỗi chặng train cũng có 18 xe. Các vòng của cùng một xe giống nhau nên không phải mẫu độc lập.

## Sai số (giây)

"MAE bỏ vòng chậm" dùng nhãn chỉ biết sau, chỉ để chẩn đoán.

| Fold | Cách đoán | MAE | Sai số tuyệt đối trung vị | MAE bỏ vòng chậm |
|---|---|---|---|---|
| 1 (Spa 2024) | mốc chính | 2,860 | 0,757 | 1,249 |
| 1 (Spa 2024) | mốc phụ | 2,754 | 0,814 | 1,129 |
| 1 (Spa 2024) | `huber` | 3,271 | 1,446 | 1,656 |
| 1 (Spa 2024) | `hgb` | 2,765 | 0,731 | 1,157 |
| 2 (Imola 2025) | mốc chính | 1,013 | 0,377 | 0,578 |
| 2 (Imola 2025) | mốc phụ | 1,012 | 0,385 | 0,589 |
| 2 (Imola 2025) | `huber` | 1,148 | 0,601 | 0,717 |
| 2 (Imola 2025) | `hgb` | 0,989 | 0,386 | 0,562 |

Mức cải thiện = MAE mốc − MAE mô hình (dương là mô hình tốt hơn), kèm khoảng 95%:

| Fold | Mô hình | So mốc chính | So mốc phụ |
|---|---|---|---|
| 1 | `huber` | −0,411 [−0,493; −0,325] | −0,517 [−0,595; −0,437] |
| 1 | `hgb` | +0,095 [+0,056; +0,131] | −0,011 [−0,052; +0,030] |
| 2 | `huber` | −0,136 [−0,170; −0,104] | −0,137 [−0,174; −0,093] |
| 2 | `hgb` | +0,023 [−0,001; +0,048] | +0,022 [−0,009; +0,069] |

Điểm chọn (trung bình `MAE mô hình / MAE mốc chính` qua 2 fold): `huber` 1,139, `hgb` 0,972, nên chọn `hgb`.

## Chẩn đoán sau khi đã thấy kết quả

**Đây là chẩn đoán, không dùng để chọn hay sửa mô hình.** Đo bằng script tạm ngoài repo trên 2 fold (không đọc chặng test), nên lệnh ở trên không in ra các số này.

### Theo từng xe (18 xe mỗi fold, so với mốc chính)

| Fold | Mô hình | MAE theo xe: thấp nhất / trung vị / cao nhất | Cải thiện theo xe: thấp nhất / trung vị / cao nhất | Số xe tốt hơn mốc |
|---|---|---|---|---|
| 1 | `hgb` | 1,128 / 1,874 / 6,693 | −0,159 / +0,089 / +0,240 | 15/18 |
| 1 | `huber` | 1,241 / 2,401 / 6,855 | −0,839 / −0,373 / +0,018 | 1/18 |
| 2 | `hgb` | 0,463 / 0,718 / 2,502 | −0,080 / +0,014 / +0,139 | 11/18 |
| 2 | `huber` | 0,623 / 0,856 / 2,737 | −0,305 / −0,142 / −0,022 | 0/18 |

### Vì sao `huber` thua

Remy nêu trong review, Benji đo lại và khớp:

- Trung vị phần `huber` cộng thêm vào mốc chính (dự đoán − mốc) là −1,08 s ở fold 1 và +0,51 s ở fold 2. Trung vị phần chênh thật (thực tế − mốc) là +0,31 s và +0,03 s.
- Ở fold 1, hai phần góp lớn nhất (trung bình của hệ số × giá trị đã chuẩn hóa) là `caution_laps_so_far` (−0,58 s) và `green_laps_so_far` (−0,32 s).

**Phỏng đoán, chưa kiểm:** mô hình tuyến tính ngoại suy đường thẳng theo những cột đếm mang đặc điểm riêng của từng chặng.

## Chưa đo

- Chặng test `wec_2025_spa_race` (chỉ người dùng quyết, chỉ chấm 1 lần).
- Python 3.12 trở lên với scikit-learn 1.10.0: chưa biết số có giống không.
- Máy hoặc hệ điều hành khác.
- Thời gian chạy nguội, bộ nhớ dùng, thời gian dự đoán 1 vòng.
- Lần đo này không hash lại `samples.parquet`; `content_sha256` là giá trị trong manifest.
- Độ biến động giữa các chặng (mới có 2 chặng chấm).
- Tốc độ dashboard (không được giao đợt này).

# Phase 2.3: thêm chặng đua, đo lại mô hình

Ngày đo: 2026-12-27. Người đo: Benji. Thiết kế: [spec 2.3](specs/2026-12-27-them-chang-dua-do-lai-mo-hinh.md). Số gốc: [phase_2_3_metrics.json](results/phase_2_3_metrics.json).

## Kết luận

**Không thắng mốc**

- Mô hình `hgb` sai ít hơn mốc ở **11/12** so sánh (6 chặng phán quyết × 2 mốc), và cả 11 khoảng 95% đó đều nằm trên 0. So sánh còn lại thua: Le Mans 2024 so mốc phụ (−0,310 s, khoảng [−0,668; +0,026]). Luật chốt trước khi đo: thua 1 so sánh là "Không thắng mốc".
- Hai số phụ, chốt trước khi đo, chỉ để đọc thêm và **không đổi kết luận**: (a) tỷ lệ MAE mô hình / MAE mốc, trung bình qua 6 chặng, là 0,923 (mốc chính) và 0,884 (mốc phụ); (b) **5/6** chặng `hgb` thắng cả 2 mốc.
- Ngoài Le Mans, `hgb` sai ít hơn mốc chính từ 0,070 đến 0,188 s/vòng.
- Mới có 6 chặng phán quyết. Khoảng 95% chỉ phản ánh khác biệt giữa các xe trong một chặng, không phản ánh khác biệt giữa các chặng, và có thể hẹp hơn thực tế.
- Chặng test `wec_2025_spa_race` **chưa chấm**.

## Kiểm chặng mới

Ngày kiểm: 2026-12-27. Luật loại: [spec 2.3](specs/2026-12-27-them-chang-dua-do-lai-mo-hinh.md) mục 3.3. Bảng này được ghi **trước** lần chạy mô hình đầu tiên của 2.3; lúc kiểm không tính sai số của mô hình hay của mốc.

```
uv run --no-sync python scripts/ingest.py <7 khóa> --skip-existing
uv run --no-sync python scripts/check_events.py <7 khóa>
```

Cả 7 chặng tải được ngay lần đầu.

| Chặng | (1) lỗi `validate_samples` | (2) xe có lỗi (tối đa 2) | (3) đủ vòng (≥95%) | Xe | (4) vòng bị cảnh báo (≤5%) | (5) `unknown_context` (≤5%) | (5) trống `flag_at_fl` (≤5%) | (5) trống `lap_time_s` (≤5%) | Kết quả | Lý do |
|---|---|---|---|---|---|---|---|---|---|---|
| `wec_2024_losail_race` | 0 | 0 | 100.00% (5103/5103) | 18 | 0.00% | 0.00% | 0.00% | 0.00% | Đạt | - |
| `wec_2024_le_mans_race` | 0 | 0 | 100.00% (5530/5530) | 23 | 0.04% | 0.00% | 0.00% | 0.00% | Đạt | - |
| `wec_2024_sao_paulo_race` | 0 | 0 | 100.00% (3422/3422) | 17 | 0.00% | 0.00% | 0.00% | 0.00% | Đạt | - |
| `wec_2024_cota_race` | 0 | 0 | 100.00% (2692/2692) | 18 | 0.04% | 0.00% | 0.00% | 0.00% | Đạt | - |
| `wec_2024_fuji_race` | 0 | 0 | 100.00% (3454/3454) | 18 | 0.00% | 0.00% | 0.00% | 0.00% | Đạt | - |
| `wec_2024_bahrain_race` | 0 | 0 | 100.00% (3533/3533) | 18 | 0.03% | 0.00% | 0.00% | 0.00% | Đạt | - |
| `wec_2025_losail_race` | 0 | 0 | 100.00% (4152/4152) | 18 | 0.05% | 0.00% | 0.00% | 0.00% | Đạt | - |

Kết quả: **7/7 đạt**, trong đó đủ 6 chặng phán quyết. Losail 2024 chỉ dùng để train.

## Bộ dữ liệu v3 so với v2

Kiểm 2026-12-27 bằng script tạm (không đưa vào repo), trước lần chạy mô hình.

- `data/ml/v3/`: 38.195 dòng, 11 chặng (4 chặng cũ giữ nhãn, 7 chặng mới là train), `content_sha256` `b1240b0040a286e789ae73f295bb114f70df9d87b820cf930b5713394809bd9a`.
- 39 cột của v2 và v3 trùng tên và thứ tự.
- Dòng của Imola 2024 (3.038), Spa 2024 (2.031), Imola 2025 (3.221) trong v3 giống v2 ở mọi cột. Chặng test: giống (chỉ so giống/khác).
- SHA-256 của 3 file trong `data/ml/v2/` giống hệt bản lưu trước khi tải chặng mới.

## Đo cái gì, chia chặng thế nào

Câu hỏi, 2 mốc, đầu vào, 2 mô hình và siêu tham số giữ nguyên như 2.2; chỉ thêm dữ liệu để train và để chấm. `hgb` được chốt từ 2.2, trước khi 6 chặng phán quyết được dùng, và không chọn lại.

- Fold theo thời gian: train trên mọi chặng diễn ra trước chặng được chấm. Losail 2024 là chặng đầu tiên nên chỉ để train.
- **Phán quyết** (vào kết luận): Le Mans, São Paulo, COTA, Fuji, Bahrain 2024 và Losail 2025.
- **Chỉ báo** (đo và ghi, không vào kết luận): Spa 2024 và Imola 2025 đã bị xem điểm ở 2.2, Imola 2024 đã bị xem dữ liệu.
- Chỉ chấm dòng `eval_eligible` và có mốc chính; mọi cách đoán chấm trên đúng cùng các dòng. Mốc phụ trống thì dùng mốc chính.
- Khoảng 95% của `MAE mốc − MAE mô hình`: bootstrap theo xe, 2.000 lần, seed 42.

## Môi trường và lệnh

| Mục | Giá trị |
|---|---|
| Máy | Intel Core i5-12600K (16 luồng), 48 GB RAM, Windows 11 Pro (build 26200) |
| Python | 3.11.18 |
| scikit-learn | 1.9.1 |
| numpy / pandas / pyarrow | 2.4.6 / 3.1.0 / 26.0.1 |
| Dữ liệu | ML v3 |
| content_sha256 (lấy từ manifest) | `b1240b0040a286e789ae73f295bb114f70df9d87b820cf930b5713394809bd9a` |
| Seed | 42 (mô hình và bootstrap) |
| Code | commit đưa `phase_2_3_metrics.json` vào repo (nền `03c92be`) |

```
uv sync
uv run python scripts/ingest.py wec_2024_losail_race wec_2024_imola_race wec_2024_spa_race wec_2024_le_mans_race wec_2024_sao_paulo_race wec_2024_cota_race wec_2024_fuji_race wec_2024_bahrain_race wec_2025_losail_race wec_2025_imola_race wec_2025_spa_race --skip-existing
uv run python scripts/build_ml_dataset.py
uv run --no-sync python scripts/evaluate_model.py
```

Lệnh cuối chạy không tham số thì không đọc dòng của chặng test. Chạy 2 lần trên máy này, JSON giống nhau từng byte (SHA-256 `9dda562246ea727e3a68724adb6c22ec093f65ce23a6e30f7f298b06c2f0e09a`). Nếu OpenWEC sửa dữ liệu nguồn thì `content_sha256` và số sẽ khác. Code hiện tại cho ra số 2.3; muốn chạy lại số 2.2 thì dùng commit `03c92be`.

## Số dòng, số xe (9 fold)

Tên chặng in đậm là chặng phán quyết. Dòng bỏ là dòng chưa có mốc chính; ở phần chấm, số dòng bỏ bằng số xe.

| Fold | Chặng chấm | Vai trò | Chặng train | Dòng train | Dòng chấm | Bỏ (train / chấm) | Xe chấm |
|---|---|---|---|---|---|---|---|
| 1 | Imola 2024 | chỉ báo | 1 | 4.557 | 2.434 | 18 / 18 | 18 |
| 2 | Spa 2024 | chỉ báo | 2 | 6.991 | 1.449 | 36 / 18 | 18 |
| 3 | **Le Mans 2024** | phán quyết | 3 | 8.440 | 3.469 | 54 / 23 | 23 |
| 4 | **São Paulo 2024** | phán quyết | 4 | 11.909 | 3.053 | 77 / 17 | 17 |
| 5 | **COTA 2024** | phán quyết | 5 | 14.962 | 2.351 | 94 / 18 | 18 |
| 6 | **Fuji 2024** | phán quyết | 6 | 17.313 | 2.781 | 112 / 18 | 18 |
| 7 | **Bahrain 2024** | phán quyết | 7 | 20.094 | 3.001 | 130 / 18 | 18 |
| 8 | **Losail 2025** | phán quyết | 8 | 23.095 | 3.387 | 148 / 18 | 18 |
| 9 | Imola 2025 | chỉ báo | 9 | 26.482 | 2.696 | 166 / 18 | 18 |

## Sai số (giây)

Cột "So mốc" = MAE mốc − MAE `hgb` (dương là `hgb` tốt hơn), kèm khoảng 95%.

| Chặng chấm | MAE mốc chính | MAE mốc phụ | MAE `hgb` | So mốc chính | So mốc phụ |
|---|---|---|---|---|---|
| Imola 2024 | 2,276 | 2,428 | 2,242 | +0,033 [+0,001; +0,067] | +0,186 [+0,005; +0,399] |
| Spa 2024 | 2,860 | 2,754 | 2,682 | +0,178 [+0,129; +0,226] | +0,072 [+0,041; +0,106] |
| **Le Mans 2024** | 11,254 | 10,293 | 10,604 | +0,650 [+0,585; +0,718] | −0,310 [−0,668; +0,026] |
| **São Paulo 2024** | 0,672 | 0,774 | 0,583 | +0,089 [+0,067; +0,116] | +0,192 [+0,163; +0,218] |
| **COTA 2024** | 1,192 | 1,203 | 1,123 | +0,070 [+0,028; +0,106] | +0,081 [+0,031; +0,171] |
| **Fuji 2024** | 1,354 | 1,380 | 1,274 | +0,079 [+0,024; +0,153] | +0,106 [+0,017; +0,218] |
| **Bahrain 2024** | 1,887 | 2,262 | 1,699 | +0,188 [+0,146; +0,235] | +0,563 [+0,372; +0,764] |
| **Losail 2025** | 1,424 | 1,471 | 1,342 | +0,082 [+0,051; +0,111] | +0,130 [+0,042; +0,266] |
| Imola 2025 | 1,013 | 1,012 | 0,923 | +0,090 [+0,068; +0,113] | +0,089 [+0,053; +0,144] |

Imola 2024 so mốc chính có cận dưới sát 0: coi như chưa chắc (chặng này cũng không vào kết luận).

Chỉ số phụ. "MAE bỏ vòng chậm" dùng nhãn chỉ biết sau (`target_slow_retrospective`), chỉ để chẩn đoán. Theo sai số tuyệt đối trung vị, `hgb` không thấp hơn mốc chính ở Fuji 2024 và Spa 2024.

| Chặng chấm | Sai số tuyệt đối trung vị: chính / phụ / `hgb` | MAE bỏ vòng chậm: chính / phụ / `hgb` |
|---|---|---|
| Imola 2024 | 0,596 / 0,606 / 0,581 | 0,824 / 0,847 / 0,806 |
| Spa 2024 | 0,757 / 0,814 / 0,764 | 1,249 / 1,129 / 1,072 |
| **Le Mans 2024** | 1,996 / 1,825 / 1,734 | 4,923 / 4,618 / 4,242 |
| **São Paulo 2024** | 0,385 / 0,539 / 0,371 | 0,625 / 0,715 / 0,536 |
| **COTA 2024** | 0,447 / 0,431 / 0,421 | 0,672 / 0,685 / 0,607 |
| **Fuji 2024** | 0,359 / 0,380 / 0,360 | 0,560 / 0,620 / 0,503 |
| **Bahrain 2024** | 0,533 / 0,693 / 0,401 | 0,808 / 1,284 / 0,644 |
| **Losail 2025** | 0,441 / 0,436 / 0,410 | 0,616 / 0,700 / 0,548 |
| Imola 2025 | 0,377 / 0,385 / 0,343 | 0,578 / 0,589 / 0,488 |

### `huber`, chỉ để tham khảo

| Chặng chấm | MAE `huber` | So mốc chính | So mốc phụ |
|---|---|---|---|
| Imola 2024 | 2,409 | −0,133 [−0,215; −0,060] | +0,020 [−0,114; +0,189] |
| Spa 2024 | 2,886 | −0,026 [−0,113; +0,042] | −0,132 [−0,217; −0,065] |
| **Le Mans 2024** | 9,899 | +1,355 [+1,118; +1,595] | +0,394 [+0,146; +0,638] |
| **São Paulo 2024** | 0,783 | −0,111 [−0,155; −0,068] | −0,009 [−0,050; +0,027] |
| **COTA 2024** | 1,210 | −0,018 [−0,100; +0,047] | −0,007 [−0,052; +0,051] |
| **Fuji 2024** | 1,411 | −0,057 [−0,139; +0,022] | −0,031 [−0,124; +0,061] |
| **Bahrain 2024** | 2,120 | −0,233 [−0,333; −0,148] | +0,141 [+0,011; +0,291] |
| **Losail 2025** | 1,480 | −0,056 [−0,132; −0,012] | −0,009 [−0,075; +0,106] |
| Imola 2025 | 1,032 | −0,020 [−0,046; +0,006] | −0,021 [−0,060; +0,037] |

`huber` thắng cả 2 mốc ở Le Mans, nhưng thua mốc chính ở cả 5 chặng phán quyết còn lại. Kết quả này không được dùng để đổi mô hình, cũng không phải gợi ý đổi.

## So với 2.2 (2 chặng chỉ báo)

Ở Spa 2024 và Imola 2025, dòng chấm và 2 mốc giống hệt 2.2, chỉ khác dữ liệu train.

| Chặng | Dòng chấm | Dòng train: 2.2 → 2.3 | MAE mốc chính / phụ (giống nhau) | MAE `hgb` 2.2 | MAE `hgb` 2.3 | Thay đổi |
|---|---|---|---|---|---|---|
| Spa 2024 | 1.449 | 2.434 → 6.991 | 2,860 / 2,754 | 2,765 | 2,682 | −0,083 |
| Imola 2025 | 2.696 | 3.883 → 26.482 | 1,013 / 1,012 | 0,989 | 0,923 | −0,067 |

Đây là chẩn đoán trên 2 chặng đã xem điểm, không phải bằng chứng chung về tác dụng của việc thêm dữ liệu. Mức giảm ở Spa 2024 **chưa chắc**: riêng sai số làm tròn trong đặc trưng đã làm MAE chặng này lệch 0,039 s, khoảng nửa mức giảm (xem mục "Kiểm độc lập").

## Chẩn đoán Le Mans sau khi đã thấy kết quả

**Không dùng để chọn hay sửa mô hình.** Remy nêu trong review, Benji đo lại bằng script tạm ngoài repo (fold 3, không đọc chặng test), nên lệnh ở trên không in ra các số này. "Vòng chậm" là vòng `target_slow_retrospective`: không có cờ ở vạch nhưng chậm hơn 1,05 lần trung vị vòng xanh của xe trong cả chặng, chỉ biết sau.

| Nhóm vòng ở Le Mans | Số vòng | Tỷ lệ | MAE `hgb` | MAE mốc phụ |
|---|---|---|---|---|
| Tất cả | 3.469 | 100% | 10,60 | 10,29 |
| Vòng chậm | 1.242 | 36% | 22,01 | 20,47 |
| Không chậm | 2.227 | 64% | 4,24 | 4,62 |
| Đầu stint, mới có 1-2 vòng xanh | 967 | 28% | 11,99 | 9,23 |

- `hgb` thua mốc phụ ở vòng chậm và thắng ở vòng không chậm. Phần thua dồn vào đầu stint, khi mới có 1-2 vòng xanh.
- Có 222 vòng (6,4%) mà trung vị stint lệch trung vị 5 vòng gần nhất hơn 20 s.
- **Đoán, chưa kiểm:** nhịp đường đua đổi đột ngột theo kiểu mô hình ít gặp lúc train.

## Kiểm độc lập và độ nhạy

- Remy tính lại bằng code riêng: cũng ra 11/12, 5/6 và cùng kết luận.
- `hgb` nhạy với sai số làm tròn. Khi train trên đặc trưng Remy tự dựng lại (khác cỡ 1e-13 s), MAE của 6 chặng phán quyết lệch tối đa 0,013 s và không so sánh nào đổi kết quả; Spa 2024 lệch 0,039 s. Vì vậy chữ số lẻ có thể khác trên máy khác.

## Giới hạn và chưa đo

- Chỉ đúng khi vòng kế tiếp được chạy dưới cờ xanh, không vào pit (điều chỉ biết sau); không đủ để ra quyết định chiến thuật.
- Dữ liệu không có nhiên liệu, lốp, thời tiết, giao thông trên đường đua.
- Chưa đo: chặng test `wec_2025_spa_race` (chỉ người dùng quyết, chỉ chấm 1 lần); Python 3.12 trở lên với scikit-learn 1.10.0; máy hoặc hệ điều hành khác; thời gian chạy, bộ nhớ, thời gian dự đoán 1 vòng.
