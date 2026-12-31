"""Lightweight native Wayland GTK4 UI designed for both Desktop and WayVR floating VR overlay."""

from __future__ import annotations

import threading
from typing import Any

from .agent import AgentCallbacks, VraiAgent
from .config import VraiConfig
from .monitor import evict_all_vram_models
from .osc import send_vrchat_chatbox
from .safety import SafetyDecision
from .tools import ToolExecutor

CSS = """
window {
  background-color: #0e1117;
  color: #edf2f7;
  font-size: 16px;
}
textview, textview text {
  background-color: #151922;
  color: #f1f5f9;
  font-size: 16px;
}
entry {
  background-color: #1c2230;
  color: #ffffff;
  padding: 10px 12px;
  font-size: 16px;
  border-radius: 10px;
  border: 1px solid #2e374d;
}
button {
  background-color: #232a3a;
  color: #f8fafc;
  padding: 8px 12px;
  border-radius: 9px;
  font-weight: 600;
  border: 1px solid #323c52;
}
button:hover {
  background-color: #313b52;
}
.btn-primary {
  background-color: #2563eb;
  border-color: #3b82f6;
}
.btn-primary:hover {
  background-color: #1d4ed8;
}
.btn-active {
  background-color: #0f766e;
  border-color: #14b8a6;
}
.btn-allow {
  background-color: #15803d;
  border-color: #22c55e;
  padding: 10px 18px;
}
.btn-allow:hover {
  background-color: #166534;
}
.btn-deny {
  background-color: #b91c1c;
  border-color: #ef4444;
  padding: 10px 18px;
}
.btn-deny:hover {
  background-color: #991b1b;
}
.badge-game {
  background-color: #2d1b4e;
  color: #e9d5ff;
  padding: 7px 12px;
  border-radius: 9px;
  font-weight: bold;
}
.badge-desk {
  background-color: #12332c;
  color: #6ee7b7;
  padding: 7px 12px;
  border-radius: 9px;
  font-weight: bold;
}
.substatus {
  color: #94a3b8;
  font-size: 13px;
}
.approval-box {
  background-color: #2b2113;
  border: 1px solid #f59e0b;
  border-radius: 10px;
  padding: 10px;
}
.approval-title {
  color: #fcd34d;
  font-weight: bold;
  font-size: 15px;
}
.approval-cmd {
  color: #fef3c7;
  font-family: monospace;
  font-size: 14px;
}
"""


def run_gtk_overlay(cfg: VraiConfig | None = None) -> int:
    try:
        import gi

        gi.require_version("Gtk", "4.0")
        gi.require_version("Pango", "1.0")
        from gi.repository import Gdk, GLib, Gtk, Pango
    except Exception as exc:
        print(
            f"[VRAI] GTK4 Python bindings are not available ({exc}).\n"
            "Install on CachyOS with: sudo pacman -S python-gobject gtk4\n"
            "Or use the terminal interface with: vrai-cli"
        )
        return 1

    active_cfg = cfg or VraiConfig.load()

    class VraiWindowApp(Gtk.Application):
        def __init__(self) -> None:
            super().__init__(application_id="org.vrai.overlay")
            self.cfg = active_cfg
            self.executor = ToolExecutor(self.cfg, on_reminder=self._on_reminder_bg)
            self.agent = VraiAgent(self.cfg, executor=self.executor)
            self.last_gaming = False
            self.streaming = False
            self.pending_image_b64: str | None = None

            # Synchronization for 1-click VR tool approval
            self._approval_event = threading.Event()
            self._approval_result = False

        def _on_reminder_bg(self, msg: str) -> None:
            GLib.idle_add(self._append_tagged, f"\n[Reminder] {msg}\n", "sys")

        def do_activate(self) -> None:
            css = Gtk.CssProvider()
            css.load_from_string(CSS)
            Gtk.StyleContext.add_provider_for_display(
                Gdk.Display.get_default(),
                css,
                Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION,
            )

            win = Gtk.ApplicationWindow(
                application=self,
                title="VRAI Overlay",
                default_width=580,
                default_height=700,
            )
            root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
            root.set_margin_top(12)
            root.set_margin_bottom(12)
            root.set_margin_start(12)
            root.set_margin_end(12)
            win.set_child(root)

            # Row 1: Live Hardware / Mode Banner
            self.badge = Gtk.Label(xalign=0, hexpand=True)
            root.append(self.badge)

            self.substatus = Gtk.Label(xalign=0, hexpand=True, label="Ready")
            self.substatus.add_css_class("substatus")
            root.append(self.substatus)

            # Row 2: Laser-friendly VR Control Buttons
            bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
            self.mode_btn = Gtk.Button(label="Mode: Auto")
            self.mode_btn.connect("clicked", self._on_cycle_mode)

            self.think_btn = Gtk.Button(label="Think: Fast")
            self.think_btn.connect("clicked", self._on_toggle_think)

            self.screen_btn = Gtk.Button(label="Screen")
            self.screen_btn.connect("clicked", self._on_attach_screen)

            self.osc_btn = Gtk.Button(label="VRC Chat")
            self.osc_btn.connect("clicked", self._on_send_osc)

            clear_btn = Gtk.Button(label="Clear")
            clear_btn.connect("clicked", self._on_clear)

            for b in (self.mode_btn, self.think_btn, self.screen_btn, self.osc_btn, clear_btn):
                bar.append(b)
            root.append(bar)

            # Row 3: Inline 1-Click Tool Approval Card (hidden by default)
            self.approval_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
            self.approval_box.add_css_class("approval-box")
            self.approval_box.set_visible(False)

            self.approval_title = Gtk.Label(xalign=0, wrap=True)
            self.approval_title.add_css_class("approval-title")
            self.approval_cmd = Gtk.Label(xalign=0, wrap=True)
            self.approval_cmd.add_css_class("approval-cmd")

            approve_btns = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
            allow_btn = Gtk.Button(label="Allow Action")
            allow_btn.add_css_class("btn-allow")
            allow_btn.connect("clicked", lambda _b: self._resolve_approval(True))

            deny_btn = Gtk.Button(label="Deny")
            deny_btn.add_css_class("btn-deny")
            deny_btn.connect("clicked", lambda _b: self._resolve_approval(False))

            approve_btns.append(allow_btn)
            approve_btns.append(deny_btn)
            self.approval_box.append(self.approval_title)
            self.approval_box.append(self.approval_cmd)
            self.approval_box.append(approve_btns)
            root.append(self.approval_box)

            # Row 4: Chat Transcript
            self.buf = Gtk.TextBuffer()
            self.buf.create_tag("user", foreground="#38bdf8", weight=Pango.Weight.BOLD)
            self.buf.create_tag("ai", foreground="#f1f5f9")
            self.buf.create_tag("tool", foreground="#c4b5fd", style=Pango.Style.ITALIC)
            self.buf.create_tag("think", foreground="#64748b", style=Pango.Style.ITALIC)
            self.buf.create_tag("sys", foreground="#fbbf24")
            self.end_mark = self.buf.create_mark("end", self.buf.get_end_iter(), False)

            self.view = Gtk.TextView(
                buffer=self.buf,
                editable=False,
                cursor_visible=False,
                wrap_mode=Gtk.WrapMode.WORD_CHAR,
            )
            self.view.set_top_margin(10)
            self.view.set_bottom_margin(10)
            self.view.set_left_margin(12)
            self.view.set_right_margin(12)

            scroll = Gtk.ScrolledWindow(vexpand=True)
            scroll.set_child(self.view)
            root.append(scroll)

            # Row 5: Input Entry + Send/Stop
            bottom = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
            self.entry = Gtk.Entry(
                placeholder_text="Ask anything or give a PC command (WayVR mic supported)...",
                hexpand=True,
            )
            self.entry.connect("activate", self._on_send_or_stop)
            self.send_btn = Gtk.Button(label="Send")
            self.send_btn.add_css_class("btn-primary")
            self.send_btn.connect("clicked", self._on_send_or_stop)
            bottom.append(self.entry)
            bottom.append(self.send_btn)
            root.append(bottom)

            self._append_tagged(
                "VRAI ready. Auto-scales to 0 VRAM + instant unload in VRChat, ~1/4 PC on Desktop.\n\n",
                "sys",
            )
            self._refresh_mode_banner()
            GLib.timeout_add_seconds(max(2, self.cfg.poll_interval_seconds), self._refresh_mode_banner)
            win.present()

        def _append_tagged(self, text: str, tag: str = "ai") -> bool:
            end_iter = self.buf.get_end_iter()
            self.buf.insert_with_tags_by_name(end_iter, text, tag)
            self.view.scroll_mark_onscreen(self.end_mark)
            return False

        def _set_substatus(self, text: str) -> bool:
            self.substatus.set_text(text)
            return False

        def _refresh_mode_banner(self) -> bool:
            gaming, det = self.agent.resolve_mode()
            if gaming and not self.last_gaming:
                threading.Thread(target=evict_all_vram_models, args=(self.cfg.ollama_url,), daemon=True).start()
            self.last_gaming = gaming

            self.badge.remove_css_class("badge-game")
            self.badge.remove_css_class("badge-desk")
            if gaming:
                self.badge.set_text(f"VRChat / Gaming Mode · 0 VRAM · {self.cfg.gaming_num_thread}T CPU · 0s unload")
                self.badge.add_css_class("badge-game")
            else:
                self.badge.set_text(f"Desktop Mode · RTX 5070 (~1/4 PC) · {self.cfg.base_model}")
                self.badge.add_css_class("badge-desk")
            return True

        def _on_cycle_mode(self, _btn: Any) -> None:
            order = ["auto", "game", "desktop"]
            nxt = order[(order.index(self.agent.mode_override) + 1) % len(order)]
            self.agent.mode_override = nxt
            labels = {"auto": "Mode: Auto", "game": "Mode: VRChat", "desktop": "Mode: Desktop"}
            self.mode_btn.set_label(labels[nxt])
            self._refresh_mode_banner()

        def _on_toggle_think(self, _btn: Any) -> None:
            self.agent.desktop_think = not self.agent.desktop_think
            self.think_btn.set_label("Think: Deep" if self.agent.desktop_think else "Think: Fast")
            if self.agent.desktop_think:
                self.think_btn.add_css_class("btn-active")
            else:
                self.think_btn.remove_css_class("btn-active")

        def _on_attach_screen(self, _btn: Any) -> None:
            if self.pending_image_b64:
                self.pending_image_b64 = None
                self.screen_btn.set_label("Screen")
                self.screen_btn.remove_css_class("btn-active")
                self._set_substatus("Detached screenshot.")
                return

            self._set_substatus("Capturing screen...")

            def _capture() -> None:
                res = self.executor.execute("take_screenshot", {})
                if res.image_b64:
                    self.pending_image_b64 = res.image_b64
                    GLib.idle_add(self._mark_screen_attached, res.text)
                else:
                    GLib.idle_add(self._set_substatus, res.text)

            threading.Thread(target=_capture, daemon=True).start()

        def _mark_screen_attached(self, info: str) -> bool:
            self.screen_btn.set_label("Screen OK")
            self.screen_btn.add_css_class("btn-active")
            self.substatus.set_text("Screenshot attached to next message.")
            return False

        def _on_send_osc(self, _btn: Any) -> None:
            reply = self.agent.last_assistant_reply.strip()
            if not reply:
                self._set_substatus("No AI reply yet to send to VRChat chatbox.")
                return
            try:
                sent = send_vrchat_chatbox(reply, host=self.cfg.osc_host, port=self.cfg.osc_port)
                self._append_tagged(f"[VRChat OSC Chatbox] Sent: \"{sent}\"\n\n", "sys")
            except Exception as exc:
                self._set_substatus(f"OSC error: {exc}")

        def _on_clear(self, _btn: Any) -> None:
            if self.streaming:
                self.agent.cancel()
            self.agent.clear_history()
            self.buf.set_text("")
            self._set_substatus("Conversation cleared.")

        def _show_approval(self, decision: SafetyDecision) -> bool:
            self.approval_title.set_text(f"Confirm Action — {decision.reason}")
            self.approval_cmd.set_text(decision.summary)
            self.approval_box.set_visible(True)
            return False

        def _resolve_approval(self, allowed: bool) -> None:
            self._approval_result = allowed
            self.approval_box.set_visible(False)
            self._approval_event.set()

        def _confirm_from_worker(self, _name: str, _args: dict[str, Any], decision: SafetyDecision) -> bool:
            self._approval_event.clear()
            self._approval_result = False
            GLib.idle_add(self._show_approval, decision)
            self._approval_event.wait()
            return self._approval_result

        def _on_send_or_stop(self, _widget: Any) -> None:
            if self.streaming:
                self.agent.cancel()
                self._resolve_approval(False)
                return

            prompt = self.entry.get_text().strip()
            if not prompt:
                return
            self.entry.set_text("")

            imgs = [self.pending_image_b64] if self.pending_image_b64 else None
            if self.pending_image_b64:
                self.pending_image_b64 = None
                self.screen_btn.set_label("Screen")
                self.screen_btn.remove_css_class("btn-active")

            tag_img = " [+Screenshot]" if imgs else ""
            self._append_tagged(f"You{tag_img}: {prompt}\n", "user")
            self._append_tagged("AI: ", "user")

            self.streaming = True
            self.send_btn.set_label("Stop")

            callbacks = AgentCallbacks(
                on_token=lambda tok: GLib.idle_add(self._append_tagged, tok, "ai"),
                on_thinking=lambda tok: GLib.idle_add(self._append_tagged, tok, "think"),
                on_tool_event=lambda msg: GLib.idle_add(self._append_tagged, f"\n  [{msg}]\n", "tool"),
                on_confirm=self._confirm_from_worker,
                on_status=lambda s: GLib.idle_add(self._set_substatus, s),
            )

            def _worker() -> None:
                try:
                    self.agent.run_turn(prompt, callbacks=callbacks, images_b64=imgs)
                finally:
                    GLib.idle_add(self._finish_turn)

            threading.Thread(target=_worker, daemon=True).start()

        def _finish_turn(self) -> bool:
            self._append_tagged("\n\n", "ai")
            self.streaming = False
            self.send_btn.set_label("Send")
            self._refresh_mode_banner()
            return False

    return VraiWindowApp().run([])
