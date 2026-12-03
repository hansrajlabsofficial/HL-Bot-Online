"""Main Tkinter Dashboard application for HL Bot Online."""

from __future__ import annotations

import os
import random
import shutil
import threading
import time
import tkinter as tk
import webbrowser
from pathlib import Path
from tkinter import filedialog, messagebox, ttk
from typing import Dict, List, Optional

from hl_bot_online import (
    APP_COPYRIGHT,
    APP_NAME,
    APP_OWNER,
    APP_VERSION,
    DISCORD_INVITE_URL,
    GITHUB_ORG_URL,
)
from hl_bot_online.backgrounds import resolve_background_path
from hl_bot_online.bot_runner import BotProcessManager
from hl_bot_online.config import AppSettings, BotProfile, ConfigStore
from hl_bot_online.dependencies import detect_dependencies, get_venv_python, install_dependencies
from hl_bot_online.importer import (
    import_from_github,
    import_local_files,
    import_local_folder,
    parse_github_url,
    update_github_bot,
)
from hl_bot_online.resource_monitor import SystemMetrics, SystemResourceMonitor
from hl_bot_online.settings_detector import (
    apply_bot_settings,
    detect_bot_settings,
    detect_entrypoints,
)
from hl_bot_online.shell_runner import BotShellRunner
from hl_bot_online.streamer_mode import (
    apply_streamer_mode_to_app_windows,
    mask_local_path,
    redact_sensitive_text,
)
from hl_bot_online.tray import TrayIconController, ensure_app_icon_file, ensure_app_png_file
from hl_bot_online.ui.dialogs import (
    AppSettingsDialog,
    BackgroundSelectorDialog,
    ImportBotDialog,
    ReportProblemDialog,
    UninstallDialog,
    UpdateDialog,
)
from hl_bot_online.ui.theme import (
    COLORS,
    FONTS,
    PillTabBar,
    RoundedCommandBar,
    apply_dark_theme,
    draw_rounded_rect,
    interpolate_hex,
    make_button,
    set_theme,
)
from hl_bot_online.uninstaller import perform_uninstall
from hl_bot_online.updater import UpdateCheckResult, check_for_updates


class EnvRowWidget:
    """Editable key/value row for environment/configuration variables."""

    def __init__(
        self,
        parent: tk.Misc,
        key: str,
        value: str,
        on_remove,
        streamer_mode: bool = False,
    ) -> None:
        self.frame = tk.Frame(parent, bg=COLORS["bg_card"])
        self.frame.pack(fill="x", pady=3)

        self.streamer_mode = streamer_mode
        self.key_var = tk.StringVar(value=key)
        self.val_var = tk.StringVar(value=value)
        is_secret = streamer_mode or any(
            word in key.upper() for word in ("TOKEN", "SECRET", "KEY", "PASSWORD", "WEBHOOK")
        )
        self.masked = tk.BooleanVar(value=is_secret)

        self.key_entry = tk.Entry(
            self.frame,
            textvariable=self.key_var,
            bg=COLORS["bg_input"],
            fg=COLORS["text_primary"],
            insertbackground=COLORS["text_primary"],
            relief="flat",
            font=FONTS["mono"],
            width=22,
        )
        self.key_entry.pack(side="left", ipady=5, padx=(0, 6))

        self.val_entry = tk.Entry(
            self.frame,
            textvariable=self.val_var,
            bg=COLORS["bg_input"],
            fg=COLORS["text_primary"],
            insertbackground=COLORS["text_primary"],
            relief="flat",
            font=FONTS["mono"],
            show="*" if is_secret else "",
        )
        self.val_entry.pack(side="left", fill="x", expand=True, ipady=5, padx=(0, 6))

        btn_label = "***" if streamer_mode else ("Show" if is_secret else "Hide")
        self.toggle_btn = make_button(
            self.frame,
            btn_label,
            self._toggle_mask,
            kind="secondary",
        )
        self.toggle_btn.configure(padx=8, pady=3)
        if streamer_mode:
            self.toggle_btn.configure(state="disabled")
        self.toggle_btn.pack(side="left", padx=(0, 4))

        rm_btn = make_button(self.frame, "✕", lambda: on_remove(self), kind="secondary")
        rm_btn.configure(padx=8, pady=3)
        rm_btn.pack(side="left")

    def _toggle_mask(self) -> None:
        if self.streamer_mode:
            self.masked.set(True)
            self.val_entry.configure(show="*")
            return
        if self.masked.get():
            self.masked.set(False)
            self.val_entry.configure(show="")
            self.toggle_btn.configure(text="Hide")
        else:
            self.masked.set(True)
            self.val_entry.configure(show="*")
            self.toggle_btn.configure(text="Show")


class HLBotOnlineApp:
    """Main desktop controller tying UI, runner, tray, startup, and updates together."""

    def __init__(self, start_minimized: bool = False) -> None:
        self.store = ConfigStore()
        self.settings: AppSettings = self.store.load_settings()
        set_theme(self.settings.background_theme, self.settings.enable_animations)
        self.bots: List[BotProfile] = self.store.load_bots()
        self.active_bot_id: Optional[str] = self._resolve_initial_bot_id()

        self.logs_by_bot: Dict[str, List[str]] = {}
        self.shell_logs_by_bot: Dict[str, List[str]] = {}
        self.busy_bots: set[str] = set()
        self.env_rows: List[EnvRowWidget] = []
        self.latest_update: Optional[UpdateCheckResult] = None
        self.active_tab: str = "console"
        self._tab_frames: Dict[str, tk.Frame] = {}
        self._running_dots: List[tk.Label] = []
        self._pulse_step: int = 0
        self._bg_particles: List[List[float]] = []
        self._sidebar_bg_photo = None
        self._main_bg_photo = None
        self._bg_redraw_job: Optional[str] = None
        self._main_widgets: List[tk.Widget] = []
        self._tray_notified = False
        self._exiting = False

        self.root = tk.Tk()
        self.root.title(f"{APP_NAME} v{APP_VERSION}")
        self.root.geometry("1100x710")
        self.root.minsize(900, 620)
        apply_dark_theme(self.root)

        self._logo_photo = None
        try:
            ico_path = ensure_app_icon_file(self.store.data_dir)
            self.root.iconbitmap(default=str(ico_path))
            png_path = ensure_app_png_file()
            if png_path is not None:
                self._window_icon_photo = tk.PhotoImage(file=str(png_path))
                self.root.iconphoto(True, self._window_icon_photo)
        except Exception:  # noqa: BLE001
            pass

        self.process_manager = BotProcessManager(
            on_log=self._on_bot_log_threadsafe,
            on_state_change=self._on_bot_state_threadsafe,
        )
        self.shell_runner = BotShellRunner(
            on_output=self._on_shell_output_threadsafe,
            on_done=self._on_shell_done_threadsafe,
        )
        self.resource_monitor = SystemResourceMonitor(
            data_dir=self.store.data_dir,
            extra_pids_provider=self.process_manager.running_pids,
        )
        self.latest_metrics = SystemMetrics()
        self._cpu_history: List[float] = []
        self._ram_history: List[float] = []
        self._monitor_bars: Dict[str, tuple[tk.Canvas, tk.StringVar, str]] = {}
        self._monitor_sampling = False
        self._metrics_after_id: Optional[str] = None
        self.live_metrics_var = tk.StringVar(value="Live Monitor: Sampling CPU, RAM, GPU, Disk, Network...")

        self.tray = TrayIconController(
            on_open=lambda: self.root.after(0, self.show_window),
            on_toggle_bot=lambda: self.root.after(0, self.toggle_active_bot),
            on_restart_bot=lambda: self.root.after(0, self.restart_active_bot),
            on_check_updates=lambda: self.root.after(0, lambda: self.check_updates(silent=False)),
            on_exit=lambda: self.root.after(0, self.exit_application),
            get_bot_running=self._is_active_bot_running,
            icon_dir=self.store.data_dir,
        )

        self._build_layout()
        self._refresh_sidebar()
        self._render_main_view()
        if self.settings.streamer_mode:
            apply_streamer_mode_to_app_windows(self.root, True)

        self.root.protocol("WM_DELETE_WINDOW", self._on_window_close)
        self.tray.start()

        # Periodic status/uptime refresh, live resource monitor & smooth UI animations
        self._status_after_id = self.root.after(2000, self._tick_status)
        self._anim_after_id = self.root.after(70, self._tick_animations)
        self._metrics_after_id = self.root.after(150, self._poll_system_metrics)

        # First-launch Discord invite auto-open
        self.root.after(400, self._handle_first_launch)

        # Automatically install any pending bot requirements on launch
        self.root.after(550, self._auto_install_pending_bots)

        # Auto-start flagged bots
        if self.settings.auto_start_bots:
            self.root.after(750, self._autostart_bots)

        # Background GitHub Releases update check
        if self.settings.check_updates_on_startup:
            self.root.after(1500, lambda: self.check_updates(silent=True))

        if start_minimized or self.settings.start_minimized:
            self.root.withdraw()

    def _resolve_initial_bot_id(self) -> Optional[str]:
        if self.settings.active_bot_id and any(b.id == self.settings.active_bot_id for b in self.bots):
            return self.settings.active_bot_id
        return self.bots[0].id if self.bots else None

    def _get_active_bot(self) -> Optional[BotProfile]:
        if not self.active_bot_id:
            return None
        for b in self.bots:
            if b.id == self.active_bot_id:
                return b
        return None

    def _is_active_bot_running(self) -> bool:
        return bool(self.active_bot_id and self.process_manager.is_running(self.active_bot_id))

    # ------------------------------------------------------------------ Layout
    def _build_layout(self) -> None:
        self.shell_frame = tk.Frame(self.root, bg=COLORS["bg_root"])
        self.shell_frame.pack(fill="both", expand=True)

        # Left Sidebar (Canvas so full-app background extends behind sidebar too)
        self.sidebar = tk.Canvas(
            self.shell_frame,
            bg=COLORS["bg_sidebar"],
            width=252,
            highlightthickness=0,
            bd=0,
        )
        self.sidebar.pack(side="left", fill="y")
        self.sidebar.pack_propagate(False)
        self.sidebar.bind("<Configure>", lambda _e: self._schedule_full_bg_render())

        brand = tk.Frame(self.sidebar, bg=COLORS["bg_card"], padx=14, pady=14)
        brand.pack(fill="x", padx=12, pady=(12, 8))

        brand_top = tk.Frame(brand, bg=COLORS["bg_card"])
        brand_top.pack(fill="x", pady=(0, 10))
        self._load_sidebar_logo(brand_top)
        brand_titles = tk.Frame(brand_top, bg=COLORS["bg_card"])
        brand_titles.pack(side="left", fill="x", expand=True)
        tk.Label(brand_titles, text=APP_NAME, bg=COLORS["bg_card"], fg=COLORS["text_primary"], font=FONTS["title"]).pack(anchor="w")
        tk.Label(brand_titles, text=f"Bot Manager · v{APP_VERSION}", bg=COLORS["bg_card"], fg=COLORS["text_muted"], font=FONTS["small"]).pack(anchor="w")

        make_button(brand, "+ Import Bot", self.open_import_dialog, kind="primary").pack(fill="x")

        bots_card = tk.Frame(self.sidebar, bg=COLORS["bg_card"], padx=10, pady=10)
        bots_card.pack(fill="both", expand=True, padx=12, pady=(0, 8))
        tk.Label(
            bots_card,
            text="MANAGED BOTS",
            bg=COLORS["bg_card"],
            fg=COLORS["text_muted"],
            font=FONTS["small_bold"],
            padx=4,
        ).pack(anchor="w", pady=(0, 6))

        self.bot_list_frame = tk.Frame(bots_card, bg=COLORS["bg_card"])
        self.bot_list_frame.pack(fill="both", expand=True)

        sidebar_footer = tk.Frame(self.sidebar, bg=COLORS["bg_card"], padx=10, pady=10)
        sidebar_footer.pack(fill="x", side="bottom", padx=12, pady=(0, 12))

        mode_row = tk.Frame(sidebar_footer, bg=COLORS["bg_card"])
        mode_row.pack(fill="x", pady=3)
        make_button(mode_row, "Background", self.open_background_dialog, kind="secondary").pack(side="left", fill="x", expand=True, padx=(0, 3))
        self.streamer_btn = make_button(
            mode_row,
            "Streamer: ON" if self.settings.streamer_mode else "Streamer: OFF",
            self.toggle_streamer_mode,
            kind="primary" if self.settings.streamer_mode else "secondary",
        )
        self.streamer_btn.pack(side="left", fill="x", expand=True, padx=(3, 0))

        make_button(sidebar_footer, "App Settings", self.open_settings_dialog, kind="secondary").pack(fill="x", pady=3)

        util_row = tk.Frame(sidebar_footer, bg=COLORS["bg_card"])
        util_row.pack(fill="x", pady=3)
        make_button(util_row, "Updates", lambda: self.check_updates(silent=False), kind="secondary").pack(side="left", fill="x", expand=True, padx=(0, 3))
        make_button(util_row, "Report Bug", self.open_report_dialog, kind="secondary").pack(side="left", fill="x", expand=True, padx=(3, 0))

        make_button(sidebar_footer, "Minimize to Tray", self.hide_to_tray, kind="secondary").pack(fill="x", pady=3)

        social_row = tk.Frame(sidebar_footer, bg=COLORS["bg_card"])
        social_row.pack(fill="x", pady=(6, 3))
        make_button(
            social_row,
            "GitHub",
            lambda: webbrowser.open(GITHUB_ORG_URL),
            kind="secondary",
        ).pack(side="left", fill="x", expand=True, padx=(0, 3))
        make_button(
            social_row,
            "Discord",
            lambda: webbrowser.open(DISCORD_INVITE_URL),
            kind="primary",
        ).pack(side="left", fill="x", expand=True, padx=(3, 0))

        make_button(sidebar_footer, "Uninstall App", self.open_uninstall_dialog, kind="danger").pack(fill="x", pady=(5, 0))

        # Main Area (Canvas spanning rest of window with direct grid children)
        self.main_area = tk.Canvas(
            self.shell_frame,
            bg=COLORS["bg_root"],
            highlightthickness=0,
            bd=0,
        )
        self.main_area.pack(side="left", fill="both", expand=True)
        self.main_area.grid_columnconfigure(0, weight=1)
        self.main_area.grid_columnconfigure(1, weight=1)
        self.main_area.bind("<Configure>", lambda _e: self._schedule_full_bg_render())

        # Update notification banner (hidden until update found)
        self.update_banner = tk.Frame(self.main_area, bg=COLORS["accent"], padx=12, pady=8)
        self.update_banner_label = tk.Label(
            self.update_banner,
            text="",
            bg=COLORS["accent"],
            fg=COLORS["text_primary"],
            font=FONTS["small_bold"],
        )
        self.update_banner_label.pack(side="left")
        make_button(self.update_banner, "View Update", self._open_latest_update_dialog, kind="secondary").pack(side="right")

        self._main_widgets = []

        # Live system metrics strip (always visible across views)
        metrics_strip = tk.Frame(self.main_area, bg=COLORS["bg_card"], padx=14, pady=7)
        metrics_strip.grid(row=4, column=0, columnspan=2, sticky="ew", padx=20, pady=(0, 8))
        tk.Label(
            metrics_strip,
            text="● APP MONITOR",
            bg=COLORS["bg_card"],
            fg=COLORS["success_text"],
            font=FONTS["small_bold"],
        ).pack(side="left", padx=(0, 10))
        tk.Label(
            metrics_strip,
            textvariable=self.live_metrics_var,
            bg=COLORS["bg_card"],
            fg=COLORS["text_secondary"],
            font=FONTS["mono"],
        ).pack(side="left")

        # Footer attribution bar
        footer_bar = tk.Frame(self.main_area, bg=COLORS["bg_card"], padx=14, pady=8)
        footer_bar.grid(row=5, column=0, columnspan=2, sticky="ew", padx=20, pady=(0, 12))
        tk.Label(
            footer_bar,
            text=f"Owner: {APP_OWNER}",
            bg=COLORS["bg_card"],
            fg=COLORS["text_primary"],
            font=FONTS["small_bold"],
        ).pack(side="left")
        tk.Label(
            footer_bar,
            text=APP_COPYRIGHT,
            bg=COLORS["bg_card"],
            fg=COLORS["text_muted"],
            font=FONTS["small"],
        ).pack(side="right")

    def _handle_first_launch(self) -> None:
        if self.settings.first_launch_discord_opened:
            return
        self.settings.first_launch_discord_opened = True
        self.store.save_settings(self.settings)
        try:
            webbrowser.open(DISCORD_INVITE_URL)
        except Exception:  # noqa: BLE001
            pass

    def _load_sidebar_logo(self, parent: tk.Frame) -> None:
        png_path = ensure_app_png_file()
        if png_path is None:
            return
        try:
            from PIL import Image, ImageTk

            img = Image.open(png_path).resize((40, 40), Image.Resampling.LANCZOS)
            self._logo_photo = ImageTk.PhotoImage(img)
        except Exception:  # noqa: BLE001
            try:
                raw = tk.PhotoImage(file=str(png_path))
                factor = max(1, raw.width() // 40)
                self._logo_photo = raw.subsample(factor, factor)
            except Exception:  # noqa: BLE001
                return
        tk.Label(parent, image=self._logo_photo, bg=COLORS["bg_card"]).pack(side="left", padx=(0, 10))

    def _refresh_sidebar(self) -> None:
        self._running_dots.clear()
        for child in self.bot_list_frame.winfo_children():
            child.destroy()

        if not self.bots:
            tk.Label(
                self.bot_list_frame,
                text="No bots added yet.",
                bg=COLORS["bg_card"],
                fg=COLORS["text_muted"],
                font=FONTS["small"],
                pady=12,
            ).pack(anchor="w", padx=6)
            return

        for bot in self.bots:
            selected = bot.id == self.active_bot_id
            status = self.process_manager.get_status(bot.id)
            if bot.id in self.busy_bots:
                dot_color = COLORS["warning"]
            elif status.state == "running":
                dot_color = COLORS["success_text"]
            elif status.state in ("starting", "restarting"):
                dot_color = COLORS["warning"]
            elif status.state == "error":
                dot_color = COLORS["danger"]
            else:
                dot_color = COLORS["text_muted"]

            row_bg = COLORS["bg_input"] if selected else COLORS["bg_card"]
            row = tk.Frame(self.bot_list_frame, bg=row_bg, padx=10, pady=8, cursor="hand2")
            row.pack(fill="x", pady=2)

            dot = tk.Label(row, text="●", bg=row_bg, fg=dot_color, font=FONTS["small_bold"])
            dot.pack(side="left", padx=(0, 8))
            if status.state == "running":
                self._running_dots.append(dot)

            name_lbl = tk.Label(
                row,
                text=bot.name,
                bg=row_bg,
                fg=COLORS["text_primary"] if selected else COLORS["text_secondary"],
                font=FONTS["body_bold"] if selected else FONTS["body"],
                anchor="w",
            )
            name_lbl.pack(side="left", fill="x", expand=True)

            badge_text = "GH" if bot.source_type == "github" else "LOCAL"
            badge = tk.Label(row, text=badge_text, bg=row_bg, fg=COLORS["text_muted"], font=FONTS["small"])
            badge.pack(side="right")

            for widget in (row, dot, name_lbl, badge):
                widget.bind("<Button-1>", lambda _e, bid=bot.id: self._select_bot(bid))

    def _select_bot(self, bot_id: str) -> None:
        self.active_bot_id = bot_id
        self.settings.active_bot_id = bot_id
        self.store.save_settings(self.settings)
        self._refresh_sidebar()
        self._render_main_view()

    def _render_main_view(self) -> None:
        for widget in self._main_widgets:
            if widget.winfo_exists():
                widget.destroy()
        self._main_widgets.clear()

        bot = self._get_active_bot()
        if bot is None:
            self.main_area.grid_rowconfigure(2, weight=0)
            self.main_area.grid_rowconfigure(3, weight=1)
            self._render_welcome_import_view()
            return

        self.main_area.grid_rowconfigure(2, weight=0)
        self.main_area.grid_rowconfigure(3, weight=1)
        self._render_bot_dashboard(bot)

    # -------------------------------------------------------- Welcome / Quick Import
    def _render_welcome_import_view(self) -> None:
        hero = tk.Frame(self.main_area, bg=COLORS["bg_card"], padx=20, pady=16)
        hero.grid(row=1, column=0, columnspan=2, sticky="ew", padx=20, pady=(16, 14))
        self._main_widgets.append(hero)

        tk.Label(
            hero,
            text=f"Welcome to {APP_NAME}",
            bg=COLORS["bg_card"],
            fg=COLORS["text_primary"],
            font=("Segoe UI", 18, "bold"),
        ).pack(anchor="w")
        tk.Label(
            hero,
            text="Import a Discord bot from GitHub or your local computer. Dependencies and settings are configured automatically.",
            bg=COLORS["bg_card"],
            fg=COLORS["text_secondary"],
            font=FONTS["body"],
        ).pack(anchor="w", pady=(4, 0))

        # Card 1: GitHub URL
        gh_card = tk.Frame(self.main_area, bg=COLORS["bg_card"], padx=18, pady=18)
        gh_card.grid(row=2, column=0, sticky="new", padx=(20, 10), pady=(0, 16))
        self._main_widgets.append(gh_card)
        tk.Label(gh_card, text="Import from GitHub URL", bg=COLORS["bg_card"], fg=COLORS["text_primary"], font=FONTS["subtitle"]).pack(anchor="w")
        tk.Label(gh_card, text="Paste a repository link (e.g. https://github.com/user/bot)", bg=COLORS["bg_card"], fg=COLORS["text_secondary"], font=FONTS["small"]).pack(anchor="w", pady=(4, 10))

        self.welcome_gh_url = tk.StringVar()
        tk.Entry(
            gh_card,
            textvariable=self.welcome_gh_url,
            bg=COLORS["bg_input"],
            fg=COLORS["text_primary"],
            insertbackground=COLORS["text_primary"],
            relief="flat",
            font=FONTS["body"],
        ).pack(fill="x", ipady=7, pady=(0, 10))

        self.welcome_gh_name = tk.StringVar()
        tk.Label(gh_card, text="Display Name (optional)", bg=COLORS["bg_card"], fg=COLORS["text_muted"], font=FONTS["small"]).pack(anchor="w")
        tk.Entry(
            gh_card,
            textvariable=self.welcome_gh_name,
            bg=COLORS["bg_input"],
            fg=COLORS["text_primary"],
            insertbackground=COLORS["text_primary"],
            relief="flat",
            font=FONTS["body"],
        ).pack(fill="x", ipady=7, pady=(4, 14))

        make_button(
            gh_card,
            "Clone & Auto-Setup",
            lambda: self._start_github_import(self.welcome_gh_url.get(), self.welcome_gh_name.get()),
            kind="primary",
        ).pack(anchor="w")

        # Card 2: Local Files
        local_card = tk.Frame(self.main_area, bg=COLORS["bg_card"], padx=18, pady=18)
        local_card.grid(row=2, column=1, sticky="new", padx=(10, 20), pady=(0, 16))
        self._main_widgets.append(local_card)
        tk.Label(local_card, text="Upload Local Bot Files", bg=COLORS["bg_card"], fg=COLORS["text_primary"], font=FONTS["subtitle"]).pack(anchor="w")
        tk.Label(local_card, text="Select a project folder, Python scripts, or a .zip archive.", bg=COLORS["bg_card"], fg=COLORS["text_secondary"], font=FONTS["small"]).pack(anchor="w", pady=(4, 14))

        make_button(local_card, "Choose Bot Folder...", self._quick_pick_folder, kind="primary").pack(fill="x", pady=(0, 8))
        make_button(local_card, "Choose Bot File(s) / .zip...", self._quick_pick_files, kind="secondary").pack(fill="x")

    def _quick_pick_folder(self) -> None:
        folder = filedialog.askdirectory(parent=self.root, title="Select Discord Bot Folder")
        if folder:
            p = Path(folder)
            self._start_local_folder_import(p, p.name)

    def _quick_pick_files(self) -> None:
        files = filedialog.askopenfilenames(
            parent=self.root,
            title="Select Bot Files or .zip Archive",
            filetypes=[
                ("Bot Files & Archives", "*.py *.zip *.txt *.env *.json *.yml *.yaml *.js"),
                ("All Files", "*.*"),
            ],
        )
        if files:
            paths = [Path(f) for f in files]
            name = paths[0].stem if len(paths) == 1 else paths[0].parent.name
            self._start_local_files_import(paths, name)

    # -------------------------------------------------------- Bot Dashboard View
    def _render_bot_dashboard(self, bot: BotProfile) -> None:
        # Header Control Bar
        header = tk.Frame(self.main_area, bg=COLORS["bg_card"], padx=16, pady=14)
        header.grid(row=1, column=0, columnspan=2, sticky="ew", padx=20, pady=(16, 10))
        self._main_widgets.append(header)

        title_col = tk.Frame(header, bg=COLORS["bg_card"])
        title_col.pack(side="left", fill="x", expand=True)

        tk.Label(title_col, text=bot.name, bg=COLORS["bg_card"], fg=COLORS["text_primary"], font=FONTS["title"]).pack(anchor="w")
        self.status_detail_var = tk.StringVar(value="")
        tk.Label(title_col, textvariable=self.status_detail_var, bg=COLORS["bg_card"], fg=COLORS["text_secondary"], font=FONTS["small"]).pack(anchor="w", pady=(2, 0))

        controls = tk.Frame(header, bg=COLORS["bg_card"])
        controls.pack(side="right")

        self.start_btn = make_button(controls, "Start Bot", lambda: self.start_bot(bot.id), kind="success")
        self.start_btn.pack(side="left", padx=3)
        self.stop_btn = make_button(controls, "Stop", lambda: self.stop_bot(bot.id), kind="danger")
        self.stop_btn.pack(side="left", padx=3)
        self.restart_btn = make_button(controls, "Restart", lambda: self.restart_bot(bot.id), kind="secondary")
        self.restart_btn.pack(side="left", padx=3)
        make_button(controls, "Reinstall Deps", lambda: self._reinstall_deps(bot.id), kind="secondary").pack(side="left", padx=3)
        if bot.source_type == "github":
            make_button(controls, "Pull Update", lambda: self._pull_github_bot(bot.id), kind="secondary").pack(side="left", padx=3)
        make_button(controls, "Delete", lambda: self._delete_bot(bot.id), kind="danger").pack(side="left", padx=(6, 0))

        # Pill Tabs: Console | Shell | Monitor | Configuration | Dependencies & Info
        self.pill_tabs = PillTabBar(
            self.main_area,
            tabs=[
                ("console", "Console & Logs"),
                ("shell", "Shell"),
                ("monitor", "Monitor"),
                ("config", "Configuration (.env)"),
                ("info", "Dependencies & Info"),
            ],
            initial_tab=self.active_tab,
            on_select=self._switch_bot_tab,
        )
        self.pill_tabs.grid(row=2, column=0, columnspan=2, sticky="w", padx=20, pady=(0, 10))
        self._main_widgets.append(self.pill_tabs)

        tab_stack = tk.Frame(self.main_area, bg=COLORS["bg_card"])
        tab_stack.grid(row=3, column=0, columnspan=2, sticky="nsew", padx=20, pady=(0, 16))
        self._main_widgets.append(tab_stack)

        console_tab = tk.Frame(tab_stack, bg=COLORS["bg_card"], padx=12, pady=12)
        shell_tab = tk.Frame(tab_stack, bg=COLORS["bg_card"], padx=12, pady=12)
        monitor_tab = tk.Frame(tab_stack, bg=COLORS["bg_card"], padx=14, pady=14)
        config_tab = tk.Frame(tab_stack, bg=COLORS["bg_card"], padx=14, pady=14)
        info_tab = tk.Frame(tab_stack, bg=COLORS["bg_card"], padx=14, pady=14)

        self._tab_frames = {
            "console": console_tab,
            "shell": shell_tab,
            "monitor": monitor_tab,
            "config": config_tab,
            "info": info_tab,
        }

        # --- Console Tab ---
        console_toolbar = tk.Frame(console_tab, bg=COLORS["bg_card"])
        console_toolbar.pack(fill="x", pady=(0, 8))
        tk.Label(console_toolbar, text="Live Bot Output", bg=COLORS["bg_card"], fg=COLORS["text_primary"], font=FONTS["subtitle"]).pack(side="left")
        make_button(console_toolbar, "Open Folder", lambda: self._open_bot_folder(bot), kind="secondary").pack(side="right", padx=(6, 0))
        make_button(console_toolbar, "Clear Console", lambda: self._clear_bot_logs(bot.id), kind="secondary").pack(side="right")

        console_wrap = tk.Frame(console_tab, bg=COLORS["bg_console"])
        console_wrap.pack(fill="both", expand=True)

        self.console_text = tk.Text(
            console_wrap,
            bg=COLORS["bg_console"],
            fg=COLORS["text_primary"],
            font=FONTS["mono"],
            relief="flat",
            wrap="word",
            padx=10,
            pady=8,
            state="disabled",
        )
        scroll = ttk.Scrollbar(console_wrap, orient="vertical", command=self.console_text.yview)
        self.console_text.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y")
        self.console_text.pack(side="left", fill="both", expand=True)

        self.console_text.tag_configure("system", foreground=COLORS["info"])
        self.console_text.tag_configure("error", foreground="#FF6B6B")
        self.console_text.tag_configure("normal", foreground=COLORS["text_primary"])

        self._populate_console(bot.id)

        # --- Interactive Shell Tab ---
        self._build_shell_tab(shell_tab, bot)

        # --- Live System Monitor Tab ---
        self._build_monitor_tab(monitor_tab)

        # --- Configuration Tab ---
        self._build_config_tab(config_tab, bot)

        # --- Dependencies & Info Tab ---
        self._build_info_tab(info_tab, bot)

        self._switch_bot_tab(self.active_tab)
        self._update_control_buttons(bot.id)

    def _switch_bot_tab(self, tab_id: str) -> None:
        if tab_id not in self._tab_frames:
            tab_id = "console"
        self.active_tab = tab_id
        for key, frame in self._tab_frames.items():
            if key == tab_id:
                frame.pack(fill="both", expand=True)
            else:
                frame.pack_forget()

    def _build_shell_tab(self, parent: tk.Frame, bot: BotProfile) -> None:
        toolbar = tk.Frame(parent, bg=COLORS["bg_card"])
        toolbar.pack(fill="x", pady=(0, 8))
        tk.Label(
            toolbar,
            text=f"Bot Shell · {Path(bot.workspace_dir).name}",
            bg=COLORS["bg_card"],
            fg=COLORS["text_primary"],
            font=FONTS["subtitle"],
        ).pack(side="left")

        make_button(toolbar, "Clear", lambda: self._clear_shell_logs(bot.id), kind="secondary").pack(side="right", padx=(6, 0))
        make_button(toolbar, "Stop", lambda: self.shell_runner.stop_command(bot.id), kind="danger").pack(side="right", padx=(6, 0))
        for quick_cmd in ("pip list", "python --version", "git status"):
            make_button(
                toolbar,
                quick_cmd,
                lambda c=quick_cmd: self._run_shell_command(bot.id, c),
                kind="secondary",
            ).pack(side="right", padx=3)

        out_wrap = tk.Frame(parent, bg=COLORS["bg_console"])
        out_wrap.pack(fill="both", expand=True, pady=(0, 10))

        self.shell_text = tk.Text(
            out_wrap,
            bg=COLORS["bg_console"],
            fg=COLORS["text_primary"],
            font=FONTS["mono"],
            relief="flat",
            wrap="word",
            padx=10,
            pady=8,
            state="disabled",
        )
        scroll = ttk.Scrollbar(out_wrap, orient="vertical", command=self.shell_text.yview)
        self.shell_text.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y")
        self.shell_text.pack(side="left", fill="both", expand=True)

        self.shell_text.tag_configure("prompt", foreground=COLORS["info"])
        self.shell_text.tag_configure("error", foreground="#FF6B6B")
        self.shell_text.tag_configure("normal", foreground=COLORS["text_primary"])

        self._populate_shell_console(bot.id)

        cmd_bar = RoundedCommandBar(
            parent,
            placeholder="Type a command: ll, pip list, npm install, node -v",
            on_submit=lambda cmd: self._run_shell_command(bot.id, cmd),
        )
        cmd_bar.pack(fill="x")

    def _build_config_tab(self, parent: tk.Frame, bot: BotProfile) -> None:
        top_grid = tk.Frame(parent, bg=COLORS["bg_card"])
        top_grid.pack(fill="x", pady=(0, 12))

        tk.Label(top_grid, text="Entrypoint Script", bg=COLORS["bg_card"], fg=COLORS["text_primary"], font=FONTS["body_bold"]).grid(row=0, column=0, sticky="w", pady=4)

        _, candidates = detect_entrypoints(Path(bot.workspace_dir))
        if bot.entrypoint and bot.entrypoint not in candidates:
            candidates.insert(0, bot.entrypoint)
        self.entrypoint_var = tk.StringVar(value=bot.entrypoint)
        combo = ttk.Combobox(top_grid, textvariable=self.entrypoint_var, values=candidates, width=36)
        combo.grid(row=0, column=1, sticky="w", padx=(12, 8), pady=4)

        self.auto_restart_var = tk.BooleanVar(value=bot.auto_restart)
        self.auto_start_var = tk.BooleanVar(value=bot.auto_start)

        flags_row = tk.Frame(parent, bg=COLORS["bg_card"])
        flags_row.pack(fill="x", pady=(0, 12))
        tk.Checkbutton(
            flags_row,
            text="Auto-restart bot if it crashes",
            variable=self.auto_restart_var,
            bg=COLORS["bg_card"],
            fg=COLORS["text_primary"],
            selectcolor=COLORS["bg_input"],
            activebackground=COLORS["bg_card"],
            activeforeground=COLORS["text_primary"],
            font=FONTS["body"],
        ).pack(side="left", padx=(0, 18))
        tk.Checkbutton(
            flags_row,
            text="Auto-start bot when HL Bot Online opens",
            variable=self.auto_start_var,
            bg=COLORS["bg_card"],
            fg=COLORS["text_primary"],
            selectcolor=COLORS["bg_input"],
            activebackground=COLORS["bg_card"],
            activeforeground=COLORS["text_primary"],
            font=FONTS["body"],
        ).pack(side="left")

        env_header = tk.Frame(parent, bg=COLORS["bg_card"])
        env_header.pack(fill="x", pady=(4, 6))
        tk.Label(env_header, text="Environment & Bot Settings (.env)", bg=COLORS["bg_card"], fg=COLORS["text_primary"], font=FONTS["subtitle"]).pack(side="left")
        make_button(env_header, "+ Add Variable", self._add_blank_env_row, kind="secondary").pack(side="right", padx=(6, 0))
        make_button(env_header, "Re-Detect Keys", lambda: self._redetect_env(bot), kind="secondary").pack(side="right")

        # Scrollable container for env rows
        canvas_wrap = tk.Frame(parent, bg=COLORS["bg_card"])
        canvas_wrap.pack(fill="both", expand=True)
        canvas = tk.Canvas(canvas_wrap, bg=COLORS["bg_card"], highlightthickness=0)
        vsb = ttk.Scrollbar(canvas_wrap, orient="vertical", command=canvas.yview)
        self.env_rows_container = tk.Frame(canvas, bg=COLORS["bg_card"])
        self.env_rows_container.bind(
            "<Configure>", lambda _e: canvas.configure(scrollregion=canvas.bbox("all"))
        )
        win_id = canvas.create_window((0, 0), window=self.env_rows_container, anchor="nw")
        canvas.bind("<Configure>", lambda e: canvas.itemconfigure(win_id, width=e.width))
        canvas.configure(yscrollcommand=vsb.set)
        vsb.pack(side="right", fill="y")
        canvas.pack(side="left", fill="both", expand=True)

        self.env_rows = []
        detected = detect_bot_settings(Path(bot.workspace_dir), existing_env=bot.env_vars)
        for k, v in detected.items():
            self._append_env_row(k, v)

        save_row = tk.Frame(parent, bg=COLORS["bg_card"])
        save_row.pack(fill="x", pady=(10, 0))
        make_button(save_row, "Save Configuration", lambda: self._save_bot_config(bot.id), kind="primary").pack(side="right")

    def _append_env_row(self, key: str = "", value: str = "") -> None:
        row = EnvRowWidget(
            self.env_rows_container,
            key,
            value,
            self._remove_env_row,
            streamer_mode=self.settings.streamer_mode,
        )
        self.env_rows.append(row)

    def _add_blank_env_row(self) -> None:
        self._append_env_row("", "")

    def _remove_env_row(self, row: EnvRowWidget) -> None:
        if row in self.env_rows:
            self.env_rows.remove(row)
        row.frame.destroy()

    def _redetect_env(self, bot: BotProfile) -> None:
        current = {r.key_var.get().strip(): r.val_var.get() for r in self.env_rows if r.key_var.get().strip()}
        detected = detect_bot_settings(Path(bot.workspace_dir), existing_env=current)
        for row in list(self.env_rows):
            row.frame.destroy()
        self.env_rows.clear()
        for k, v in detected.items():
            self._append_env_row(k, v)

    def _save_bot_config(self, bot_id: str) -> None:
        bot = self.store.get_bot(bot_id)
        if not bot:
            return
        env_map: Dict[str, str] = {}
        for row in self.env_rows:
            k = row.key_var.get().strip()
            if k:
                env_map[k] = row.val_var.get()

        bot.entrypoint = self.entrypoint_var.get().strip()
        bot.auto_restart = self.auto_restart_var.get()
        bot.auto_start = self.auto_start_var.get()
        bot.env_vars = env_map
        apply_bot_settings(Path(bot.workspace_dir), env_map)
        self.store.upsert_bot(bot)
        self.bots = self.store.load_bots()
        self._on_bot_log_threadsafe(bot.id, "[HL Bot Online] Configuration saved to .env and profile.")
        messagebox.showinfo(APP_NAME, "Bot configuration saved!", parent=self.root)

    def _build_info_tab(self, parent: tk.Frame, bot: BotProfile) -> None:
        plan = detect_dependencies(Path(bot.workspace_dir))
        sm = self.settings.streamer_mode
        info_lines = [
            ("Bot ID", bot.id),
            ("Source Type", bot.source_type.upper()),
            ("Source", mask_local_path(bot.source_location, sm)),
            ("Workspace", mask_local_path(bot.workspace_dir, sm)),
            ("Virtual Env", mask_local_path(bot.venv_dir, sm)),
            ("Runtime", plan.runtime),
            ("Dependency Source", plan.source),
            ("Packages", ", ".join(plan.packages) if plan.packages else "None detected"),
        ]
        for label, val in info_lines:
            row = tk.Frame(parent, bg=COLORS["bg_card"])
            row.pack(fill="x", pady=4)
            tk.Label(row, text=f"{label}:", bg=COLORS["bg_card"], fg=COLORS["text_muted"], font=FONTS["small_bold"], width=18, anchor="w").pack(side="left")
            tk.Label(row, text=val, bg=COLORS["bg_card"], fg=COLORS["text_primary"], font=FONTS["small"], anchor="w", wraplength=540, justify="left").pack(side="left", fill="x", expand=True)

    # -------------------------------------------------------- Import Workflows
    def open_import_dialog(self) -> None:
        ImportBotDialog(
            self.root,
            on_import_github=self._start_github_import,
            on_import_local_folder=self._start_local_folder_import,
            on_import_local_files=self._start_local_files_import,
        )
        apply_streamer_mode_to_app_windows(self.root, self.settings.streamer_mode)

    def _start_github_import(self, url: str, custom_name: str) -> None:
        try:
            ref = parse_github_url(url)
        except ValueError as exc:
            messagebox.showerror(APP_NAME, str(exc), parent=self.root)
            return

        bot_name = custom_name.strip() or ref.repo
        bot_id, workspace_dir, venv_dir = self.store.allocate_bot_dirs(bot_name)
        profile = BotProfile(
            id=bot_id,
            name=bot_name,
            source_type="github",
            source_location=ref.web_url,
            workspace_dir=str(workspace_dir),
            venv_dir=str(venv_dir),
            branch=ref.branch or "",
        )
        self._register_and_setup_bot(
            profile,
            lambda log: import_from_github(url, workspace_dir, log=log),
        )

    def _start_local_folder_import(self, src_folder: Path, custom_name: str) -> None:
        bot_name = custom_name.strip() or src_folder.name
        bot_id, workspace_dir, venv_dir = self.store.allocate_bot_dirs(bot_name)
        profile = BotProfile(
            id=bot_id,
            name=bot_name,
            source_type="local",
            source_location=str(src_folder),
            workspace_dir=str(workspace_dir),
            venv_dir=str(venv_dir),
        )
        self._register_and_setup_bot(
            profile,
            lambda log: import_local_folder(src_folder, workspace_dir, log=log),
        )

    def _start_local_files_import(self, files: List[Path], custom_name: str) -> None:
        fallback_name = files[0].stem if len(files) == 1 else files[0].parent.name
        bot_name = custom_name.strip() or fallback_name
        bot_id, workspace_dir, venv_dir = self.store.allocate_bot_dirs(bot_name)
        profile = BotProfile(
            id=bot_id,
            name=bot_name,
            source_type="local",
            source_location=", ".join(str(f) for f in files),
            workspace_dir=str(workspace_dir),
            venv_dir=str(venv_dir),
        )
        self._register_and_setup_bot(
            profile,
            lambda log: import_local_files(files, workspace_dir, log=log),
        )

    def _register_and_setup_bot(self, profile: BotProfile, import_fn) -> None:
        self.store.upsert_bot(profile)
        self.bots = self.store.load_bots()
        self.active_bot_id = profile.id
        self.settings.active_bot_id = profile.id
        self.store.save_settings(self.settings)
        self.busy_bots.add(profile.id)

        self._refresh_sidebar()
        self._render_main_view()

        def _worker():
            log = lambda line: self._on_bot_log_threadsafe(profile.id, line)
            try:
                log(f"[HL Bot Online] Importing '{profile.name}'...")
                result = import_fn(log)
                if hasattr(result, "branch") and result.branch:
                    profile.branch = result.branch

                workspace = Path(profile.workspace_dir)
                venv_dir = Path(profile.venv_dir)

                log("[HL Bot Online] Detecting entrypoint and settings...")
                entry, _ = detect_entrypoints(workspace)
                profile.entrypoint = entry
                profile.env_vars = detect_bot_settings(workspace)
                apply_bot_settings(workspace, profile.env_vars)

                log("[HL Bot Online] Installing dependencies...")
                plan = install_dependencies(workspace, venv_dir, log=log)
                profile.runtime = plan.runtime
                profile.detected_packages = plan.packages
                profile.dependencies_installed = True

                self.store.upsert_bot(profile)
                log("[HL Bot Online] Setup complete! Review Configuration (.env) and click 'Start Bot'.")
            except Exception as exc:  # noqa: BLE001
                log(f"[HL Bot Online] Setup failed: {exc}")
            finally:
                self.root.after(0, lambda: self._finish_setup(profile.id))

        threading.Thread(target=_worker, daemon=True).start()

    def _finish_setup(self, bot_id: str) -> None:
        self.busy_bots.discard(bot_id)
        self.bots = self.store.load_bots()
        self._refresh_sidebar()
        if self.active_bot_id == bot_id:
            self._render_main_view()

    def _auto_install_pending_bots(self) -> None:
        """Automatically install dependencies for any bot whose setup is incomplete."""
        for bot in list(self.bots):
            if bot.id in self.busy_bots:
                continue
            workspace = Path(bot.workspace_dir)
            if not workspace.exists():
                continue
            needs_install = not bot.dependencies_installed
            if bot.runtime == "python" and not get_venv_python(Path(bot.venv_dir)).exists():
                needs_install = True
            if needs_install:
                self._on_bot_log_threadsafe(
                    bot.id,
                    "[HL Bot Online] Pending Discord bot requirements detected; installing automatically...",
                )
                self._reinstall_deps(bot.id)

    def _reinstall_deps(self, bot_id: str) -> None:
        bot = self.store.get_bot(bot_id)
        if not bot or bot_id in self.busy_bots:
            return
        self.busy_bots.add(bot_id)
        self._refresh_sidebar()
        self._update_control_buttons(bot_id)

        def _worker():
            log = lambda line: self._on_bot_log_threadsafe(bot_id, line)
            try:
                plan = install_dependencies(Path(bot.workspace_dir), Path(bot.venv_dir), log=log)
                bot.runtime = plan.runtime
                bot.detected_packages = plan.packages
                bot.dependencies_installed = True
                self.store.upsert_bot(bot)
                if self.settings.auto_start_bots and bot.auto_start and bot.entrypoint:
                    self.root.after(100, lambda: self.start_bot(bot.id))
            except Exception as exc:  # noqa: BLE001
                log(f"[HL Bot Online] Dependency install failed: {exc}")
            finally:
                self.root.after(0, lambda: self._finish_setup(bot_id))

        threading.Thread(target=_worker, daemon=True).start()

    def _pull_github_bot(self, bot_id: str) -> None:
        bot = self.store.get_bot(bot_id)
        if not bot or bot_id in self.busy_bots:
            return
        if self.process_manager.is_running(bot_id):
            self.process_manager.stop_bot(bot_id)
        self.busy_bots.add(bot_id)
        self._refresh_sidebar()

        def _worker():
            log = lambda line: self._on_bot_log_threadsafe(bot_id, line)
            try:
                update_github_bot(bot.source_location, Path(bot.workspace_dir), log=log)
                plan = install_dependencies(Path(bot.workspace_dir), Path(bot.venv_dir), log=log)
                bot.detected_packages = plan.packages
                self.store.upsert_bot(bot)
                log("[HL Bot Online] Repository updated.")
            except Exception as exc:  # noqa: BLE001
                log(f"[HL Bot Online] Update failed: {exc}")
            finally:
                self.root.after(0, lambda: self._finish_setup(bot_id))

        threading.Thread(target=_worker, daemon=True).start()

    def _delete_bot(self, bot_id: str) -> None:
        bot = self.store.get_bot(bot_id)
        if not bot:
            return
        if not messagebox.askyesno(
            APP_NAME,
            f"Delete bot '{bot.name}' and its local workspace/venv?",
            parent=self.root,
        ):
            return
        self.process_manager.stop_bot(bot_id)
        bot_root = Path(bot.workspace_dir).parent
        self.store.remove_bot(bot_id)
        if bot_root.exists():
            shutil.rmtree(bot_root, ignore_errors=True)
        self.bots = self.store.load_bots()
        self.active_bot_id = self.bots[0].id if self.bots else None
        self.settings.active_bot_id = self.active_bot_id
        self.store.save_settings(self.settings)
        self._refresh_sidebar()
        self._render_main_view()

    # -------------------------------------------------------- Runner Controls
    def start_bot(self, bot_id: str) -> None:
        bot = self.store.get_bot(bot_id)
        if not bot:
            return
        if bot_id in self.busy_bots:
            messagebox.showinfo(APP_NAME, "Setup is still in progress for this bot.", parent=self.root)
            return
        if not bot.entrypoint:
            messagebox.showwarning(
                APP_NAME,
                "No entrypoint script was detected. Please select one under Configuration (.env).",
                parent=self.root,
            )
            return
        try:
            self.process_manager.start_bot(bot)
        except Exception as exc:  # noqa: BLE001
            self._on_bot_log_threadsafe(bot_id, f"[HL Bot Online] Failed to start: {exc}")
            messagebox.showerror(APP_NAME, str(exc), parent=self.root)

    def stop_bot(self, bot_id: str) -> None:
        threading.Thread(target=lambda: self.process_manager.stop_bot(bot_id), daemon=True).start()

    def restart_bot(self, bot_id: str) -> None:
        bot = self.store.get_bot(bot_id)
        if bot:
            threading.Thread(target=lambda: self.process_manager.restart_bot(bot), daemon=True).start()

    def toggle_active_bot(self) -> None:
        if not self.active_bot_id:
            return
        if self.process_manager.is_running(self.active_bot_id):
            self.stop_bot(self.active_bot_id)
        else:
            self.start_bot(self.active_bot_id)

    def restart_active_bot(self) -> None:
        if self.active_bot_id:
            self.restart_bot(self.active_bot_id)

    def _autostart_bots(self) -> None:
        for bot in self.bots:
            if bot.auto_start and bot.entrypoint and bot.dependencies_installed and bot.id not in self.busy_bots:
                try:
                    self.process_manager.start_bot(bot)
                except Exception as exc:  # noqa: BLE001
                    self._on_bot_log_threadsafe(bot.id, f"[HL Bot Online] Auto-start failed: {exc}")

    # -------------------------------------------------------- Console & Status
    def _on_bot_log_threadsafe(self, bot_id: str, line: str) -> None:
        self.root.after(0, lambda: self._append_log_line(bot_id, line))

    def _on_bot_state_threadsafe(self, bot_id: str, _state: str) -> None:
        def _update():
            self._refresh_sidebar()
            if self.active_bot_id == bot_id:
                self._update_control_buttons(bot_id)
        self.root.after(0, _update)

    def _append_log_line(self, bot_id: str, line: str) -> None:
        buf = self.logs_by_bot.setdefault(bot_id, [])
        buf.append(line)
        if len(buf) > 2000:
            del buf[: len(buf) - 2000]

        if self.active_bot_id == bot_id and hasattr(self, "console_text") and self.console_text.winfo_exists():
            self._insert_formatted_line(line)

    def _active_secret_values(self) -> List[str]:
        bot = self._get_active_bot()
        if not bot:
            return []
        return [v for v in bot.env_vars.values() if v and len(v.strip()) >= 4]

    def _insert_formatted_line(self, line: str) -> None:
        display_line = redact_sensitive_text(
            line,
            self.settings.streamer_mode,
            extra_secrets=self._active_secret_values(),
        )
        tag = "normal"
        lower = display_line.lower()
        if display_line.startswith("[HL Bot Online]"):
            tag = "system"
        if "error" in lower or "traceback" in lower or "exception" in lower or "failed" in lower:
            tag = "error"

        self.console_text.configure(state="normal")
        self.console_text.insert("end", display_line + "\n", tag)
        self.console_text.see("end")
        self.console_text.configure(state="disabled")

    def _populate_console(self, bot_id: str) -> None:
        if not hasattr(self, "console_text") or not self.console_text.winfo_exists():
            return
        self.console_text.configure(state="normal")
        self.console_text.delete("1.0", "end")
        self.console_text.configure(state="disabled")
        for line in self.logs_by_bot.get(bot_id, []):
            self._insert_formatted_line(line)

    def _clear_bot_logs(self, bot_id: str) -> None:
        self.logs_by_bot[bot_id] = []
        self._populate_console(bot_id)

    def _open_bot_folder(self, bot: BotProfile) -> None:
        p = Path(bot.workspace_dir)
        if p.exists():
            os.startfile(str(p))

    def _update_control_buttons(self, bot_id: str) -> None:
        if not hasattr(self, "start_btn") or not self.start_btn.winfo_exists():
            return
        running = self.process_manager.is_running(bot_id)
        busy = bot_id in self.busy_bots
        self.start_btn.configure(state="disabled" if (running or busy) else "normal")
        self.stop_btn.configure(state="normal" if running else "disabled")
        self.restart_btn.configure(state="normal" if (running and not busy) else "disabled")
        self._refresh_status_label(bot_id)

    def _refresh_status_label(self, bot_id: str) -> None:
        if not hasattr(self, "status_detail_var"):
            return
        bot = self.store.get_bot(bot_id)
        if not bot:
            return
        if bot_id in self.busy_bots:
            self.status_detail_var.set("Setting up dependencies and configuration...")
            return
        st = self.process_manager.get_status(bot_id)
        if st.state == "running":
            uptime = int(time.time() - (st.started_at or time.time()))
            mins, secs = divmod(uptime, 60)
            hrs, mins = divmod(mins, 60)
            usage = self.process_manager.get_resource_usage(bot_id)
            usage_str = f" · {usage[1]:.1f} MB RAM" if usage else ""
            self.status_detail_var.set(
                f"Running · PID {st.pid} · Uptime {hrs:02d}:{mins:02d}:{secs:02d}{usage_str}"
            )
        elif st.state == "restarting":
            self.status_detail_var.set(f"Crashed — auto-restarting (attempt {st.restart_count})...")
        elif st.state == "error":
            self.status_detail_var.set(f"Exited with error code {st.last_exit_code}")
        else:
            entry_info = bot.entrypoint or "no entrypoint"
            self.status_detail_var.set(f"Stopped · Entrypoint: {entry_info}")

    def _tick_status(self) -> None:
        if self._exiting:
            return
        if self.active_bot_id:
            self._refresh_status_label(self.active_bot_id)
        self._status_after_id = self.root.after(2000, self._tick_status)

    # -------------------------------------------------------- Live Resource Monitor
    def _build_monitor_tab(self, parent: tk.Frame) -> None:
        self._monitor_bars.clear()
        tk.Label(
            parent,
            text="Application Resource Usage (HL Bot Online + Managed Bots)",
            bg=COLORS["bg_card"],
            fg=COLORS["text_primary"],
            font=FONTS["subtitle"],
        ).pack(anchor="w")
        tk.Label(
            parent,
            text="Counts only HL Bot Online and its running bot subprocesses (CPU, RAM, GPU, Disk, Network).",
            bg=COLORS["bg_card"],
            fg=COLORS["text_secondary"],
            font=FONTS["small"],
        ).pack(anchor="w", pady=(2, 12))

        grid_box = tk.Frame(parent, bg=COLORS["bg_card"])
        grid_box.pack(fill="x")
        grid_box.grid_columnconfigure(0, weight=1)
        grid_box.grid_columnconfigure(1, weight=1)

        cards = [
            ("cpu", "App CPU Usage", COLORS["info"], 0, 0),
            ("ram", "App RAM Usage", COLORS["accent"], 0, 1),
            ("gpu", "App GPU Usage", COLORS["success_text"], 1, 0),
            ("disk", "App Disk Footprint", COLORS["warning"], 1, 1),
        ]
        for key, title, bar_color, r, c in cards:
            card = tk.Frame(grid_box, bg=COLORS["bg_card_alt"], padx=12, pady=10)
            card.grid(row=r, column=c, sticky="ew", padx=5, pady=5)
            top = tk.Frame(card, bg=COLORS["bg_card_alt"])
            top.pack(fill="x", pady=(0, 6))
            tk.Label(top, text=title, bg=COLORS["bg_card_alt"], fg=COLORS["text_primary"], font=FONTS["small_bold"]).pack(side="left")
            val_var = tk.StringVar(value="--")
            tk.Label(top, textvariable=val_var, bg=COLORS["bg_card_alt"], fg=COLORS["text_secondary"], font=FONTS["mono"]).pack(side="right")

            bar_canvas = tk.Canvas(card, height=12, bg=COLORS["bg_card_alt"], highlightthickness=0, bd=0)
            bar_canvas.pack(fill="x")
            self._monitor_bars[key] = (bar_canvas, val_var, bar_color)

        # Network Card
        net_card = tk.Frame(parent, bg=COLORS["bg_card_alt"], padx=14, pady=10)
        net_card.pack(fill="x", padx=5, pady=(6, 10))
        tk.Label(net_card, text="App Network & Disk I/O", bg=COLORS["bg_card_alt"], fg=COLORS["text_primary"], font=FONTS["small_bold"]).pack(side="left")
        self.net_detail_var = tk.StringVar(value="0 sockets · ↓ 0.0 KB/s ↑ 0.0 KB/s · Disk I/O 0.0 KB/s")
        tk.Label(net_card, textvariable=self.net_detail_var, bg=COLORS["bg_card_alt"], fg=COLORS["info"], font=FONTS["mono"]).pack(side="right")

        # Live Sparkline Canvas
        tk.Label(parent, text="CPU & RAM History", bg=COLORS["bg_card"], fg=COLORS["text_muted"], font=FONTS["small_bold"]).pack(anchor="w", padx=5, pady=(2, 4))
        self.spark_canvas = tk.Canvas(parent, height=110, bg=COLORS["bg_console"], highlightthickness=0, bd=0)
        self.spark_canvas.pack(fill="both", expand=True, padx=5)
        self._render_monitor_widgets()

    def _poll_system_metrics(self) -> None:
        if self._exiting:
            return
        if not self._monitor_sampling:
            self._monitor_sampling = True

            def _worker() -> None:
                try:
                    fast_metrics = self.resource_monitor.sample(include_gpu=False)
                    if not self._exiting and self.root.winfo_exists():
                        self.root.after(0, lambda m=fast_metrics: self._apply_system_metrics(m))
                    full_metrics = self.resource_monitor.sample(include_gpu=True)
                    if not self._exiting and self.root.winfo_exists():
                        self.root.after(0, lambda m=full_metrics: self._apply_system_metrics(m))
                finally:
                    self._monitor_sampling = False

            threading.Thread(target=_worker, daemon=True, name="ResourceMonitorThread").start()

        self._metrics_after_id = self.root.after(1500, self._poll_system_metrics)

    def _apply_system_metrics(self, m: SystemMetrics) -> None:
        self.latest_metrics = m
        self._cpu_history.append(m.cpu_percent)
        self._ram_history.append(m.ram_percent)
        if len(self._cpu_history) > 60:
            self._cpu_history = self._cpu_history[-60:]
        if len(self._ram_history) > 60:
            self._ram_history = self._ram_history[-60:]

        gpu_str = f"{m.gpu_percent:.1f}%" if m.gpu_percent is not None else "0.0%"
        self.live_metrics_var.set(
            f"Procs {m.process_count}  |  CPU {m.cpu_percent:.1f}%  |  RAM {m.ram_mb:.1f} MB ({m.ram_percent:.1f}%)  |  "
            f"GPU {gpu_str}  |  Disk {m.disk_used_mb:.1f} MB (I/O {m.disk_io_kbps:.1f} KB/s)  |  "
            f"Net {m.net_sockets} sock · ↓ {m.net_down_kbps:.1f} ↑ {m.net_up_kbps:.1f} KB/s"
        )
        self._render_monitor_widgets()

    def _render_monitor_widgets(self) -> None:
        m = self.latest_metrics
        if hasattr(self, "net_detail_var"):
            self.net_detail_var.set(
                f"{m.net_sockets} socket(s) · ↓ {m.net_down_kbps:.1f} KB/s  ↑ {m.net_up_kbps:.1f} KB/s · Disk I/O {m.disk_io_kbps:.1f} KB/s"
            )

        values = {
            "cpu": (m.cpu_percent, f"{m.cpu_percent:.1f}% ({m.process_count} proc)"),
            "ram": (m.ram_percent, f"{m.ram_mb:.1f} MB ({m.ram_percent:.1f}%)"),
            "gpu": (m.gpu_percent or 0.0, f"{m.gpu_percent:.1f}%" if m.gpu_percent is not None else "0.0%"),
            "disk": (min(100.0, m.disk_percent * 10.0) if m.disk_used_mb > 0 else 0.0, f"{m.disk_used_mb:.1f} MB ({m.disk_io_kbps:.1f} KB/s I/O)"),
        }
        for key, (canvas, var, color) in list(self._monitor_bars.items()):
            if not canvas.winfo_exists():
                continue
            pct, text = values[key]
            var.set(text)
            w = max(canvas.winfo_width(), 180)
            canvas.delete("all")
            draw_rounded_rect(canvas, 0, 1, w - 1, 11, radius=5, fill=COLORS["bg_console"], outline="")
            fill_w = max(8, int((w - 2) * max(0.0, min(100.0, pct)) / 100.0)) if pct > 0 else 0
            if fill_w > 0:
                draw_rounded_rect(canvas, 0, 1, fill_w, 11, radius=5, fill=color, outline="")

        if hasattr(self, "spark_canvas") and self.spark_canvas.winfo_exists():
            sc = self.spark_canvas
            w = max(sc.winfo_width(), 240)
            h = max(sc.winfo_height(), 90)
            sc.delete("all")
            for frac in (0.25, 0.5, 0.75):
                y = int(h * frac)
                sc.create_line(0, y, w, y, fill=COLORS["bg_input"], dash=(3, 3))

            for series, color in ((self._ram_history, COLORS["accent"]), (self._cpu_history, COLORS["info"])):
                if len(series) < 2:
                    continue
                pts: List[float] = []
                step_x = w / max(len(series) - 1, 1)
                for idx, val in enumerate(series):
                    x = idx * step_x
                    y = h - 8 - (max(0.0, min(100.0, val)) / 100.0) * (h - 16)
                    pts.extend((x, y))
                sc.create_line(*pts, fill=color, width=2, smooth=True)

    # -------------------------------------------------------- Shell Runner & Animations
    def _run_shell_command(self, bot_id: str, command: str) -> None:
        if command.strip().lower() in ("clear", "cls"):
            self._clear_shell_logs(bot_id)
            return
        bot = self.store.get_bot(bot_id)
        if bot:
            self.shell_runner.run_command(bot, command)

    def _on_shell_output_threadsafe(self, bot_id: str, line: str) -> None:
        self.root.after(0, lambda: self._append_shell_line(bot_id, line))

    def _on_shell_done_threadsafe(self, bot_id: str, rc: int) -> None:
        if rc != 0:
            self.root.after(0, lambda: self._append_shell_line(bot_id, f"[Shell] Exited with code {rc}"))

    def _append_shell_line(self, bot_id: str, line: str) -> None:
        buf = self.shell_logs_by_bot.setdefault(bot_id, [])
        buf.append(line)
        if len(buf) > 1500:
            del buf[: len(buf) - 1500]
        if self.active_bot_id == bot_id and hasattr(self, "shell_text") and self.shell_text.winfo_exists():
            self._insert_shell_line(line)

    def _insert_shell_line(self, line: str) -> None:
        display_line = redact_sensitive_text(
            line,
            self.settings.streamer_mode,
            extra_secrets=self._active_secret_values(),
        )
        tag = "normal"
        lower = display_line.lower()
        if display_line.startswith("$ ") or display_line.startswith("[Shell]"):
            tag = "prompt"
        elif "error" in lower or "not recognized" in lower or "failed" in lower:
            tag = "error"
        self.shell_text.configure(state="normal")
        self.shell_text.insert("end", display_line + "\n", tag)
        self.shell_text.see("end")
        self.shell_text.configure(state="disabled")

    def _populate_shell_console(self, bot_id: str) -> None:
        if not hasattr(self, "shell_text") or not self.shell_text.winfo_exists():
            return
        self.shell_text.configure(state="normal")
        self.shell_text.delete("1.0", "end")
        self.shell_text.configure(state="disabled")
        for line in self.shell_logs_by_bot.get(bot_id, []):
            self._insert_shell_line(line)

    def _clear_shell_logs(self, bot_id: str) -> None:
        self.shell_logs_by_bot[bot_id] = []
        self._populate_shell_console(bot_id)

    def _schedule_full_bg_render(self) -> None:
        if self._bg_redraw_job is not None:
            try:
                self.root.after_cancel(self._bg_redraw_job)
            except tk.TclError:
                pass
        self._bg_redraw_job = self.root.after(25, self._render_background_canvas)

    def _render_background_canvas(self) -> None:
        self._bg_redraw_job = None
        if (
            not hasattr(self, "sidebar")
            or not self.sidebar.winfo_exists()
            or not hasattr(self, "main_area")
            or not self.main_area.winfo_exists()
        ):
            return

        sb_w = max(self.sidebar.winfo_width(), 252)
        main_w = max(self.main_area.winfo_width(), 600)
        total_w = sb_w + main_w
        total_h = max(self.sidebar.winfo_height(), self.main_area.winfo_height(), 560)

        self.sidebar.configure(bg=COLORS["bg_sidebar"])
        self.main_area.configure(bg=COLORS["bg_root"])
        self.sidebar.delete("all")
        self.main_area.delete("all")
        self._sidebar_bg_photo = None
        self._main_bg_photo = None

        resolved_bg = resolve_background_path(self.settings.custom_background_path)
        if resolved_bg is not None:
            try:
                from PIL import Image, ImageEnhance, ImageOps, ImageTk

                with Image.open(resolved_bg) as raw_img:
                    full_img = ImageOps.fit(
                        raw_img.convert("RGB"),
                        (total_w, total_h),
                        method=Image.Resampling.LANCZOS,
                    )
                    full_img = ImageEnhance.Brightness(full_img).enhance(0.58)
                    left_slice = ImageEnhance.Brightness(full_img.crop((0, 0, sb_w, total_h))).enhance(0.75)
                    right_slice = full_img.crop((sb_w, 0, total_w, total_h))

                    self._sidebar_bg_photo = ImageTk.PhotoImage(left_slice)
                    self._main_bg_photo = ImageTk.PhotoImage(right_slice)

                self.sidebar.create_image(0, 0, image=self._sidebar_bg_photo, anchor="nw")
                self.main_area.create_image(0, 0, image=self._main_bg_photo, anchor="nw")
                return
            except Exception:  # noqa: BLE001
                pass

        if not self._bg_particles:
            rng = random.Random(42)
            self._bg_particles = [
                [
                    rng.uniform(0, total_w),
                    rng.uniform(0, total_h),
                    rng.uniform(-0.38, 0.38),
                    rng.uniform(-0.38, 0.38),
                    rng.uniform(1.6, 3.4),
                ]
                for _ in range(36)
            ]
        self._paint_particles(sb_w)

    def _paint_particles(self, sb_w: int) -> None:
        self.sidebar.delete("all")
        self.main_area.delete("all")
        for px, py, _vx, _vy, r in self._bg_particles:
            if px < sb_w:
                self.sidebar.create_oval(
                    px - r, py - r, px + r, py + r, fill=COLORS["particle"], outline=""
                )
            else:
                mx = px - sb_w
                self.main_area.create_oval(
                    mx - r, py - r, mx + r, py + r, fill=COLORS["particle"], outline=""
                )

    def _tick_animations(self) -> None:
        if self._exiting:
            return
        if self.settings.enable_animations:
            self._pulse_step = (self._pulse_step + 1) % 24
            wave = abs(self._pulse_step - 12) / 12.0
            pulse_color = interpolate_hex(COLORS["success"], COLORS["success_text"], wave)
            for dot in list(self._running_dots):
                if dot.winfo_exists():
                    dot.configure(fg=pulse_color)

            if (
                hasattr(self, "sidebar")
                and self.sidebar.winfo_exists()
                and hasattr(self, "main_area")
                and self.main_area.winfo_exists()
                and resolve_background_path(self.settings.custom_background_path) is None
                and self._bg_particles
            ):
                sb_w = max(self.sidebar.winfo_width(), 252)
                main_w = max(self.main_area.winfo_width(), 600)
                total_w = sb_w + main_w
                total_h = max(self.sidebar.winfo_height(), self.main_area.winfo_height(), 560)
                for p in self._bg_particles:
                    p[0] = (p[0] + p[2]) % total_w
                    p[1] = (p[1] + p[3]) % total_h
                self._paint_particles(sb_w)
        if not self._exiting and self.root.winfo_exists():
            self._anim_after_id = self.root.after(70, self._tick_animations)

    def open_background_dialog(self) -> None:
        BackgroundSelectorDialog(
            self.root,
            current_theme=self.settings.background_theme,
            custom_image_path=self.settings.custom_background_path,
            animations_enabled=self.settings.enable_animations,
            on_apply=self._apply_background_settings,
        )
        apply_streamer_mode_to_app_windows(self.root, self.settings.streamer_mode)

    def _apply_background_settings(self, theme_name: str, custom_image: str, animations_enabled: bool) -> None:
        resolved = set_theme(theme_name, animations_enabled)
        self.settings.background_theme = resolved
        self.settings.custom_background_path = custom_image
        self.settings.enable_animations = animations_enabled
        self.store.save_settings(self.settings)
        self._rebuild_theme_layout()

    def _rebuild_theme_layout(self) -> None:
        apply_dark_theme(self.root)
        if hasattr(self, "shell_frame") and self.shell_frame.winfo_exists():
            self.shell_frame.destroy()
        self._bg_particles.clear()
        self._build_layout()
        self._refresh_sidebar()
        self._render_main_view()
        if self.settings.streamer_mode:
            apply_streamer_mode_to_app_windows(self.root, True)

    # -------------------------------------------------------- Streamer Mode / Settings / Updates / Uninstall
    def toggle_streamer_mode(self) -> None:
        self.settings.streamer_mode = not self.settings.streamer_mode
        self.store.save_settings(self.settings)
        self._apply_streamer_mode()

    def _apply_streamer_mode(self) -> None:
        enabled = self.settings.streamer_mode
        apply_streamer_mode_to_app_windows(self.root, enabled)
        if hasattr(self, "streamer_btn") and self.streamer_btn.winfo_exists():
            self.streamer_btn.configure(
                text="Streamer: ON" if enabled else "Streamer: OFF",
                bg=COLORS["accent"] if enabled else COLORS["bg_input"],
            )
        self._render_main_view()

    def open_settings_dialog(self) -> None:
        AppSettingsDialog(
            self.root,
            self.settings,
            on_save=self._on_settings_saved,
            on_uninstall_requested=self.open_uninstall_dialog,
        )
        apply_streamer_mode_to_app_windows(self.root, self.settings.streamer_mode)

    def _on_settings_saved(self, new_settings: AppSettings) -> None:
        prev_streamer = self.settings.streamer_mode
        self.settings = new_settings
        set_theme(new_settings.background_theme, new_settings.enable_animations)
        self.store.save_settings(new_settings)
        self._render_background_canvas()
        if new_settings.streamer_mode != prev_streamer:
            self._apply_streamer_mode()
        else:
            apply_streamer_mode_to_app_windows(self.root, new_settings.streamer_mode)

    def check_updates(self, silent: bool = False) -> None:
        def _worker():
            result = check_for_updates(APP_VERSION)
            self.root.after(0, lambda: self._handle_update_result(result, silent=silent))

        threading.Thread(target=_worker, daemon=True).start()

    def _handle_update_result(self, result: UpdateCheckResult, silent: bool) -> None:
        self.latest_update = result
        if result.status == "update_available":
            self.update_banner_label.configure(
                text=f"Update available: {result.latest_version} (current v{result.current_version})"
            )
            self.update_banner.grid(row=0, column=0, columnspan=2, sticky="ew", padx=20, pady=(16, 0))
            if not silent:
                UpdateDialog(self.root, result)
        elif not silent:
            UpdateDialog(self.root, result)

    def _open_latest_update_dialog(self) -> None:
        if self.latest_update:
            UpdateDialog(self.root, self.latest_update)

    def open_report_dialog(self) -> None:
        excerpt = ""
        default_gh = ""
        if self.active_bot_id and self.active_bot_id in self.logs_by_bot:
            raw_lines = self.logs_by_bot[self.active_bot_id][-20:]
            excerpt = redact_sensitive_text(
                "\n".join(raw_lines),
                self.settings.streamer_mode,
                extra_secrets=self._active_secret_values(),
            )
        bot = self._get_active_bot()
        if bot and bot.source_type == "github":
            default_gh = bot.source_location
        ReportProblemDialog(self.root, log_excerpt=excerpt, default_github_url=default_gh)
        apply_streamer_mode_to_app_windows(self.root, self.settings.streamer_mode)

    def open_uninstall_dialog(self) -> None:
        self.show_window()
        UninstallDialog(self.root, on_confirm=self._execute_uninstall)
        apply_streamer_mode_to_app_windows(self.root, self.settings.streamer_mode)

    def _execute_uninstall(self, remove_app_files: bool) -> None:
        self._exiting = True
        self.shell_runner.stop_all()
        self.tray.stop()
        report = perform_uninstall(
            process_manager=self.process_manager,
            data_dir=self.store.data_dir,
            remove_app_files=remove_app_files,
        )
        msg = (
            f"{APP_NAME} has been uninstalled.\n\n"
            f"Stopped bots: {report.stopped_bots}\n"
            f"Startup entry removed: {'Yes' if report.startup_removed else 'No'}\n"
            f"Shortcuts removed: {len(report.shortcuts_removed)}\n"
            f"Data directory removed: {report.data_dir_removed or 'None'}"
        )
        if report.install_dir_scheduled_removal:
            msg += f"\nApplication folder queued for removal:\n{report.install_dir_scheduled_removal}"
        if report.errors:
            msg += "\n\nWarnings:\n" + "\n".join(report.errors)
        messagebox.showinfo(APP_NAME, msg, parent=self.root)
        self.root.destroy()

    # -------------------------------------------------------- Window & Tray Lifecycle
    def _on_window_close(self) -> None:
        if self.settings.minimize_to_tray:
            self.hide_to_tray()
        else:
            self.exit_application()

    def hide_to_tray(self) -> None:
        self.root.withdraw()
        if not self._tray_notified:
            self._tray_notified = True
            self.tray.notify(APP_NAME, "Running in the background. Click the tray icon to reopen.")

    def show_window(self) -> None:
        self.root.deiconify()
        self.root.state("normal")
        self.root.lift()
        self.root.focus_force()

    def exit_application(self) -> None:
        self._exiting = True
        for job_attr in ("_anim_after_id", "_status_after_id", "_metrics_after_id", "_bg_redraw_job"):
            job = getattr(self, job_attr, None)
            if job is not None:
                try:
                    self.root.after_cancel(job)
                except tk.TclError:
                    pass
                setattr(self, job_attr, None)
        self.shell_runner.stop_all()
        self.process_manager.stop_all()
        self.tray.stop()
        self.root.destroy()

    def run(self) -> None:
        self.root.mainloop()
