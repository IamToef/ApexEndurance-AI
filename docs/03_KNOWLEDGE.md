# Kiến thức liên quan

Tài liệu này giải thích các khái niệm cần biết để hiểu dự án: phần đua xe sức bền, phần dữ liệu
bấm giờ, phần kỹ thuật dữ liệu và phần thống kê.

## A. Đua xe sức bền (Endurance racing)

### FIA WEC
**FIA World Endurance Championship** — giải vô địch đua sức bền thế giới, do FIA và ACO tổ chức.
Các chặng dài 6 giờ, 8 giờ, 10 giờ hoặc 24 giờ (Le Mans). Mùa 2025 có các chặng như Qatar, Imola,
Spa-Francorchamps, Le Mans...

### Hạng xe (class)
Nhiều hạng xe chạy **cùng lúc trên cùng đường đua**:
- **Hypercar** — hạng cao nhất, nhanh nhất.
- **LMGT3** — xe GT dựa trên xe thương mại (Corvette, Porsche 911, Ferrari 296, BMW M4...). Chậm hơn
  Hypercar khoảng 10+ giây/vòng ở Spa.

Vì vậy so sánh tốc độ chỉ có ý nghĩa **trong cùng một hạng**. Vị trí "overall" (ví dụ #33 về 27)
là thứ hạng chung tất cả các hạng.

### Balance of Performance (BoP)
Ban tổ chức điều chỉnh trọng lượng, công suất của từng mẫu xe để các hãng cân bằng nhau. Nghĩa là
tốc độ của xe phản ánh cả BoP chứ không chỉ năng lực đội / tay đua.

### Tay đua và đổi lái
Mỗi xe có 2–3 tay đua thay nhau lái. Ở LMGT3 thường có tay đua chuyên nghiệp và tay đua nghiệp dư
(phân hạng FIA Bronze / Silver / Gold / Platinum) — nên tốc độ giữa các tay đua trong cùng xe
thường chênh lệch rõ.

### Stint
Một **stint** là quãng xe chạy liên tục giữa hai lần vào pit. Trong dự án, stint là đoạn
**pit-to-pit** — không đồng nghĩa với "một bình nhiên liệu" hay "một bộ lốp" vì dữ liệu không có
thông tin đó.

### Pit stop và các loại vòng liên quan
- **In-lap** — vòng kết thúc trong pit lane (xe đi vào pit). Chậm vì giảm tốc giới hạn tốc độ.
- **Out-lap** — vòng ngay sau in-lap (xe ra khỏi pit). Chậm vì có thời gian dừng + lốp nguội.
- **Pit loss** — tổng thời gian mất vì vào pit so với chạy bình thường.
- **Drive-through / stop-and-go** — các dạng penalty buộc xe đi qua pit; trên dữ liệu bấm giờ trông
  giống một lần vào pit.

### Cờ và tình huống đường đua
- **GF (Green Flag)** — đua bình thường.
- **FCY (Full Course Yellow)** — toàn đường giới hạn tốc độ (80 km/h), không được vượt.
- **Safety Car (SC)** — xe an toàn dẫn đoàn, mọi xe chạy chậm phía sau.
- **Slow zone / local yellow** — chỉ một đoạn đường bị giới hạn; thường **không** hiện trong cờ
  tại vạch đích, nên dự án phát hiện gián tiếp qua vòng chậm bất thường.
- **Chequered flag** — cờ caro kết thúc cuộc đua.

Vòng dưới FCY / SC chậm hơn bình thường rất nhiều; vòng ngay sau đó (restart) cũng không đại diện
cho tốc độ thật.

### Traffic
Xe LMGT3 chậm hơn bị Hypercar vượt liên tục, và cũng phải vượt xe chậm hơn. Giao thông làm lap time
dao động mà dữ liệu bấm giờ không ghi lại.

### Các yếu tố khác ảnh hưởng tốc độ
- **Nhiên liệu:** đầu stint xe nặng hơn → chậm hơn; nhẹ dần theo stint.
- **Lốp:** mòn dần → chậm dần (degradation). Lốp mới cần một vòng để đạt nhiệt.
- **Track evolution:** mặt đường bám hơn dần khi cao su bám lên; nhiệt độ thay đổi theo giờ.

Đây là lý do dự án đặt tên chỉ số xu hướng tốc độ là `pace_trend_s_per_lap_uncontrolled`: nó trộn
tất cả các yếu tố trên, **không** phải đo độ mòn lốp.

## B. Dữ liệu bấm giờ (Timing data)

### Nguồn
- **Al Kamel Systems** — đơn vị bấm giờ chính thức của WEC, xuất dữ liệu công khai.
- **OpenWEC API** (`https://api.openwec.com`) — dịch vụ cộng đồng tái xuất bản dữ liệu Al Kamel dưới
  dạng REST API, có SDK Python `openwec`. Không liên kết với ACO / FIA.

### Endpoint dự án sử dụng
| Endpoint | Nội dung | Cần key? |
|---|---|---|
| `/sessions/{id}` | Thông tin session | Không |
| `/sessions/{id}/results` | Bảng classification | Không |
| `/sessions/{id}/laps/{car}` | Toàn bộ vòng của một xe | Không |
| `/sessions/{id}/stints?car=` | Stint do OpenWEC tính | Không |
| `/sessions/{id}/race-control` | Giai đoạn cờ do OpenWEC suy ra | Không |
| `/sessions/{id}/laps` (mọi xe) | | Có — dự án tránh dùng |

API key chỉ nâng giới hạn tần suất; dự án chạy được không cần key.

### Trường dữ liệu mỗi vòng
- **Lap time** và **sector 1/2/3** — đường đua chia làm 3 sector; tổng sector = lap time.
- **Elapsed** — thời gian từ lúc xuất phát đến khi kết thúc vòng.
- **Hour** — giờ đồng hồ khi qua vạch.
- **Flag at finish line** — cờ tại thời điểm qua vạch đích (`GF`, `FCY`, `Other`).
- **Crossing finish in pit** — vòng kết thúc trong pit lane.
- **Top speed, kph** — tốc độ.

### Quan sát / suy diễn / do nguồn suy diễn
Phân biệt quan trọng nhất của dự án:
- **Observed** — giá trị đo được bởi hệ thống bấm giờ.
- **Derived** — dự án tính từ observed, có ghi rõ phương pháp.
- **Source-derived** — OpenWEC tự tính (ví dụ `degradation_s_per_lap`). Tên nghe như dữ liệu lốp
  nhưng thực ra chỉ tính từ lap time. Chỉ dùng để đối chiếu.

## C. Kỹ thuật dữ liệu

### Raw-first (lưu nguyên bản)
Luôn lưu đúng dữ liệu nguồn trả về trước khi xử lý. Lợi ích: sửa logic xử lý thì chạy lại được mà
không cần gọi API; có bằng chứng gốc khi nghi ngờ số liệu.

### Manifest và hash
`manifest.json` ghi lại nguồn gốc mỗi file (endpoint, tham số, thời gian, sha256). Hash cho phép phát
hiện file bị sửa / hỏng; đây là **data provenance** (truy xuất nguồn gốc dữ liệu).

### Idempotent
Chạy một thao tác nhiều lần cho cùng kết quả như chạy một lần. Ingestion ghi đè theo file (không
append) nên retry không tạo bản ghi trùng.

### Atomic write / atomic publish
Ghi vào file tạm rồi đổi tên (rename là thao tác nguyên tử trên hệ điều hành). Người đọc chỉ thấy
"bản cũ hoàn chỉnh" hoặc "bản mới hoàn chỉnh", không bao giờ thấy bản ghi dở. Dự án áp dụng cho cả
từng file lẫn cả thế hệ Parquet (file `CURRENT` trỏ tới thế hệ đang dùng).

### Retry và exponential backoff
Lỗi tạm thời (429 Too Many Requests, 5xx, mất mạng) thì thử lại, mỗi lần chờ lâu gấp đôi. Lỗi vĩnh
viễn (401, 403, 404) thì dừng ngay vì thử lại cũng vô ích.

### Parquet và DuckDB
- **Parquet** — định dạng lưu bảng theo cột, có kiểu dữ liệu, nén tốt, đọc nhanh. Phù hợp phân tích.
- **DuckDB** — database phân tích chạy nhúng trong process, truy vấn SQL trực tiếp trên file
  Parquet, không cần server.

### Data quality log
Thay vì âm thầm bỏ qua dữ liệu xấu, mọi vấn đề được ghi thành một dòng trong bảng `quality` với
mức độ (`error` / `warning` / `info`). Nguyên tắc: **dữ liệu thiếu phải nhìn thấy được**.

### Cross-check (tự đối chiếu)
Kiểm tra tính nhất quán nội bộ: elapsed phải tăng đúng bằng lap time, số vòng phải khớp
classification, stint tự tính phải khớp stint của nguồn. Lưu ý: khớp nội bộ **không** chứng minh
độ chính xác chính thức.

### Config-driven
Những gì thay đổi theo chặng (tên chặng, hạng xe, xe theo dõi) nằm trong YAML; code không chứa số xe.

### Công cụ
| Công cụ | Vai trò |
|---|---|
| Python 3.11, `uv` | Ngôn ngữ, quản lý môi trường và dependency |
| `openwec` SDK, `httpx` | Gọi API |
| pandas | Xử lý bảng |
| Parquet (pyarrow), DuckDB | Lưu và truy vấn |
| Plotly, Streamlit | Biểu đồ và dashboard |
| pytest, Ruff | Test và lint |

## D. Thống kê dùng trong dự án

| Chỉ số | Ý nghĩa | Tại sao dùng |
|---|---|---|
| **Median** (trung vị) | Giá trị ở giữa khi sắp xếp | Ít bị ảnh hưởng bởi vòng bất thường hơn trung bình. Dùng để xếp hạng tốc độ |
| **Mean** (trung bình) | Tổng / số lượng | Tham khảo, nhạy với ngoại lai |
| **Best** | Vòng nhanh nhất | Tốc độ tối đa, không phản ánh tốc độ đua |
| **Std** (độ lệch chuẩn) | Độ phân tán quanh trung bình | Đo độ ổn định |
| **IQR** | Khoảng giữa phân vị 25% và 75% | Độ ổn định, ít nhạy ngoại lai |
| **CV %** | Std / mean × 100 | Độ ổn định, so sánh được giữa các xe có tốc độ khác nhau |
| **Hồi quy tuyến tính** | Độ dốc của lap time theo vòng trong stint (≥ 5 clean lap) | Xu hướng nhanh / chậm dần trong stint |
| **Ngưỡng 105%** | Vòng > 1.05 × median của xe bị coi là chậm bất thường | Lọc vòng bị ảnh hưởng bởi sự cố không ghi nhận; đây là giả định, chỉnh được bằng `SLOW_FACTOR` |
| **Box plot** | Hiển thị median, IQR, ngoại lai | Dùng ở tab Pace comparison và Drivers |

### Pit loss ước tính
```
pit_loss_est_s = in_lap + out_lap − 2 × median_clean_lap_của_xe
```
Là khoảng thời gian 2 vòng quanh pit chậm hơn 2 vòng bình thường. Gồm cả thời gian chạy pit lane,
thời gian dừng, và tốc độ vòng in/out. Không so sánh được khi vào pit dưới cờ vàng hoặc vào pit
hai vòng liên tiếp.

### Tương quan ≠ nhân quả
Tay đua A có median nhanh hơn B không có nghĩa A giỏi hơn: có thể A lái lúc đường đẹp, xe nhẹ,
ít giao thông. Mọi so sánh trong Phase 1 là **mô tả**, chưa phải kết luận.
