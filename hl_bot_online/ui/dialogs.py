"""Modal dialogs for importing bots, app settings, updates, and uninstalling."""

from __future__ import annotations

import tkinter as tk
import webbrowser
from pathlib import Path
from tkinter import filedialog, messagebox, ttk
from typing import Callable, Dict, List, Optional

from hl_bot_online import APP_NAME, APP_VERSION, GITHUB_URL
from hl_bot_online.backgrounds import (
    BUILTIN_BACKGROUNDS,
    download_background_url,
    list_saved_custom_backgrounds,
    resolve_background_path,
    upload_background_file,
)
from hl_bot_online.config import AppSettings
from hl_bot_online.reporter import send_problem_report
from hl_bot_online.startup import create_shortcut, get_shortcut_paths, is_startup_enabled, set_startup_enabled
from hl_bot_online.ui.theme import BACKGROUND_PRESETS, COLORS, FONTS, make_button
from hl_bot_online.updater import (
    UpdateCheckResult,
    download_release_asset,
    select_preferred_asset,
)


class ImportBotDialog(tk.Toplevel):
    """Dialog allowing the user to import a Discord bot from GitHub URL or local files."""

    def __init__(
        self,
        parent: tk.Misc,
        on_import_github: Callable[[str, str], None],
        on_import_local_folder: Callable[[Path, str], None],
        on_import_local_files: Callable[[List[Path], str], None],
    ) -> None:
        super().__init__(parent)
        self.title(f"Import Discord Bot — {APP_NAME}")
        self.configure(bg=COLORS["bg_root"])
        self.geometry("560x390")
        self.resizable(False, False)
        self.transient(parent)
        self.grab_set()

        self._on_import_github = on_import_github
        self._on_import_local_folder = on_import_local_folder
        self._on_import_local_files = on_import_local_files

        self.selected_folder: Optional[Path] = None
        self.selected_files: List[Path] = []

        self._build_ui()
        self._center_on_parent(parent)

    def _center_on_parent(self, parent: tk.Misc) -> None:
        self.update_idletasks()
        px = parent.winfo_rootx() + (parent.winfo_width() - self.winfo_width()) // 2
        py = parent.winfo_rooty() + (parent.winfo_height() - self.winfo_height()) // 2
        self.geometry(f"+{max(px, 20)}+{max(py, 20)}")

    def _build_ui(self) -> None:
        container = tk.Frame(self, bg=COLORS["bg_root"], padx=20, pady=16)
        container.pack(fill="both", expand=True)

        tk.Label(
            container,
            text="Import a Discord Bot",
            bg=COLORS["bg_root"],
            fg=COLORS["text_primary"],
            font=FONTS["title"],
        ).pack(anchor="w")
        tk.Label(
            container,
            text="HL Bot Online will automatically install dependencies and detect settings.",
            bg=COLORS["bg_root"],
            fg=COLORS["text_secondary"],
            font=FONTS["small"],
        ).pack(anchor="w", pady=(2, 12))

        notebook = ttk.Notebook(container)
        notebook.pack(fill="both", expand=True)

        # Tab 1: GitHub URL
        gh_tab = tk.Frame(notebook, bg=COLORS["bg_card"], padx=16, pady=16)
        notebook.add(gh_tab, text="  GitHub URL  ")

        tk.Label(gh_tab, text="GitHub Repository URL", bg=COLORS["bg_card"], fg=COLORS["text_primary"], font=FONTS["body_bold"]).pack(anchor="w")
        tk.Label(
            gh_tab,
            text="Example: https://github.com/username/my-discord-bot",
            bg=COLORS["bg_card"],
            fg=COLORS["text_muted"],
            font=FONTS["small"],
        ).pack(anchor="w", pady=(2, 6))

        self.gh_url_var = tk.StringVar()
        gh_entry = tk.Entry(
            gh_tab,
            textvariable=self.gh_url_var,
            bg=COLORS["bg_input"],
            fg=COLORS["text_primary"],
            insertbackground=COLORS["text_primary"],
            relief="flat",
            font=FONTS["body"],
        )
        gh_entry.pack(fill="x", ipady=7)
        gh_entry.focus_set()

        tk.Label(gh_tab, text="Bot Display Name (optional)", bg=COLORS["bg_card"], fg=COLORS["text_primary"], font=FONTS["body_bold"]).pack(anchor="w", pady=(14, 4))
        self.gh_name_var = tk.StringVar()
        tk.Entry(
            gh_tab,
            textvariable=self.gh_name_var,
            bg=COLORS["bg_input"],
            fg=COLORS["text_primary"],
            insertbackground=COLORS["text_primary"],
            relief="flat",
            font=FONTS["body"],
        ).pack(fill="x", ipady=7)

        gh_actions = tk.Frame(gh_tab, bg=COLORS["bg_card"])
        gh_actions.pack(fill="x", pady=(20, 0))
        make_button(gh_actions, "Cancel", self.destroy, kind="secondary").pack(side="right", padx=(8, 0))
        make_button(gh_actions, "Clone & Auto-Setup", self._submit_github, kind="primary").pack(side="right")

        # Tab 2: Local Files / Folder
        local_tab = tk.Frame(notebook, bg=COLORS["bg_card"], padx=16, pady=16)
        notebook.add(local_tab, text="  Upload Local Files  ")

        tk.Label(local_tab, text="Choose Bot Source", bg=COLORS["bg_card"], fg=COLORS["text_primary"], font=FONTS["body_bold"]).pack(anchor="w")
        btn_row = tk.Frame(local_tab, bg=COLORS["bg_card"])
        btn_row.pack(fill="x", pady=(8, 8))
        make_button(btn_row, "Select Bot Folder...", self._pick_folder, kind="secondary").pack(side="left", padx=(0, 8))
        make_button(btn_row, "Select File(s) or .zip...", self._pick_files, kind="secondary").pack(side="left")

        self.local_summary_var = tk.StringVar(value="No folder or files selected yet.")
        tk.Label(
            local_tab,
            textvariable=self.local_summary_var,
            bg=COLORS["bg_input"],
            fg=COLORS["text_secondary"],
            font=FONTS["small"],
            anchor="w",
            padx=10,
            pady=8,
        ).pack(fill="x", pady=(4, 12))

        tk.Label(local_tab, text="Bot Display Name (optional)", bg=COLORS["bg_card"], fg=COLORS["text_primary"], font=FONTS["body_bold"]).pack(anchor="w", pady=(2, 4))
        self.local_name_var = tk.StringVar()
        tk.Entry(
            local_tab,
            textvariable=self.local_name_var,
            bg=COLORS["bg_input"],
            fg=COLORS["text_primary"],
            insertbackground=COLORS["text_primary"],
            relief="flat",
            font=FONTS["body"],
        ).pack(fill="x", ipady=7)

        local_actions = tk.Frame(local_tab, bg=COLORS["bg_card"])
        local_actions.pack(fill="x", pady=(18, 0))
        make_button(local_actions, "Cancel", self.destroy, kind="secondary").pack(side="right", padx=(8, 0))
        make_button(local_actions, "Import & Auto-Setup", self._submit_local, kind="primary").pack(side="right")

    def _pick_folder(self) -> None:
        folder = filedialog.askdirectory(parent=self, title="Select Discord Bot Folder")
        if folder:
            self.selected_folder = Path(folder)
            self.selected_files = []
            self.local_summary_var.set(f"Folder: {self.selected_folder}")
            if not self.local_name_var.get().strip():
                self.local_name_var.set(self.selected_folder.name)

    def _pick_files(self) -> None:
        files = filedialog.askopenfilenames(
            parent=self,
            title="Select Bot Python Files, requirements.txt, .env, or .zip",
            filetypes=[
                ("Bot Files & Archives", "*.py *.zip *.txt *.env *.json *.yml *.yaml *.js"),
                ("All Files", "*.*"),
            ],
        )
        if files:
            self.selected_files = [Path(f) for f in files]
            self.selected_folder = None
            if len(self.selected_files) == 1:
                self.local_summary_var.set(f"File: {self.selected_files[0].name}")
                if not self.local_name_var.get().strip():
                    self.local_name_var.set(self.selected_files[0].stem)
            else:
                names = ", ".join(p.name for p in self.selected_files[:4])
                extra = f" (+{len(self.selected_files) - 4} more)" if len(self.selected_files) > 4 else ""
                self.local_summary_var.set(f"Selected {len(self.selected_files)} files: {names}{extra}")
                if not self.local_name_var.get().strip():
                    self.local_name_var.set(self.selected_files[0].parent.name)

    def _submit_github(self) -> None:
        url = self.gh_url_var.get().strip()
        if not url:
            messagebox.showwarning(APP_NAME, "Please enter a GitHub repository URL.", parent=self)
            return
        name = self.gh_name_var.get().strip()
        self.destroy()
        self._on_import_github(url, name)

    def _submit_local(self) -> None:
        name = self.local_name_var.get().strip()
        if self.selected_folder:
            folder = self.selected_folder
            self.destroy()
            self._on_import_local_folder(folder, name)
            return
        if self.selected_files:
            files = list(self.selected_files)
            self.destroy()
            self._on_import_local_files(files, name)
            return
        messagebox.showwarning(APP_NAME, "Please select a bot folder or local files first.", parent=self)


class BackgroundSelectorDialog(tk.Toplevel):
    """Select background preset, built-in wallpapers, upload local image, or add background URL."""

    def __init__(
        self,
        parent: tk.Misc,
        current_theme: str,
        custom_image_path: str,
        animations_enabled: bool,
        on_apply: Callable[[str, str, bool], None],
    ) -> None:
        super().__init__(parent)
        self.title(f"Select Background — {APP_NAME}")
        self.configure(bg=COLORS["bg_root"])
        self.geometry("650x640")
        self.resizable(False, False)
        self.transient(parent)
        self.grab_set()

        self.selected_theme = tk.StringVar(
            value=current_theme if current_theme in BACKGROUND_PRESETS else "obsidian"
        )
        self.selected_bg_spec = tk.StringVar(value=custom_image_path or "")
        self.bg_url_var = tk.StringVar()
        self.url_status_var = tk.StringVar(value="")
        self.animations_var = tk.BooleanVar(value=animations_enabled)
        self.on_apply = on_apply
        self._thumb_refs: list = []

        self._build_ui()
        self.update_idletasks()
        px = parent.winfo_rootx() + (parent.winfo_width() - self.winfo_width()) // 2
        py = parent.winfo_rooty() + (parent.winfo_height() - self.winfo_height()) // 2
        self.geometry(f"+{max(px, 20)}+{max(py, 20)}")

    def _build_ui(self) -> None:
        frame = tk.Frame(self, bg=COLORS["bg_root"], padx=20, pady=16)
        frame.pack(fill="both", expand=True)

        tk.Label(
            frame,
            text="Select Background & Theme",
            bg=COLORS["bg_root"],
            fg=COLORS["text_primary"],
            font=FONTS["title"],
        ).pack(anchor="w")
        tk.Label(
            frame,
            text="Pick a theme preset, choose a built-in wallpaper, upload an image, or add a background URL.",
            bg=COLORS["bg_root"],
            fg=COLORS["text_secondary"],
            font=FONTS["small"],
        ).pack(anchor="w", pady=(2, 10))

        # 1. Color Theme Presets
        presets_card = tk.Frame(frame, bg=COLORS["bg_card"], padx=12, pady=10)
        presets_card.pack(fill="x")
        tk.Label(
            presets_card,
            text="Color Theme",
            bg=COLORS["bg_card"],
            fg=COLORS["text_muted"],
            font=FONTS["small_bold"],
        ).pack(anchor="w", pady=(0, 4))

        preset_row = tk.Frame(presets_card, bg=COLORS["bg_card"])
        preset_row.pack(fill="x")
        for key, palette in BACKGROUND_PRESETS.items():
            rb = tk.Radiobutton(
                preset_row,
                text=palette["label"],
                value=key,
                variable=self.selected_theme,
                bg=COLORS["bg_card"],
                fg=COLORS["text_primary"],
                selectcolor=COLORS["bg_input"],
                activebackground=COLORS["bg_card"],
                activeforeground=COLORS["text_primary"],
                font=FONTS["small_bold"],
            )
            rb.pack(side="left", padx=(0, 14))

        # 2. Wallpaper Gallery (Built-in + Saved Custom)
        gallery_card = tk.Frame(frame, bg=COLORS["bg_card"], padx=12, pady=10)
        gallery_card.pack(fill="both", expand=True, pady=(10, 0))
        tk.Label(
            gallery_card,
            text="Background Wallpaper",
            bg=COLORS["bg_card"],
            fg=COLORS["text_primary"],
            font=FONTS["body_bold"],
        ).pack(anchor="w", pady=(0, 6))

        self.gallery_grid = tk.Frame(gallery_card, bg=COLORS["bg_card"])
        self.gallery_grid.pack(fill="x")
        self._render_gallery()

        # 3. Upload Background + Add Background URL
        actions_card = tk.Frame(frame, bg=COLORS["bg_card"], padx=12, pady=10)
        actions_card.pack(fill="x", pady=(10, 0))

        upload_row = tk.Frame(actions_card, bg=COLORS["bg_card"])
        upload_row.pack(fill="x", pady=(0, 8))
        make_button(upload_row, "Upload Background...", self._upload_background, kind="primary").pack(side="left", padx=(0, 8))
        make_button(upload_row, "Clear Background", lambda: self._select_bg(""), kind="secondary").pack(side="left")

        tk.Label(
            actions_card,
            text="Add Background URL",
            bg=COLORS["bg_card"],
            fg=COLORS["text_primary"],
            font=FONTS["small_bold"],
        ).pack(anchor="w", pady=(2, 4))

        url_row = tk.Frame(actions_card, bg=COLORS["bg_card"])
        url_row.pack(fill="x")
        url_entry = tk.Entry(
            url_row,
            textvariable=self.bg_url_var,
            bg=COLORS["bg_input"],
            fg=COLORS["text_primary"],
            insertbackground=COLORS["text_primary"],
            relief="flat",
            font=FONTS["small"],
        )
        url_entry.pack(side="left", fill="x", expand=True, ipady=6, padx=(0, 8))
        self.add_url_btn = make_button(url_row, "Add URL", self._add_background_url, kind="secondary")
        self.add_url_btn.pack(side="right")

        tk.Label(
            actions_card,
            textvariable=self.url_status_var,
            bg=COLORS["bg_card"],
            fg=COLORS["info"],
            font=FONTS["small"],
        ).pack(anchor="w", pady=(4, 0))

        tk.Checkbutton(
            frame,
            text="Enable smooth UI & background particle animations",
            variable=self.animations_var,
            bg=COLORS["bg_root"],
            fg=COLORS["text_primary"],
            selectcolor=COLORS["bg_input"],
            activebackground=COLORS["bg_root"],
            activeforeground=COLORS["text_primary"],
            font=FONTS["body"],
        ).pack(anchor="w", pady=(10, 0))

        bottom = tk.Frame(frame, bg=COLORS["bg_root"])
        bottom.pack(fill="x", side="bottom", pady=(10, 0))
        make_button(bottom, "Cancel", self.destroy, kind="secondary").pack(side="right", padx=(8, 0))
        make_button(bottom, "Apply Background", self._apply, kind="primary").pack(side="right")

    def _render_gallery(self) -> None:
        self._thumb_refs.clear()
        for child in self.gallery_grid.winfo_children():
            child.destroy()

        items: List[tuple[str, str]] = list(BUILTIN_BACKGROUNDS)
        for saved_path in list_saved_custom_backgrounds()[:5]:
            items.append((str(saved_path), saved_path.stem[:14]))

        current = self.selected_bg_spec.get().strip()
        cols = 5
        for idx, (spec, label) in enumerate(items[:10]):
            r, c = divmod(idx, cols)
            is_selected = spec == current
            border_color = COLORS["accent"] if is_selected else COLORS["border"]
            tile = tk.Frame(
                self.gallery_grid,
                bg=border_color,
                padx=2,
                pady=2,
                cursor="hand2",
            )
            tile.grid(row=r, column=c, padx=4, pady=4, sticky="nsew")

            inner = tk.Frame(tile, bg=COLORS["bg_input"], width=106, height=74)
            inner.pack()
            inner.pack_propagate(False)

            thumb_lbl = self._build_thumb_widget(inner, spec)
            thumb_lbl.pack(fill="both", expand=True)

            cap = tk.Label(
                inner,
                text=label,
                bg=COLORS["bg_card_alt"],
                fg=COLORS["text_primary"] if is_selected else COLORS["text_secondary"],
                font=("Segoe UI", 8, "bold" if is_selected else "normal"),
            )
            cap.pack(fill="x", side="bottom")

            for w in (tile, inner, thumb_lbl, cap):
                w.bind("<Button-1>", lambda _e, s=spec: self._select_bg(s))

    def _build_thumb_widget(self, parent: tk.Misc, spec: str) -> tk.Label:
        resolved = resolve_background_path(spec)
        if resolved is not None:
            try:
                from PIL import Image, ImageOps, ImageTk

                with Image.open(resolved) as img:
                    thumb = ImageOps.fit(img.convert("RGB"), (102, 52), method=Image.Resampling.LANCZOS)
                    photo = ImageTk.PhotoImage(thumb)
                self._thumb_refs.append(photo)
                return tk.Label(parent, image=photo, bg=COLORS["bg_console"])
            except Exception:  # noqa: BLE001
                pass
        return tk.Label(parent, text="✦", bg=COLORS["bg_console"], fg=COLORS["text_muted"], font=FONTS["subtitle"])

    def _select_bg(self, spec: str) -> None:
        self.selected_bg_spec.set(spec)
        self._render_gallery()

    def _upload_background(self) -> None:
        chosen = filedialog.askopenfilename(
            parent=self,
            title="Upload Background Image",
            filetypes=[
                ("Images", "*.png *.jpg *.jpeg *.webp *.bmp *.gif"),
                ("All Files", "*.*"),
            ],
        )
        if not chosen:
            return
        try:
            saved = upload_background_file(Path(chosen))
            self.url_status_var.set(f"Uploaded: {saved.name}")
            self._select_bg(str(saved))
        except Exception as exc:  # noqa: BLE001
            messagebox.showerror(APP_NAME, f"Failed to upload background:\n{exc}", parent=self)

    def _add_background_url(self) -> None:
        import threading

        url = self.bg_url_var.get().strip()
        if not url:
            messagebox.showwarning(APP_NAME, "Please enter an image URL first.", parent=self)
            return

        self.url_status_var.set("Downloading background image...")
        self.add_url_btn.configure(state="disabled")

        def _worker() -> None:
            try:
                saved = download_background_url(url)
                def _ok() -> None:
                    if not self.winfo_exists():
                        return
                    self.add_url_btn.configure(state="normal")
                    self.url_status_var.set(f"Added from URL: {saved.name}")
                    self.bg_url_var.set("")
                    self._select_bg(str(saved))
                self.after(0, _ok)
            except Exception as exc:  # noqa: BLE001
                def _err() -> None:
                    if not self.winfo_exists():
                        return
                    self.add_url_btn.configure(state="normal")
                    self.url_status_var.set("")
                    messagebox.showerror(APP_NAME, f"Could not load image from URL:\n{exc}", parent=self)
                self.after(0, _err)

        threading.Thread(target=_worker, daemon=True).start()

    def _apply(self) -> None:
        theme = self.selected_theme.get()
        custom_img = self.selected_bg_spec.get().strip()
        anims = self.animations_var.get()
        self.destroy()
        self.on_apply(theme, custom_img, anims)


class AppSettingsDialog(tk.Toplevel):
    """Global application settings: startup, system tray, updates, and shortcuts."""

    def __init__(
        self,
        parent: tk.Misc,
        settings: AppSettings,
        on_save: Callable[[AppSettings], None],
        on_uninstall_requested: Callable[[], None],
    ) -> None:
        super().__init__(parent)
        self.title(f"Settings — {APP_NAME}")
        self.configure(bg=COLORS["bg_root"])
        self.geometry("490x465")
        self.resizable(False, False)
        self.transient(parent)
        self.grab_set()

        self.settings = settings
        self.on_save = on_save
        self.on_uninstall_requested = on_uninstall_requested

        self.startup_var = tk.BooleanVar(value=is_startup_enabled() or settings.launch_on_startup)
        self.tray_var = tk.BooleanVar(value=settings.minimize_to_tray)
        self.start_min_var = tk.BooleanVar(value=settings.start_minimized)
        self.updates_var = tk.BooleanVar(value=settings.check_updates_on_startup)
        self.autostart_bots_var = tk.BooleanVar(value=settings.auto_start_bots)
        self.animations_var = tk.BooleanVar(value=settings.enable_animations)
        self.streamer_mode_var = tk.BooleanVar(value=settings.streamer_mode)

        self._build_ui()
        self.update_idletasks()
        px = parent.winfo_rootx() + (parent.winfo_width() - self.winfo_width()) // 2
        py = parent.winfo_rooty() + (parent.winfo_height() - self.winfo_height()) // 2
        self.geometry(f"+{max(px, 20)}+{max(py, 20)}")

    def _build_ui(self) -> None:
        frame = tk.Frame(self, bg=COLORS["bg_root"], padx=20, pady=18)
        frame.pack(fill="both", expand=True)

        tk.Label(frame, text=f"{APP_NAME} Settings", bg=COLORS["bg_root"], fg=COLORS["text_primary"], font=FONTS["title"]).pack(anchor="w")
        tk.Label(frame, text=f"Version {APP_VERSION} · {GITHUB_URL}", bg=COLORS["bg_root"], fg=COLORS["text_muted"], font=FONTS["small"]).pack(anchor="w", pady=(2, 14))

        card = tk.Frame(frame, bg=COLORS["bg_card"], padx=14, pady=12)
        card.pack(fill="x")

        checks = [
            (self.startup_var, "Launch HL Bot Online on Windows startup (minimized to tray)"),
            (self.tray_var, "Keep running in System Tray when window is closed"),
            (self.start_min_var, "Always start minimized to System Tray"),
            (self.updates_var, "Automatically check GitHub Releases for updates on launch"),
            (self.autostart_bots_var, "Auto-start bots marked with 'Auto-start' on launch"),
            (self.animations_var, "Enable smooth UI & background animations"),
            (self.streamer_mode_var, "Streamer Mode (hide app from live streams & mask secrets)"),
        ]
        for var, label in checks:
            cb = tk.Checkbutton(
                card,
                text=label,
                variable=var,
                bg=COLORS["bg_card"],
                fg=COLORS["text_primary"],
                selectcolor=COLORS["bg_input"],
                activebackground=COLORS["bg_card"],
                activeforeground=COLORS["text_primary"],
                font=FONTS["body"],
                anchor="w",
            )
            cb.pack(fill="x", pady=4)

        shortcut_row = tk.Frame(frame, bg=COLORS["bg_root"])
        shortcut_row.pack(fill="x", pady=(14, 6))
        make_button(shortcut_row, "Create Desktop & Start Menu Shortcuts", self._create_shortcuts, kind="secondary").pack(side="left")

        bottom = tk.Frame(frame, bg=COLORS["bg_root"])
        bottom.pack(fill="x", side="bottom", pady=(12, 0))
        make_button(bottom, "Uninstall App...", self._trigger_uninstall, kind="danger").pack(side="left")
        make_button(bottom, "Cancel", self.destroy, kind="secondary").pack(side="right", padx=(8, 0))
        make_button(bottom, "Save Settings", self._save, kind="primary").pack(side="right")

    def _create_shortcuts(self) -> None:
        for lnk in get_shortcut_paths():
            create_shortcut(lnk)
        messagebox.showinfo(APP_NAME, "Desktop and Start Menu shortcuts created.", parent=self)

    def _trigger_uninstall(self) -> None:
        self.destroy()
        self.on_uninstall_requested()

    def _save(self) -> None:
        desired_startup = self.startup_var.get()
        try:
            set_startup_enabled(desired_startup)
        except Exception as exc:  # noqa: BLE001
            messagebox.showerror(APP_NAME, f"Failed to update Windows startup setting:\n{exc}", parent=self)
            return

        self.settings.launch_on_startup = desired_startup
        self.settings.minimize_to_tray = self.tray_var.get()
        self.settings.start_minimized = self.start_min_var.get()
        self.settings.check_updates_on_startup = self.updates_var.get()
        self.settings.auto_start_bots = self.autostart_bots_var.get()
        self.settings.enable_animations = self.animations_var.get()
        self.settings.streamer_mode = self.streamer_mode_var.get()
        self.on_save(self.settings)
        self.destroy()


class UpdateDialog(tk.Toplevel):
    """Displays GitHub Release update info and lets the user download/open it."""

    def __init__(self, parent: tk.Misc, result: UpdateCheckResult) -> None:
        super().__init__(parent)
        self.title(f"Updates — {APP_NAME}")
        self.configure(bg=COLORS["bg_root"])
        self.geometry("500x360")
        self.resizable(False, False)
        self.transient(parent)
        self.grab_set()
        self.result = result

        self._build_ui()
        self.update_idletasks()
        px = parent.winfo_rootx() + (parent.winfo_width() - self.winfo_width()) // 2
        py = parent.winfo_rooty() + (parent.winfo_height() - self.winfo_height()) // 2
        self.geometry(f"+{max(px, 20)}+{max(py, 20)}")

    def _build_ui(self) -> None:
        frame = tk.Frame(self, bg=COLORS["bg_root"], padx=20, pady=18)
        frame.pack(fill="both", expand=True)

        headline = (
            f"Update Available: {self.result.latest_version}"
            if self.result.status == "update_available"
            else "Version Check"
        )
        tk.Label(frame, text=headline, bg=COLORS["bg_root"], fg=COLORS["text_primary"], font=FONTS["title"]).pack(anchor="w")
        tk.Label(
            frame,
            text=f"Current: v{self.result.current_version}   |   {self.result.message}",
            bg=COLORS["bg_root"],
            fg=COLORS["text_secondary"],
            font=FONTS["small"],
        ).pack(anchor="w", pady=(4, 12))

        notes_box = tk.Text(
            frame,
            bg=COLORS["bg_console"],
            fg=COLORS["text_primary"],
            relief="flat",
            font=FONTS["mono"],
            wrap="word",
            height=10,
            padx=10,
            pady=8,
        )
        notes_box.pack(fill="both", expand=True)
        notes_text = self.result.release_notes or self.result.message or "No release notes provided."
        notes_box.insert("1.0", notes_text)
        notes_box.configure(state="disabled")

        self.progress_var = tk.StringVar(value="")
        tk.Label(frame, textvariable=self.progress_var, bg=COLORS["bg_root"], fg=COLORS["info"], font=FONTS["small"]).pack(anchor="w", pady=(6, 0))

        btn_row = tk.Frame(frame, bg=COLORS["bg_root"])
        btn_row.pack(fill="x", pady=(10, 0))
        make_button(btn_row, "Close", self.destroy, kind="secondary").pack(side="right", padx=(8, 0))
        make_button(btn_row, "Open GitHub Releases", lambda: webbrowser.open(self.result.html_url), kind="secondary").pack(side="right", padx=(8, 0))

        asset = select_preferred_asset(self.result.assets)
        if self.result.status == "update_available" and asset is not None:
            make_button(btn_row, f"Download {asset.name}", lambda: self._download(asset), kind="primary").pack(side="right")

    def _download(self, asset) -> None:
        import os
        import threading

        self.progress_var.set(f"Downloading {asset.name}...")

        def _worker():
            try:
                path = download_release_asset(
                    asset,
                    on_progress=lambda dl, total: self.after(
                        0,
                        lambda: self.progress_var.set(
                            f"Downloaded {dl // 1024} KB" + (f" / {total // 1024} KB" if total else "")
                        ),
                    ),
                )
                def _done():
                    self.progress_var.set(f"Saved to {path}")
                    if messagebox.askyesno(
                        APP_NAME,
                        f"Downloaded update to:\n{path}\n\nOpen the downloaded file/folder now?",
                        parent=self,
                    ):
                        os.startfile(str(path if path.suffix.lower() == ".exe" else path.parent))
                self.after(0, _done)
            except Exception as exc:  # noqa: BLE001
                self.after(0, lambda: messagebox.showerror(APP_NAME, f"Download failed:\n{exc}", parent=self))

        threading.Thread(target=_worker, daemon=True).start()


class UninstallDialog(tk.Toplevel):
    """Confirmation dialog for completely uninstalling HL Bot Online."""

    def __init__(
        self,
        parent: tk.Misc,
        on_confirm: Callable[[bool], None],
    ) -> None:
        super().__init__(parent)
        self.title(f"Uninstall {APP_NAME}")
        self.configure(bg=COLORS["bg_root"])
        self.geometry("460x290")
        self.resizable(False, False)
        self.transient(parent)
        self.grab_set()
        self.on_confirm = on_confirm
        self.remove_files_var = tk.BooleanVar(value=True)

        frame = tk.Frame(self, bg=COLORS["bg_root"], padx=20, pady=18)
        frame.pack(fill="both", expand=True)

        tk.Label(frame, text=f"Uninstall {APP_NAME}?", bg=COLORS["bg_root"], fg=COLORS["danger"], font=FONTS["title"]).pack(anchor="w")
        tk.Label(
            frame,
            text=(
                "This will stop all running Discord bots, remove the Windows startup "
                "entry, delete Desktop/Start Menu shortcuts, and permanently erase all "
                "saved settings, logs, and imported bots."
            ),
            bg=COLORS["bg_root"],
            fg=COLORS["text_secondary"],
            font=FONTS["body"],
            wraplength=415,
            justify="left",
        ).pack(anchor="w", pady=(8, 12))

        tk.Checkbutton(
            frame,
            text="Also delete the application folder completely after exit",
            variable=self.remove_files_var,
            bg=COLORS["bg_root"],
            fg=COLORS["text_primary"],
            selectcolor=COLORS["bg_input"],
            activebackground=COLORS["bg_root"],
            activeforeground=COLORS["text_primary"],
            font=FONTS["body"],
        ).pack(anchor="w", pady=(0, 16))

        btn_row = tk.Frame(frame, bg=COLORS["bg_root"])
        btn_row.pack(fill="x", side="bottom")
        make_button(btn_row, "Cancel", self.destroy, kind="secondary").pack(side="right", padx=(8, 0))
        make_button(btn_row, "Uninstall Completely", self._confirm, kind="danger").pack(side="right")

        self.update_idletasks()
        px = parent.winfo_rootx() + (parent.winfo_width() - self.winfo_width()) // 2
        py = parent.winfo_rooty() + (parent.winfo_height() - self.winfo_height()) // 2
        self.geometry(f"+{max(px, 20)}+{max(py, 20)}")

    def _confirm(self) -> None:
        remove_files = self.remove_files_var.get()
        self.destroy()
        self.on_confirm(remove_files)


class ReportProblemDialog(tk.Toplevel):
    """User-initiated dialog to report a problem to HL Bot Online Discord support."""

    def __init__(
        self,
        parent: tk.Misc,
        log_excerpt: str = "",
        default_github_url: str = "",
    ) -> None:
        super().__init__(parent)
        self.title(f"Report a Problem — {APP_NAME}")
        self.configure(bg=COLORS["bg_root"])
        self.geometry("500x500")
        self.resizable(False, False)
        self.transient(parent)
        self.grab_set()
        self._log_excerpt = log_excerpt

        frame = tk.Frame(self, bg=COLORS["bg_root"], padx=20, pady=18)
        frame.pack(fill="both", expand=True)

        tk.Label(
            frame,
            text="Report a Problem",
            bg=COLORS["bg_root"],
            fg=COLORS["text_primary"],
            font=FONTS["title"],
        ).pack(anchor="w")
        tk.Label(
            frame,
            text="Send your username and problem description directly to the support Discord.",
            bg=COLORS["bg_root"],
            fg=COLORS["text_secondary"],
            font=FONTS["small"],
        ).pack(anchor="w", pady=(2, 12))

        tk.Label(
            frame,
            text="Client Username (e.g. Discord username)",
            bg=COLORS["bg_root"],
            fg=COLORS["text_primary"],
            font=FONTS["body_bold"],
        ).pack(anchor="w", pady=(0, 4))
        self.username_var = tk.StringVar()
        user_entry = tk.Entry(
            frame,
            textvariable=self.username_var,
            bg=COLORS["bg_input"],
            fg=COLORS["text_primary"],
            insertbackground=COLORS["text_primary"],
            relief="flat",
            font=FONTS["body"],
        )
        user_entry.pack(fill="x", ipady=6, pady=(0, 10))
        user_entry.focus_set()

        tk.Label(
            frame,
            text="Project GitHub URL (optional)",
            bg=COLORS["bg_root"],
            fg=COLORS["text_primary"],
            font=FONTS["body_bold"],
        ).pack(anchor="w", pady=(0, 4))
        self.github_url_var = tk.StringVar(value=default_github_url)
        tk.Entry(
            frame,
            textvariable=self.github_url_var,
            bg=COLORS["bg_input"],
            fg=COLORS["text_primary"],
            insertbackground=COLORS["text_primary"],
            relief="flat",
            font=FONTS["body"],
        ).pack(fill="x", ipady=6, pady=(0, 10))

        tk.Label(
            frame,
            text="Client Problem",
            bg=COLORS["bg_root"],
            fg=COLORS["text_primary"],
            font=FONTS["body_bold"],
        ).pack(anchor="w", pady=(0, 4))
        self.problem_text = tk.Text(
            frame,
            bg=COLORS["bg_input"],
            fg=COLORS["text_primary"],
            insertbackground=COLORS["text_primary"],
            relief="flat",
            font=FONTS["body"],
            wrap="word",
            height=7,
            padx=10,
            pady=8,
        )
        self.problem_text.pack(fill="both", expand=True)

        self.include_logs_var = tk.BooleanVar(value=bool(log_excerpt.strip()))
        tk.Checkbutton(
            frame,
            text="Include recent app/bot console log excerpt (last 20 lines)",
            variable=self.include_logs_var,
            bg=COLORS["bg_root"],
            fg=COLORS["text_secondary"],
            selectcolor=COLORS["bg_input"],
            activebackground=COLORS["bg_root"],
            activeforeground=COLORS["text_primary"],
            font=FONTS["small"],
        ).pack(anchor="w", pady=(8, 4))

        self.status_var = tk.StringVar(value="")
        tk.Label(
            frame,
            textvariable=self.status_var,
            bg=COLORS["bg_root"],
            fg=COLORS["info"],
            font=FONTS["small"],
        ).pack(anchor="w")

        btn_row = tk.Frame(frame, bg=COLORS["bg_root"])
        btn_row.pack(fill="x", pady=(10, 0))
        make_button(btn_row, "Cancel", self.destroy, kind="secondary").pack(side="right", padx=(8, 0))
        self.send_btn = make_button(btn_row, "Send Report", self._submit, kind="primary")
        self.send_btn.pack(side="right")

        self.update_idletasks()
        px = parent.winfo_rootx() + (parent.winfo_width() - self.winfo_width()) // 2
        py = parent.winfo_rooty() + (parent.winfo_height() - self.winfo_height()) // 2
        self.geometry(f"+{max(px, 20)}+{max(py, 20)}")

    def _submit(self) -> None:
        import threading

        username = self.username_var.get().strip()
        github_url = self.github_url_var.get().strip()
        problem = self.problem_text.get("1.0", "end").strip()
        if not problem:
            messagebox.showwarning(APP_NAME, "Please describe the problem first.", parent=self)
            return

        logs = self._log_excerpt if self.include_logs_var.get() else ""
        self.send_btn.configure(state="disabled")
        self.status_var.set("Sending report to Discord...")

        def _worker() -> None:
            try:
                send_problem_report(
                    username=username,
                    problem=problem,
                    github_url=github_url,
                    log_excerpt=logs,
                )

                def _ok() -> None:
                    if not self.winfo_exists():
                        return
                    messagebox.showinfo(
                        APP_NAME,
                        "Thank you! Your problem report has been sent.",
                        parent=self,
                    )
                    self.destroy()

                self.after(0, _ok)
            except Exception as exc:  # noqa: BLE001
                def _err() -> None:
                    if not self.winfo_exists():
                        return
                    self.send_btn.configure(state="normal")
                    self.status_var.set("")
                    messagebox.showerror(APP_NAME, str(exc), parent=self)

                self.after(0, _err)

        threading.Thread(target=_worker, daemon=True).start()
