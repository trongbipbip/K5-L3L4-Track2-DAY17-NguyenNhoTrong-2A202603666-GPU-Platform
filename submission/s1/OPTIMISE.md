S1 Optimization Notes

## Baseline

- GPU: NVIDIA Tesla T4 (Colab)
- Tag: baseline
- Train throughput: 698 img/s
- Train epoch time: 14.3 s
- Inference throughput: 1,693 img/s
- Inference p50 / p95: 3.61 / 3.92 ms
- Cold start: 0.2 s
- Agreement: 1.000; valid: true
- Profile data wait: 6.5 ms
- Profile move + compute: 18.4 ms
- Profile CUDA: convolution backward accounted for 47.43% of CUDA time.

## Thử nghiệm 1 — amp_fp16

- Bằng chứng trước khi sửa: data wait 6.5 ms, move + compute 18.4 ms; convolution backward chiếm 47.43% CUDA time.
- Thay đổi: bật AMP FP16 trong phần train; các phần khác giữ nguyên.
- Train throughput: 698 → 755 img/s (+8.2%); epoch 14.3 → 13.3 s.
- Train loss tail: 1.921038 → 1.827357 (giảm khoảng 4.9%).
- Inference throughput: 1,693 → 1,795 img/s (mức đo tăng khoảng 6.0%).
- Inference p50 / p95: 3.61 / 3.92 → 3.41 / 4.10 ms; p95 tăng 0.18 ms.
- Cold start: 0.2 → 0.2 s.
- Agreement: 1.000 → 1.000; valid: true ở cả hai lượt.
- Kết luận: train nhanh hơn và loss tail thấp hơn; inference p95 lại cao hơn. Vì phần thay đổi là train, không kết luận rằng AMP đã làm inference nhanh hơn chỉ từ lượt đo này.
- Giải thích: cần đối chiếu độ trễ p95 với các lượt đo tiếp theo; đây là một kết quả có đánh đổi, chưa đủ để chọn tag tốt nhất.

## Thử nghiệm 2 — amp_fp16_w2

- Bằng chứng trước khi sửa: lượt `amp_fp16` có data wait 6.5 ms; thử thêm worker để xem có giảm thời gian chờ dữ liệu không.
- Thay đổi duy nhất so với lượt trước: `NUM_WORKERS` tăng từ 0 lên 2; AMP giữ nguyên.
- Train throughput: 755 → 726 img/s; epoch 13.3 → 13.8 s.
- Train loss tail: 1.827357 → 1.827357.
- Inference throughput: 1,795 → 1,720 img/s.
- Inference p50 / p95: 3.41 / 4.10 → 5.08 / 7.63 ms.
- Cold start: 0.2 → 0.4 s.
- Agreement: 1.000 → 1.000; valid: true ở cả hai lượt.
- Kết luận: thêm 2 worker không cải thiện so với `amp_fp16`; throughput thấp hơn, p95 cao hơn và cold start dài hơn.
- Giải thích: overhead của worker có thể lớn hơn phần thời gian chờ dữ liệu tiết kiệm được trên runtime Colab 2 CPU; đây là giả thuyết, chưa được đo riêng bằng profile cho lượt này.

## Thử nghiệm 3 — amp_fp16_w1

- Bằng chứng trước khi sửa: với `amp_fp16_w2`, train đạt 726 img/s nhưng inference chỉ đạt 1,720 img/s, p95 là 7.63 ms và cold start là 0.4 s.
- Thay đổi duy nhất so với lượt trước: `NUM_WORKERS` giảm từ 2 xuống 1; AMP giữ nguyên.
- Train throughput: 726 → 734 img/s; epoch 13.8 → 13.6 s.
- Train loss tail: 1.827357 → 1.827357.
- Inference throughput: 1,720 → 1,459 img/s.
- Inference p50 / p95: 5.08 / 7.63 → 5.23 / 9.87 ms.
- Cold start: 0.4 → 0.3 s.
- Agreement: 1.000 → 1.000; valid: true ở cả hai lượt.
- Kết luận: một worker giúp train tăng nhẹ so với hai worker, nhưng inference throughput giảm và p95 tăng; lượt này không cải thiện tổng thể.
- Giải thích: số worker thấp hơn có thể giảm một phần overhead khởi tạo, nhưng cấu hình này vẫn không đạt hiệu năng inference của `amp_fp16`.

## Tag tốt nhất

- Tag được chọn: `amp_fp16`.
- Các số liệu làm căn cứ: valid true, agreement 1.000; train đạt 755 img/s so với baseline 698 img/s; inference đạt 1,795 img/s so với baseline 1,693 img/s; loss tail giảm 1.921038 → 1.827357. P95 tăng nhẹ 3.92 → 4.10 ms, nên lựa chọn này đánh đổi một phần độ trễ p95 để tăng throughput.
