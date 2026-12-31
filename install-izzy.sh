#!/usr/bin/env bash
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
    --model=*) BASE_MODEL="${arg#--model=}" ;;
    -h|--help)
      echo "Usage: bash install-izzy.sh [--user-only] [--skip-wayvr] [--model=qwen3.5:4b]"
      exit 0
      ;;
  esac
done

DATA_HOME="${XDG_DATA_HOME:-$HOME/.local/share}/izzy"
CONFIG_HOME="${XDG_CONFIG_HOME:-$HOME/.config}/izzy"
BIN_DIR="$HOME/.local/bin"
APP_DIR="${XDG_DATA_HOME:-$HOME/.local/share}/applications"
USER_SYSTEMD_DIR="${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user"

echo "==> Installing Izzy into $DATA_HOME"
mkdir -p "$DATA_HOME/pkg" "$CONFIG_HOME" "$BIN_DIR" "$APP_DIR" "$USER_SYSTEMD_DIR"

# 1. Extract verified Python package
base64 -d <<'__IZZY_TARBALL__' | tar -xzf - -C "$DATA_HOME/pkg"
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
4DYAuAEA
__IZZY_TARBALL__

# 2. Create CLI, GUI, and Guard launcher executables
cat <<EOF > "$BIN_DIR/izzy"
#!/usr/bin/env bash
export PYTHONPATH="$DATA_HOME/pkg\${PYTHONPATH:+:\$PYTHONPATH}"
exec python3 -c "import sys; from izzy.cli import main_gui; sys.exit(main_gui())" "\$@"
EOF

cat <<EOF > "$BIN_DIR/izzy-cli"
#!/usr/bin/env bash
export PYTHONPATH="$DATA_HOME/pkg\${PYTHONPATH:+:\$PYTHONPATH}"
exec python3 -m izzy.cli "\$@"
EOF

cat <<EOF > "$BIN_DIR/izzy-guard"
#!/usr/bin/env bash
export PYTHONPATH="$DATA_HOME/pkg\${PYTHONPATH:+:\$PYTHONPATH}"
exec python3 -m izzy.guard "\$@"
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
AUTOSTART_DIR="${XDG_CONFIG_HOME:-$HOME/.config}/autostart"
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
rm -f "$USER_SYSTEMD_DIR/izzy-guard.service" "$APP_DIR/izzy.desktop" \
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
sudo pacman -S --needed --noconfirm \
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
echo "  • Terminal CLI            : izzy-cli  |  izzy-cli status  |  izzy-cli "pause music""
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
