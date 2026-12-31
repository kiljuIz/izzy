#!/usr/bin/env python3
"""Builds the self-contained install-izzy.sh script from the tested izzy/ package."""

from __future__ import annotations

import base64
import io
import tarfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
PKG_DIR = ROOT / "izzy"
OUT_PATH = ROOT / "install-izzy.sh"

buf = io.BytesIO()
with tarfile.open(fileobj=buf, mode="w:gz") as tf:
    for p in sorted(PKG_DIR.glob("*.py")):
        tf.add(p, arcname=f"izzy/{p.name}")

b64_payload = base64.b64encode(buf.getvalue()).decode("ascii")
wrapped = "\n".join(b64_payload[i : i + 76] for i in range(0, len(b64_payload), 76))

INSTALLER = f'''#!/usr/bin/env bash
# ==============================================================================
# Izzy — VRChat-Safe Local Computer Agent & WayVR Overlay Installer (CachyOS)
# Tuned for: Ryzen 7 5700X3D · 32 GB DDR4 · NVIDIA RTX 5070 (12 GB VRAM)
# ==============================================================================
set -euo pipefail

USER_ONLY=0
SKIP_WAYVR=0
BASE_MODEL="qwen3.5:4b"

for arg in "$@"; do
  case "$arg" in
    --user-only) USER_ONLY=1 ;;
    --skip-wayvr) SKIP_WAYVR=1 ;;
    --model=*) BASE_MODEL="${{arg#--model=}}" ;;
    -h|--help)
      echo "Usage: bash install-izzy.sh [--user-only] [--skip-wayvr] [--model=qwen3.5:4b]"
      exit 0
      ;;
  esac
done

DATA_HOME="${{XDG_DATA_HOME:-$HOME/.local/share}}/izzy"
CONFIG_HOME="${{XDG_CONFIG_HOME:-$HOME/.config}}/izzy"
BIN_DIR="$HOME/.local/bin"
APP_DIR="${{XDG_DATA_HOME:-$HOME/.local/share}}/applications"
USER_SYSTEMD_DIR="${{XDG_CONFIG_HOME:-$HOME/.config}}/systemd/user"

echo "==> Installing Izzy into $DATA_HOME"
mkdir -p "$DATA_HOME/pkg" "$CONFIG_HOME" "$BIN_DIR" "$APP_DIR" "$USER_SYSTEMD_DIR"

# 1. Extract verified Python package
base64 -d <<'__IZZY_TARBALL__' | tar -xzf - -C "$DATA_HOME/pkg"
{wrapped}
__IZZY_TARBALL__

# 2. Create CLI, GUI, and Guard launcher executables
cat <<EOF > "$BIN_DIR/izzy"
#!/usr/bin/env bash
export PYTHONPATH="$DATA_HOME/pkg\\${{PYTHONPATH:+:\\$PYTHONPATH}}"
exec python3 -c "import sys; from izzy.cli import main_gui; sys.exit(main_gui())" "\\$@"
EOF

cat <<EOF > "$BIN_DIR/izzy-cli"
#!/usr/bin/env bash
export PYTHONPATH="$DATA_HOME/pkg\\${{PYTHONPATH:+:\\$PYTHONPATH}}"
exec python3 -m izzy.cli "\\$@"
EOF

cat <<EOF > "$BIN_DIR/izzy-guard"
#!/usr/bin/env bash
export PYTHONPATH="$DATA_HOME/pkg\\${{PYTHONPATH:+:\\$PYTHONPATH}}"
exec python3 -m izzy.guard "\\$@"
EOF

chmod +x "$BIN_DIR/izzy" "$BIN_DIR/izzy-cli" "$BIN_DIR/izzy-guard"

# 3. Desktop entry (KDE Plasma 6 Start Menu / KRunner & WayVR native app launcher)
cat <<EOF > "$APP_DIR/izzy.desktop"
[Desktop Entry]
Type=Application
Name=Izzy
GenericName=Local AI Computer Agent
Comment=VRChat-safe local AI assistant (0 VRAM in VR, ~1/4 PC on Desktop)
Exec=$BIN_DIR/izzy
Icon=utilities-terminal
Terminal=false
StartupNotify=true
StartupWMClass=org.izzy.overlay
Categories=Utility;System;
Keywords=ai;llm;vr;vrchat;assistant;ollama;izzy;
EOF

# KDE Autostart entry (visible in KDE System Settings -> Autostart)
AUTOSTART_DIR="${{XDG_CONFIG_HOME:-$HOME/.config}}/autostart"
mkdir -p "$AUTOSTART_DIR"
cp "$APP_DIR/izzy.desktop" "$AUTOSTART_DIR/izzy.desktop"

# Refresh KDE Plasma 6 & XDG desktop menu caches so Izzy appears immediately
update-desktop-database "$APP_DIR" 2>/dev/null || true
kbuildsycoca6 2>/dev/null || true

# 4. Background VRAM Guard user service (~10MB RAM, zero subprocesses idle)
cat <<EOF > "$USER_SYSTEMD_DIR/izzy-guard.service"
[Unit]
Description=Izzy VRChat/Gaming VRAM Guard (auto-evicts Ollama VRAM when a game starts)
After=default.target

[Service]
Type=simple
ExecStart=$BIN_DIR/izzy-guard
Restart=on-failure
RestartSec=5
Nice=19

[Install]
WantedBy=default.target
EOF

# 5. Clean uninstaller helper
cat <<EOF > "$DATA_HOME/uninstall.sh"
#!/usr/bin/env bash
set -euo pipefail
systemctl --user disable --now izzy-guard.service 2>/dev/null || true
rm -f "$USER_SYSTEMD_DIR/izzy-guard.service" "$APP_DIR/izzy.desktop" \\
      "$AUTOSTART_DIR/izzy.desktop" "$BIN_DIR/izzy" "$BIN_DIR/izzy-cli" "$BIN_DIR/izzy-guard"
kbuildsycoca6 2>/dev/null || true
rm -rf "$DATA_HOME"
echo "Izzy removed. (Config kept in $CONFIG_HOME; remove manually if desired.)"
EOF
chmod +x "$DATA_HOME/uninstall.sh"

# Write default config if not already present
if [[ ! -f "$CONFIG_HOME/config.json" ]]; then
  PYTHONPATH="$DATA_HOME/pkg" python3 -c "from izzy.config import IzzyConfig; cfg = IzzyConfig(base_model='$BASE_MODEL'); cfg.save()"
fi

if [[ "$USER_ONLY" -eq 1 ]]; then
  echo "==> User-only install complete! Run: $BIN_DIR/izzy-cli status"
  exit 0
fi

# 6. Install CachyOS system packages (Ollama CUDA, GTK4, PipeWire/media/clipboard/screenshot)
echo "==> Installing CachyOS dependencies (ollama-cuda, gtk4, wl-clipboard, playerctl, libnotify, grim)..."
sudo pacman -S --needed --noconfirm \\
  ollama-cuda python-gobject gtk4 wl-clipboard playerctl libnotify grim

# Optional WayVR install via paru
if [[ "$SKIP_WAYVR" -eq 0 ]] && ! command -v wayvr >/dev/null 2>&1; then
  if command -v paru >/dev/null 2>&1; then
    echo "==> Installing WayVR (Linux VR Overlay for SteamVR / WiVRn / Monado / ALVR)..."
    paru -S --needed wayvr || echo "[warn] Skipped WayVR AUR install; grab the AppImage from https://github.com/wayvr-org/wayvr/releases"
  else
    echo "[info] paru not found. Install WayVR from https://github.com/wayvr-org/wayvr/releases"
  fi
fi

# 7. Configure Ollama systemd priority so VRChat ALWAYS gets CPU & disk priority first
echo "==> Configuring Ollama systemd service (Nice=19, IOSchedulingClass=idle, max 1 loaded model)..."
sudo mkdir -p /etc/systemd/system/ollama.service.d
sudo tee /etc/systemd/system/ollama.service.d/izzy.conf >/dev/null <<'EOF'
[Service]
Nice=19
IOSchedulingClass=idle
Environment="OLLAMA_MAX_LOADED_MODELS=1"
EOF

sudo systemctl daemon-reload
sudo systemctl enable --now ollama

# Wait briefly for Ollama daemon to listen
for _ in $(seq 1 15); do
  curl -sf http://127.0.0.1:11434/api/version >/dev/null && break
  sleep 1
done

# 8. Pull ONE compact multimodal + tool-calling base model and build BOTH profiles
echo "==> Pulling $BASE_MODEL (one download shared by both profiles)..."
ollama pull "$BASE_MODEL"

TMP_DIR="$(mktemp -d)"
trap 'rm -rf "$TMP_DIR"' EXIT

cat <<EOF > "$TMP_DIR/Modelfile.gaming"
FROM $BASE_MODEL
PARAMETER num_gpu 0
PARAMETER num_thread 3
PARAMETER num_ctx 4096
EOF

cat <<EOF > "$TMP_DIR/Modelfile.desktop"
FROM $BASE_MODEL
PARAMETER num_gpu 99
PARAMETER num_thread 4
PARAMETER num_ctx 8192
EOF

echo "==> Creating izzy-gaming (0 VRAM · 3T CPU · 4K ctx) and izzy-desktop (RTX 5070 ~1/4 PC · 4T · 8K ctx)..."
ollama create izzy-gaming -f "$TMP_DIR/Modelfile.gaming"
ollama create izzy-desktop -f "$TMP_DIR/Modelfile.desktop"

# 9. Enable background VRAM guard user service
systemctl --user daemon-reload || true
systemctl --user enable --now izzy-guard.service || true

echo ""
echo "=============================================================================="
echo " Izzy installed successfully!"
echo "=============================================================================="
echo "  • Desktop / WayVR Overlay : Open 'Izzy' from your app menu (or run: izzy)"
echo "  • Terminal CLI            : izzy-cli  |  izzy-cli status  |  izzy-cli \"pause music\""
echo "  • Background VRAM Guard   : systemctl --user status izzy-guard"
echo "  • Config file             : $CONFIG_HOME/config.json"
echo "  • Uninstall anytime       : bash $DATA_HOME/uninstall.sh"
echo ""
echo " VRChat + WayVR Tips:"
echo "  1. In Steam -> VRChat -> Properties -> Launch Options, prepend:"
echo "       ollama stop izzy-desktop; %command%"
echo "  2. In WayVR, open the App Launcher -> star 'Izzy' as a Favorite."
echo "  3. Tap WayVR's mic icon on the taskbar to speak prompts hands-free in VR."
echo "     (Set WayVR Speech-to-Text to CPU in WayVR Settings to keep 100% VRAM free.)"
echo "  4. In VRChat, enable OSC in the Action Menu (Options -> OSC -> Enabled)"
echo "     so Izzy can post to your chatbox or toggle avatar parameters!"
echo "=============================================================================="
'''

OUT_PATH.write_text(INSTALLER, encoding="utf-8")
OUT_PATH.chmod(0o755)
print(f"Built {OUT_PATH} ({OUT_PATH.stat().st_size} bytes)")
