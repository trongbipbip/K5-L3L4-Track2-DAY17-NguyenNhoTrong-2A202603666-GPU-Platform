# Thiết kế CP5: mở rộng dịch vụ phân loại ảnh kiện hàng

## Tóm tắt

Thiết kế này mở rộng prototype phân loại ảnh dùng CNN của lab thành dịch vụ nhận ảnh kiện hàng. Nhân viên gửi ảnh qua API; API kiểm tra định dạng, tạo `request_id`, ghi job vào queue và trả mã tra cứu. GPU worker lấy job, chạy model, lưu nhãn cùng confidence rồi ack message. Nếu confidence thấp, job được chuyển cho người kiểm tra.

Đây là sizing giả định cho bài tập, chưa phải cam kết production. Tải trung bình giả định 833 ảnh/giây, peak 2.500 ảnh/giây (peak/average = 3) khi nhiều kiện được quét cùng lúc. SLO end-to-end p95 là 2 giây. Chọn mức này vì CP4 của chính bài đo được queue-policy p95 chờ 1 giây, còn lại tối đa khoảng một giây cho upload, inference, ghi kết quả và dao động tải. Trước khi triển khai thật cần thay các giả định bằng log traffic và benchmark model production.

```mermaid
flowchart LR
  U[Nhân viên / thiết bị quét] -->|ảnh + request_id| A[API upload · CPU]
  A -->|job bền vững| Q[(Queue)]
  Q -->|job| G[GPU inference worker · T4]
  G -->|nhãn + confidence| R[(Kết quả / object storage)]
  G -->|confidence thấp| H[Hàng chờ kiểm tra thủ công]
  A -. autoscale CPU .-> A
  Q -. queue depth + tuổi job .-> G
```

## 1. Tải, nút thắt và bằng chứng

Tải 2.500 ảnh/giây là giả định peak cho 100 người dùng, không phải số đo người dùng hiện tại. Peak/average bằng 3 mô tả các đợt quét theo lô. API trả `request_id` sớm để client không phải giữ kết nối trong lúc inference; SLO 2 giây đo từ lúc nhận ảnh đến khi kết quả sẵn sàng.

GPU inference là tầng compute-bound. S1 đo trên Tesla T4 được `X_gpu_img_s = 1794.826` ảnh/giây và p95 `4.103 ms` ở batch 16; cold start đo được `0.224 s`. Đây là số liệu thực nghiệm của CIFAR-10 CNN trong lab, dùng làm proxy sizing cho prototype. Throughput batch-1, ảnh kiện hàng thực tế, tiền xử lý, truyền mạng và khởi động pod chưa được đo; phải benchmark lại trước production. API/queue là CPU- và IO-bound. S2 cho thấy W1 Python thuần chỉ đạt speed-up processes `3.30×` ở 8 process; W3 chờ server đạt `8.94×` với threads và `7.67×` với async. Vì vậy API dùng concurrency cho IO, còn inference tách riêng lên GPU.

CP4 là bằng chứng về tín hiệu autoscale: với cùng trace `seed=1315`, CPU policy có p95 wait `173 s`, 94% request vượt SLO; queue policy có p95 `1 s`, 0% vượt SLO. Queue policy tốn `560` worker-giây so với `259`, nhưng tổng cost mô phỏng giảm `35.271,2` xuống `560` theo công thức lab. Sharding S2 xử lý đủ `6.000/6.000` kiện, không trùng/mất, imbalance `1.03×`. Các số CP4 dùng để chọn queue depth/tuổi job, không được hiểu là benchmark trực tiếp của model ảnh.

## 2. Sizing hai tầng

Dùng `replicas_peak = ceil(λ × share / (X × ρ))`, `L = λW`. Với API, X = 500 request/s/replica và ρ = 0,70 là giả định capacity cần xác nhận bằng load test. Với GPU, X = 1.794,826 ảnh/s/GPU lấy từ S1 (batch 16) và ρ = 0,70 là headroom thiết kế. Cả hai tầng nhận toàn bộ tải nên share = 1.

| Tầng | Giới hạn | λ peak | X mỗi replica | ρ | Replicas peak | Replicas min | W | L = λW peak | Scale signal |
|---|---|---:|---:|---:|---:|---:|---:|---:|---|
| API upload | CPU / IO | 2.500 req/s | 500 req/s (giả định) | 0,70 | `ceil(2500/(500×0,70)) = 8` | 3 | 0,020 s (giả định) | 50 request | CPU; min 3, max 8 |
| GPU inference worker | GPU | 2.500 ảnh/s | 1.794,826 ảnh/s (S1) | 0,70 | `ceil(2500/(1794,826×0,70)) = 2` | 1 | 0,004103 s (S1 p95 batch-16 proxy) | 10,26 ảnh | queue depth + tuổi job; min 1, max 2 |

`L` là số request/ảnh đang nằm trong một tầng theo Little, không gồm số job chờ trong queue trước khi vào worker. Để giữ headroom trong lúc scale, tải mới đến trong cold start là `λ × T_cold`: GPU ở peak 2.500 × 0,224 = khoảng `561` ảnh. Queue bền vững phải chứa được burst đó cộng với backlog đang có; đặt cảnh báo khi tuổi job tiến gần ngân sách SLO 2 giây. Cold start 0,224 giây là đo model trong lab, chưa gồm kéo image, cấp GPU và khởi động node; production phải đo lại các thành phần đó.

## 3. Runtime, GPU và manifest

API là Kubernetes Deployment CPU, scale từ 3 đến 8 replicas theo CPU; mỗi request được enqueue và xử lý idempotent theo `request_id`. GPU inference là Deployment riêng, scale từ 1 đến 2 replicas theo queue depth/tuổi job qua custom metrics adapter. CPU không phải tín hiệu đủ tốt cho worker này: CP4 cho thấy worker IO-bound có thể chỉ dùng khoảng 15% CPU dù hàng đợi lớn. Readiness endpoint `/readyz` chỉ trả thành công sau khi model đã nạp và GPU sẵn sàng nhận inference.

Chọn Tesla T4 với một GPU nguyên cho mỗi inference pod, không time-slicing/MPS/MIG trong prototype để tránh tranh chấp tài nguyên và giữ kết quả throughput dễ diễn giải. Khi nhiều nhóm dùng chung cluster, GPU workload cần quota và queue công bằng qua Kueue; giới hạn mỗi nhóm tối đa 2 GPU cho service này, không để pod chờ GPU được tính là Ready. Các manifest là bản khung; cần thay image, secret, storage, queue backend và custom metrics adapter theo hạ tầng triển khai.

Manifest: [API](manifests/api.yaml), [GPU worker](manifests/inference.yaml), [autoscaling](manifests/autoscaling.yaml).

## 4. Failure modes và phản ứng

| Tình huống riêng của dịch vụ | Phát hiện | Phản ứng |
|---|---|---|
| Burst quét làm queue tăng nhanh hơn hai T4 xử lý | Queue depth, tuổi job lâu nhất, p95 wait, GPU utilization; báo động khi tuổi job chạm 1 giây | Scale đến 2 worker; nếu vẫn quá tải thì giới hạn nhận job, trả 429/Retry-After; giữ job đã nhận trong queue bền vững |
| Model mới không nạp được hoặc hết VRAM | Readiness fail, restart count, GPU memory và lỗi load model | Pod chưa Ready không nhận traffic; rollback model, giữ worker phiên bản ổn định và kiểm tra kích thước batch |
| Ảnh mờ/sai định dạng gây nhãn kiện hàng sai | Decode errors, confidence thấp theo lớp, audit mẫu dự đoán | Cách ly ảnh lỗi; confidence thấp chuyển kiểm tra thủ công, không tự động phân loại tiếp |
| Worker chết sau khi xử lý nhưng trước khi ack, dẫn đến xử lý lặp | Đối soát job nhận/hoàn tất/retry theo `request_id`, dead-letter count | Lưu kết quả idempotent trước ack; retry có giới hạn và đưa job lỗi vào dead-letter để phát lại |

## 5. Chi phí và phương án rẻ hơn

Giả định planning price là `$0,35 / GPU-giờ` cho một T4; đây là con số đầu vào giả định, không phải báo giá nhà cung cấp. Một GPU tối thiểu chạy cả ngày tương đương `24 GPU-giờ/ngày`, `$8,40/ngày`. Peak cần 2 GPU, tương đương `48 GPU-giờ/ngày`, `$16,80/ngày` nếu giữ peak cả ngày. Ở average 833,33 request/s, chi phí GPU ước tính `$0,0001167 / 1.000 ảnh`; ở peak 2.500 ảnh/s và 2 GPU là khoảng `$0,0000778 / 1.000 ảnh`. Chưa tính CPU, storage, network, queue, logging và phí nền tảng; giá thực tế thay đổi theo vùng và cam kết sử dụng.

Phương án rẻ hơn: giờ thấp điểm scale GPU về 0, chỉ khởi động worker khi có queue. Mức tiết kiệm lý thuyết tối đa so với giữ 1 GPU đủ 24 giờ là `$8,40/ngày` nếu không cần GPU trong ngày đó, nhưng request đầu sẽ chịu cold start. S1 đo cold start model `0,224 s`; thời gian tạo node/pod thật chưa đo, nên chỉ bật scale-to-zero nếu SLO async chấp nhận độ trễ khởi động và có CPU fallback hoặc thông báo trạng thái. Điểm hòa vốn vận hành cần so phí GPU idle tiết kiệm với chi phí vi phạm SLO và tải thực tế.

## 6. Tám câu hỏi CP5

1. **Ứng dụng và tải:** dịch vụ phân loại ảnh kiện hàng; API nhận ảnh, queue job, GPU dự đoán, lưu nhãn/confidence. Tải 2.500 ảnh/s peak, peak/average 3, SLO p95 2 giây; đây là giả định để minh họa 100 người dùng, cần thay bằng traffic thật.
2. **Nút thắt:** model inference compute-bound trên T4; S1 đo 1.794,826 ảnh/s và p95 4,103 ms ở batch 16. API/queue IO-bound; S2 W3 threads 8,94×, async 7,67×; W1 Python processes 8 worker 3,30×.
3. **Sizing:** API 8 replicas peak, 3 min; GPU 2 peak, 1 min. Công thức và Little’s Law được điền trong `design.yaml`; GPU headroom cold-start là khoảng 561 ảnh ở peak.
4. **Kiến trúc và tín hiệu:** API scale CPU; GPU worker scale queue depth/tuổi job. Không scale GPU theo CPU đơn lẻ vì CP4 cho thấy CPU baseline không nhận ra backlog lớn.
5. **GPU:** một T4 nguyên mỗi pod, tối đa 2 pod; không chia sẻ GPU trong prototype. Nếu cluster dùng chung, áp quota và fairness qua Kueue.
6. **Manifest:** ba file YAML ở `manifests/`; readiness GPU chỉ thành công khi model load xong.
7. **Hỏng hóc:** bốn failure mode gắn với queue burst, model/VRAM, ảnh không hợp lệ và retry trùng; mỗi tình huống có metric phát hiện và phản ứng ở bảng trên.
8. **Chi phí:** giả định `$0,35/GPU-giờ`, 24 GPU-giờ/ngày ở mức tối thiểu và 48 ở peak; phương án scale-to-zero tiết kiệm GPU idle nhưng đánh đổi cold start.
