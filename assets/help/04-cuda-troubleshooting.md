# Hardware and CUDA troubleshooting

**The badge says CPU but I have an NVIDIA GPU**
- Install a current NVIDIA Game Ready or Studio driver (570 or newer is recommended for the bundled CUDA 12.8 build of PyTorch).
- Auto mode needs about 3.5 GB of VRAM. On a 4 GB card choose **NVIDIA GPU only** with **FP16**, close games and browsers that use the GPU, and keep the OOM fallback on.
- Check **Help › About › System** for the detected GPU and driver.

**"GPU memory ran out"**
- Lower *Batch size*, use FP16, and load one engine at a time in the model manager.
- Very long texts and videos are processed in chunks; shorter chunks need less memory.

**The engine does not start**
- Open **Tools › Open logs** and read `engine.log`.
- Make sure the install folder path contains only plain characters and that antivirus did not quarantine files in `runtime\`.
- Reinstall over the top: your data and settings are kept.

**Slow on CPU**
- Set *CPU threads* to your physical core count and close other heavy apps.
- Smaller models (for example KittenTTS or Whisper tiny) are much faster on CPU.
