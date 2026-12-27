# Benchmark: dự đoán thời gian vòng kế tiếp (Phase 2.2)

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
