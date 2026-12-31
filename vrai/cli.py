"""CLI & entrypoint for VRAI (interactive terminal agent, one-shot commands, status, unload, guard, GUI)."""

from __future__ import annotations

import argparse
import json
import sys
from typing import Any

from .agent import AgentCallbacks, VraiAgent
from .config import VraiConfig
from .guard import run_guard
from .monitor import (
    detect_gaming_proc,
    evict_all_models,
    get_ollama_loaded_models,
    read_gpu_stats,
    read_memory_stats,
)
from .safety import SafetyDecision
from .ui_gtk import run_gtk_overlay


def _cli_confirm(name: str, args: dict[str, Any], decision: SafetyDecision) -> bool:
    print(f"\n[CONFIRM] {decision.summary}", flush=True)
    print(f"          Reason: {decision.reason}", flush=True)
    try:
        ans = input("          Allow? [y/N]: ").strip().lower()
    except EOFError:
        return False
    return ans in {"y", "yes"}


def print_status(cfg: VraiConfig) -> int:
    det = detect_gaming_proc(cfg.extra_game_processes)
    mem = read_memory_stats()
    gpu = read_gpu_stats()
    loaded = get_ollama_loaded_models(cfg.ollama_url)

    status = {
        "detected_mode": det.label,
        "gaming_triggers": det.triggers,
        "active_model_choice": cfg.gaming_model if det.is_gaming else cfg.desktop_model,
        "ram": mem,
        "gpu": gpu,
        "ollama_loaded_models": [
            {
                "name": m.get("name"),
                "vram_mib": round(int(m.get("size_vram", 0) or 0) / (1024 * 1024)),
                "ram_mib": round(int(m.get("size", 0) or 0) / (1024 * 1024)),
            }
            for m in loaded
        ],
    }
    print(json.dumps(status, indent=2))
    return 0


def run_cli(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="vrai-cli",
        description="VRAI: VRChat-safe local computer agent for CachyOS.",
    )
    parser.add_argument("prompt", nargs="*", help="One-shot prompt, or subcommand: status | unload | guard | gui")
    parser.add_argument("--game", action="store_true", help="Force VRChat/Gaming CPU-only 0-VRAM mode")
    parser.add_argument("--desktop", action="store_true", help="Force Desktop RTX 5070 mode (~1/4 PC)")
    parser.add_argument("--think", action="store_true", help="Enable deep thinking mode on Desktop")
    parser.add_argument("--yes", action="store_true", help="Auto-approve non-blocked tool confirmations")
    args = parser.parse_args(argv)

    cfg = VraiConfig.load()

    if len(args.prompt) == 1:
        sub = args.prompt[0].lower()
        if sub == "status":
            return print_status(cfg)
        if sub == "unload":
            evicted = evict_all_models(cfg.ollama_url)
            print("Unloaded:", ", ".join(evicted) if evicted else "(none loaded)")
            return 0
        if sub == "guard":
            return run_guard()
        if sub == "gui":
            return run_gtk_overlay(cfg)

    agent = VraiAgent(cfg)
    if args.game:
        agent.mode_override = "game"
    elif args.desktop:
        agent.mode_override = "desktop"
    if args.think:
        agent.desktop_think = True

    callbacks = AgentCallbacks(
        on_token=lambda tok: print(tok, end="", flush=True),
        on_tool_event=lambda msg: print(f"\n  [{msg}]", flush=True),
        on_confirm=(lambda _n, _a, _d: True) if args.yes else _cli_confirm,
        on_status=lambda s: print(f"\r[{s}]", file=sys.stderr, flush=True),
    )

    if args.prompt:
        text = " ".join(args.prompt)
        agent.run_turn(text, callbacks=callbacks)
        print()
        return 0

    # Interactive terminal loop
    gaming, det = agent.resolve_mode()
    print(f"VRAI CLI — Current mode: {'VRChat/Gaming (0 VRAM)' if gaming else 'Desktop (RTX 5070 ~1/4 PC)'} [{det.label}]")
    print("Type 'exit' to quit, '/clear' to reset, '/status' to inspect hardware.\n")

    while True:
        try:
            line = input("You> ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            return 0
        if not line:
            continue
        if line.lower() in {"exit", "quit", "/quit"}:
            return 0
        if line == "/clear":
            agent.clear_history()
            print("[History cleared]")
            continue
        if line == "/status":
            print_status(cfg)
            continue

        print("AI> ", end="", flush=True)
        agent.run_turn(line, callbacks=callbacks)
        print("\n")


def main_gui() -> int:
    return run_gtk_overlay(VraiConfig.load())


if __name__ == "__main__":
    sys.exit(run_cli())
