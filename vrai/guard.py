"""Ultra-lightweight background VRAM guard daemon (~10MB RAM, zero subprocesses in idle).

Watches /proc every few seconds and immediately unloads any GPU-resident Ollama model
the moment VRChat, a VR runtime, or any game launches—even if the VRAI overlay is closed.
"""

from __future__ import annotations

import signal
import sys
import time

from .config import VraiConfig
from .monitor import detect_gaming_proc, evict_all_vram_models


def run_guard(poll_seconds: float | None = None) -> int:
    cfg = VraiConfig.load()
    interval = max(1.0, float(poll_seconds or cfg.poll_interval_seconds))
    running = True

    def _stop(_signum: int, _frame: object) -> None:
        nonlocal running
        running = False

    signal.signal(signal.SIGINT, _stop)
    signal.signal(signal.SIGTERM, _stop)

    was_gaming = False
    print(f"[vrai-guard] Watching /proc every {interval:g}s to protect RTX 5070 VRAM.", flush=True)

    while running:
        det = detect_gaming_proc(cfg.extra_game_processes)
        if det.is_gaming:
            # Always evict VRAM on transition OR periodically if desktop model was somehow reloaded
            evicted = evict_all_vram_models(cfg.ollama_url)
            if evicted:
                print(
                    f"[vrai-guard] Detected {det.label} ({', '.join(det.triggers)}); evicted VRAM models: {', '.join(evicted)}",
                    flush=True,
                )
            elif not was_gaming:
                print(f"[vrai-guard] Gaming/VR active ({', '.join(det.triggers)}); VRAM already clear.", flush=True)
            was_gaming = True
        else:
            if was_gaming:
                print("[vrai-guard] Returned to Desktop mode.", flush=True)
            was_gaming = False

        # Sleep in short slices so SIGTERM exits immediately
        slept = 0.0
        while running and slept < interval:
            step = min(0.5, interval - slept)
            time.sleep(step)
            slept += step

    print("[vrai-guard] Stopped cleanly.", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(run_guard())
