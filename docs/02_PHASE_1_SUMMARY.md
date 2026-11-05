# Phase 1 — Motorsport Data Foundation: đã làm được gì

**Trạng thái:** hoàn thành, nghiệm thu APPROVED_WITH_LIMITATIONS ngày 2026-11-05, release `v0.1.0`. Case study: FIA WEC 2025, 6 Hours of Spa-Francorchamps, Race, LMGT3.

## 1. Sản phẩm bàn giao

| Thành phần | File | Chức năng |
|---|---|---|
| Cấu hình chặng | `configs/events.yaml` | Khai báo series / năm / chặng / session / hạng xe / luật chọn xe theo dõi |
| CLI ingest | `scripts/ingest.py` | Một lệnh: tải → chuẩn hóa → xuất Parquet. Có chế độ `--offline` và `--refresh` |
| Ingestion | `src/apex/ingestion/openwec_source.py` | Gọi OpenWEC API, retry, lưu raw JSON + `manifest.json` |
| Processing | `src/apex/processing/normalize.py` | Validate, parse thời gian, phân loại vòng, tự đối chiếu, ghi log chất lượng, publish Parquet |
| Analytics | `src/apex/analytics/metrics.py` | Pace theo xe / tay đua, stint, pit entry, thống kê loại vòng |
| Visualization | `src/apex/visualization/charts.py` | Biểu đồ Plotly |
| Dashboard | `app.py` | Streamlit, 6 tab |
| Tests | `tests/` | 92 test (unit + integration với API giả lập), không cần mạng |
| Tài liệu | `README.md`, `docs/` | Hướng dẫn chạy, kiến trúc, data dictionary, tài liệu này |

## 2. Luồng dữ liệu

```
events.yaml → ingest (OpenWEC API) → data/raw/  (JSON nguyên bản + manifest)
                                   → normalize → data/processed/gen-*/ (8 bảng Parquet)
                                               → Dashboard (DuckDB + pandas + Plotly)
```

Mỗi tầng chỉ đọc đầu ra của tầng trước từ đĩa: xử lý lại được khi offline, dashboard không bao
giờ gọi mạng.

## 3. Các năng lực chính

### 3.1 Thu thập dữ liệu đáng tin
- **Raw-first:** lưu đúng byte JSON API trả về, không sửa. Mọi xử lý sau đều tái tạo được từ raw.
- **Manifest:** mỗi file có endpoint, tham số, thời điểm tải, hash sha256, số bản ghi.
- **Idempotent:** chạy lại bỏ qua file đã có và còn khớp hash; không bao giờ append nên không trùng.
- **Retry thông minh:** 429 / 5xx / lỗi mạng retry tối đa 4 lần với exponential backoff (tôn trọng
  `Retry-After`); 401/403/404 dừng ngay.
- **Không cần API key:** chỉ dùng endpoint công khai (lap theo từng xe). Spa LMGT3 = 40 request,
  khoảng 45 giây.

### 3.2 Chuẩn hóa và phân loại vòng
- Parse `m:ss.sss` / `h:mm:ss.sss` → giây; xử lý qua nửa đêm cho giờ đồng hồ.
- Khớp tên tay đua giữa bảng lap và bảng classification (khác hoa/thường).
- Phân loại từng vòng theo thứ tự ưu tiên: `in_lap` → `unknown_context` → `out_lap` → `start` →
  `caution_or_other` → `after_caution` → `green`.
- **Clean lap** = vòng `green` và không chậm bất thường (> 1.05 × median của xe). Mọi chỉ số tốc độ
  chỉ dùng clean lap.

### 3.3 Tự kiểm tra với nguồn
Pipeline tự đối chiếu, và tại Spa 2025 tất cả đều khớp cho cả 18 xe LMGT3:
- Thời gian cộng dồn tăng đúng bằng lap time từng vòng.
- Giờ đồng hồ tăng dần.
- Dấu hiệu pit khớp nhau.
- Số vòng khớp bảng classification.
- Cách chia stint của dự án khớp cách chia của OpenWEC.

### 3.4 Dữ liệu thiếu luôn hiển thị
Thiếu file, file hỏng, file rỗng, giá trị không hợp lệ → ghi vào bảng `quality` với mức
`error` / `warning` / `info`, và hiện banner trên dashboard. Không có lỗi nào bị nuốt im lặng.

### 3.5 Publish an toàn
Parquet được build vào thư mục tạm, đọc lại để kiểm tra, rồi mới trỏ file `CURRENT` sang thế hệ
mới (atomic). Build lỗi → thế hệ cũ vẫn đang chạy.

### 3.6 Dashboard (6 tab)

| Tab | Trả lời câu hỏi |
|---|---|
| Lap times | Lap time của xe thay đổi thế nào qua cuộc đua, vòng nào là pit / cờ vàng? |
| Pace comparison | Xe này nhanh đến đâu so với cả hạng (median clean lap, xếp hạng, khoảng cách)? |
| Drivers | Tay đua nào nhanh hơn trong cùng một xe? |
| Stints | Cuộc đua được chia thành những stint nào, ai lái, tốc độ ra sao? |
| Pit entries | Mỗi lần vào pit mất ước tính bao nhiêu thời gian, có đổi tay đua không? |
| Data quality | Dữ liệu có vấn đề gì, ở xe / vòng nào? |

## 4. Kết quả trên dữ liệu thật (Spa 2025)

**Quy mô dữ liệu:** 36 xe trong classification, 18 xe LMGT3 có timing, 2.167 vòng, 1.623 clean lap,
139 lần vào pit, 157 stint.

**Hai chiếc Corvette:**

| | #33 | #81 |
|---|---|---|
| Tay đua | Keating / Edgar / Juncadella | Van Rompuy / Andrade / Eastwood |
| Vị trí chung cuộc (overall) | 27 | 28 |
| Số vòng | 136 | 136 |
| Clean lap | 101 | 102 |
| Median clean lap | 143.480 s | 143.337 s |
| Xếp hạng tốc độ (18 xe LMGT3) | 16 | 14 |
| Cách median tốt nhất hạng (#21, 141.732 s) | +1.748 s | +1.605 s |
| Số lần vào pit / số stint | 9 / 10 | 10 / 11 |

**Một số quan sát (mô tả, chưa phải kết luận):**
- #33 về thứ 13 trong hạng nhưng tốc độ chỉ thứ 16 — minh chứng cho việc thứ hạng và tốc độ là hai
  câu hỏi khác nhau.
- Trong #81, Eastwood (median 142.50 s) nhanh hơn Andrade (143.45 s) và Van Rompuy (144.09 s).
  So sánh này chưa loại trừ BoP, giao thông, nhiên liệu, lốp, thời điểm lái.
- 40 vòng bị đánh dấu "chậm không rõ lý do"; 31 vòng rơi vào hai khoảng thời gian (~70–90 phút và
  ~320–350 phút) → gợi ý có sự kiện ảnh hưởng toàn đường đua mà dữ liệu không ghi tên.

## 5. Chất lượng và kiểm chứng

- 92 test pass, Ruff (lint) pass.
- Tất cả bảng Parquet đã publish khớp với việc rebuild độc lập từ raw.
- Các phép tính (clean lap, median, rank, stint, pit) được kiểm tra lại bằng cách tính độc lập.
- Dashboard được chạy headless với dữ liệu thật trên mọi lựa chọn xe, không lỗi.
- Chi tiết nghiệm thu và bảng kiểm tra thủ công: [PHASE_1_UAT_REPORT.md](PHASE_1_UAT_REPORT.md).

## 6. Giới hạn đã biết

1. Ngưỡng 1.05 × median cho vòng chậm là giả định, không phải quyết định chính thức.
2. `pit_loss_est_s` gộp thời gian chạy trong pit lane, thời gian dừng, và tốc độ vòng in/out;
   không phân biệt được penalty với pit stop thường.
3. So sánh tay đua bị nhiễu bởi thời điểm lái (nhiên liệu, lốp, track evolution).
4. Nguồn không có: nhiên liệu, lốp, telemetry, thời gian dừng thực tế, thông báo race-control
   chính thức, penalty, thời tiết.
5. Hai bảng của nguồn mâu thuẫn về vòng nhanh nhất của #81: classification ghi 141.662 s (vòng
   104), dữ liệu lap có 141.623 s (vòng 106). Chưa có nguồn chính thức để phân xử; đã chấp nhận là giới hạn dữ liệu khi nghiệm thu.
6. Ingestion dùng hàm private `_get` của SDK `openwec` → đã pin phiên bản `0.3.0`.
7. Dữ liệu là đối chiếu nội bộ, **không** phải chứng nhận độ chính xác chính thức của FIA/ACO.

## 7. Hướng tiếp theo

- Biểu đồ khoảng cách tới xe dẫn đầu hạng (dữ liệu `race_elapsed_s` đã có).
- Phát hiện slow zone toàn đường đua bằng cách căn theo giờ đồng hồ thay vì số vòng.
- Ingest thêm các chặng 2025 (chỉ cần thêm config) và so sánh xuyên chặng bằng DuckDB.
- Smoke test định kỳ với API thật.
- Các phase sau: đưa AI / LLM vào phân tích chiến thuật trên nền dữ liệu đã kiểm chứng này.
