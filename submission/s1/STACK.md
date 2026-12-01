# S1 Runtime Stack

## Measured Colab environment

| Layer | Measured value |
|---|---|
| OS | Linux 6.6.159+ (Colab) |
| Python | 3.13.16 |
| GPU | NVIDIA Tesla T4, 15,360 MiB |
| GPU compute capability | 7.5 (`sm_75`) |
| NVIDIA driver | 580.82.07 |
| CUDA runtime reported by PyTorch | 13.0 |
| PyTorch | 2.14.1+cu130 |
| cuDNN | 92800 |

The measured execution chain is:

`S1 pipeline.py → PyTorch 2.14.1+cu130 / cuDNN 92800 → CUDA runtime 13.0 → NVIDIA driver 580.82.07 → Tesla T4 (sm_75) → Linux`

## Compatibility questions

### PyTorch CUDA wheel requires a newer driver

The CUDA runtime bundled with the wheel can require driver support that the installed NVIDIA driver does not provide. CUDA initialization or a later runtime call may report `cudaErrorInsufficientDriver` / “CUDA driver version is insufficient for CUDA runtime version”. This is a CUDA driver/runtime compatibility failure, below the model and application logic. The CUDA runtime documents this error for a driver older than the runtime's requirement; the remedy is a compatible driver/runtime combination.

### Image compiled only for `sm_90` on this T4

This T4 reports compute capability 7.5 (`sm_75`), while `sm_90` targets a different GPU architecture. If the image contains only `sm_90` machine code and no compatible PTX fallback, the kernel cannot run on this T4. A launch can fail with `cudaErrorNoKernelImageForDevice` (“no kernel image is available that is suitable for the device”) or a related unsupported-device-function error. This is a CUDA kernel architecture compatibility issue.

## References

- NVIDIA, [CUDA C++ Best Practices Guide: Minimum Driver Versions](https://docs.nvidia.com/cuda/cuda-c-best-practices-guide/index.html)
- NVIDIA, [CUDA Runtime API error types](https://docs.nvidia.com/cuda/cuda-runtime-api/cuda_runtime_api/group__CUDART__TYPES.html)
