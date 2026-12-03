"""Dark theme colors, typography, and ttk styling for HL Bot Online."""

from __future__ import annotations

import tkinter as tk
from tkinter import ttk

COLORS = {
    "bg_root": "#1E1F22",
    "bg_sidebar": "#1A1B1E",
    "bg_card": "#2B2D31",
    "bg_card_alt": "#232428",
    "bg_input": "#313338",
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
}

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
}


def apply_dark_theme(root: tk.Tk) -> ttk.Style:
    """Configure ttk widgets to match the Discord-inspired dark theme."""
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
    """Create a cleanly styled flat button."""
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

    def _on_enter(_):
        if str(btn["state"]) != "disabled":
            btn.configure(bg=hover)

    def _on_leave(_):
        btn.configure(bg=bg)

    btn.bind("<Enter>", _on_enter)
    btn.bind("<Leave>", _on_leave)
    return btn
