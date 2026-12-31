"""Curated 10-tool computer interaction suite tuned for small local LLMs (Qwen3.5-4B) on CachyOS."""

from __future__ import annotations

import base64
import html
import json
import os
import re
import shutil
import subprocess
import tempfile
import threading
import time
import urllib.parse
import urllib.request
from dataclasses import dataclass
from datetime import datetime
from html.parser import HTMLParser
from pathlib import Path
from typing import Any, Callable

from .config import NOTES_PATH, IzzyConfig
from .monitor import (
    detect_gaming_proc,
    get_ollama_loaded_models,
    read_gpu_stats,
    read_memory_stats,
)
from .osc import send_vrchat_chatbox, send_vrchat_parameter, send_vrchat_typing


@dataclass
class ToolResult:
    text: str
    image_b64: str | None = None
    ok: bool = True


# Compact, unambiguous Ollama tool schemas optimized for 4B-class tool-calling accuracy
TOOL_SCHEMAS: list[dict[str, Any]] = [
    {
        "type": "function",
        "function": {
            "name": "get_system_info",
            "description": "Get live PC stats: CPU load, RAM, NVIDIA GPU/VRAM/temp, running processes, disk space, or gaming/VR status.",
            "parameters": {
                "type": "object",
                "properties": {
                    "scope": {
                        "type": "string",
                        "enum": ["summary", "gpu", "processes", "disk", "network"],
                        "description": "Which stats to inspect (default: summary).",
                    }
                },
                "required": [],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "control_audio_media",
            "description": "Control system volume, mute, microphone mute, or music/media playback (Spotify, browser, etc.).",
            "parameters": {
                "type": "object",
                "properties": {
                    "action": {
                        "type": "string",
                        "enum": [
                            "volume_get",
                            "volume_set",
                            "volume_up",
                            "volume_down",
                            "mute_toggle",
                            "mic_mute_toggle",
                            "media_play_pause",
                            "media_next",
                            "media_prev",
                            "media_status",
                        ],
                        "description": "Audio or media action to perform.",
                    },
                    "value": {
                        "type": "integer",
                        "description": "Volume percent (0-100) for volume_set or step percent (default 5) for volume_up/down.",
                    },
                    "target": {
                        "type": "string",
                        "description": "Optional media player name (e.g. 'spotify', 'firefox') for media actions.",
                    },
                },
                "required": ["action"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "clipboard_tool",
            "description": "Read from or write text to the system clipboard.",
            "parameters": {
                "type": "object",
                "properties": {
                    "action": {"type": "string", "enum": ["read", "write"]},
                    "text": {"type": "string", "description": "Text to copy when action is 'write'."},
                },
                "required": ["action"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "file_tool",
            "description": "List directories, read text files, search files/text, or write/append text files.",
            "parameters": {
                "type": "object",
                "properties": {
                    "action": {"type": "string", "enum": ["list", "read", "search", "write", "append"]},
                    "path": {"type": "string", "description": "File or directory path (supports ~)."},
                    "content": {"type": "string", "description": "Text content for write/append."},
                    "query": {"type": "string", "description": "Search term when action is 'search'."},
                    "start_line": {"type": "integer", "description": "1-based start line for read."},
                    "end_line": {"type": "integer", "description": "1-based end line for read."},
                },
                "required": ["action", "path"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "app_and_window",
            "description": "Launch an app, open a website URL, list open desktop windows, or focus a window.",
            "parameters": {
                "type": "object",
                "properties": {
                    "action": {"type": "string", "enum": ["launch", "open_url", "list_windows", "focus_window"]},
                    "target": {"type": "string", "description": "App command/name, URL, or window title substring."},
                },
                "required": ["action"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "take_screenshot",
            "description": "Capture the user's current screen so you can see what is displayed (errors, menus, text, games).",
            "parameters": {
                "type": "object",
                "properties": {
                    "monitor": {"type": "string", "description": "Optional monitor name (leave empty for full desktop)."}
                },
                "required": [],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "web_tool",
            "description": "Search the web or read the text content of a webpage URL.",
            "parameters": {
                "type": "object",
                "properties": {
                    "action": {"type": "string", "enum": ["search", "fetch"]},
                    "query_or_url": {"type": "string", "description": "Search query for 'search', or http(s) URL for 'fetch'."},
                },
                "required": ["action", "query_or_url"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "vrchat_osc",
            "description": "Send a message to VRChat's chatbox, toggle typing indicator, or set an avatar OSC parameter.",
            "parameters": {
                "type": "object",
                "properties": {
                    "action": {"type": "string", "enum": ["chatbox", "typing", "parameter"]},
                    "text_or_param": {"type": "string", "description": "Chatbox text or avatar parameter name."},
                    "value": {"type": "string", "description": "Parameter value (true/false/number) or typing state."},
                },
                "required": ["action"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "notes_and_reminders",
            "description": "Save/list/delete persistent local notes, or set a timed reminder that pops up in Desktop & WayVR.",
            "parameters": {
                "type": "object",
                "properties": {
                    "action": {"type": "string", "enum": ["save_note", "list_notes", "delete_note", "remind"]},
                    "text": {"type": "string", "description": "Note text, reminder message, or note ID (for delete_note)."},
                    "delay_minutes": {"type": "number", "description": "Minutes until reminder fires (for 'remind')."},
                },
                "required": ["action"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "run_shell",
            "description": "Run any Linux bash command on CachyOS to interact with apps, settings, scripts, git, pacman, etc.",
            "parameters": {
                "type": "object",
                "properties": {
                    "command": {"type": "string", "description": "Bash command to execute."},
                    "cwd": {"type": "string", "description": "Optional working directory (default: ~)."},
                },
                "required": ["command"],
            },
        },
    },
]


class _HTMLTextExtractor(HTMLParser):
    """Minimal stdlib HTML-to-text converter stripping script/style tags."""

    def __init__(self) -> None:
        super().__init__()
        self._skip = 0
        self._parts: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in {"script", "style", "noscript", "svg"}:
            self._skip += 1
        elif tag in {"p", "div", "br", "li", "tr", "h1", "h2", "h3", "h4"}:
            self._parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        if tag in {"script", "style", "noscript", "svg"} and self._skip > 0:
            self._skip -= 1

    def handle_data(self, data: str) -> None:
        if self._skip == 0:
            s = data.strip()
            if s:
                self._parts.append(s + " ")

    def get_text(self) -> str:
        raw = html.unescape("".join(self._parts))
        lines = [re.sub(r"\s+", " ", line).strip() for line in raw.splitlines()]
        return "\n".join(l for l in lines if l)


def _truncate(text: str, limit: int) -> str:
    if len(text) <= limit:
        return text
    return text[:limit] + f"\n... [truncated {len(text) - limit} chars]"


def _run(cmd: list[str], timeout: float = 10.0, cwd: str | None = None, stdin_text: str | None = None) -> tuple[int, str]:
    try:
        res = subprocess.run(
            cmd,
            input=stdin_text,
            capture_output=True,
            text=True,
            timeout=timeout,
            cwd=cwd,
        )
        out = (res.stdout or "") + (("\n" + res.stderr) if res.stderr else "")
        return res.returncode, out.strip()
    except FileNotFoundError:
        return 127, f"Command not found: {cmd[0]}"
    except subprocess.TimeoutExpired:
        return 124, f"Command timed out after {timeout}s"
    except Exception as exc:
        return 1, f"Error: {exc}"


class ToolExecutor:
    """Executes all Izzy local tools cleanly with strict output bounds."""

    def __init__(
        self,
        cfg: IzzyConfig,
        notes_path: Path | None = None,
        on_reminder: Callable[[str], None] | None = None,
    ) -> None:
        self.cfg = cfg
        self.notes_path = notes_path or NOTES_PATH
        self.on_reminder = on_reminder
        self._timers: list[threading.Timer] = []

    def execute(self, name: str, args: dict[str, Any]) -> ToolResult:
        handlers: dict[str, Callable[[dict[str, Any]], ToolResult]] = {
            "get_system_info": self._system_info,
            "control_audio_media": self._audio_media,
            "clipboard_tool": self._clipboard,
            "file_tool": self._file_tool,
            "app_and_window": self._app_window,
            "take_screenshot": self._screenshot,
            "web_tool": self._web_tool,
            "vrchat_osc": self._vrchat_osc,
            "notes_and_reminders": self._notes_and_reminders,
            "run_shell": self._run_shell,
        }
        handler = handlers.get(name)
        if not handler:
            return ToolResult(f"Unknown tool: {name}", ok=False)
        try:
            res = handler(args or {})
            res.text = _truncate(res.text, self.cfg.max_tool_output_chars)
            return res
        except Exception as exc:
            return ToolResult(f"Tool '{name}' failed: {exc}", ok=False)

    # 1. System Info
    def _system_info(self, args: dict[str, Any]) -> ToolResult:
        scope = str(args.get("scope", "summary")).lower()
        if scope == "gpu":
            gpu = read_gpu_stats()
            return ToolResult(json.dumps(gpu, indent=2))
        if scope == "processes":
            _, out = _run(["ps", "-eo", "pid,comm,%cpu,%mem", "--sort=-%cpu"])
            return ToolResult("\n".join(out.splitlines()[:18]))
        if scope == "disk":
            _, out = _run(["df", "-h", "-x", "tmpfs", "-x", "devtmpfs"])
            return ToolResult(out)
        if scope == "network":
            _, out = _run(["ip", "-brief", "addr"])
            return ToolResult(out)

        # summary
        game = detect_gaming_proc(self.cfg.extra_game_processes)
        mem = read_memory_stats()
        gpu = read_gpu_stats()
        loaded = [
            {
                "name": m.get("name"),
                "vram_mib": round(int(m.get("size_vram", 0) or 0) / (1024 * 1024)),
                "ram_mib": round(int(m.get("size", 0) or 0) / (1024 * 1024)),
            }
            for m in get_ollama_loaded_models(self.cfg.ollama_url)
        ]
        load1, load5, load15 = os.getloadavg()
        summary = {
            "time": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "mode": game.label,
            "gaming_triggers": game.triggers,
            "cpu_load_avg": [round(load1, 2), round(load5, 2), round(load15, 2)],
            "ram": mem,
            "gpu": gpu,
            "ollama_loaded_models": loaded,
        }
        return ToolResult(json.dumps(summary, indent=2))

    # 2. Audio & Media (PipeWire wpctl + playerctl)
    def _audio_media(self, args: dict[str, Any]) -> ToolResult:
        action = str(args.get("action", "")).lower()
        val = args.get("value")
        target = str(args.get("target", "")).strip()

        if action.startswith("media_"):
            if not shutil.which("playerctl"):
                return ToolResult("playerctl is not installed (install with: sudo pacman -S playerctl)", ok=False)
            base = ["playerctl"] + (["-p", target] if target else [])
            if action == "media_status":
                _, out = _run(base + ["metadata", "--format", "{{playerName}} [{{status}}]: {{artist}} - {{title}}"])
                return ToolResult(out or "No active media player.")
            cmd_map = {
                "media_play_pause": "play-pause",
                "media_next": "next",
                "media_prev": "previous",
            }
            rc, out = _run(base + [cmd_map[action]])
            return ToolResult(out or f"Executed {action}" + (f" on {target}" if target else ""), ok=(rc == 0))

        # PipeWire wpctl (CachyOS default)
        if shutil.which("wpctl"):
            if action == "volume_get":
                _, out = _run(["wpctl", "get-volume", "@DEFAULT_AUDIO_SINK@"])
                return ToolResult(out)
            if action == "volume_set":
                pct = max(0, min(100, int(val if val is not None else 50)))
                rc, out = _run(["wpctl", "set-volume", "@DEFAULT_AUDIO_SINK@", f"{pct}%"])
                return ToolResult(out or f"Volume set to {pct}%", ok=(rc == 0))
            if action == "volume_up":
                step = max(1, min(50, int(val if val is not None else 5)))
                rc, out = _run(["wpctl", "set-volume", "-l", "1.0", "@DEFAULT_AUDIO_SINK@", f"{step}%+"])
                return ToolResult(out or f"Volume +{step}%", ok=(rc == 0))
            if action == "volume_down":
                step = max(1, min(50, int(val if val is not None else 5)))
                rc, out = _run(["wpctl", "set-volume", "@DEFAULT_AUDIO_SINK@", f"{step}%-"])
                return ToolResult(out or f"Volume -{step}%", ok=(rc == 0))
            if action == "mute_toggle":
                rc, out = _run(["wpctl", "set-mute", "@DEFAULT_AUDIO_SINK@", "toggle"])
                _, state = _run(["wpctl", "get-volume", "@DEFAULT_AUDIO_SINK@"])
                return ToolResult(state or out or "Toggled audio mute", ok=(rc == 0))
            if action == "mic_mute_toggle":
                rc, out = _run(["wpctl", "set-mute", "@DEFAULT_AUDIO_SOURCE@", "toggle"])
                _, state = _run(["wpctl", "get-volume", "@DEFAULT_AUDIO_SOURCE@"])
                return ToolResult(f"Mic: {state}" if state else "Toggled mic mute", ok=(rc == 0))
        return ToolResult("PipeWire wpctl not found on this system.", ok=False)

    # 3. Clipboard (Wayland wl-clipboard with X11 xclip fallback)
    def _clipboard(self, args: dict[str, Any]) -> ToolResult:
        action = str(args.get("action", "read")).lower()
        if action == "read":
            if shutil.which("wl-paste"):
                rc, out = _run(["wl-paste", "--no-newline"])
                return ToolResult(out if rc == 0 else f"Clipboard read failed: {out}", ok=(rc == 0))
            if shutil.which("xclip"):
                rc, out = _run(["xclip", "-o", "-selection", "clipboard"])
                return ToolResult(out, ok=(rc == 0))
            return ToolResult("Install wl-clipboard (Wayland) or xclip (X11) for clipboard access.", ok=False)

        text = str(args.get("text", ""))
        if shutil.which("wl-copy"):
            rc, out = _run(["wl-copy"], stdin_text=text)
            return ToolResult(f"Copied {len(text)} chars to clipboard." if rc == 0 else out, ok=(rc == 0))
        if shutil.which("xclip"):
            rc, out = _run(["xclip", "-i", "-selection", "clipboard"], stdin_text=text)
            return ToolResult(f"Copied {len(text)} chars to clipboard." if rc == 0 else out, ok=(rc == 0))
        return ToolResult("Install wl-clipboard (Wayland) or xclip (X11) for clipboard access.", ok=False)

    # 4. File operations
    def _file_tool(self, args: dict[str, Any]) -> ToolResult:
        action = str(args.get("action", "read")).lower()
        raw_path = str(args.get("path", "~")).strip() or "~"
        p = Path(os.path.expanduser(raw_path)).resolve()

        if action == "list":
            if not p.exists():
                return ToolResult(f"Path not found: {p}", ok=False)
            if not p.is_dir():
                return ToolResult(f"Not a directory: {p}", ok=False)
            entries = sorted(p.iterdir(), key=lambda x: (not x.is_dir(), x.name.lower()))
            lines = [f"{'[DIR] ' if e.is_dir() else '      '}{e.name}" for e in entries[:80]]
            suffix = f"\n... ({len(entries) - 80} more)" if len(entries) > 80 else ""
            return ToolResult(f"{p}:\n" + "\n".join(lines) + suffix)

        if action == "read":
            if not p.is_file():
                return ToolResult(f"File not found: {p}", ok=False)
            lines = p.read_text(encoding="utf-8", errors="replace").splitlines()
            start = max(1, int(args.get("start_line") or 1))
            end = min(len(lines), int(args.get("end_line") or (start + 119)))
            numbered = [f"{i}: {lines[i - 1]}" for i in range(start, end + 1)]
            return ToolResult(f"{p} (lines {start}-{end} of {len(lines)}):\n" + "\n".join(numbered))

        if action == "search":
            query = str(args.get("query", "")).strip()
            if not query:
                return ToolResult("Search requires a non-empty 'query'.", ok=False)
            if shutil.which("rg"):
                rc, out = _run(["rg", "-n", "-i", "--max-count", "3", "--max-filesize", "1M", query, str(p)], timeout=8.0)
                return ToolResult(out or f"No matches for '{query}' in {p}")
            # Pure-Python fallback
            hits: list[str] = []
            qlow = query.lower()
            for root, _, files in os.walk(p):
                for fn in files:
                    fp = Path(root) / fn
                    if qlow in fn.lower():
                        hits.append(f"[FILE] {fp}")
                    if len(hits) >= 30:
                        break
                if len(hits) >= 30:
                    break
            return ToolResult("\n".join(hits) if hits else f"No matches for '{query}' in {p}")

        if action in {"write", "append"}:
            content = str(args.get("content", ""))
            p.parent.mkdir(parents=True, exist_ok=True)
            mode = "a" if action == "append" else "w"
            with p.open(mode, encoding="utf-8") as fh:
                fh.write(content)
            return ToolResult(f"{'Appended' if action == 'append' else 'Wrote'} {len(content)} chars to {p}")

        return ToolResult(f"Unknown file_tool action: {action}", ok=False)

    # 5. App launcher & window control
    def _app_window(self, args: dict[str, Any]) -> ToolResult:
        action = str(args.get("action", "list_windows")).lower()
        target = str(args.get("target", "")).strip()

        if action == "open_url":
            if not target.startswith(("http://", "https://")):
                target = "https://" + target
            subprocess.Popen(["xdg-open", target], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
            return ToolResult(f"Opened URL: {target}")

        if action == "launch":
            if not target:
                return ToolResult("No app name provided.", ok=False)
            if target.endswith(".desktop") and shutil.which("gtk-launch"):
                subprocess.Popen(["gtk-launch", target], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
                return ToolResult(f"Launched {target}")
            exe = shutil.which(target.split()[0])
            if exe:
                subprocess.Popen(target.split(), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
                return ToolResult(f"Launched {target}")
            if shutil.which("gtk-launch"):
                subprocess.Popen(["gtk-launch", target], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
                return ToolResult(f"Launched desktop entry {target}")
            return ToolResult(f"App '{target}' not found in PATH.", ok=False)

        if action == "list_windows":
            if shutil.which("hyprctl"):
                rc, out = _run(["hyprctl", "clients", "-j"])
                if rc == 0:
                    try:
                        clients = json.loads(out)
                        lines = [f"- [{c.get('class')}] {c.get('title')}" for c in clients[:30]]
                        return ToolResult("\n".join(lines) or "No open windows.")
                    except Exception:
                        pass
            if shutil.which("wmctrl"):
                _, out = _run(["wmctrl", "-l"])
                return ToolResult(out or "No open windows.")
            if shutil.which("kdotool"):
                _, out = _run(["kdotool", "search", "--name", ".*"])
                return ToolResult(out or "No windows found via kdotool.")
            return ToolResult("No window-listing backend found (hyprctl/wmctrl/kdotool).", ok=False)

        if action == "focus_window":
            if not target:
                return ToolResult("Provide a window title/class to focus.", ok=False)
            if shutil.which("hyprctl"):
                rc, out = _run(["hyprctl", "dispatch", "focuswindow", f"title:{target}"])
                return ToolResult(out or f"Focused window matching '{target}'", ok=(rc == 0))
            if shutil.which("wmctrl"):
                rc, out = _run(["wmctrl", "-a", target])
                return ToolResult(out or f"Focused '{target}'", ok=(rc == 0))
            if shutil.which("kdotool"):
                rc, ids = _run(["kdotool", "search", "--name", target])
                if rc == 0 and ids.splitlines():
                    _run(["kdotool", "windowactivate", ids.splitlines()[0]])
                    return ToolResult(f"Focused '{target}'")
            return ToolResult("Could not focus window on this desktop environment.", ok=False)

        return ToolResult(f"Unknown app_and_window action: {action}", ok=False)

    # 6. Screenshot for native Qwen3.5-4B vision
    def _screenshot(self, args: dict[str, Any]) -> ToolResult:
        monitor = str(args.get("monitor", "")).strip()
        with tempfile.TemporaryDirectory(prefix="izzy-shot-") as tmp:
            raw_path = Path(tmp) / "raw.png"
            final_path = Path(tmp) / "scaled.jpg"
            captured = False

            if shutil.which("grim"):
                cmd = ["grim"] + (["-o", monitor] if monitor else []) + [str(raw_path)]
                rc, _ = _run(cmd, timeout=5.0)
                captured = rc == 0 and raw_path.exists()
            elif shutil.which("spectacle"):
                rc, _ = _run(["spectacle", "-b", "-n", "-o", str(raw_path)], timeout=6.0)
                captured = rc == 0 and raw_path.exists()
            elif shutil.which("scrot"):
                rc, _ = _run(["scrot", str(raw_path)], timeout=5.0)
                captured = rc == 0 and raw_path.exists()

            if not captured:
                return ToolResult(
                    "Could not capture screenshot (install 'grim' for Wayland/Hyprland or 'spectacle' for KDE).",
                    ok=False,
                )

            # Downscale to <=1024px wide JPEG for fast vision processing on 4B model
            img_path = raw_path
            if shutil.which("ffmpeg"):
                rc, _ = _run(
                    ["ffmpeg", "-y", "-i", str(raw_path), "-vf", "scale='min(1024,iw)':-2", "-q:v", "6", str(final_path)],
                    timeout=5.0,
                )
                if rc == 0 and final_path.exists():
                    img_path = final_path
            elif shutil.which("magick"):
                rc, _ = _run(["magick", str(raw_path), "-resize", "1024x1024>", "-quality", "80", str(final_path)], timeout=5.0)
                if rc == 0 and final_path.exists():
                    img_path = final_path

            b64 = base64.b64encode(img_path.read_bytes()).decode("ascii")
            kb = round(img_path.stat().st_size / 1024, 1)
            return ToolResult(f"Captured screen ({kb} KB). Inspect the attached image to answer the user.", image_b64=b64)

    # 7. Web Search & Fetch (stdlib only)
    def _web_tool(self, args: dict[str, Any]) -> ToolResult:
        action = str(args.get("action", "search")).lower()
        q = str(args.get("query_or_url", "")).strip()
        if not q:
            return ToolResult("Empty query_or_url.", ok=False)

        headers = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) Izzy/1.0"}
        if action == "search":
            url = "https://lite.duckduckgo.com/lite/?q=" + urllib.parse.quote_plus(q)
            req = urllib.request.Request(url, headers=headers)
            with urllib.request.urlopen(req, timeout=10.0) as resp:
                body = resp.read().decode("utf-8", errors="replace")
            extractor = _HTMLTextExtractor()
            extractor.feed(body)
            return ToolResult(f"Search results for '{q}':\n" + extractor.get_text())

        # fetch
        url = q if q.startswith(("http://", "https://")) else "https://" + q
        req = urllib.request.Request(url, headers=headers)
        with urllib.request.urlopen(req, timeout=10.0) as resp:
            body = resp.read(250_000).decode("utf-8", errors="replace")
        extractor = _HTMLTextExtractor()
        extractor.feed(body)
        return ToolResult(f"Content from {url}:\n" + extractor.get_text())

    # 8. VRChat OSC
    def _vrchat_osc(self, args: dict[str, Any]) -> ToolResult:
        action = str(args.get("action", "chatbox")).lower()
        target = str(args.get("text_or_param", "")).strip()
        value = args.get("value", "")

        if action == "chatbox":
            if not target:
                return ToolResult("Provide text_or_param for VRChat chatbox.", ok=False)
            sent = send_vrchat_chatbox(target, host=self.cfg.osc_host, port=self.cfg.osc_port)
            return ToolResult(f"Sent to VRChat chatbox: \"{sent}\"")

        if action == "typing":
            state = str(value or target).lower() in {"true", "1", "on", "yes"}
            send_vrchat_typing(state, host=self.cfg.osc_host, port=self.cfg.osc_port)
            return ToolResult(f"VRChat typing indicator set to {state}")

        if action == "parameter":
            if not target:
                return ToolResult("Provide avatar parameter name.", ok=False)
            addr, coerced = send_vrchat_parameter(target, value, host=self.cfg.osc_host, port=self.cfg.osc_port)
            return ToolResult(f"Sent OSC {addr} = {coerced!r}")

        return ToolResult(f"Unknown vrchat_osc action: {action}", ok=False)

    # 9. Notes & Timed Reminders (pops up in Desktop + WayVR toast via notify-send)
    def _load_notes(self) -> list[dict[str, Any]]:
        if not self.notes_path.exists():
            return []
        try:
            return json.loads(self.notes_path.read_text(encoding="utf-8"))
        except Exception:
            return []

    def _save_notes(self, notes: list[dict[str, Any]]) -> None:
        self.notes_path.parent.mkdir(parents=True, exist_ok=True)
        self.notes_path.write_text(json.dumps(notes, indent=2) + "\n", encoding="utf-8")

    def _notes_and_reminders(self, args: dict[str, Any]) -> ToolResult:
        action = str(args.get("action", "list_notes")).lower()
        text = str(args.get("text", "")).strip()

        if action == "save_note":
            if not text:
                return ToolResult("Note text cannot be empty.", ok=False)
            notes = self._load_notes()
            next_id = max((n.get("id", 0) for n in notes), default=0) + 1
            notes.append({"id": next_id, "created": datetime.now().strftime("%Y-%m-%d %H:%M"), "text": text})
            self._save_notes(notes)
            return ToolResult(f"Saved note #{next_id}: {text}")

        if action == "list_notes":
            notes = self._load_notes()
            if not notes:
                return ToolResult("No saved notes yet.")
            return ToolResult("\n".join(f"#{n['id']} [{n['created']}] {n['text']}" for n in notes))

        if action == "delete_note":
            notes = self._load_notes()
            if text.lower() == "all":
                self._save_notes([])
                return ToolResult("Cleared all notes.")
            try:
                nid = int(text.lstrip("#"))
            except ValueError:
                return ToolResult("Specify a numeric note ID or 'all'.", ok=False)
            kept = [n for n in notes if n.get("id") != nid]
            if len(kept) == len(notes):
                return ToolResult(f"Note #{nid} not found.", ok=False)
            self._save_notes(kept)
            return ToolResult(f"Deleted note #{nid}.")

        if action == "remind":
            mins = float(args.get("delay_minutes") or 5)
            delay_s = max(1.0, mins * 60.0)
            msg = text or "Timer finished!"

            def _fire() -> None:
                if shutil.which("notify-send"):
                    subprocess.Popen(["notify-send", "-u", "normal", "Izzy Reminder", msg])
                if self.on_reminder:
                    self.on_reminder(msg)

            timer = threading.Timer(delay_s, _fire)
            timer.daemon = True
            timer.start()
            self._timers.append(timer)
            return ToolResult(f"Reminder set for {mins:g} min: \"{msg}\" (will appear as Desktop & WayVR notification).")

        return ToolResult(f"Unknown notes_and_reminders action: {action}", ok=False)

    # 10. Universal Shell Escape Hatch (protected by Safety Policy)
    def _run_shell(self, args: dict[str, Any]) -> ToolResult:
        cmd = str(args.get("command", "")).strip()
        cwd = os.path.expanduser(str(args.get("cwd", "~")).strip() or "~")
        if not cmd:
            return ToolResult("Empty command.", ok=False)
        rc, out = _run(["bash", "-lc", cmd], timeout=20.0, cwd=cwd)
        header = f"[exit {rc}]\n" if rc != 0 else ""
        return ToolResult(header + (out or "(no output)"), ok=(rc == 0))
