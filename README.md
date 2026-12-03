<p align="center">
  <img src="assets/logo_round.png" alt="VU3INI YourVoice logo" width="128">
</p>

<h1 align="center">VU3INI YourVoice</h1>

<p align="center">
  An offline voice studio for Windows: voice cloning, text-to-speech, dubbing, dictation and transcription in one desktop app.<br>
  <b>By Sasanka Boruah — VU3INI</b> · hamvu3ini@gmail.com
</p>

---

## What it is

VU3INI YourVoice is a native Windows 10/11 app that packages the open-source
[VoiceStudio](https://github.com/debpalash/VoiceStudio) project. Everything
VoiceStudio needs is bundled into one installer, so nothing else has to be set up.
That includes the voice engine, a private Python runtime, PyTorch with NVIDIA CUDA,
FFmpeg and the default AI models.

After installation **it runs fully offline**. Your voice recordings, text and
generated audio never leave your PC.

**Main features**

- **Voice cloning and text-to-speech** with the OmniVoice model, plus voice design, a voice library and audiobook projects
- **Transcription** with Whisper large-v3 Turbo: timestamps, speakers, and export to TXT, SRT, VTT, JSON and DOCX
- **Dubbing, live dictation and batch jobs**: every VoiceStudio feature is in the workspace
- **GPU, CPU or Hybrid compute**, chosen automatically. If the graphics card runs out of memory, the app switches to the CPU and keeps working
- **Offline-strict mode** (on by default), which blocks every connection that isn't to your own PC
- Light and dark themes, searchable Help (**F1**), Settings (**Ctrl+,**), Batch Transcribe and Transcript Export tools

## System requirements

| | Minimum | Recommended |
|---|---|---|
| OS | Windows 10 1809+ or Windows 11, 64-bit | Windows 11 |
| RAM | 8 GB | 16 GB |
| Disk | 25 GB free (download + install) | SSD |
| GPU | Not required, runs on the CPU | NVIDIA GeForce/RTX with 4 GB+ VRAM and a recent driver |

No administrator rights and no internet connection are needed to install or use it.

## Download and install

1. Open the [**latest release**](https://github.com/hamvu3ini/VU3INI-YourVoice/releases/latest).
2. Download **all** of these files into the **same folder**:
   - `VU3INI_YourVoice_Setup_v1.0.1.exe`
   - every `VU3INI_YourVoice_Setup_v1.0.1-N.bin` file (the installer's data, split into pieces under 2 GB)
3. *(Optional)* Check the downloads against `SHA256SUMS.txt` from the release:
   ```powershell
   Get-FileHash .\VU3INI_YourVoice_Setup_v1.0.1* -Algorithm SHA256
   ```
4. Double-click `VU3INI_YourVoice_Setup_v1.0.1.exe` and follow the wizard.
   Windows SmartScreen may warn that the app is from an unknown publisher, because it is not code-signed.
   If you downloaded it from this page, choose **More info → Run anyway**.
5. Installation takes about 10 minutes and uses about 14 GB. It creates a Start Menu
   entry and, if you tick the box, a desktop shortcut.

## How to use it

1. **Start** VU3INI YourVoice from the Start Menu.
2. **Accept the Terms of Use** on the splash screen. *Decline / Exit* closes the app.
3. **Wait for the engine.** The status bar shows *Starting the voice engine…*.
   On the very first start it then shows *Preparing speech engines…* for up to a
   minute while it checks your hardware. Later starts take about 30 seconds.
4. **Finish VoiceStudio's short setup** (System check → Model packs → Privacy → Enter studio).
5. **Accept the OmniVoice model licence once.** The first time you generate speech,
   VoiceStudio asks you to accept the model's licence (non-commercial, CC BY-NC).
   You can also do this in **Model Catalogue**.
6. Then:
   - **Clone a voice**: add a short, clean recording of a voice *you have permission to use*, then type text and generate.
   - **Transcribe**: drop in an audio or video file and export subtitles or text.
   - **Batch transcribe**: **Tools → Batch Transcribe** processes a whole folder.

**Useful shortcuts:** F1 Help · Ctrl+, Settings · Ctrl+T switch theme · Ctrl+R reload the workspace · F11 full screen · Ctrl+Q quit.

**Where your files are:** work in `%LOCALAPPDATA%\VU3INI_YourVoice\data`, settings in
`%APPDATA%\VU3INI_YourVoice\config.json`. Both are kept when you upgrade or reinstall.

**Uninstall:** go to Windows **Settings → Apps → Installed apps → VU3INI YourVoice → Uninstall**.
The uninstaller asks whether to keep your voices and projects.

### Troubleshooting

| Problem | What to do |
|---|---|
| Setup says a `.bin` file is missing | Put every `.bin` file in the same folder as the `.exe` |
| The badge shows **CPU** although you have an NVIDIA card | Update the NVIDIA driver, then pick **NVIDIA GPU** in Settings → Compute |
| "GPU memory ran out" banner | Nothing to do: the app has switched to the CPU. Close other GPU-heavy apps to use the GPU again |
| Speech generation asks for a licence | Accept the OmniVoice licence in Model Catalogue (see step 5 above) |
| Anything else | **Tools → Open logs**, and see Help (F1) → CUDA troubleshooting |

## Responsible use

Clone or imitate a voice only with that person's clear consent. Never use this
app for fraud, impersonation, harassment or misleading content. You are
responsible for how you use it, including under the Information Technology Act,
2000 (India) and the laws where you live. The full Terms of Use appear on first
start and in **Help → Terms & credits**.

## Licence and credits

- This app is released under **AGPL-3.0** (see [`LICENSE`](LICENSE)), the same licence as the VoiceStudio project it bundles. The installer includes VoiceStudio's complete source at the pinned commit in [`UPSTREAM_REF`](UPSTREAM_REF).
- **OmniVoice** model weights (k2-fsa): **non-commercial**, CC BY-NC.
- **Whisper** (OpenAI, MIT), **faster-whisper / CTranslate2** (MIT), **WhisperX** (BSD-2-Clause), **sherpa-onnx** (Apache-2.0), **PyTorch** (BSD), **Qt / PySide6** (LGPL-3.0), **FFmpeg** (LGPL/GPL).
- Full credits are under **Help → About** in the app.

---

## For developers

### How it fits together

```
VU3INI YourVoice (PySide6, native window)
├─ Splash / Terms gate (4 in × 3 in)        app/splash.py
├─ Header: logo · title · CPU/GPU/Hybrid badge · live CPU/RAM/VRAM · theme toggle
├─ Workspace: VoiceStudio's own UI in an embedded Chromium view (every upstream feature)
│     loopback-only request filter in offline-strict mode
├─ Tools: Batch Transcribe (hybrid CPU+GPU), Transcript Export
├─ Settings (Ctrl+,) · Help (F1, searchable) · About
├─ Footer: "By Sasanka Boruah -VU3INI" on every screen
└─ BackendSupervisor ──starts hidden──► runtime\pythonw.exe -m app.backend_launcher
                                          └─ VoiceStudio backend/main.py on 127.0.0.1
ComputeManager: hardware detection, device plan, NVML telemetry, CUDA-OOM → CPU fallback
```

The app does not re-implement VoiceStudio. It runs the real engine at a pinned
commit (`UPSTREAM_REF`) and shows its interface, so new upstream features arrive
by moving the pin.

### Compute modes

| Mode | Behaviour |
|---|---|
| Auto | GPU if an NVIDIA card has ≥ 3.5 GB VRAM, else CPU; Hybrid when RAM ≥ 8 GB and ≥ 4 cores |
| NVIDIA GPU | `OMNIVOICE_DEVICE=cuda`, chosen GPU index and precision |
| CPU only | `OMNIVOICE_DEVICE=cpu`, GPUs hidden, thread count applied to OpenMP/MKL |
| Hybrid | GPU inference with CPU-thread preprocessing in parallel (`HybridPipeline`) |

**Out-of-memory fallback.**
- In-process work runs through `ComputeManager.run_with_fallback()`. On `torch.cuda.OutOfMemoryError` it calls `torch.cuda.empty_cache()`, shows a banner and re-runs the same call on the CPU. Batch jobs keep their finished items and continue on the CPU.
- Inside the VoiceStudio engine, the supervisor spots OOM in the engine log and restarts the engine on the CPU. VoiceStudio resumes dubbing and long-form jobs from their checkpoints; a short clip has to be generated again.

### Building a release

You need these on the build machine only: Python 3.11+, [uv](https://docs.astral.sh/uv/), Git,
[Bun](https://bun.sh) and [Inno Setup 6.3+](https://jrsoftware.org/isdl.php).
You also need internet access and about 60 GB of free disk space.

```bat
build_release.bat          :: builds the version in VERSION
build_release.bat patch    :: bump 1.0.1 -> 1.0.2, then build (also: minor, major)
```

The build runs these steps in order:
1. Vendor the payload with `scripts/vendor.py`: CPython 3.11, the locked dependencies with CUDA 12.8 PyTorch, the cuDNN 8 side-load for CTranslate2, FFmpeg, VoiceStudio and the models.
2. Run `tests/` with the bundled runtime, including end-to-end tests on the real engine.
3. Run `verify_before_zip.py payload --deep`, which re-hashes every installed wheel file and every model file.
4. Compile the Inno Setup wizard. Data slices are kept under 2 GiB.
5. Verify the installer.
6. Pack and verify `dist\VU3INI_YourVoice_Installer_v<ver>.zip`.

The staging folder defaults to `C:\VU3INI_build`. Keep it short, because Windows
cannot load DLLs from paths longer than 260 characters.

### Development

```bat
uv venv --python 3.11 .venv
uv pip install --python .venv\Scripts\python.exe -r requirements-shell.txt psutil pillow
.venv\Scripts\python.exe -m pytest tests -q
.venv\Scripts\python.exe scripts\make_assets.py   :: regenerate logo/icon/wizard images
```

To run the app from source against a built payload, set
`VU3INI_PAYLOAD=C:\VU3INI_build\payload` and run
`C:\VU3INI_build\payload\runtime\python.exe -m app`.

| Path | Purpose |
|---|---|
| `app/` | Application: splash, main window, settings, help, about, tools, compute, supervisor |
| `assets/` | Logo, `app.ico`, help pages; optional `cover.png` splash background |
| `installer/` | Inno Setup script, wizard images, licence and info pages |
| `scripts/` | Vendoring, verification, zip, version bump, asset generation |
| `tests/test_suite.py` | Verification suite |
| `VERSION` | Single source of the version number |
| `UPSTREAM_REF` | Pinned VoiceStudio commit |
