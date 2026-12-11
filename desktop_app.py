import base64
from datetime import datetime, timezone
from io import BytesIO
import os
from pathlib import Path
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
from typing import Any, Callable
from uuid import uuid4

import customtkinter as ctk
from PIL import Image, ImageGrab

from agent.diagnostics import (
    extract_text_from_screenshot,
    extract_text_from_screenshot_base64,
)
from agent.gmail_service import generate_escalation_email_content, open_gmail_and_guide_user
from agent.guardrails import classify_request_scope, out_of_scope_message
from chatbot.rag_chat import (
    apply_selected_updates,
    ask_diagnostic_confirmation,
    classify_issue_from_kb,
    execute_autonomous_resolution,
    handle_software_install,
    handle_software_uninstall,
    list_pending_updates,
)
from config.settings import (
    KB_DOCS_DIR,
    LLM_MODEL,
    TECH_TEAM_EMAIL,
    USER_CONFIG_FILE,
    load_user_config,
    save_user_config,
)
from rag.ingest import (
    add_markdown_files_to_kb,
    list_kb_files,
    save_markdown_runbook,
)
from storage.sqlite_store import (
    create_incident,
    get_issue_stats,
    init_db,
    list_recent_incidents,
    mark_incident_escalated,
    mark_incident_resolved,
    save_chat_message,
)

ctk.set_appearance_mode("Dark")
ctk.set_default_color_theme("blue")


class SettingsDialog(ctk.CTkToplevel):
    """Modal dialog to configure Groq API key, model, and tech team email."""

    def __init__(self, parent: ctk.CTk) -> None:
        super().__init__(parent)
        self.title("Support Copilot — Settings")
        self.geometry("500x360")
        self.resizable(False, False)
        self.transient(parent)
        self.grab_set()

        saved = load_user_config()
        current_key = saved.get("GROQ_API_KEY") or os.getenv("GROQ_API_KEY", "")
        current_model = saved.get("LLM_MODEL") or LLM_MODEL
        current_email = saved.get("TECH_TEAM_EMAIL") or TECH_TEAM_EMAIL

        frame = ctk.CTkFrame(self, fg_color="transparent")
        frame.pack(fill="both", expand=True, padx=24, pady=20)

        ctk.CTkLabel(
            frame,
            text="API & Support Configuration",
            font=ctk.CTkFont(size=16, weight="bold"),
        ).pack(anchor="w", pady=(0, 12))

        ctk.CTkLabel(frame, text="Groq API Key (stored locally in AppData):").pack(anchor="w")
        self.key_var = tk.StringVar(value=current_key)
        ctk.CTkEntry(frame, textvariable=self.key_var, show="*", width=440).pack(
            fill="x", pady=(4, 12)
        )

        ctk.CTkLabel(frame, text="Model Name:").pack(anchor="w")
        self.model_var = tk.StringVar(value=current_model)
        ctk.CTkEntry(frame, textvariable=self.model_var, width=440).pack(
            fill="x", pady=(4, 12)
        )

        ctk.CTkLabel(frame, text="Tech Team Email:").pack(anchor="w")
        self.email_var = tk.StringVar(value=current_email)
        ctk.CTkEntry(frame, textvariable=self.email_var, width=440).pack(
            fill="x", pady=(4, 10)
        )

        ctk.CTkLabel(
            frame,
            text=f"Config file: {USER_CONFIG_FILE}",
            text_color=("gray45", "gray65"),
            font=ctk.CTkFont(size=11),
            wraplength=440,
        ).pack(anchor="w", pady=(0, 14))

        btn_row = ctk.CTkFrame(frame, fg_color="transparent")
        btn_row.pack(fill="x")
        ctk.CTkButton(btn_row, text="Save Settings", command=self._on_save, width=130).pack(
            side="right"
        )
        ctk.CTkButton(
            btn_row,
            text="Cancel",
            fg_color="transparent",
            border_width=1,
            command=self.destroy,
            width=100,
        ).pack(side="right", padx=(0, 10))

    def _on_save(self) -> None:
        api_key = self.key_var.get().strip()
        if not api_key:
            messagebox.showwarning("Missing Key", "Please enter your Groq API key.", parent=self)
            return
        save_user_config(
            groq_api_key=api_key,
            llm_model=self.model_var.get().strip(),
            tech_team_email=self.email_var.get().strip(),
        )
        messagebox.showinfo("Saved", "Settings saved safely.", parent=self)
        self.destroy()


class SupportCopilotDesktopApp(ctk.CTk):
    """Modern chatbot-first Windows 11 desktop app for IT troubleshooting and software management."""

    def __init__(self) -> None:
        super().__init__()
        self.title("Support Copilot — AI Computer Assistant")
        self.geometry("1080x760")
        self.minsize(900, 640)

        init_db()
        self.session_id = f"GUI-{uuid4().hex[:8].upper()}"

        self.active_incident_id: str | None = None
        self.active_started_at: str | None = None
        self.active_issue_summary: str = ""
        self.active_tech_report: str = ""

        self.screenshot_base64: str | None = None
        self.screenshot_path: str | None = None
        self.attached_pil: Image.Image | None = None
        self._bubble_images: list[ctk.CTkImage] = []

        self.update_vars: list[tuple[tk.BooleanVar, dict[str, str]]] = []
        self.is_busy = False
        self._status_bubble_label: ctk.CTkLabel | None = None
        self._status_bubble_frame: ctk.CTkFrame | None = None

        self._build_layout()
        self._show_view("chat")
        self._add_welcome_message()
        self.after(300, self._check_initial_key)

    def _check_initial_key(self) -> None:
        saved = load_user_config()
        key = saved.get("GROQ_API_KEY") or os.getenv("GROQ_API_KEY", "")
        if not key:
            messagebox.showinfo(
                "Setup Needed",
                "Please enter your Groq API key in Settings before chatting.",
                parent=self,
            )
            self._open_settings()

    def _open_settings(self) -> None:
        SettingsDialog(self)

    # ---------------- LAYOUT & SIDEBAR ----------------
    def _build_layout(self) -> None:
        self.grid_columnconfigure(1, weight=1)
        self.grid_rowconfigure(0, weight=1)

        # Sidebar
        self.sidebar = ctk.CTkFrame(self, width=230, corner_radius=0)
        self.sidebar.grid(row=0, column=0, sticky="nsew")
        self.sidebar.grid_rowconfigure(6, weight=1)

        brand_frame = ctk.CTkFrame(self.sidebar, fg_color="transparent")
        brand_frame.grid(row=0, column=0, padx=18, pady=(20, 16), sticky="ew")

        ctk.CTkLabel(
            brand_frame,
            text="Support Copilot",
            font=ctk.CTkFont(size=20, weight="bold"),
        ).pack(anchor="w")
        ctk.CTkLabel(
            brand_frame,
            text="Windows 11 AI Assistant",
            font=ctk.CTkFont(size=12),
            text_color=("gray45", "gray65"),
        ).pack(anchor="w", pady=(2, 0))

        self.nav_buttons: dict[str, ctk.CTkButton] = {}
        nav_items = [
            ("chat", "💬   Chat Assistant"),
            ("apps", "📦   Apps & Updates"),
            ("kb", "📚   IT Knowledge Base"),
            ("records", "📋   Past Records"),
        ]
        for idx, (key, label) in enumerate(nav_items, start=1):
            btn = ctk.CTkButton(
                self.sidebar,
                text=label,
                anchor="w",
                height=40,
                corner_radius=8,
                font=ctk.CTkFont(size=13, weight="bold"),
                command=lambda k=key: self._show_view(k),
            )
            btn.grid(row=idx, column=0, padx=14, pady=4, sticky="ew")
            self.nav_buttons[key] = btn

        ctk.CTkButton(
            self.sidebar,
            text="✨   New Chat",
            anchor="w",
            height=36,
            corner_radius=8,
            fg_color="transparent",
            border_width=1,
            command=self._reset_chat,
        ).grid(row=5, column=0, padx=14, pady=(14, 4), sticky="ew")

        # Live Activity Card in Sidebar
        activity_box = ctk.CTkFrame(self.sidebar, corner_radius=10)
        activity_box.grid(row=7, column=0, padx=14, pady=(8, 10), sticky="ew")

        ctk.CTkLabel(
            activity_box,
            text="LIVE STATUS",
            font=ctk.CTkFont(size=10, weight="bold"),
            text_color=("gray45", "gray65"),
        ).pack(anchor="w", padx=12, pady=(10, 2))

        self.status_label = ctk.CTkLabel(
            activity_box,
            text="Ready to help.",
            font=ctk.CTkFont(size=12),
            wraplength=180,
            justify="left",
        )
        self.status_label.pack(anchor="w", padx=12, pady=(0, 8))

        self.progress_bar = ctk.CTkProgressBar(activity_box, mode="indeterminate", height=6)
        self.progress_bar.pack(fill="x", padx=12, pady=(0, 12))
        self.progress_bar.set(0)

        # Bottom controls
        bottom_box = ctk.CTkFrame(self.sidebar, fg_color="transparent")
        bottom_box.grid(row=8, column=0, padx=14, pady=(0, 16), sticky="ew")

        self.theme_switch = ctk.CTkSwitch(
            bottom_box,
            text="Dark Mode",
            command=self._toggle_theme,
        )
        self.theme_switch.select()
        self.theme_switch.pack(anchor="w", pady=(0, 10))

        ctk.CTkButton(
            bottom_box,
            text="⚙   Settings",
            height=36,
            fg_color=("gray82", "gray25"),
            text_color=("gray10", "gray95"),
            hover_color=("gray75", "gray32"),
            command=self._open_settings,
        ).pack(fill="x")

        # Main Content Container
        self.main_container = ctk.CTkFrame(self, fg_color="transparent")
        self.main_container.grid(row=0, column=1, sticky="nsew", padx=16, pady=14)
        self.main_container.grid_rowconfigure(0, weight=1)
        self.main_container.grid_columnconfigure(0, weight=1)

        self.views: dict[str, ctk.CTkFrame] = {
            "chat": self._build_chat_view(),
            "apps": self._build_apps_view(),
            "kb": self._build_kb_view(),
            "records": self._build_records_view(),
        }

    def _toggle_theme(self) -> None:
        ctk.set_appearance_mode("Dark" if self.theme_switch.get() else "Light")

    def _show_view(self, view_key: str) -> None:
        for key, frame in self.views.items():
            if key == view_key:
                frame.grid(row=0, column=0, sticky="nsew")
                self.nav_buttons[key].configure(
                    fg_color=("#1f6aa5", "#1f6aa5"),
                    text_color="white",
                )
            else:
                frame.grid_forget()
                self.nav_buttons[key].configure(
                    fg_color="transparent",
                    text_color=("gray15", "gray88"),
                )
        if view_key == "records":
            self._refresh_records()
        elif view_key == "kb":
            self._refresh_kb_list()

    def _set_busy(self, busy: bool, status_text: str) -> None:
        self.is_busy = busy
        self.status_label.configure(text=status_text)
        if busy:
            self.progress_bar.start()
            self.send_btn.configure(state="disabled")
        else:
            self.progress_bar.stop()
            self.progress_bar.set(0)
            self.send_btn.configure(state="normal")

    # ---------------- VIEW 1: MODERN CHATBOT ----------------
    def _build_chat_view(self) -> ctk.CTkFrame:
        view = ctk.CTkFrame(self.main_container, fg_color="transparent")
        view.grid_rowconfigure(1, weight=1)
        view.grid_columnconfigure(0, weight=1)

        # Header
        header = ctk.CTkFrame(view, fg_color="transparent")
        header.grid(row=0, column=0, sticky="ew", pady=(0, 8))
        ctk.CTkLabel(
            header,
            text="IT Support Chat",
            font=ctk.CTkFont(size=20, weight="bold"),
        ).pack(side="left")
        ctk.CTkLabel(
            header,
            text="Describe any computer issue, paste a screenshot, or ask to install/update apps",
            font=ctk.CTkFont(size=12),
            text_color=("gray45", "gray65"),
        ).pack(side="left", padx=(12, 0), pady=(4, 0))

        # Scrollable Chat Feed
        self.chat_feed = ctk.CTkScrollableFrame(view, corner_radius=12)
        self.chat_feed.grid(row=1, column=0, sticky="nsew", pady=(0, 10))
        self.chat_feed.grid_columnconfigure(0, weight=1)

        # Quick suggestion chips
        chips_row = ctk.CTkFrame(view, fg_color="transparent")
        chips_row.grid(row=2, column=0, sticky="ew", pady=(0, 8))
        suggestions = [
            "Excel keeps freezing",
            "Wi-Fi or VPN is not working",
            "Install 7-Zip",
            "Check for app updates",
        ]
        for s in suggestions:
            ctk.CTkButton(
                chips_row,
                text=s,
                height=28,
                corner_radius=14,
                font=ctk.CTkFont(size=11),
                fg_color=("gray85", "gray22"),
                text_color=("gray15", "gray90"),
                hover_color=("gray75", "gray30"),
                command=lambda txt=s: self._use_quick_prompt(txt),
            ).pack(side="left", padx=(0, 8))

        # Attachment preview bar (hidden until image attached)
        self.attach_bar = ctk.CTkFrame(view, corner_radius=8, height=44)
        self.attach_label = ctk.CTkLabel(self.attach_bar, text="", font=ctk.CTkFont(size=12))
        self.attach_label.pack(side="left", padx=12, pady=6)
        ctk.CTkButton(
            self.attach_bar,
            text="✕ Remove",
            width=80,
            height=26,
            fg_color="transparent",
            border_width=1,
            command=self._clear_screenshot,
        ).pack(side="right", padx=10, pady=6)

        # Composer Bar
        composer = ctk.CTkFrame(view, corner_radius=12)
        composer.grid(row=4, column=0, sticky="ew")
        composer.grid_columnconfigure(2, weight=1)

        ctk.CTkButton(
            composer,
            text="📋 Paste",
            width=76,
            height=38,
            fg_color=("gray82", "gray25"),
            text_color=("gray10", "gray95"),
            hover_color=("gray75", "gray32"),
            command=self._paste_screenshot,
        ).grid(row=0, column=0, padx=(10, 4), pady=10)

        ctk.CTkButton(
            composer,
            text="🖼 Image",
            width=76,
            height=38,
            fg_color=("gray82", "gray25"),
            text_color=("gray10", "gray95"),
            hover_color=("gray75", "gray32"),
            command=self._browse_screenshot,
        ).grid(row=0, column=1, padx=4, pady=10)

        self.chat_input = ctk.CTkTextbox(
            composer,
            height=46,
            wrap="word",
            font=ctk.CTkFont(size=13),
            corner_radius=8,
        )
        self.chat_input.grid(row=0, column=2, padx=6, pady=10, sticky="ew")
        self.chat_input.bind("<Return>", self._on_enter_pressed)

        self.send_btn = ctk.CTkButton(
            composer,
            text="Send  ➤",
            width=100,
            height=38,
            font=ctk.CTkFont(size=13, weight="bold"),
            command=self._send_chat_message,
        )
        self.send_btn.grid(row=0, column=3, padx=(4, 10), pady=10)

        return view

    def _on_enter_pressed(self, event: tk.Event) -> str | None:
        if event.state & 0x1:  # Shift+Enter inserts newline
            return None
        self._send_chat_message()
        return "break"

    def _use_quick_prompt(self, text: str) -> None:
        if self.is_busy:
            return
        self.chat_input.delete("1.0", "end")
        self.chat_input.insert("1.0", text)
        self._send_chat_message()

    def _scroll_chat_to_bottom(self) -> None:
        self.update_idletasks()
        try:
            self.chat_feed._parent_canvas.yview_moveto(1.0)
        except Exception:
            pass

    def _add_welcome_message(self) -> None:
        self._add_assistant_bubble(
            "Hi! I'm your Windows Support Copilot.\n\n"
            "Tell me what's going wrong on your computer, paste a screenshot of an error, "
            "or ask me to install, remove, or update a program (for example: \"Install VLC\" or \"Check updates\")."
        )

    def _reset_chat(self) -> None:
        if self.is_busy:
            return
        for child in self.chat_feed.winfo_children():
            child.destroy()
        self._bubble_images.clear()
        self.active_incident_id = None
        self.session_id = f"GUI-{uuid4().hex[:8].upper()}"
        self._clear_screenshot()
        self._add_welcome_message()

    def _add_user_bubble(self, text: str, pil_img: Image.Image | None = None) -> None:
        row_frame = ctk.CTkFrame(self.chat_feed, fg_color="transparent")
        row_frame.pack(fill="x", padx=10, pady=6)

        bubble = ctk.CTkFrame(row_frame, corner_radius=14, fg_color=("#1f6aa5", "#1f6aa5"))
        bubble.pack(side="right", anchor="e", padx=(90, 4))

        if pil_img is not None:
            thumb = pil_img.copy()
            thumb.thumbnail((240, 140))
            c_img = ctk.CTkImage(light_image=thumb, dark_image=thumb, size=thumb.size)
            self._bubble_images.append(c_img)
            ctk.CTkLabel(bubble, image=c_img, text="").pack(padx=12, pady=(10, 4))

        if text.strip():
            ctk.CTkLabel(
                bubble,
                text=text.strip(),
                text_color="white",
                font=ctk.CTkFont(size=13),
                justify="left",
                wraplength=520,
            ).pack(padx=14, pady=(8, 10))

        self._scroll_chat_to_bottom()

    def _add_assistant_bubble(
        self,
        text: str,
        actions: list[tuple[str, Callable[[], None]]] | None = None,
    ) -> ctk.CTkFrame:
        row_frame = ctk.CTkFrame(self.chat_feed, fg_color="transparent")
        row_frame.pack(fill="x", padx=10, pady=6)

        bubble = ctk.CTkFrame(
            row_frame,
            corner_radius=14,
            fg_color=("gray88", "gray20"),
        )
        bubble.pack(side="left", anchor="w", padx=(4, 90))

        ctk.CTkLabel(
            bubble,
            text="Support Copilot",
            font=ctk.CTkFont(size=11, weight="bold"),
            text_color=("#1f6aa5", "#6cb6ff"),
        ).pack(anchor="w", padx=14, pady=(8, 2))

        ctk.CTkLabel(
            bubble,
            text=text.strip(),
            font=ctk.CTkFont(size=13),
            justify="left",
            wraplength=560,
        ).pack(anchor="w", padx=14, pady=(0, 10))

        if actions:
            btn_row = ctk.CTkFrame(bubble, fg_color="transparent")
            btn_row.pack(anchor="w", padx=14, pady=(0, 10))

            def make_cmd(fn: Callable[[], None], container: ctk.CTkFrame) -> Callable[[], None]:
                def _run() -> None:
                    for w in container.winfo_children():
                        if isinstance(w, ctk.CTkButton):
                            w.configure(state="disabled")
                    fn()

                return _run

            for idx, (label, callback) in enumerate(actions):
                is_primary = idx == 0
                ctk.CTkButton(
                    btn_row,
                    text=label,
                    height=32,
                    corner_radius=8,
                    fg_color=("#1f6aa5", "#1f6aa5") if is_primary else ("gray76", "gray30"),
                    text_color="white" if is_primary else ("gray10", "gray95"),
                    command=make_cmd(callback, btn_row),
                ).pack(side="left", padx=(0, 8))

        self._scroll_chat_to_bottom()
        return bubble

    def _show_typing_bubble(self, initial_text: str) -> None:
        self._remove_typing_bubble()
        row_frame = ctk.CTkFrame(self.chat_feed, fg_color="transparent")
        row_frame.pack(fill="x", padx=10, pady=6)
        bubble = ctk.CTkFrame(row_frame, corner_radius=14, fg_color=("gray88", "gray20"))
        bubble.pack(side="left", anchor="w", padx=(4, 90))

        lbl = ctk.CTkLabel(
            bubble,
            text=f"⏳  {initial_text}",
            font=ctk.CTkFont(size=12, slant="italic"),
            text_color=("gray35", "gray75"),
            wraplength=520,
            justify="left",
        )
        lbl.pack(padx=14, pady=10)
        self._status_bubble_frame = row_frame
        self._status_bubble_label = lbl
        self._scroll_chat_to_bottom()

    def _update_typing_bubble(self, text: str) -> None:
        self.status_label.configure(text=text)
        if self._status_bubble_label is not None:
            self._status_bubble_label.configure(text=f"⏳  {text}")
            self._scroll_chat_to_bottom()

    def _remove_typing_bubble(self) -> None:
        if self._status_bubble_frame is not None:
            self._status_bubble_frame.destroy()
            self._status_bubble_frame = None
            self._status_bubble_label = None

    # ---------------- SCREENSHOTS ----------------
    def _paste_screenshot(self) -> None:
        try:
            grabbed = ImageGrab.grabclipboard()
            if isinstance(grabbed, Image.Image):
                buf = BytesIO()
                grabbed.save(buf, format="PNG")
                self.screenshot_base64 = base64.b64encode(buf.getvalue()).decode("ascii")
                self.screenshot_path = None
                self.attached_pil = grabbed.copy()
                self._show_attachment_bar("Clipboard screenshot attached")
                return
            if isinstance(grabbed, list) and grabbed:
                first_path = Path(grabbed[0])
                if first_path.exists():
                    with Image.open(first_path) as img:
                        self.attached_pil = img.copy()
                    self.screenshot_path = str(first_path)
                    self.screenshot_base64 = None
                    self._show_attachment_bar(f"Attached: {first_path.name}")
                    return
            messagebox.showinfo(
                "Clipboard Empty",
                "No image found in clipboard. Press Win+Shift+S to capture your screen first.",
                parent=self,
            )
        except Exception as exc:
            messagebox.showerror("Paste Error", f"Could not read clipboard image: {exc}", parent=self)

    def _browse_screenshot(self) -> None:
        selected = filedialog.askopenfilename(
            title="Select Screenshot",
            filetypes=[("Image Files", "*.png *.jpg *.jpeg *.bmp")],
        )
        if selected:
            try:
                with Image.open(selected) as img:
                    self.attached_pil = img.copy()
                self.screenshot_path = selected
                self.screenshot_base64 = None
                self._show_attachment_bar(f"Attached: {Path(selected).name}")
            except Exception as exc:
                messagebox.showerror("Image Error", f"Could not open image: {exc}", parent=self)

    def _show_attachment_bar(self, label_text: str) -> None:
        self.attach_label.configure(text=f"📎  {label_text}")
        self.attach_bar.grid(row=3, column=0, sticky="ew", pady=(0, 6))

    def _clear_screenshot(self) -> None:
        self.screenshot_path = None
        self.screenshot_base64 = None
        self.attached_pil = None
        self.attach_bar.grid_forget()

    # ---------------- CHATBOT ORCHESTRATION ----------------
    def _send_chat_message(self) -> None:
        if self.is_busy:
            return
        user_text = self.chat_input.get("1.0", "end").strip()
        if not user_text and not self.screenshot_base64 and not self.screenshot_path:
            return

        b64_snap = self.screenshot_base64
        path_snap = self.screenshot_path
        pil_snap = self.attached_pil
        has_screenshot = bool(b64_snap or path_snap)

        self.chat_input.delete("1.0", "end")
        self._clear_screenshot()

        display_text = user_text or "Shared a screenshot"
        self._add_user_bubble(display_text, pil_img=pil_snap)
        save_chat_message(session_id=self.session_id, role="user", content=display_text)

        self._set_busy(True, "Understanding your request...")
        self._show_typing_bubble("Understanding your request...")

        def worker() -> None:
            try:
                scope = classify_request_scope(user_text, has_screenshot=has_screenshot)

                if scope == "OUT_OF_SCOPE":
                    msg = out_of_scope_message()
                    self.after(0, lambda m=msg: self._on_simple_reply(m))
                    return

                if scope == "INSTALL_REQUEST":
                    res = handle_software_install(
                        user_text,
                        progress_cb=lambda m: self.after(0, lambda msg=m: self._update_typing_bubble(msg)),
                    )
                    self.after(0, lambda r=res: self._on_simple_reply(r["user_message"]))
                    return

                if scope == "UNINSTALL_REQUEST":
                    self.after(0, lambda t=user_text: self._ask_uninstall_confirmation(t))
                    return

                if scope == "UPDATE_REQUEST":
                    self.after(0, lambda: self._update_typing_bubble("Checking Windows for available updates..."))
                    info = list_pending_updates()
                    self.after(0, lambda res=info: self._on_chat_updates_found(res))
                    return

                # IN_SCOPE_ISSUE
                screen_text = ""
                if b64_snap:
                    self.after(0, lambda: self._update_typing_bubble("Reading text from your screenshot..."))
                    screen_text = extract_text_from_screenshot_base64(b64_snap)
                elif path_snap:
                    self.after(0, lambda: self._update_typing_bubble("Reading text from your screenshot..."))
                    screen_text = extract_text_from_screenshot(path_snap)

                combined_input = display_text
                if screen_text and not screen_text.startswith("["):
                    combined_input = (
                        f"{user_text}\n\nText from screenshot:\n{screen_text}"
                        if user_text
                        else f"Screenshot text:\n{screen_text}"
                    )

                self.after(0, lambda: self._update_typing_bubble("Checking knowledge base runbooks..."))
                classification = classify_issue_from_kb(combined_input)
                confirm_prompt = ask_diagnostic_confirmation(classification)
                self.after(
                    0,
                    lambda ci=combined_input, cls=classification, cp=confirm_prompt: self._on_issue_classified(
                        ci, cls, cp
                    ),
                )
            except Exception as exc:
                err_msg = str(exc)
                self.after(0, lambda m=err_msg: self._on_chat_error(m))

        threading.Thread(target=worker, daemon=True).start()

    def _on_simple_reply(self, message: str) -> None:
        self._remove_typing_bubble()
        self._set_busy(False, "Ready to help.")
        self._add_assistant_bubble(message)
        save_chat_message(session_id=self.session_id, role="assistant", content=message)

    def _ask_uninstall_confirmation(self, request_text: str) -> None:
        self._remove_typing_bubble()
        self._set_busy(False, "Waiting for confirmation...")
        msg = f"Just to confirm — should I go ahead and remove this program ({request_text}) from your computer?"
        self._add_assistant_bubble(
            msg,
            actions=[
                ("Yes, Uninstall", lambda t=request_text: self._run_chat_uninstall(t)),
                ("Cancel", lambda: self._on_simple_reply("Okay, I cancelled the removal.")),
            ],
        )

    def _run_chat_uninstall(self, request_text: str) -> None:
        self._set_busy(True, "Removing program...")
        self._show_typing_bubble("Locating and removing program...")

        def worker() -> None:
            try:
                res = handle_software_uninstall(
                    request_text,
                    user_confirmed=True,
                    progress_cb=lambda m: self.after(0, lambda msg=m: self._update_typing_bubble(msg)),
                )
                self.after(0, lambda r=res: self._on_simple_reply(r["user_message"]))
            except Exception as exc:
                err_msg = str(exc)
                self.after(0, lambda m=err_msg: self._on_chat_error(m))

        threading.Thread(target=worker, daemon=True).start()

    def _on_chat_updates_found(self, info: dict[str, Any]) -> None:
        self._remove_typing_bubble()
        self._set_busy(False, "Ready to help.")
        updates = info.get("updates") or []
        if not updates:
            self._add_assistant_bubble(info.get("user_message", "Everything is up to date."))
            return

        preview = "\n".join(
            f"• {u['name']} ({u['current']} → {u['available']})" for u in updates[:8]
        )
        extra = f"\n...and {len(updates) - 8} more." if len(updates) > 8 else ""
        msg = f"{info.get('user_message', '')}\n\n{preview}{extra}"
        self._add_assistant_bubble(
            msg,
            actions=[
                (f"Update All ({len(updates)})", lambda u=updates: self._run_chat_updates(u)),
                ("Open Updates Tab", lambda: self._show_view("apps")),
            ],
        )

    def _run_chat_updates(self, updates: list[dict[str, str]]) -> None:
        self._set_busy(True, "Installing updates...")
        self._show_typing_bubble(f"Installing {len(updates)} updates...")

        def worker() -> None:
            try:
                res = apply_selected_updates(selected_updates=updates, user_approved=True)
                self.after(0, lambda r=res: self._on_simple_reply(r["user_message"]))
            except Exception as exc:
                err_msg = str(exc)
                self.after(0, lambda m=err_msg: self._on_chat_error(m))

        threading.Thread(target=worker, daemon=True).start()

    def _on_issue_classified(
        self, combined_input: str, classification: dict[str, Any], confirm_prompt: str
    ) -> None:
        self._remove_typing_bubble()
        self._set_busy(False, "Waiting for your confirmation...")
        save_chat_message(session_id=self.session_id, role="assistant", content=confirm_prompt)

        self._add_assistant_bubble(
            confirm_prompt,
            actions=[
                (
                    "Yes, Fix It",
                    lambda ci=combined_input, cls=classification: self._start_autonomous_fix(ci, cls),
                ),
                ("No, Cancel", lambda: self._on_simple_reply("Okay, I won't make any changes.")),
            ],
        )

    def _start_autonomous_fix(self, combined_input: str, classification: dict[str, Any]) -> None:
        inc_id = f"INC-{uuid4().hex[:8].upper()}"
        started_ts = datetime.now(timezone.utc).isoformat()
        create_incident(
            incident_id=inc_id,
            error_title=combined_input[:120],
            error_logs=classification.get("tech_note", ""),
            started_at=started_ts,
            issue_type=classification.get("category", "App"),
        )
        self.active_incident_id = inc_id
        self.active_started_at = started_ts
        self.active_issue_summary = combined_input

        self._set_busy(True, "Working on fixing your issue...")
        self._show_typing_bubble("Checking diagnostics and running safe fixes...")

        def fix_worker() -> None:
            try:
                result = execute_autonomous_resolution(
                    user_text=combined_input,
                    classification=classification,
                    progress_cb=lambda msg: self.after(0, lambda m=msg: self._update_typing_bubble(m)),
                )
                self.after(0, lambda r=result: self._on_fix_finished(r))
            except Exception as exc:
                err_msg = str(exc)
                self.after(0, lambda m=err_msg: self._on_chat_error(m))

        threading.Thread(target=fix_worker, daemon=True).start()

    def _on_fix_finished(self, result: dict[str, Any]) -> None:
        self._remove_typing_bubble()
        self._set_busy(False, "Ready to help.")

        outcome = result.get("outcome", "RESOLVED_BY_AGENT")
        user_msg = result.get("user_message", "")
        self.active_tech_report = result.get("tech_team_report", "")
        save_chat_message(session_id=self.session_id, role="assistant", content=user_msg)

        if outcome == "NEEDS_TECH_TEAM":
            full_msg = f"{user_msg}\n\nThis looks like it needs the tech team. Should I draft the diagnostic email in Gmail for you?"
            actions = [
                ("Draft Email to Tech Team", self._draft_tech_email),
                ("Yes, Problem Solved", self._mark_resolved_in_chat),
            ]
        else:
            full_msg = f"{user_msg}\n\nDid that solve your problem?"
            actions = [
                ("Yes, Problem Solved", self._mark_resolved_in_chat),
                ("Still Broken — Email Tech Team", self._draft_tech_email),
            ]

        self._add_assistant_bubble(full_msg, actions=actions)

    def _mark_resolved_in_chat(self) -> None:
        if not self.active_incident_id:
            return
        duration = mark_incident_resolved(
            incident_id=self.active_incident_id,
            resolution_summary="Resolved automatically by Support Copilot.",
        )
        self.active_incident_id = None
        msg = f"Glad everything is working smoothly! I saved this record (time taken: {duration} seconds)."
        self._add_assistant_bubble(msg)
        save_chat_message(session_id=self.session_id, role="assistant", content=msg)

    def _draft_tech_email(self) -> None:
        if not self.active_incident_id:
            return
        inc_id = self.active_incident_id
        started = self.active_started_at or datetime.now(timezone.utc).isoformat()
        summary = self.active_issue_summary
        tech_report = self.active_tech_report

        self._set_busy(True, "Preparing tech-team email...")
        self._show_typing_bubble("Drafting diagnostic email and opening Gmail...")

        def mail_worker() -> None:
            try:
                mark_incident_escalated(
                    incident_id=inc_id,
                    notes="Escalated to tech team with user confirmation.",
                )
                draft = generate_escalation_email_content(
                    incident_id=inc_id,
                    timestamp=started,
                    error_summary=summary,
                    logs=tech_report,
                    guidance_tried="Automated check and safe remediation attempted by Support Copilot.",
                )
                gmail_info = open_gmail_and_guide_user(draft)
                self.after(0, lambda d=draft, g=gmail_info: self._on_mail_drafted(d, g))
            except Exception as exc:
                err_msg = str(exc)
                self.after(0, lambda m=err_msg: self._on_chat_error(m))

        threading.Thread(target=mail_worker, daemon=True).start()

    def _on_mail_drafted(self, draft: dict, gmail_info: dict) -> None:
        self._remove_typing_bubble()
        self._set_busy(False, "Email drafted.")
        self.active_incident_id = None
        msg = (
            "I copied the diagnostic message to your clipboard and opened Gmail.\n\n"
            f"To: {draft.get('to', '')}\n"
            f"Subject: {draft.get('subject', '')}\n\n"
            f"{draft.get('body', '')}\n\n"
            f"How to send:\n{gmail_info.get('paste_instructions', '')}"
        )
        self._add_assistant_bubble(msg)

    def _on_chat_error(self, message: str) -> None:
        self._remove_typing_bubble()
        self._set_busy(False, "Stopped due to an error.")
        self._add_assistant_bubble(
            f"Something went wrong while processing that.\nIf this is an AI model error, check your Groq API key in Settings.\n\nDetails: {message}"
        )

    # ---------------- VIEW 2: APPS & UPDATES ----------------
    def _build_apps_view(self) -> ctk.CTkFrame:
        view = ctk.CTkFrame(self.main_container, fg_color="transparent")
        view.grid_rowconfigure(2, weight=1)
        view.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(
            view,
            text="Apps & Windows Updates",
            font=ctk.CTkFont(size=20, weight="bold"),
        ).grid(row=0, column=0, sticky="w", pady=(0, 12))

        # Install / Uninstall card
        sw_card = ctk.CTkFrame(view, corner_radius=12)
        sw_card.grid(row=1, column=0, sticky="ew", pady=(0, 14))

        ctk.CTkLabel(
            sw_card,
            text="Install or Uninstall Software",
            font=ctk.CTkFont(size=15, weight="bold"),
        ).pack(anchor="w", padx=16, pady=(14, 8))

        sw_row = ctk.CTkFrame(sw_card, fg_color="transparent")
        sw_row.pack(fill="x", padx=16, pady=(0, 8))

        self.app_name_var = tk.StringVar()
        ctk.CTkEntry(
            sw_row,
            textvariable=self.app_name_var,
            placeholder_text="Enter program name (e.g., Notepad++, VLC, 7-Zip)...",
            width=360,
            height=36,
        ).pack(side="left", padx=(0, 10))

        self.install_btn = ctk.CTkButton(
            sw_row, text="Install", width=110, height=36, command=self._install_app
        )
        self.install_btn.pack(side="left", padx=(0, 8))

        self.uninstall_btn = ctk.CTkButton(
            sw_row,
            text="Uninstall",
            width=110,
            height=36,
            fg_color=("#c0392b", "#a93226"),
            hover_color=("#922b21", "#922b21"),
            command=self._uninstall_app,
        )
        self.uninstall_btn.pack(side="left")

        self.sw_result_var = tk.StringVar(value="")
        ctk.CTkLabel(
            sw_card,
            textvariable=self.sw_result_var,
            wraplength=740,
            justify="left",
            text_color=("gray30", "gray80"),
        ).pack(anchor="w", padx=16, pady=(4, 14))

        # Updates Card
        upd_card = ctk.CTkFrame(view, corner_radius=12)
        upd_card.grid(row=2, column=0, sticky="nsew")
        upd_card.grid_rowconfigure(2, weight=1)
        upd_card.grid_columnconfigure(0, weight=1)

        upd_top = ctk.CTkFrame(upd_card, fg_color="transparent")
        upd_top.grid(row=0, column=0, sticky="ew", padx=16, pady=(14, 6))

        ctk.CTkLabel(
            upd_top,
            text="Available App Updates",
            font=ctk.CTkFont(size=15, weight="bold"),
        ).pack(side="left")

        self.apply_upd_btn = ctk.CTkButton(
            upd_top,
            text="Update Selected",
            state="disabled",
            command=self._apply_updates,
        )
        self.apply_upd_btn.pack(side="right")

        self.check_upd_btn = ctk.CTkButton(
            upd_top,
            text="Check Updates",
            command=self._check_updates,
        )
        self.check_upd_btn.pack(side="right", padx=(0, 8))

        self.upd_msg_var = tk.StringVar(
            value="Click 'Check Updates' to scan for waiting software updates."
        )
        ctk.CTkLabel(
            upd_card,
            textvariable=self.upd_msg_var,
            wraplength=740,
            justify="left",
        ).grid(row=1, column=0, sticky="w", padx=16, pady=(0, 8))

        self.updates_scroll = ctk.CTkScrollableFrame(upd_card, corner_radius=8)
        self.updates_scroll.grid(row=2, column=0, sticky="nsew", padx=16, pady=(0, 14))

        return view

    def _install_app(self) -> None:
        name = self.app_name_var.get().strip()
        if not name:
            messagebox.showwarning("Program Name", "Enter a program name first.", parent=self)
            return

        self._set_busy(True, f"Installing {name}...")
        self.install_btn.configure(state="disabled")
        self.uninstall_btn.configure(state="disabled")
        self.sw_result_var.set(f"Looking up and installing {name}...")

        def worker() -> None:
            try:
                res = handle_software_install(
                    f"Install {name}",
                    progress_cb=lambda m: self.after(0, lambda msg=m: self.status_label.configure(text=msg)),
                )
                self.after(0, lambda msg=res["user_message"]: self._on_sw_done(msg))
            except Exception as exc:
                err_msg = str(exc)
                self.after(0, lambda m=err_msg: self._on_sw_error(m))

        threading.Thread(target=worker, daemon=True).start()

    def _uninstall_app(self) -> None:
        name = self.app_name_var.get().strip()
        if not name:
            messagebox.showwarning("Program Name", "Enter a program name first.", parent=self)
            return

        confirmed = messagebox.askyesno(
            "Confirm Removal",
            f"Are you sure you want to uninstall {name} from your computer?",
            parent=self,
        )
        if not confirmed:
            self.sw_result_var.set(f"Cancelled — kept {name} installed.")
            return

        self._set_busy(True, f"Uninstalling {name}...")
        self.install_btn.configure(state="disabled")
        self.uninstall_btn.configure(state="disabled")
        self.sw_result_var.set(f"Removing {name}...")

        def worker() -> None:
            try:
                res = handle_software_uninstall(
                    f"Uninstall {name}",
                    user_confirmed=True,
                    progress_cb=lambda m: self.after(0, lambda msg=m: self.status_label.configure(text=msg)),
                )
                self.after(0, lambda msg=res["user_message"]: self._on_sw_done(msg))
            except Exception as exc:
                err_msg = str(exc)
                self.after(0, lambda m=err_msg: self._on_sw_error(m))

        threading.Thread(target=worker, daemon=True).start()

    def _on_sw_done(self, message: str) -> None:
        self.install_btn.configure(state="normal")
        self.uninstall_btn.configure(state="normal")
        self.sw_result_var.set(message)
        self._set_busy(False, "Ready to help.")

    def _on_sw_error(self, message: str) -> None:
        self.install_btn.configure(state="normal")
        self.uninstall_btn.configure(state="normal")
        self.sw_result_var.set(f"Error: {message}")
        self._set_busy(False, "Stopped due to an error.")

    def _check_updates(self) -> None:
        self.check_upd_btn.configure(state="disabled")
        self.apply_upd_btn.configure(state="disabled")
        self.upd_msg_var.set("Scanning for available updates...")
        self._set_busy(True, "Checking for updates...")

        for child in self.updates_scroll.winfo_children():
            child.destroy()
        self.update_vars.clear()

        def worker() -> None:
            try:
                result = list_pending_updates()
                self.after(0, lambda r=result: self._on_updates_listed(r))
            except Exception as exc:
                err_msg = str(exc)
                self.after(0, lambda m=err_msg: self._on_updates_error(m))

        threading.Thread(target=worker, daemon=True).start()

    def _on_updates_listed(self, result: dict) -> None:
        self.check_upd_btn.configure(state="normal")
        self._set_busy(False, "Update check complete.")
        updates = result.get("updates") or []
        self.upd_msg_var.set(result.get("user_message", ""))

        if not updates:
            return

        for item in updates:
            var = tk.BooleanVar(value=True)
            label = f"{item['name']}   ({item['current']}  →  {item['available']})"
            chk = ctk.CTkCheckBox(self.updates_scroll, text=label, variable=var)
            chk.pack(anchor="w", padx=8, pady=4)
            self.update_vars.append((var, item))

        self.apply_upd_btn.configure(state="normal")

    def _apply_updates(self) -> None:
        chosen = [item for var, item in self.update_vars if var.get()]
        if not chosen:
            messagebox.showinfo("None Selected", "Check at least one update to install.", parent=self)
            return

        names_preview = "\n".join(f"• {u['name']}" for u in chosen[:10])
        if not messagebox.askyesno(
            "Permission to Update",
            f"Update these {len(chosen)} item(s)?\n\n{names_preview}",
            parent=self,
        ):
            self.upd_msg_var.set("Updates cancelled — nothing was changed.")
            return

        self.apply_upd_btn.configure(state="disabled")
        self.check_upd_btn.configure(state="disabled")
        self._set_busy(True, f"Updating {len(chosen)} item(s)...")
        self.upd_msg_var.set("Installing selected updates... Please wait.")

        def worker() -> None:
            try:
                res = apply_selected_updates(selected_updates=chosen, user_approved=True)
                self.after(0, lambda r=res: self._on_updates_applied(r))
            except Exception as exc:
                err_msg = str(exc)
                self.after(0, lambda m=err_msg: self._on_updates_error(m))

        threading.Thread(target=worker, daemon=True).start()

    def _on_updates_applied(self, res: dict) -> None:
        self.check_upd_btn.configure(state="normal")
        self._set_busy(False, "Selected updates finished.")
        self.upd_msg_var.set(res.get("user_message", "Done."))

    def _on_updates_error(self, message: str) -> None:
        self.check_upd_btn.configure(state="normal")
        if self.update_vars:
            self.apply_upd_btn.configure(state="normal")
        self.upd_msg_var.set(f"Error: {message}")
        self._set_busy(False, "Update check failed.")

    # ---------------- VIEW 3: ENTERPRISE IT KNOWLEDGE BASE ----------------
    def _build_kb_view(self) -> ctk.CTkFrame:
        view = ctk.CTkFrame(self.main_container, fg_color="transparent")
        view.grid_rowconfigure(2, weight=1)
        view.grid_columnconfigure(0, weight=1)

        top = ctk.CTkFrame(view, fg_color="transparent")
        top.grid(row=0, column=0, sticky="ew", pady=(0, 10))
        ctk.CTkLabel(
            top,
            text="Enterprise IT Knowledge Base",
            font=ctk.CTkFont(size=20, weight="bold"),
        ).pack(side="left")
        ctk.CTkLabel(
            top,
            text="Add internal Markdown (.md) runbooks — auto-embedded into the FAISS vector DB",
            font=ctk.CTkFont(size=12),
            text_color=("gray45", "gray65"),
        ).pack(side="left", padx=(12, 0), pady=(4, 0))

        # Upload & Author Card
        author_card = ctk.CTkFrame(view, corner_radius=12)
        author_card.grid(row=1, column=0, sticky="ew", pady=(0, 12))
        author_card.grid_columnconfigure(0, weight=1)

        upload_row = ctk.CTkFrame(author_card, fg_color="transparent")
        upload_row.grid(row=0, column=0, sticky="ew", padx=16, pady=(14, 8))

        self.kb_upload_btn = ctk.CTkButton(
            upload_row,
            text="📄  Upload Markdown (.md) Files",
            height=36,
            command=self._upload_kb_markdown,
        )
        self.kb_upload_btn.pack(side="left")

        self.kb_status_var = tk.StringVar(
            value=f"KB Folder: {KB_DOCS_DIR}"
        )
        ctk.CTkLabel(
            upload_row,
            textvariable=self.kb_status_var,
            font=ctk.CTkFont(size=12),
            text_color=("gray40", "gray70"),
            wraplength=520,
            justify="left",
        ).pack(side="left", padx=(14, 0))

        ctk.CTkLabel(
            author_card,
            text="Or Write / Paste a New Internal App Runbook (Markdown):",
            font=ctk.CTkFont(size=13, weight="bold"),
        ).grid(row=1, column=0, sticky="w", padx=16, pady=(6, 4))

        name_row = ctk.CTkFrame(author_card, fg_color="transparent")
        name_row.grid(row=2, column=0, sticky="ew", padx=16, pady=(0, 6))
        ctk.CTkLabel(name_row, text="Runbook Filename:").pack(side="left", padx=(0, 8))
        self.kb_filename_var = tk.StringVar()
        ctk.CTkEntry(
            name_row,
            textvariable=self.kb_filename_var,
            placeholder_text="e.g., sap_erp_login_fix.md",
            width=300,
        ).pack(side="left", padx=(0, 10))

        self.kb_save_btn = ctk.CTkButton(
            name_row,
            text="Save & Embed to Vector DB",
            height=34,
            command=self._save_authored_kb,
        )
        self.kb_save_btn.pack(side="left")

        self.kb_editor = ctk.CTkTextbox(
            author_card,
            height=130,
            wrap="word",
            font=ctk.CTkFont(size=12),
            corner_radius=8,
        )
        self.kb_editor.grid(row=3, column=0, sticky="ew", padx=16, pady=(0, 14))
        self.kb_editor.insert(
            "1.0",
            "# Internal App Troubleshooting\n\n## Symptoms\n- \n\n## Resolution Steps\n1. \n",
        )

        # Indexed Files List Card
        list_card = ctk.CTkFrame(view, corner_radius=12)
        list_card.grid(row=2, column=0, sticky="nsew")
        list_card.grid_rowconfigure(1, weight=1)
        list_card.grid_columnconfigure(0, weight=1)

        list_hdr = ctk.CTkFrame(list_card, fg_color="transparent")
        list_hdr.grid(row=0, column=0, sticky="ew", padx=16, pady=(12, 4))
        ctk.CTkLabel(
            list_hdr,
            text="Indexed Runbooks in Knowledge Base",
            font=ctk.CTkFont(size=14, weight="bold"),
        ).pack(side="left")
        ctk.CTkButton(
            list_hdr, text="Refresh", width=90, command=self._refresh_kb_list
        ).pack(side="right")

        self.kb_files_scroll = ctk.CTkScrollableFrame(list_card, corner_radius=8)
        self.kb_files_scroll.grid(row=1, column=0, sticky="nsew", padx=16, pady=(4, 14))

        return view

    def _refresh_kb_list(self) -> None:
        for child in self.kb_files_scroll.winfo_children():
            child.destroy()
        files = list_kb_files()
        if not files:
            ctk.CTkLabel(
                self.kb_files_scroll,
                text="No markdown runbooks found yet.",
                text_color=("gray45", "gray65"),
            ).pack(anchor="w", padx=8, pady=6)
            return
        for f in files:
            ctk.CTkLabel(
                self.kb_files_scroll,
                text=f"📄  {f['name']}   ({f['size_kb']} KB)",
                font=ctk.CTkFont(size=12),
            ).pack(anchor="w", padx=8, pady=3)

    def _upload_kb_markdown(self) -> None:
        selected = filedialog.askopenfilenames(
            title="Select Enterprise Markdown Runbooks",
            filetypes=[("Markdown / Text Files", "*.md *.txt")],
        )
        if not selected:
            return

        self.kb_upload_btn.configure(state="disabled")
        self.kb_save_btn.configure(state="disabled")
        self._set_busy(True, "Embedding Markdown files into vector DB...")
        self.kb_status_var.set("Converting Markdown files to embeddings...")

        def worker() -> None:
            try:
                stats = add_markdown_files_to_kb(list(selected))
                self.after(0, lambda s=stats: self._on_kb_updated(s))
            except Exception as exc:
                err_msg = str(exc)
                self.after(0, lambda m=err_msg: self._on_kb_error(m))

        threading.Thread(target=worker, daemon=True).start()

    def _save_authored_kb(self) -> None:
        filename = self.kb_filename_var.get().strip()
        content = self.kb_editor.get("1.0", "end").strip()
        if not filename or not content:
            messagebox.showwarning(
                "Missing Details",
                "Enter a runbook filename and Markdown content first.",
                parent=self,
            )
            return

        self.kb_upload_btn.configure(state="disabled")
        self.kb_save_btn.configure(state="disabled")
        self._set_busy(True, "Saving and embedding runbook...")
        self.kb_status_var.set("Saving Markdown and updating FAISS embeddings...")

        def worker() -> None:
            try:
                stats = save_markdown_runbook(filename, content)
                self.after(0, lambda s=stats: self._on_kb_updated(s))
            except Exception as exc:
                err_msg = str(exc)
                self.after(0, lambda m=err_msg: self._on_kb_error(m))

        threading.Thread(target=worker, daemon=True).start()

    def _on_kb_updated(self, stats: dict[str, Any]) -> None:
        self.kb_upload_btn.configure(state="normal")
        self.kb_save_btn.configure(state="normal")
        self._set_busy(False, "Knowledge base updated.")
        doc_cnt = stats.get("doc_count", 0)
        vec_cnt = stats.get("vector_count", 0)
        self.kb_status_var.set(
            f"Embedded {doc_cnt} runbook(s) ({vec_cnt} vector chunks) into FAISS vector DB."
        )
        self._refresh_kb_list()
        messagebox.showinfo(
            "Knowledge Base Updated",
            f"Successfully converted Markdown to embeddings and stored in vector DB.\n\n"
            f"Total runbooks: {doc_cnt}\nVector chunks: {vec_cnt}",
            parent=self,
        )

    def _on_kb_error(self, message: str) -> None:
        self.kb_upload_btn.configure(state="normal")
        self.kb_save_btn.configure(state="normal")
        self._set_busy(False, "KB embedding failed.")
        self.kb_status_var.set(f"Error: {message}")
        messagebox.showerror("Knowledge Base Error", message, parent=self)

    # ---------------- VIEW 4: PAST RECORDS (MAX 10) & STATS ----------------
    def _build_records_view(self) -> ctk.CTkFrame:
        view = ctk.CTkFrame(self.main_container, fg_color="transparent")
        view.grid_rowconfigure(2, weight=1)
        view.grid_columnconfigure(0, weight=1)

        top = ctk.CTkFrame(view, fg_color="transparent")
        top.grid(row=0, column=0, sticky="ew", pady=(0, 10))

        ctk.CTkLabel(
            top,
            text="Past Records & Issue Metrics (Latest 10)",
            font=ctk.CTkFont(size=20, weight="bold"),
        ).pack(side="left")

        ctk.CTkButton(top, text="Refresh", width=100, command=self._refresh_records).pack(
            side="right"
        )

        # Stats Summary Strip
        stats_bar = ctk.CTkFrame(view, corner_radius=12)
        stats_bar.grid(row=1, column=0, sticky="ew", pady=(0, 12))

        self.stats_summary_var = tk.StringVar(value="Loading issue metrics...")
        ctk.CTkLabel(
            stats_bar,
            textvariable=self.stats_summary_var,
            font=ctk.CTkFont(size=13, weight="bold"),
            justify="left",
            wraplength=780,
        ).pack(anchor="w", padx=16, pady=(12, 4))

        self.stats_type_var = tk.StringVar(value="")
        ctk.CTkLabel(
            stats_bar,
            textvariable=self.stats_type_var,
            font=ctk.CTkFont(size=12),
            text_color=("gray40", "gray75"),
            justify="left",
            wraplength=780,
        ).pack(anchor="w", padx=16, pady=(0, 12))

        table_card = ctk.CTkFrame(view, corner_radius=12)
        table_card.grid(row=2, column=0, sticky="nsew")
        table_card.grid_rowconfigure(0, weight=1)
        table_card.grid_columnconfigure(0, weight=1)

        style = ttk.Style()
        style.theme_use("clam")
        style.configure(
            "Treeview",
            background="#242424",
            foreground="#f0f0f0",
            fieldbackground="#242424",
            rowheight=28,
            borderwidth=0,
        )
        style.configure(
            "Treeview.Heading",
            background="#1f6aa5",
            foreground="white",
            font=("Segoe UI", 10, "bold"),
        )

        cols = ("id", "issue", "type", "status", "duration")
        self.records_tree = ttk.Treeview(
            table_card, columns=cols, show="headings", height=14
        )
        self.records_tree.heading("id", text="Incident ID")
        self.records_tree.heading("issue", text="Issue Name")
        self.records_tree.heading("type", text="Issue Type")
        self.records_tree.heading("status", text="Status")
        self.records_tree.heading("duration", text="Time Taken (s)")

        self.records_tree.column("id", width=110)
        self.records_tree.column("issue", width=370)
        self.records_tree.column("type", width=110)
        self.records_tree.column("status", width=130)
        self.records_tree.column("duration", width=110)
        self.records_tree.grid(row=0, column=0, sticky="nsew", padx=12, pady=12)

        return view

    def _refresh_records(self) -> None:
        stats = get_issue_stats()
        self.stats_summary_var.set(
            f"Issues Solved (All Time): {stats['total_solved']}   |   "
            f"Total Issues Logged: {stats['total_issues']}   |   "
            f"Stored Past Records: {stats['stored_count']} / {stats['max_stored']}"
        )
        by_type = stats.get("by_type") or {}
        if by_type:
            parts = [
                f"{t}: {vals['solved']} solved / {vals['total']} total"
                for t, vals in sorted(by_type.items())
            ]
            self.stats_type_var.set("By Issue Type:  " + "   •   ".join(parts))
        else:
            self.stats_type_var.set("By Issue Type:  No issues logged yet.")

        for row_id in self.records_tree.get_children():
            self.records_tree.delete(row_id)

        for rec in list_recent_incidents(limit=10):
            self.records_tree.insert(
                "",
                "end",
                values=(
                    rec.get("incident_id", ""),
                    rec.get("error_title", ""),
                    rec.get("issue_type", "App"),
                    rec.get("status", ""),
                    rec.get("duration_seconds") if rec.get("duration_seconds") is not None else "-",
                ),
            )


if __name__ == "__main__":
    app = SupportCopilotDesktopApp()
    app.mainloop()
