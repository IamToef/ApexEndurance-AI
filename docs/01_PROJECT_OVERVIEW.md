# ApexEndurance AI — Tổng quan dự án

## Một câu tóm tắt

ApexEndurance AI biến dữ liệu bấm giờ công khai của giải đua sức bền (FIA WEC) thành bộ dữ liệu
sạch, có kiểm chứng và một dashboard phân tích tốc độ — làm nền móng cho các phase sau dùng AI để
phân tích chiến thuật.

## Tại sao làm dự án này

Đua sức bền (6 giờ, 24 giờ) là một bài toán dữ liệu thật sự: mỗi xe chạy hơn trăm vòng, đổi 3
tay đua, vào pit hàng chục lần, bị ảnh hưởng bởi cờ vàng, Safety Car, giao thông giữa các hạng xe.
Kết quả cuối cùng (ai về thứ mấy) chỉ là phần nổi. Câu hỏi thú vị nằm bên dưới:

- Xe này **thực sự nhanh** đến đâu so với đối thủ cùng hạng?
- Tay đua nào trong đội đang kéo tốc độ lên, ai đang chậm?
- Đội mất bao nhiêu thời gian ở mỗi lần vào pit?
- Thứ hạng chung cuộc phản ánh tốc độ, hay phản ánh chiến thuật / may mắn?

Dữ liệu để trả lời những câu này **đã có công khai**, nhưng chưa dùng được ngay. Dự án này lấp
khoảng trống đó.

Case study đầu tiên: **FIA WEC 2025, 6 Hours of Spa-Francorchamps, hạng LMGT3**, tập trung vào hai
chiếc **TF Sport Corvette Z06 LMGT3.R (#33 và #81)**.

## Pain point

| # | Pain point | Hậu quả nếu không giải quyết |
|---|---|---|
| 1 | **Dữ liệu thô, rời rạc.** Bấm giờ nằm ở nhiều endpoint / file (kết quả, từng vòng của từng xe, stint, race-control), định dạng thời gian dạng chuỗi (`1:02:23.456`), tên tay đua viết hoa không đồng nhất. | Mỗi lần muốn phân tích phải tự tải, ghép, parse lại bằng tay. Dễ sai, không lặp lại được. |
| 2 | **Lap time "thô" gây hiểu nhầm.** Vòng vào pit, vòng ra pit, vòng dưới cờ vàng / Safety Car dài hơn bình thường 10–100+ giây. | Tính trung bình đơn giản sẽ cho kết luận sai về tốc độ (xe vào pit nhiều trông "chậm" hơn thực tế). |
| 3 | **Thứ hạng ≠ tốc độ.** Vị trí chung cuộc bị chi phối bởi chiến thuật pit, penalty, thời điểm cờ vàng. | Đánh giá sai đội / tay đua nếu chỉ nhìn bảng kết quả. |
| 4 | **Lỗi dữ liệu im lặng.** Thiếu vòng, file hỏng, trường null, giá trị không hợp lệ, nguồn tự mâu thuẫn. | Biểu đồ trông vẫn "đẹp" nhưng con số sai mà không ai biết. |
| 5 | **Không rõ con số nào là quan sát, con số nào là suy diễn.** Một số trường của nguồn (ví dụ "tyre degradation") thực ra chỉ được tính từ lap time, không có dữ liệu lốp thật. | Người đọc tin vào những kết luận mà dữ liệu không hề chứng minh. |
| 6 | **Khó mở rộng.** Code viết riêng cho một chặng / một xe thì muốn phân tích chặng khác phải viết lại. | Tốn công, không tích lũy được dữ liệu qua nhiều chặng. |

## Dự án đã giải quyết được gì (Phase 1)

| Pain point | Cách giải quyết |
|---|---|
| 1. Dữ liệu thô, rời rạc | Pipeline một lệnh (`scripts/ingest.py`) tải toàn bộ dữ liệu từ OpenWEC API, lưu nguyên bản JSON, rồi chuẩn hóa thành 8 bảng Parquet có schema rõ ràng. Chạy lại an toàn, không trùng dữ liệu. |
| 2. Lap time gây hiểu nhầm | Mỗi vòng được phân loại (`in_lap`, `out_lap`, `start`, `caution_or_other`, `after_caution`, `green`...) chỉ dựa trên các trường quan sát được. Mọi chỉ số tốc độ chỉ dùng **clean lap**. |
| 3. Thứ hạng ≠ tốc độ | Dashboard tách riêng "Pace comparison" (xếp hạng theo median clean lap) khỏi kết quả chung cuộc. Ví dụ #33 về thứ 13 trong hạng nhưng tốc độ chỉ xếp thứ 16. |
| 4. Lỗi dữ liệu im lặng | Bảng `quality` ghi mọi phát hiện với mức `error` / `warning` / `info`; dashboard có tab Data quality và banner cảnh báo. Pipeline tự đối chiếu với nguồn (số vòng, thời gian cộng dồn, stint). |
| 5. Quan sát vs suy diễn | Data dictionary gắn nhãn từng cột: **observed**, **derived**, hoặc **source-derived**. Các chỉ số có giới hạn được đặt tên rõ (`pace_trend_s_per_lap_uncontrolled`, `pit_loss_est_s`). |
| 6. Khó mở rộng | Chặng đua và xe theo dõi khai báo trong `configs/events.yaml`. Xe được tìm theo luật (`team: TF Sport, vehicle: Corvette`), không hard-code số xe. Thêm chặng mới = thêm vài dòng config. |

## Ai dùng được

- **Người phân tích / fan đua xe** muốn so sánh tốc độ thật giữa các xe và tay đua.
- **Kỹ sư dữ liệu / ML** cần một bộ dữ liệu đua xe sạch, có nguồn gốc rõ ràng để xây tiếp.
- **Bản thân dự án** ở các phase sau: AI / LLM cần dữ liệu đáng tin làm đầu vào — "garbage in,
  garbage out".

## Phạm vi Phase 1 (cố ý giới hạn)

Có: thu thập, kiểm tra, lưu trữ, phân tích mô tả, trực quan hóa.

Không có: AI agent, LLM, dự đoán, tối ưu chiến thuật. Những thứ này chỉ đáng làm khi lớp dữ liệu
bên dưới đã đúng và kiểm chứng được — đó chính là mục tiêu của Phase 1.

## Đọc tiếp

- [02_PHASE_1_SUMMARY.md](02_PHASE_1_SUMMARY.md) — Phase 1 đã làm được gì, kết quả, giới hạn.
- [03_KNOWLEDGE.md](03_KNOWLEDGE.md) — kiến thức đua sức bền và kỹ thuật dữ liệu liên quan.
- [ARCHITECTURE.md](ARCHITECTURE.md) — thiết kế chi tiết.
- [DATA_DICTIONARY.md](DATA_DICTIONARY.md) — ý nghĩa từng bảng, từng cột.
