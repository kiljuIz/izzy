"""Configuration management for Izzy (VRChat-safe local computer agent for CachyOS)."""

from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

CONFIG_DIR = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config")) / "izzy"
DATA_DIR = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local" / "share")) / "izzy"
CONFIG_PATH = CONFIG_DIR / "config.json"
NOTES_PATH = DATA_DIR / "notes.json"


@dataclass
class IzzyConfig:
    """User-editable settings tuned for CachyOS + Ryzen 5700X3D + 32GB RAM + RTX 5070."""

    ollama_url: str = "http://127.0.0.1:11434"
    base_model: str = "qwen3.5:4b"
    gaming_model: str = "izzy-gaming"
    desktop_model: str = "izzy-desktop"

    # Resource scaling
    gaming_keep_alive_mid_turn: str = "30s"
    desktop_keep_alive: str = "5m"
    gaming_num_thread: int = 3
    desktop_num_thread: int = 4
    gaming_num_ctx: int = 4096
    desktop_num_ctx: int = 8192

    # Behavior
    max_tool_steps: int = 6
    max_tool_output_chars: int = 3200
    max_history_messages: int = 24
    gaming_think: bool = False
    desktop_think: bool = False
    poll_interval_seconds: int = 4

    # Safety & approvals
    auto_approve_safe: bool = True
    auto_approve_osc: bool = False
    auto_approve_apps: bool = False
    # Shell commands and file writes ALWAYS require confirmation unless user explicitly flips this
    auto_approve_shell: bool = False

    # VRChat OSC
    osc_host: str = "127.0.0.1"
    osc_port: int = 9000

    # Extra process names (case-insensitive substring match against /proc/<pid>/comm or cmdline)
    extra_game_processes: list[str] = field(default_factory=list)

    @classmethod
    def load(cls, path: Path | None = None) -> "IzzyConfig":
        target = path or CONFIG_PATH
        cfg = cls()
        if target.exists():
            try:
                raw = json.loads(target.read_text(encoding="utf-8"))
                valid_fields = {f for f in asdict(cfg)}
                for k, v in raw.items():
                    if k in valid_fields:
                        setattr(cfg, k, v)
            except Exception:
                pass
        return cfg

    def save(self, path: Path | None = None) -> Path:
        target = path or CONFIG_PATH
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(asdict(self), indent=2) + "\n", encoding="utf-8")
        return target

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)
