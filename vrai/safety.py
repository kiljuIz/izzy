"""Three-tier safety classifier for local computer interaction."""

from __future__ import annotations

import re
from dataclasses import dataclass
from enum import Enum
from typing import Any

from .config import VraiConfig


class RiskTier(str, Enum):
    SAFE = "safe"        # Runs immediately without nagging
    CONFIRM = "confirm"  # Requires 1-click Allow / Deny in overlay or CLI
    BLOCKED = "blocked"  # Hard-blocked catastrophic patterns


@dataclass
class SafetyDecision:
    tier: RiskTier
    reason: str
    summary: str


# Hard-blocked catastrophic shell patterns
BLOCKED_SHELL_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"\brm\s+-[^\s]*r[^\s]*f[^\s]*\s+(/($|\s)|/\*|\$HOME\b|~/?($|\s))", re.I),
     "Blocked recursive forced deletion of root or home directory."),
    (re.compile(r"\brm\s+-[^\s]*f[^\s]*r[^\s]*\s+(/($|\s)|/\*|\$HOME\b|~/?($|\s))", re.I),
     "Blocked recursive forced deletion of root or home directory."),
    (re.compile(r"\bmkfs(\.[a-z0-9]+)?\b", re.I),
     "Blocked filesystem formatting command (mkfs)."),
    (re.compile(r"\bdd\s+.*\bof=/dev/(sd|nvme|vd|hd|loop)", re.I),
     "Blocked raw block device overwrite (dd to /dev/*)."),
    (re.compile(r":\(\)\s*\{\s*:\s*\|\s*:\s*&\s*\}\s*;\s*:"),
     "Blocked fork bomb pattern."),
    (re.compile(r"\bchmod\s+(-R\s+)?(777|000)\s+/($|\s)", re.I),
     "Blocked recursive permission destruction on root filesystem."),
    (re.compile(r"\b(curl|wget)\b[^|]*\|\s*(sudo\s+)?(ba)?sh\b", re.I),
     "Blocked piping remote script directly into a shell."),
]

# Extra-warning patterns that remain CONFIRM (never auto-approved even if auto_approve_shell=True)
HIGH_RISK_SHELL_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"\b(sudo|doas|pkexec)\b", re.I), "Elevated root privileges requested"),
    (re.compile(r"\b(shutdown|reboot|poweroff|systemctl\s+(reboot|poweroff|halt))\b", re.I),
     "System power/reboot action"),
    (re.compile(r"\b(kill|pkill|killall)\b.*(vrchat|vrserver|wayvr|wivrn|monado|steam)", re.I),
     "Would terminate VRChat / VR runtime / Steam"),
    (re.compile(r"\b(rm|mv|dd|shred|wipefs|pacman\s+-R|paru\s+-R)\b", re.I),
     "Modifies/removes files or packages"),
]

# Protected system directories for file_tool write/append
BLOCKED_WRITE_PREFIXES = (
    "/boot/",
    "/etc/",
    "/usr/",
    "/bin/",
    "/sbin/",
    "/lib/",
    "/sys/",
    "/proc/",
    "/dev/",
)


def evaluate_tool_call(
    tool_name: str,
    args: dict[str, Any],
    cfg: VraiConfig,
) -> SafetyDecision:
    """Classify a tool call into SAFE, CONFIRM, or BLOCKED with a VR-readable summary."""
    # Always-safe read-only or benign local utilities
    if tool_name in {"get_system_info", "control_audio_media", "take_screenshot", "web_tool", "notes_and_reminders"}:
        return SafetyDecision(RiskTier.SAFE, "Read-only or benign local utility", f"{tool_name}({args})")

    if tool_name == "clipboard_tool":
        action = str(args.get("action", "read")).lower()
        return SafetyDecision(
            RiskTier.SAFE,
            f"Clipboard {action}",
            f"Clipboard {action}",
        )

    if tool_name == "file_tool":
        action = str(args.get("action", "read")).lower()
        path = str(args.get("path", "")).strip()
        if action in {"list", "read", "search"}:
            return SafetyDecision(RiskTier.SAFE, "Read-only file operation", f"file_tool:{action} {path}")
        # Write / append (resolve symlinks & .. traversal before checking protected prefixes)
        import os
        from pathlib import Path

        try:
            norm = str(Path(os.path.expanduser(path)).resolve())
        except Exception:
            norm = path.replace("\\", "/")
        for prefix in BLOCKED_WRITE_PREFIXES:
            if norm == prefix.rstrip("/") or norm.startswith(prefix):
                return SafetyDecision(
                    RiskTier.BLOCKED,
                    f"Writing to protected system path ({prefix}) is blocked.",
                    f"Blocked write to {path}",
                )
        return SafetyDecision(
            RiskTier.CONFIRM,
            f"Will {action} file on disk",
            f"{action.upper()} file: {path}",
        )

    if tool_name == "app_and_window":
        action = str(args.get("action", "list_windows")).lower()
        target = str(args.get("target", "")).strip()
        if action == "list_windows":
            return SafetyDecision(RiskTier.SAFE, "Read-only window list", "List open windows")
        tier = RiskTier.SAFE if cfg.auto_approve_apps else RiskTier.CONFIRM
        return SafetyDecision(tier, f"Desktop action: {action}", f"{action}: {target}")

    if tool_name == "vrchat_osc":
        action = str(args.get("action", "chatbox")).lower()
        detail = str(args.get("text_or_param", ""))
        val = args.get("value", "")
        summary = f"VRChat OSC {action}: {detail}" + (f" = {val}" if val != "" else "")
        tier = RiskTier.SAFE if cfg.auto_approve_osc else RiskTier.CONFIRM
        return SafetyDecision(tier, "Sends live OSC packet to VRChat", summary)

    if tool_name == "run_shell":
        cmd = str(args.get("command", "")).strip()
        if not cmd:
            return SafetyDecision(RiskTier.BLOCKED, "Empty command", "Empty shell command")
        for pat, reason in BLOCKED_SHELL_PATTERNS:
            if pat.search(cmd):
                return SafetyDecision(RiskTier.BLOCKED, reason, f"BLOCKED: {cmd}")
        warnings = [msg for pat, msg in HIGH_RISK_SHELL_PATTERNS if pat.search(cmd)]
        if warnings:
            return SafetyDecision(
                RiskTier.CONFIRM,
                "CAUTION: " + "; ".join(warnings),
                f"Run shell: {cmd}",
            )
        tier = RiskTier.SAFE if cfg.auto_approve_shell else RiskTier.CONFIRM
        return SafetyDecision(tier, "Executes a shell command on your PC", f"Run shell: {cmd}")

    return SafetyDecision(RiskTier.CONFIRM, "Unknown tool call", f"{tool_name}({args})")
