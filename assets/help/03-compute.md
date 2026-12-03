# Compute modes (CPU, GPU, Hybrid)

Choose a mode in **Settings › Compute & Performance**:

| Mode | What happens |
|---|---|
| **Auto (recommended)** | Uses your NVIDIA GPU when it has at least 3.5 GB of VRAM; otherwise the CPU. With 8 GB+ RAM and 4+ cores it also runs CPU stages in parallel (Hybrid). |
| **NVIDIA GPU only** | Neural inference runs on CUDA at the precision you pick (FP16, BF16, FP32 or INT8 for quantised engines). |
| **CPU only** | Everything runs on the CPU with multi-threaded math libraries. GPUs are hidden from the engine. |
| **Hybrid** | Inference runs on the GPU while decoding, resampling, noise reduction, chunking and diarization run on CPU threads at the same time. |

**Out-of-memory protection.** If the GPU runs out of memory, the app frees the GPU cache, shows a yellow banner and continues on the CPU:

- In **Batch Transcribe**, finished files are kept and the remaining files continue on the CPU.
- In the **workspace**, the engine restarts on the CPU. Dubbing and long-form jobs resume from their checkpoints; for a short clip, press Generate again.

Turn this off with *If the GPU runs out of memory, continue on the CPU automatically*. To go back to the GPU after a fallback, use **Tools › Restart engine**.
