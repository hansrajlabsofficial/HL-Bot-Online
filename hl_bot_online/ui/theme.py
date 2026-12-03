"""Theme presets, color interpolation, and animated rounded UI components."""

from __future__ import annotations

import tkinter as tk
from tkinter import ttk
from typing import Callable, Dict, List, Optional, Tuple

BACKGROUND_PRESETS: Dict[str, Dict[str, str]] = {
    "obsidian": {
        "label": "Obsidian Navy",
        "bg_root": "#0E1120",
        "bg_sidebar": "#0A0D18",
        "bg_card": "#15192D",
        "bg_card_alt": "#111526",
        "bg_input": "#1D233D",
        "bg_pill_track": "#111528",
        "bg_pill_active": "#262E4E",
        "bg_console": "#080A14",
        "border": "#2B3459",
        "text_primary": "#F2F4FC",
        "text_secondary": "#A7B0D1",
        "text_muted": "#6D779C",
        "accent": "#5865F2",
        "accent_hover": "#4752C4",
        "success": "#1E824C",
        "success_hover": "#16653B",
        "success_text": "#3FE08D",
        "danger": "#D93848",
        "danger_hover": "#A82633",
        "warning": "#F0B232",
        "info": "#38BDF8",
        "particle": "#36457A",
    },
    "cyber_emerald": {
        "label": "Cyber Emerald",
        "bg_root": "#081214",
        "bg_sidebar": "#060D0F",
        "bg_card": "#0F1E22",
        "bg_card_alt": "#0B1619",
        "bg_input": "#162A30",
        "bg_pill_track": "#0A1518",
        "bg_pill_active": "#1D3840",
        "bg_console": "#050B0D",
        "border": "#244952",
        "text_primary": "#ECFDF5",
        "text_secondary": "#9BC4BE",
        "text_muted": "#5E8A84",
        "accent": "#00C896",
        "accent_hover": "#00A37A",
        "success": "#10B981",
        "success_hover": "#059669",
        "success_text": "#34D399",
        "danger": "#E11D48",
        "danger_hover": "#BE123C",
        "warning": "#F59E0B",
        "info": "#22D3EE",
        "particle": "#1A525C",
    },
    "discord_slate": {
        "label": "Discord Slate",
        "bg_root": "#1E1F22",
        "bg_sidebar": "#1A1B1E",
        "bg_card": "#2B2D31",
        "bg_card_alt": "#232428",
        "bg_input": "#313338",
        "bg_pill_track": "#1E1F24",
        "bg_pill_active": "#3C3F47",
        "bg_console": "#111214",
        "border": "#3F4147",
        "text_primary": "#F2F3F5",
        "text_secondary": "#B5BAC1",
        "text_muted": "#80848E",
        "accent": "#5865F2",
        "accent_hover": "#4752C4",
        "success": "#248046",
        "success_hover": "#1A6334",
        "success_text": "#4CE08A",
        "danger": "#DA373C",
        "danger_hover": "#A1282C",
        "warning": "#F0B232",
        "info": "#00A8FC",
        "particle": "#4E5260",
    },
    "midnight_purple": {
        "label": "Midnight Violet",
        "bg_root": "#120E21",
        "bg_sidebar": "#0D0A19",
        "bg_card": "#1A1530",
        "bg_card_alt": "#151027",
        "bg_input": "#251E42",
        "bg_pill_track": "#120E24",
        "bg_pill_active": "#342A5E",
        "bg_console": "#090712",
        "border": "#423675",
        "text_primary": "#F5F3FF",
        "text_secondary": "#B9B0D9",
        "text_muted": "#7C72A3",
        "accent": "#8B5CF6",
        "accent_hover": "#7C3AED",
        "success": "#1E824C",
        "success_hover": "#16653B",
        "success_text": "#4ADE80",
        "danger": "#E11D48",
        "danger_hover": "#BE123C",
        "warning": "#FBBF24",
        "info": "#60A5FA",
        "particle": "#4C3B82",
    },
}

# Active mutable color palette (starts with Obsidian Navy)
COLORS: Dict[str, str] = dict(BACKGROUND_PRESETS["obsidian"])
ANIMATIONS_ENABLED: bool = True

FONT_FAMILY = "Segoe UI"
MONO_FAMILY = "Consolas"

FONTS = {
    "title": (FONT_FAMILY, 15, "bold"),
    "subtitle": (FONT_FAMILY, 11, "bold"),
    "body": (FONT_FAMILY, 10),
    "body_bold": (FONT_FAMILY, 10, "bold"),
    "small": (FONT_FAMILY, 9),
    "small_bold": (FONT_FAMILY, 9, "bold"),
    "mono": (MONO_FAMILY, 9),
    "mono_input": (MONO_FAMILY, 10),
}


def set_theme(theme_name: str, animations_enabled: Optional[bool] = None) -> str:
    """Update COLORS in place from a preset name and return the resolved preset key."""
    global ANIMATIONS_ENABLED
    key = theme_name if theme_name in BACKGROUND_PRESETS else "obsidian"
    COLORS.clear()
    COLORS.update(BACKGROUND_PRESETS[key])
    if animations_enabled is not None:
        ANIMATIONS_ENABLED = bool(animations_enabled)
    return key


def _hex_to_rgb(hex_color: str) -> Tuple[int, int, int]:
    h = hex_color.lstrip("#")
    if len(h) != 6:
        return (30, 31, 34)
    return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)


def interpolate_hex(c1: str, c2: str, t: float) -> str:
    """Linearly interpolate between two #RRGGBB colors (t in [0.0, 1.0])."""
    t = max(0.0, min(1.0, t))
    r1, g1, b1 = _hex_to_rgb(c1)
    r2, g2, b2 = _hex_to_rgb(c2)
    r = int(r1 + (r2 - r1) * t)
    g = int(g1 + (g2 - g1) * t)
    b = int(b1 + (b2 - b1) * t)
    return f"#{r:02x}{g:02x}{b:02x}"


def draw_rounded_rect(
    canvas: tk.Canvas,
    x1: float,
    y1: float,
    x2: float,
    y2: float,
    radius: float,
    **kwargs,
) -> int:
    """Draw a smooth rounded rectangle polygon on a Tkinter Canvas."""
    r = min(radius, (x2 - x1) / 2.0, (y2 - y1) / 2.0)
    points = [
        x1 + r, y1,
        x2 - r, y1,
        x2, y1,
        x2, y1 + r,
        x2, y2 - r,
        x2, y2,
        x2 - r, y2,
        x1 + r, y2,
        x1, y2,
        x1, y2 - r,
        x1, y1 + r,
        x1, y1,
    ]
    return canvas.create_polygon(points, smooth=True, **kwargs)


def apply_dark_theme(root: tk.Tk) -> ttk.Style:
    """Configure ttk widgets to match the active dark palette."""
    root.configure(bg=COLORS["bg_root"])
    style = ttk.Style(root)
    try:
        style.theme_use("clam")
    except tk.TclError:
        pass

    style.configure(".", background=COLORS["bg_card"], foreground=COLORS["text_primary"], font=FONTS["body"])
    style.configure("TFrame", background=COLORS["bg_card"])
    style.configure("Root.TFrame", background=COLORS["bg_root"])
    style.configure("Sidebar.TFrame", background=COLORS["bg_sidebar"])
    style.configure("TLabel", background=COLORS["bg_card"], foreground=COLORS["text_primary"])
    style.configure("Muted.TLabel", background=COLORS["bg_card"], foreground=COLORS["text_secondary"], font=FONTS["small"])

    style.configure(
        "TNotebook",
        background=COLORS["bg_root"],
        borderwidth=0,
        tabmargins=[0, 0, 0, 0],
    )
    style.configure(
        "TNotebook.Tab",
        background=COLORS["bg_card_alt"],
        foreground=COLORS["text_secondary"],
        padding=[14, 8],
        borderwidth=0,
        font=FONTS["body_bold"],
    )
    style.map(
        "TNotebook.Tab",
        background=[("selected", COLORS["bg_card"]), ("active", COLORS["bg_input"])],
        foreground=[("selected", COLORS["text_primary"])],
    )

    style.configure(
        "TCombobox",
        fieldbackground=COLORS["bg_input"],
        background=COLORS["bg_input"],
        foreground=COLORS["text_primary"],
        arrowcolor=COLORS["text_primary"],
        borderwidth=1,
    )
    style.map(
        "TCombobox",
        fieldbackground=[("readonly", COLORS["bg_input"])],
        selectbackground=[("readonly", COLORS["accent"])],
        selectforeground=[("readonly", COLORS["text_primary"])],
    )

    style.configure(
        "Vertical.TScrollbar",
        background=COLORS["bg_input"],
        troughcolor=COLORS["bg_console"],
        borderwidth=0,
        arrowcolor=COLORS["text_secondary"],
    )
    return style


def make_button(
    parent: tk.Misc,
    text: str,
    command,
    kind: str = "secondary",
    width: int | None = None,
) -> tk.Button:
    """Create a cleanly styled flat button with smooth animated hover fade."""
    if kind == "primary":
        bg, hover = COLORS["accent"], COLORS["accent_hover"]
    elif kind == "success":
        bg, hover = COLORS["success"], COLORS["success_hover"]
    elif kind == "danger":
        bg, hover = COLORS["danger"], COLORS["danger_hover"]
    else:
        bg, hover = COLORS["bg_input"], COLORS["border"]

    btn = tk.Button(
        parent,
        text=text,
        command=command,
        bg=bg,
        fg=COLORS["text_primary"],
        activebackground=hover,
        activeforeground=COLORS["text_primary"],
        disabledforeground=COLORS["text_muted"],
        relief="flat",
        bd=0,
        padx=12,
        pady=6,
        cursor="hand2",
        font=FONTS["small_bold"],
    )
    if width is not None:
        btn.configure(width=width)

    anim_state = {"after_id": None, "step": 0}

    def _animate_to(target_hover: bool) -> None:
        if anim_state["after_id"] is not None:
            try:
                btn.after_cancel(anim_state["after_id"])
            except tk.TclError:
                pass
            anim_state["after_id"] = None

        if not ANIMATIONS_ENABLED:
            btn.configure(bg=hover if target_hover else bg)
            return

        steps = 6

        def _tick(step: int) -> None:
            if not btn.winfo_exists():
                return
            t = step / steps
            color = interpolate_hex(bg, hover, t if target_hover else 1.0 - t)
            btn.configure(bg=color)
            if step < steps:
                anim_state["after_id"] = btn.after(18, lambda: _tick(step + 1))
            else:
                anim_state["after_id"] = None

        _tick(1)

    def _on_enter(_):
        if str(btn["state"]) != "disabled":
            _animate_to(True)

    def _on_leave(_):
        _animate_to(False)

    btn.bind("<Enter>", _on_enter)
    btn.bind("<Leave>", _on_leave)
    return btn


class PillTabBar(tk.Frame):
    """Rounded pill tab selector styled with smooth active-pill indicator."""

    def __init__(
        self,
        parent: tk.Misc,
        tabs: List[Tuple[str, str]],
        initial_tab: str,
        on_select: Callable[[str], None],
    ) -> None:
        super().__init__(parent, bg=COLORS["bg_root"])
        self.tabs = tabs
        self.active_tab = initial_tab
        self.on_select = on_select
        self._tab_rects: Dict[str, Tuple[int, int]] = {}
        self._hover_tab: Optional[str] = None
        self._indicator_x: float = 0.0
        self._indicator_w: float = 0.0
        self._anim_id: Optional[str] = None

        self._compute_geometry()
        track_w = max((r[1] for r in self._tab_rects.values()), default=400) + 8

        self.canvas = tk.Canvas(
            self,
            width=track_w,
            height=42,
            bg=COLORS["bg_root"],
            highlightthickness=0,
            bd=0,
            cursor="hand2",
        )
        self.canvas.pack(anchor="w")
        self.canvas.bind("<Configure>", lambda _e: self._redraw(animate=False))
        self.canvas.bind("<Button-1>", self._on_click)
        self.canvas.bind("<Motion>", self._on_motion)
        self.canvas.bind("<Leave>", self._on_leave)

    def select(self, tab_id: str, notify: bool = True) -> None:
        if tab_id == self.active_tab:
            return
        self.active_tab = tab_id
        self._redraw(animate=ANIMATIONS_ENABLED)
        if notify:
            self.on_select(tab_id)

    def _compute_geometry(self) -> None:
        x = 6
        self._tab_rects.clear()
        for tab_id, label in self.tabs:
            w = max(92, len(label) * 8 + 28)
            self._tab_rects[tab_id] = (x, x + w)
            x += w + 6

    def _redraw(self, animate: bool = False) -> None:
        if not self.canvas.winfo_exists():
            return
        self._compute_geometry()
        target_x1, target_x2 = self._tab_rects.get(self.active_tab, (6, 100))
        target_w = float(target_x2 - target_x1)

        if not animate or self._indicator_w <= 0:
            self._indicator_x = float(target_x1)
            self._indicator_w = target_w
            self._paint_frame()
            return

        if self._anim_id is not None:
            try:
                self.canvas.after_cancel(self._anim_id)
            except tk.TclError:
                pass
            self._anim_id = None

        start_x = self._indicator_x
        start_w = self._indicator_w
        steps = 8

        def _step(i: int) -> None:
            if not self.canvas.winfo_exists():
                return
            t = i / steps
            # Ease-out cubic
            eased = 1.0 - (1.0 - t) ** 3
            self._indicator_x = start_x + (target_x1 - start_x) * eased
            self._indicator_w = start_w + (target_w - start_w) * eased
            self._paint_frame()
            if i < steps:
                self._anim_id = self.canvas.after(16, lambda: _step(i + 1))
            else:
                self._anim_id = None

        _step(1)

    def _paint_frame(self) -> None:
        c = self.canvas
        c.delete("all")
        total_w = max(c.winfo_width(), 420)
        last_x2 = max((r[1] for r in self._tab_rects.values()), default=total_w) + 6
        track_w = min(total_w - 2, last_x2)

        # Outer dark pill track
        draw_rounded_rect(
            c,
            1,
            2,
            track_w,
            40,
            radius=12,
            fill=COLORS["bg_pill_track"],
            outline=COLORS["border"],
            width=1,
        )

        # Hover highlight
        if self._hover_tab and self._hover_tab != self.active_tab and self._hover_tab in self._tab_rects:
            hx1, hx2 = self._tab_rects[self._hover_tab]
            draw_rounded_rect(
                c,
                hx1,
                6,
                hx2,
                36,
                radius=9,
                fill=COLORS["bg_card"],
                outline="",
            )

        # Active pill indicator
        draw_rounded_rect(
            c,
            self._indicator_x,
            6,
            self._indicator_x + self._indicator_w,
            36,
            radius=9,
            fill=COLORS["bg_pill_active"],
            outline=COLORS["border"],
            width=1,
        )

        # Tab labels
        for tab_id, label in self.tabs:
            x1, x2 = self._tab_rects[tab_id]
            cx = (x1 + x2) / 2.0
            fg = COLORS["text_primary"] if tab_id == self.active_tab else COLORS["text_secondary"]
            font = FONTS["small_bold"] if tab_id == self.active_tab else FONTS["small"]
            c.create_text(cx, 21, text=label, fill=fg, font=font)

    def _hit_test(self, x: int) -> Optional[str]:
        for tab_id, (x1, x2) in self._tab_rects.items():
            if x1 <= x <= x2:
                return tab_id
        return None

    def _on_click(self, event: tk.Event) -> None:
        hit = self._hit_test(event.x)
        if hit:
            self.select(hit, notify=True)

    def _on_motion(self, event: tk.Event) -> None:
        hit = self._hit_test(event.x)
        if hit != self._hover_tab:
            self._hover_tab = hit
            self._paint_frame()

    def _on_leave(self, _event: tk.Event) -> None:
        if self._hover_tab is not None:
            self._hover_tab = None
            self._paint_frame()


class RoundedCommandBar(tk.Frame):
    """Rounded obsidian command input bar with placeholder and history navigation."""

    def __init__(
        self,
        parent: tk.Misc,
        placeholder: str,
        on_submit: Callable[[str], None],
    ) -> None:
        super().__init__(parent, bg=COLORS["bg_card"])
        self.placeholder = placeholder
        self.on_submit = on_submit
        self.history: List[str] = []
        self.history_idx: int = -1
        self._focused = False
        self._showing_placeholder = True

        self.canvas = tk.Canvas(
            self,
            height=42,
            bg=COLORS["bg_card"],
            highlightthickness=0,
            bd=0,
        )
        self.canvas.pack(fill="x", expand=True)

        self.entry_var = tk.StringVar()
        self.entry = tk.Entry(
            self.canvas,
            textvariable=self.entry_var,
            bg=COLORS["bg_console"],
            fg=COLORS["text_muted"],
            insertbackground=COLORS["text_primary"],
            relief="flat",
            bd=0,
            font=FONTS["mono_input"],
        )
        self.entry.insert(0, self.placeholder)

        self._entry_window = self.canvas.create_window(16, 21, window=self.entry, anchor="w")

        self.canvas.bind("<Configure>", self._redraw)
        self.entry.bind("<FocusIn>", self._on_focus_in)
        self.entry.bind("<FocusOut>", self._on_focus_out)
        self.entry.bind("<Return>", self._on_enter)
        self.entry.bind("<Up>", self._on_history_up)
        self.entry.bind("<Down>", self._on_history_down)

    def _redraw(self, _event=None) -> None:
        w = max(self.canvas.winfo_width(), 200)
        h = 42
        self.canvas.delete("border_bg")
        outline = COLORS["accent"] if self._focused else COLORS["border"]
        draw_rounded_rect(
            self.canvas,
            1,
            2,
            w - 2,
            h - 2,
            radius=10,
            fill=COLORS["bg_console"],
            outline=outline,
            width=1,
            tags="border_bg",
        )
        self.canvas.tag_lower("border_bg")
        self.canvas.coords(self._entry_window, 14, h // 2)
        self.canvas.itemconfigure(self._entry_window, width=max(w - 28, 120))

    def _on_focus_in(self, _event) -> None:
        self._focused = True
        if self._showing_placeholder:
            self._showing_placeholder = False
            self.entry.delete(0, "end")
            self.entry.configure(fg=COLORS["text_primary"])
        self._redraw()

    def _on_focus_out(self, _event) -> None:
        self._focused = False
        if not self.entry.get():
            self._showing_placeholder = True
            self.entry.insert(0, self.placeholder)
            self.entry.configure(fg=COLORS["text_muted"])
        self._redraw()

    def _on_enter(self, _event) -> None:
        if self._showing_placeholder:
            return
        cmd = self.entry.get().strip()
        if not cmd:
            return
        if not self.history or self.history[-1] != cmd:
            self.history.append(cmd)
        self.history_idx = len(self.history)
        self.entry.delete(0, "end")
        self.on_submit(cmd)

    def _on_history_up(self, _event) -> str:
        if not self.history:
            return "break"
        if self._showing_placeholder:
            self._on_focus_in(None)
        self.history_idx = max(0, self.history_idx - 1) if self.history_idx >= 0 else len(self.history) - 1
        self.entry.delete(0, "end")
        self.entry.insert(0, self.history[self.history_idx])
        return "break"

    def _on_history_down(self, _event) -> str:
        if not self.history:
            return "break"
        self.history_idx = min(len(self.history), self.history_idx + 1)
        self.entry.delete(0, "end")
        if self.history_idx < len(self.history):
            self.entry.insert(0, self.history[self.history_idx])
        return "break"
