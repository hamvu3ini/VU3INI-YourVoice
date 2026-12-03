# Getting started

**VU3INI YourVoice** puts the full VoiceStudio voice studio in a native Windows app that runs entirely on your computer.

1. **Start the app** from the Start Menu or desktop shortcut.
2. **Read and accept the Terms of Use** on the splash screen. *Decline / Exit* closes the app.
3. Wait for the status bar to show **Engine ready**. The first start takes longest, because the engine loads PyTorch and the speech model. On a new install you then see **Preparing speech engines…** for up to about a minute while VoiceStudio checks which speech engines can run on this PC; later starts skip most of this.
4. Use the **workspace** in the main window. It contains every VoiceStudio feature (see *Features*).

Your work is saved in `%LOCALAPPDATA%\VU3INI_YourVoice\data`. Your settings are in `%APPDATA%\VU3INI_YourVoice\config.json`.

The footer always shows **By Sasanka Boruah -VU3INI**, the compute badge in the header shows where the voice model runs (CPU, GPU or Hybrid), and the live readout shows CPU, RAM and GPU memory.
