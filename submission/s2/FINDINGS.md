# Kết quả S2

## Matrix: dự đoán và số đo

File dự đoán đã được commit trước lần chạy matrix đầu tiên, với `n_workers: 8`. Matrix cuối cùng chạy đủ 12 ô workload/mode.

| Công việc | Cách chạy | Dự đoán speed-up | Speed-up đo được |
|---|---|---:|---:|
| W1 tính chi phí tuyến đường | threads | 0.90× | 1.02× |
| W1 tính chi phí tuyến đường | processes | 4.50× | 2.62× |
| W1 tính chi phí tuyến đường | async | 1.00× | 1.07× |
| W2 tính checksum | threads | 5.50× | 5.85× |
| W2 tính checksum | processes | 4.00× | 2.16× |
| W2 tính checksum | async | 1.00× | 0.91× |
| W3 gọi server từ xa | threads | 7.00× | 8.94× |
| W3 gọi server từ xa | processes | 5.50× | 6.91× |
| W3 gọi server từ xa | async | 7.50× | 7.67× |

W1 là phép tính Python thuần và giữ GIL, nên threads gần như chạy tuần tự; số đo 1.02× gần tương đương chạy tuần tự. Processes tăng thông lượng nhưng thấp hơn dự đoán 4.50×; chi phí khởi tạo process và lập lịch có thể đã hạn chế mức tăng. Async cũng gần mức tuần tự vì hàm CPU không nhường quyền cho event loop.

W2 băm 160 MB mỗi tác vụ bằng `hashlib`; phần cài đặt C nhả GIL khi xử lý các khối dữ liệu lớn này. Vì vậy threads chạy tốt, gần với dự đoán 5.50×. Processes cũng chạy song song nhưng chỉ đạt 2.16×, thấp hơn dự đoán 4.00×. Async chậm hơn tuần tự một chút vì hàm checksum là hàm đồng bộ, thiên về CPU; bọc nó trong coroutine không làm phép băm chạy đồng thời.

W3 chờ server socket cục bộ 60 ms cho mỗi request. Threads và async chồng lấp thời gian chờ; processes cũng làm được nhưng tốn thêm chi phí khởi tạo. Async đo được 7.67×, gần dự đoán 7.50×. Threads đo được 8.94×, cao hơn số worker là 8. Đây là tỷ lệ giữa các lượt đo riêng biệt, nên xem là biến động đo lường chứ không phải bảo đảm tăng tốc siêu tuyến tính.

## Scaling W1 bằng processes và fit Amdahl

| Số processes, n | Thời gian (s) | Speed-up S(n) | Hiệu suất S(n)/n |
|---:|---:|---:|---:|
| 1 | 1.740 | 1.00× | 100% |
| 2 | 0.965 | 1.80× | 90% |
| 4 | 0.614 | 2.83× | 71% |
| 8 | 0.527 | 3.30× | 41% |

Fit công thức `S(n) = 1 / (s + (1-s)/n)` vào số đo tại n=2, 4 và 8 bằng bình phương tối thiểu cho kết quả `s ≈ 0.189`, tương đương khoảng 19% công việc hiệu dụng không song song được. Theo mô hình này, thêm worker vẫn có ích nhưng mức tăng giảm dần; giới hạn lý thuyết khi n tăng lớn là `1/s ≈ 5.3×`. Ước lượng s riêng từ từng điểm khác nhau (khoảng 0.110, 0.137 và 0.203), nên đây là fit gần đúng. Thời gian đo bao gồm cả khởi tạo process, lập lịch và biến động của các lượt chạy đơn.

## So sánh autoscaling CP4

Chờ số đo autoscaling theo CPU và theo queue ở CP4.
