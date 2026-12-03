# Offline mode and privacy

**Offline-strict mode** is on by default. While it is on:

- The app, the engine and the embedded workspace can connect only to this computer (`127.0.0.1`).
- DNS lookups for internet hosts are refused.
- Hugging Face and Transformers run in offline mode and use only the bundled models.

To download extra models or check for updates, open **Settings › Updates & Network**, turn off offline-strict mode, and turn on the option you need. The engine restarts to apply the change.

Nothing you record, type or generate leaves your computer unless you export it yourself.
