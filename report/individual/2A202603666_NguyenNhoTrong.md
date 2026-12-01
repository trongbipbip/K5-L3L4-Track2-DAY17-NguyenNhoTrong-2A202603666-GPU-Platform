# Báo cáo cá nhân · Lab 17

## 1. Thông tin học viên

- Họ và tên: Nguyễn Nho Trọng
- MSSV: 2A202603666
- Lớp: K5 · L3/L4 · Track 2
- Email: chưa cung cấp
- Repo: https://github.com/trongbipbip/K5-L3L4-Track2-DAY17-NguyenNhoTrong-2A202603666-GPU-Platform
- Ngày theo timestamp kết quả: 2026-12-01; đối chiếu lại lịch lớp trước khi nộp LMS
- Môi trường S1: Google Colab, Tesla T4 15 GiB, PyTorch CUDA 13.0. Môi trường S2: Windows 11, Python 3.12.10, dùng process với spawn.
- Nguồn S1: benchmark thực tế trên Tesla T4, không dùng fixture.

## 2. Tóm tắt cách làm

CP1 ghi nhận môi trường GPU Colab và laptop. CP2 đo baseline/profile, thử AMP FP16 và số worker DataLoader. CP3 so sánh tuần tự, threads, processes và async trên ba workload, sau đó đo scaling W1 và fit Amdahl. CP4 sửa chia shard ổn định giữa process, viết queue autoscaler và so với CPU policy bằng mô phỏng. CP5 thiết kế dịch vụ nhận ảnh, queue và GPU inference để phục vụ tải giả định lớn hơn.

Tải và giá trong CP5 là giả định thiết kế, không phải dữ liệu production hay báo giá cloud. S1 đo model CIFAR-10 batch 16; dùng làm proxy cho prototype phân loại ảnh và cần benchmark lại model/traffic production. Mô phỏng CP4 là replay trace, không phải live cluster.

## 3. Kết quả và bằng chứng

### S1 — GPU

- Stack: [STACK.md](../../submission/s1/STACK.md); tối ưu và phân tích: [OPTIMISE.md](../../submission/s1/OPTIMISE.md); kết quả: [s1.json](../../results/s1.json).
- Baseline: 698 img/s train, 1.693 img/s infer; infer p95 3,92 ms.
- AMP FP16: 755 img/s train, 1.795 img/s infer; infer p95 4,10 ms; agreement 1,000; valid.
- So với baseline, AMP FP16 tăng train throughput 1,08× và inference throughput 1,06×. Loss tail giảm từ 1,921 xuống 1,827.
- DataLoader workers=1: train 734 img/s, infer 1.459 img/s, p95 9,87 ms. Workers=2: train 726 img/s, infer 1.720 img/s, p95 7,63 ms. Cả hai không tốt hơn AMP FP16 với workers=0.
- Tag export: amp_fp16. Benchmark thô ở results/s1/bench_*.json; profile ở results/s1/profile_baseline_summary.json.

### S2 — Cụm worker

- Dự đoán ban đầu: [predictions.yaml](../../submission/s2/predictions.yaml), commit trước matrix b901910.
- Phân tích: [FINDINGS.md](../../submission/s2/FINDINGS.md); dữ liệu: [s2.json](../../results/s2.json).
- Matrix đủ 12/12 ô. W1 processes đạt 2,62× ở 8 workers; W2 threads 5,85×; W3 threads 8,94× và async 7,67×.
- Scaling W1/processes tại n=1,2,4,8: 1,00×, 1,80×, 2,83×, 3,30×; fit bình phương tối thiểu cho s ≈ 0,189.
- Spawn demo chạy thành công. Sharding xử lý 6.000 kiện đúng một lần, 0 trùng, 0 mất; imbalance 1,03×.
- CP4 replay cùng trace seed 1315: CPU policy p95 wait 173 s, 94% vượt SLO, cost 35.271,2; queue policy p95 wait 1 s, 0% vượt SLO, cost 560. Queue policy đạt 8/8 điểm policy trên sáu cặp seed/cold start công khai trong self-check.

### S3 — Thiết kế scale

- Cấu hình máy kiểm: [design.yaml](../../submission/s3/design.yaml).
- Thiết kế và câu trả lời tám câu hỏi: [DESIGN.md](../../submission/s3/DESIGN.md).
- Manifest: [API](../../submission/s3/manifests/api.yaml), [GPU inference](../../submission/s3/manifests/inference.yaml), [autoscaling](../../submission/s3/manifests/autoscaling.yaml).
- Ứng dụng là prototype phân loại ảnh bất đồng bộ. Tải peak 2.500 ảnh/s, peak/average=3 và giá 0,35 USD/GPU-giờ là giả định. Sizing tính 8 API replicas và 2 GPU workers ở peak; tối thiểu 3 API và 1 GPU worker.
- python run.py s3 check: 19/19 kiểm tra nhất quán đạt. Checker không đánh giá chất lượng thiết kế hoặc xác nhận tải production.

## 4. Quyết định kỹ thuật

Chọn AMP FP16 vì inference throughput trên T4 tăng từ 1.693 lên 1.795 img/s và agreement vẫn bằng 1,000. Không tăng DataLoader workers vì workers=1/2 giảm inference throughput và tăng p95. Ở S2, queue phù hợp làm tín hiệu scale hơn CPU: trên trace này, queue policy giảm p95 wait từ 173 xuống 1 giây dù dùng 560 thay vì 259 worker-giây. Trong CP5, X_gpu_img_s=1794,826 được dùng để tính GPU replicas với target utilization 0,70. Nếu X giảm một nửa, số replica peak tăng từ 2 lên 3.

## 5. Khó khăn và cách xử lý

- Laptop có PyTorch CPU-only và thiếu torchvision, nên S1 GPU chạy ở Colab T4; laptop dùng cho S2.
- Trên Windows, process spawn cần bảo vệ entry point và hàm worker phải pickle được. Đã sửa demo spawn/executors; demo chạy thành công.
- Python hash() không đảm bảo shard ổn định giữa các process. Dùng BLAKE2b trên toàn bộ parcel ID; kiểm tra không mất/trùng kiện và tải lệch 1,03×.
- CPU autoscaler bỏ lỡ backlog IO-bound. Queue policy ước lượng tốc độ đến và backlog; đã kiểm tra trên các seed công khai.

## 6. Tự đánh giá

CP1–CP5 có bằng chứng trong repo. S3 checker đạt 19/19. Public self-check sau CP5 đạt 60/67 scripted points; S3 nhất quán 19/19 và đạt 12/12 điểm script. S1 speed-up chưa đạt toàn bộ ngưỡng provisional. Đây là điểm ước tính của script, chưa phải điểm TA chấm; điểm vấn đáp chưa có.

ChatGPT/Codex đã hỗ trợ gỡ lỗi, sửa một số phần code CP3/CP4 và soạn bản nháp tài liệu CP4/CP5. Số liệu được lấy từ artifacts trong repo; giả định CP5 cần được người nộp đọc, kiểm tra và giải thích trước khi nộp.

## 7. Tài liệu tham khảo

- Lab 17: docs/s1-gpu.md, docs/s2-cluster.md, docs/s3-design.md và các file kết quả S1/S2 được liên kết ở trên.
- Không dùng báo giá cloud bên ngoài; giá GPU CP5 là giả định planning, không phải báo giá hiện hành.
