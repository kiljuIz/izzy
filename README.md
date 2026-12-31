# VRAI — VRChat-Safe Local Computer Agent & WayVR Overlay for CachyOS

A lightweight, local computer-use AI assistant built for **CachyOS (Arch Linux)** with **Ryzen 7 5700X3D · 32 GB DDR4 · NVIDIA RTX 5070 (12 GB VRAM)**, designed for **VRChat (VR + Desktop)** and everyday desktop tasks.

## Dynamic Resource Scaling
- **Gaming / VRChat (Idle):** **0 MB VRAM · 0% CPU · ~45 MB RAM** (model unloaded).
- **Gaming / VRChat (Active):** `vrai-gaming` (`qwen3.5:4b`, `0 GPU`, `3 threads` at `Nice=19`, `think=false`) — automatically **unloads immediately (`keep_alive: 0`)** after replying.
- **Desktop (~1/4 of PC):** `vrai-desktop` (`qwen3.5:4b`, RTX 5070 ~3.8 GB VRAM, `4 threads`, 8K context, optional Deep Think toggle).
- **Background Guard (`vrai-guard.service`):** Scans `/proc` with zero subprocesses and immediately evicts Ollama VRAM the instant VRChat, SteamVR, WiVRn, Monado, ALVR, or any game starts.

## One-Command Install on CachyOS
```bash
bash install-vrai.sh
```

### After Installing
- **Desktop / WayVR:** Launch **VRAI Overlay** from your app menu or star it as a Favorite in **WayVR**.
- **Terminal:** `vrai-cli`, `vrai-cli status`, `vrai-cli unload`, or `vrai-cli "lower volume by 10"`.
- **Steam VRChat Launch Options (recommended):**
  ```bash
  ollama stop vrai-desktop; %command%
  ```
- **VRChat OSC:** Enable **Options → OSC → Enabled** in VRChat's radial menu for chatbox & avatar parameter control.

## Running Tests
```bash
python3 -m unittest discover -s tests -v
```
