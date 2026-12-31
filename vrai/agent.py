"""Streaming Ollama agent loop with native tool calling, vision, safety gates, and VRChat resource scaling."""

from __future__ import annotations

import json
import threading
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Any, Callable

from .config import VraiConfig
from .monitor import (
    GameDetectionResult,
    detect_gaming_proc,
    evict_all_vram_models,
    unload_ollama_model,
)
from .safety import RiskTier, SafetyDecision, evaluate_tool_call
from .tools import TOOL_SCHEMAS, ToolExecutor

SYSTEM_PROMPT = """You are VRAI, a concise, capable local AI assistant running on the user's CachyOS Linux PC (Ryzen 7 5700X3D, 32GB RAM, NVIDIA RTX 5070).
Rules:
- Keep answers crisp and easy to read in a VR headset overlay (short paragraphs or brief bullets) unless the user asks for deep detail.
- You can interact directly with the user's computer using your tools. Prefer specific tools (audio/media, system info, files, clipboard, apps, screenshot, web, VRChat OSC, notes/reminders) over run_shell when one fits; use run_shell for anything else on the system.
- When asked what is on screen or about a visible error, call take_screenshot.
- Never fabricate tool output. If a tool fails or the user denies permission, acknowledge it concisely.
"""


@dataclass
class AgentCallbacks:
    on_token: Callable[[str], None] = lambda _t: None
    on_thinking: Callable[[str], None] = lambda _t: None
    on_tool_event: Callable[[str], None] = lambda _msg: None
    on_confirm: Callable[[str, dict[str, Any], SafetyDecision], bool] = lambda _n, _a, _d: False
    on_status: Callable[[str], None] = lambda _s: None


class VraiAgent:
    """Manages conversation history, dynamic resource scaling, and multi-step tool execution."""

    def __init__(
        self,
        cfg: VraiConfig,
        executor: ToolExecutor | None = None,
    ) -> None:
        self.cfg = cfg
        self.executor = executor or ToolExecutor(cfg)
        self.mode_override: str = "auto"  # "auto" | "game" | "desktop"
        self.desktop_think: bool = cfg.desktop_think
        self.history: list[dict[str, Any]] = [{"role": "system", "content": SYSTEM_PROMPT}]
        self.last_assistant_reply: str = ""
        self._cancel = threading.Event()
        self._lock = threading.Lock()

    def clear_history(self) -> None:
        with self._lock:
            self.history = [{"role": "system", "content": SYSTEM_PROMPT}]
            self.last_assistant_reply = ""

    def cancel(self) -> None:
        self._cancel.set()

    def resolve_mode(self) -> tuple[bool, GameDetectionResult]:
        det = detect_gaming_proc(self.cfg.extra_game_processes)
        if self.mode_override == "game":
            return True, GameDetectionResult(True, det.is_vr, det.triggers or ["manual"])
        if self.mode_override == "desktop":
            return False, det
        return det.is_gaming, det

    def _prune_history(self) -> None:
        """Keep history within bounds and strip stale base64 images from older turns."""
        if len(self.history) > 3:
            for msg in self.history[1:-2]:
                if "images" in msg:
                    msg.pop("images", None)

        max_msgs = max(6, self.cfg.max_history_messages)
        if len(self.history) <= max_msgs + 1:
            return

        # Keep system prompt + newest slice starting cleanly at a user message
        tail = self.history[-max_msgs:]
        start_idx = 0
        for i, m in enumerate(tail):
            if m.get("role") == "user":
                start_idx = i
                break
        self.history = [self.history[0]] + tail[start_idx:]

    def _call_ollama_stream(
        self,
        model: str,
        keep_alive: str | int,
        think: bool,
        callbacks: AgentCallbacks,
    ) -> tuple[str, list[dict[str, Any]]]:
        """Stream one /api/chat round from Ollama; returns (assistant_content, tool_calls)."""
        url = f"{self.cfg.ollama_url.rstrip('/')}/api/chat"
        payload: dict[str, Any] = {
            "model": model,
            "messages": self.history,
            "tools": TOOL_SCHEMAS,
            "stream": True,
            "keep_alive": keep_alive,
            "think": think,
        }
        body = json.dumps(payload).encode("utf-8")
        req = urllib.request.Request(
            url,
            data=body,
            headers={"Content-Type": "application/json"},
            method="POST",
        )

        content_parts: list[str] = []
        tool_calls: list[dict[str, Any]] = []

        with urllib.request.urlopen(req, timeout=180) as resp:
            for raw_line in resp:
                if self._cancel.is_set():
                    break
                line = raw_line.decode("utf-8", errors="replace").strip()
                if not line:
                    continue
                chunk = json.loads(line)
                msg = chunk.get("message") or {}

                thinking_tok = msg.get("thinking")
                if thinking_tok:
                    callbacks.on_thinking(thinking_tok)

                token = msg.get("content")
                if token:
                    content_parts.append(token)
                    callbacks.on_token(token)

                if msg.get("tool_calls"):
                    tool_calls.extend(msg["tool_calls"])

                if chunk.get("done"):
                    break

        return "".join(content_parts), tool_calls

    def run_turn(
        self,
        user_text: str,
        callbacks: AgentCallbacks | None = None,
        images_b64: list[str] | None = None,
    ) -> str:
        """Execute one full user turn (including multi-step tool calling) with automatic resource scaling."""
        cb = callbacks or AgentCallbacks()
        self._cancel.clear()

        gaming, det = self.resolve_mode()
        model = self.cfg.gaming_model if gaming else self.cfg.desktop_model
        think = self.cfg.gaming_think if gaming else self.desktop_think
        # Keep model warm briefly between tool steps, then immediately unload on gaming finish
        step_keep_alive: str | int = self.cfg.gaming_keep_alive_mid_turn if gaming else self.cfg.desktop_keep_alive

        if gaming:
            evicted = evict_all_vram_models(self.cfg.ollama_url)
            if evicted:
                cb.on_status(f"Freed VRAM ({', '.join(evicted)}) before gaming turn")
            cb.on_status(f"Running on CPU ({self.cfg.gaming_num_thread}T · 0 VRAM · {det.label})")
        else:
            cb.on_status("Running on RTX 5070 (~1/4 PC)")

        user_msg: dict[str, Any] = {"role": "user", "content": user_text}
        if images_b64:
            user_msg["images"] = images_b64

        with self._lock:
            self.history.append(user_msg)
            self._prune_history()

        final_reply_parts: list[str] = []

        try:
            for step in range(self.cfg.max_tool_steps):
                if self._cancel.is_set():
                    break

                try:
                    content, tool_calls = self._call_ollama_stream(model, step_keep_alive, think, cb)
                except urllib.error.URLError as exc:
                    err = f"[Ollama connection error: {exc.reason}. Is `ollama` running?]"
                    cb.on_token(err)
                    return err
                except Exception as exc:
                    err = f"[Error: {exc}]"
                    cb.on_token(err)
                    return err

                assistant_msg: dict[str, Any] = {"role": "assistant", "content": content}
                if tool_calls:
                    assistant_msg["tool_calls"] = tool_calls
                with self._lock:
                    self.history.append(assistant_msg)

                if content:
                    final_reply_parts.append(content)

                if not tool_calls or self._cancel.is_set():
                    break

                # Execute each requested tool call through the 3-tier safety engine
                for call in tool_calls:
                    if self._cancel.is_set():
                        break
                    fn = call.get("function") or {}
                    tool_name = str(fn.get("name", ""))
                    raw_args = fn.get("arguments", {})
                    if isinstance(raw_args, str):
                        try:
                            args = json.loads(raw_args)
                        except Exception:
                            args = {}
                    else:
                        args = dict(raw_args or {})

                    decision = evaluate_tool_call(tool_name, args, self.cfg)

                    if decision.tier == RiskTier.BLOCKED:
                        cb.on_tool_event(f"BLOCKED: {decision.summary} ({decision.reason})")
                        tool_text = f"Blocked by safety policy: {decision.reason}"
                        image_b64 = None
                    elif decision.tier == RiskTier.CONFIRM:
                        cb.on_tool_event(f"Waiting for approval: {decision.summary}")
                        approved = cb.on_confirm(tool_name, args, decision)
                        if not approved:
                            cb.on_tool_event(f"Denied: {decision.summary}")
                            tool_text = "User denied permission to run this action."
                            image_b64 = None
                        else:
                            cb.on_tool_event(f"Running {tool_name}...")
                            res = self.executor.execute(tool_name, args)
                            cb.on_tool_event(f"Done: {tool_name}")
                            tool_text = res.text
                            image_b64 = res.image_b64
                    else:
                        cb.on_tool_event(f"Running {tool_name}...")
                        res = self.executor.execute(tool_name, args)
                        cb.on_tool_event(f"Done: {tool_name}")
                        tool_text = res.text
                        image_b64 = res.image_b64

                    with self._lock:
                        self.history.append({
                            "role": "tool",
                            "tool_name": tool_name,
                            "content": tool_text,
                        })
                        if image_b64:
                            # Inject image on a user message for universal Ollama vision compatibility
                            self.history.append({
                                "role": "user",
                                "content": "Here is the captured screenshot from take_screenshot. Inspect it to answer my request.",
                                "images": [image_b64],
                            })

                # Separate any post-tool text cleanly if model already emitted preamble text
                if content and not content.endswith("\n"):
                    cb.on_token("\n")

            final_text = "".join(final_reply_parts).strip()
            self.last_assistant_reply = final_text
            return final_text
        finally:
            if gaming:
                # Immediately drop back to minimum resources (0 VRAM, ~0 RAM, 0% CPU)
                unload_ollama_model(self.cfg.ollama_url, model)
                cb.on_status("Idle (VRChat safe · model unloaded · 0 VRAM)")
            else:
                cb.on_status("Ready (Desktop · RTX 5070 ~1/4 PC)")
