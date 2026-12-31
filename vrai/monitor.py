"""Zero-subprocess /proc game & VR detector, system telemetry, and Ollama memory manager."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Any

# Exact process names (/proc/<pid>/comm) that indicate VR or active gaming on CachyOS
EXACT_VR_OR_GAME_COMMS = frozenset({
    "vrserver",
    "vrcompositor",
    "vrmonitor",
    "monado-service",
    "wivrn-server",
    "alvr_dashboard",
    "alvr_launcher",
    "gamescope",
    "reaper",
    "wineserver",
})

# Substrings checked against /proc/<pid>/cmdline (lowercased)
CMDLINE_GAME_MARKERS = (
    "vrchat.exe",
    "steamlaunch appid=",
    "lutris-wrapper",
)


@dataclass
class GameDetectionResult:
    is_gaming: bool
    is_vr: bool
    triggers: list[str]

    @property
    def label(self) -> str:
        if self.is_vr:
            return "VR / VRChat"
        if self.is_gaming:
            return "Gaming"
        return "Desktop"


def detect_gaming_proc(
    extra_processes: list[str] | None = None,
    proc_root: Path = Path("/proc"),
) -> GameDetectionResult:
    """Fast, zero-subprocess scan of /proc to detect VRChat, VR runtimes, or active games.

    Reading /proc directly avoids spawning pgrep every few seconds, preventing micro-stutters
    in VRChat frame pacing.
    """
    triggers: list[str] = []
    is_vr = False
    extras = tuple(p.lower() for p in (extra_processes or []) if p.strip())

    try:
        entries = os.scandir(proc_root)
    except OSError:
        return GameDetectionResult(False, False, [])

    with entries:
        for entry in entries:
            if not entry.name.isdigit():
                continue
            pdir = Path(entry.path)
            try:
                comm = (pdir / "comm").read_text(encoding="utf-8", errors="ignore").strip().lower()
            except OSError:
                continue

            if comm in EXACT_VR_OR_GAME_COMMS:
                triggers.append(comm)
                if comm in {"vrserver", "vrcompositor", "monado-service", "wivrn-server", "alvr_dashboard"}:
                    is_vr = True
                continue

            if extras and any(ex in comm for ex in extras):
                triggers.append(comm)
                continue

            # Check cmdline only for Wine/Proton/Steam wrappers or user-specified extras
            if comm.endswith(".exe") or "wine" in comm or "proton" in comm or "steam" in comm or extras:
                try:
                    raw_cmd = (pdir / "cmdline").read_bytes()
                    cmdline = raw_cmd.replace(b"\x00", b" ").decode("utf-8", errors="ignore").lower()
                except OSError:
                    continue

                for marker in CMDLINE_GAME_MARKERS:
                    if marker in cmdline:
                        triggers.append(marker)
                        if "vrchat" in marker:
                            is_vr = True
                        break
                else:
                    if extras:
                        for ex in extras:
                            if ex in cmdline:
                                triggers.append(ex)
                                break

    # Optional GameMode check via dbus/gamemoded only if nothing found yet and gamemoded exists
    if not triggers and shutil.which("gamemoded"):
        try:
            res = subprocess.run(
                ["gamemoded", "-s"],
                capture_output=True,
                text=True,
                timeout=0.5,
            )
            if "is active" in res.stdout.lower():
                triggers.append("gamemoded")
        except Exception:
            pass

    unique_triggers = sorted(set(triggers))
    return GameDetectionResult(
        is_gaming=bool(unique_triggers),
        is_vr=is_vr,
        triggers=unique_triggers,
    )


def get_ollama_loaded_models(ollama_url: str, timeout: float = 2.0) -> list[dict[str, Any]]:
    """Query Ollama /api/ps for currently loaded models and their VRAM/RAM footprints."""
    url = f"{ollama_url.rstrip('/')}/api/ps"
    req = urllib.request.Request(url, method="GET")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            return data.get("models", [])
    except Exception:
        return []


def unload_ollama_model(ollama_url: str, model_name: str, timeout: float = 3.0) -> bool:
    """Immediately unload a model from VRAM/RAM via Ollama's HTTP API (keep_alive=0)."""
    url = f"{ollama_url.rstrip('/')}/api/chat"
    payload = json.dumps({"model": model_name, "messages": [], "keep_alive": 0}).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=payload,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            resp.read()
        return True
    except Exception:
        return False


def evict_all_vram_models(ollama_url: str) -> list[str]:
    """Unload any Ollama model currently occupying GPU VRAM (size_vram > 0)."""
    evicted: list[str] = []
    for m in get_ollama_loaded_models(ollama_url):
        name = m.get("name") or m.get("model")
        vram = int(m.get("size_vram", 0) or 0)
        if name and vram > 0:
            if unload_ollama_model(ollama_url, name):
                evicted.append(name)
    return evicted


def evict_all_models(ollama_url: str) -> list[str]:
    """Unload all currently loaded Ollama models from both RAM and VRAM."""
    evicted: list[str] = []
    for m in get_ollama_loaded_models(ollama_url):
        name = m.get("name") or m.get("model")
        if name and unload_ollama_model(ollama_url, name):
            evicted.append(name)
    return evicted


def read_memory_stats() -> dict[str, float]:
    """Read system RAM usage from /proc/meminfo (in GiB)."""
    info: dict[str, int] = {}
    try:
        for line in Path("/proc/meminfo").read_text(encoding="utf-8").splitlines():
            parts = line.split(":")
            if len(parts) == 2:
                val = parts[1].strip().split()[0]
                if val.isdigit():
                    info[parts[0].strip()] = int(val)
    except OSError:
        return {}
    total_kb = info.get("MemTotal", 0)
    avail_kb = info.get("MemAvailable", 0)
    used_kb = max(0, total_kb - avail_kb)
    return {
        "total_gib": round(total_kb / (1024 * 1024), 2),
        "used_gib": round(used_kb / (1024 * 1024), 2),
        "available_gib": round(avail_kb / (1024 * 1024), 2),
    }


def read_gpu_stats() -> dict[str, Any]:
    """Query NVIDIA GPU stats via nvidia-smi if available."""
    if not shutil.which("nvidia-smi"):
        return {"available": False}
    try:
        res = subprocess.run(
            [
                "nvidia-smi",
                "--query-gpu=name,utilization.gpu,memory.used,memory.total,temperature.gpu,power.draw",
                "--format=csv,noheader,nounits",
            ],
            capture_output=True,
            text=True,
            timeout=2.0,
        )
        if res.returncode != 0 or not res.stdout.strip():
            return {"available": False}
        parts = [p.strip() for p in res.stdout.strip().splitlines()[0].split(",")]
        return {
            "available": True,
            "name": parts[0],
            "gpu_util_pct": parts[1],
            "vram_used_mib": parts[2],
            "vram_total_mib": parts[3],
            "temp_c": parts[4],
            "power_w": parts[5] if len(parts) > 5 else "n/a",
        }
    except Exception:
        return {"available": False}
