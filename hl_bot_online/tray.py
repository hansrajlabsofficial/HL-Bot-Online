"""System tray icon manager with pystray + pure-Win32 ctypes fallback."""

from __future__ import annotations

import os
import struct
import sys
import tempfile
import threading
from pathlib import Path
from typing import Callable, Optional

from hl_bot_online import APP_NAME


def _generate_ico_bytes(size: int = 32) -> bytes:
    """Generate a crisp 32x32 RGBA Windows .ico in pure Python (Discord blurple badge + HL monogram)."""
    width = size
    height = size
    pixels = bytearray(width * height * 4)  # BGRA bottom-up for ICO BMP

    cx = (width - 1) / 2.0
    cy = (height - 1) / 2.0
    radius = width * 0.45

    for y in range(height):
        # BMP rows are stored bottom-up
        src_y = height - 1 - y
        for x in range(width):
            dx = x - cx
            dy = src_y - cy
            dist = (dx * dx + dy * dy) ** 0.5
            idx = (y * width + x) * 4

            if dist > radius:
                # Transparent outside circle
                pixels[idx : idx + 4] = b"\x00\x00\x00\x00"
                continue

            # Discord-inspired blurple circle (#5865F2 -> BGR: 242, 101, 88)
            b, g, r, a = 242, 101, 88, 255

            # Draw white 'H' and 'L' style bars inside
            nx = x / width
            ny = src_y / height
            is_white = False
            # 'H' on left
            if 0.22 <= nx <= 0.30 and 0.28 <= ny <= 0.72:
                is_white = True
            elif 0.42 <= nx <= 0.50 and 0.28 <= ny <= 0.72:
                is_white = True
            elif 0.22 <= nx <= 0.50 and 0.46 <= ny <= 0.54:
                is_white = True
            # 'L' on right
            elif 0.58 <= nx <= 0.66 and 0.28 <= ny <= 0.72:
                is_white = True
            elif 0.58 <= nx <= 0.80 and 0.64 <= ny <= 0.72:
                is_white = True

            if is_white:
                b, g, r, a = 255, 255, 255, 255

            pixels[idx : idx + 4] = bytes((b, g, r, a))

    # AND mask (1 bit per pixel, padded to 4-byte boundary per row)
    row_bytes = ((width + 31) // 32) * 4
    and_mask = b"\x00" * (row_bytes * height)

    # BITMAPINFOHEADER (40 bytes) — height is doubled for XOR + AND masks
    bmp_header = struct.pack(
        "<IIIHHIIIIII",
        40,
        width,
        height * 2,
        1,
        32,
        0,
        len(pixels) + len(and_mask),
        0,
        0,
        0,
        0,
    )
    image_data = bmp_header + bytes(pixels) + and_mask

    # ICONDIR (6 bytes) + ICONDIRENTRY (16 bytes)
    icon_dir = struct.pack("<HHH", 0, 1, 1)
    icon_entry = struct.pack(
        "<BBBBHHII",
        width if width < 256 else 0,
        height if height < 256 else 0,
        0,
        0,
        1,
        32,
        len(image_data),
        6 + 16,
    )
    return icon_dir + icon_entry + image_data


def get_bundled_asset_path(filename: str) -> Optional[Path]:
    """Locate a bundled asset in either PyInstaller _MEIPASS or the package assets folder."""
    meipass = getattr(sys, "_MEIPASS", None)
    candidates = []
    if meipass:
        candidates.append(Path(meipass) / "hl_bot_online" / "assets" / filename)
        candidates.append(Path(meipass) / "assets" / filename)
    candidates.append(Path(__file__).resolve().parent / "assets" / filename)
    for candidate in candidates:
        if candidate.exists():
            return candidate
    return None


def ensure_app_png_file() -> Optional[Path]:
    """Return path to the bundled PNG application icon if available."""
    return get_bundled_asset_path("app_icon.png")


def ensure_app_icon_file(target_dir: Optional[Path] = None) -> Path:
    """Return the bundled .ico application icon, or generate a fallback .ico if missing."""
    bundled = get_bundled_asset_path("app_icon.ico")
    if bundled is not None:
        return bundled
    base = Path(target_dir) if target_dir else Path(tempfile.gettempdir()) / "HL-Bot-Online"
    base.mkdir(parents=True, exist_ok=True)
    ico_path = base / "hl_bot_online.ico"
    if not ico_path.exists():
        ico_path.write_bytes(_generate_ico_bytes(32))
    return ico_path


class TrayIconController:
    """Manages the background system tray icon using pystray or Win32 ctypes."""

    def __init__(
        self,
        on_open: Callable[[], None],
        on_toggle_bot: Callable[[], None],
        on_restart_bot: Callable[[], None],
        on_check_updates: Callable[[], None],
        on_exit: Callable[[], None],
        get_bot_running: Callable[[], bool],
        icon_dir: Optional[Path] = None,
    ) -> None:
        self.on_open = on_open
        self.on_toggle_bot = on_toggle_bot
        self.on_restart_bot = on_restart_bot
        self.on_check_updates = on_check_updates
        self.on_exit = on_exit
        self.get_bot_running = get_bot_running
        self.icon_path = ensure_app_icon_file(icon_dir)

        self._thread: Optional[threading.Thread] = None
        self._pystray_icon = None
        self._win32_hwnd: Optional[int] = None
        self._running = False

    def start(self) -> None:
        if self._running:
            return
        self._running = True
        if self._try_start_pystray():
            return
        if sys.platform == "win32":
            self._thread = threading.Thread(
                target=self._run_win32_tray,
                daemon=True,
                name="Win32TrayThread",
            )
            self._thread.start()

    def _try_start_pystray(self) -> bool:
        try:
            import pystray
            from PIL import Image
        except ImportError:
            return False

        try:
            with Image.open(self.icon_path) as raw_img:
                image = raw_img.copy()
            menu = pystray.Menu(
                pystray.MenuItem("Open Dashboard", lambda *_: self.on_open(), default=True),
                pystray.MenuItem(
                    lambda item: "Stop Active Bot" if self.get_bot_running() else "Start Active Bot",
                    lambda *_: self.on_toggle_bot(),
                ),
                pystray.MenuItem("Restart Active Bot", lambda *_: self.on_restart_bot()),
                pystray.Menu.SEPARATOR,
                pystray.MenuItem("Check for Updates", lambda *_: self.on_check_updates()),
                pystray.MenuItem("Exit HL Bot Online", lambda *_: self.on_exit()),
            )
            self._pystray_icon = pystray.Icon(APP_NAME, image, APP_NAME, menu)
            self._thread = threading.Thread(
                target=self._pystray_icon.run,
                daemon=True,
                name="PystrayThread",
            )
            self._thread.start()
            return True
        except Exception:  # noqa: BLE001
            self._pystray_icon = None
            return False

    def _run_win32_tray(self) -> None:
        """Pure Win32 Shell_NotifyIconW fallback when pystray is not installed."""
        import ctypes
        from ctypes import wintypes

        user32 = ctypes.windll.user32
        shell32 = ctypes.windll.shell32
        kernel32 = ctypes.windll.kernel32

        WM_DESTROY = 0x0002
        WM_COMMAND = 0x0111
        WM_USER = 0x0400
        WM_TRAYICON = WM_USER + 20
        WM_LBUTTONUP = 0x0202
        WM_LBUTTONDBLCLK = 0x0203
        WM_RBUTTONUP = 0x0205

        NIM_ADD = 0x00000000
        NIM_MODIFY = 0x00000001
        NIM_DELETE = 0x00000002
        NIF_MESSAGE = 0x00000001
        NIF_ICON = 0x00000002
        NIF_TIP = 0x00000004
        NIF_INFO = 0x00000010

        IMAGE_ICON = 1
        LR_LOADFROMFILE = 0x0010
        LR_DEFAULTSIZE = 0x0040
        TPM_LEFTALIGN = 0x0000
        TPM_BOTTOMALIGN = 0x0020
        TPM_RIGHTBUTTON = 0x0002
        MF_STRING = 0x0000
        MF_SEPARATOR = 0x0800

        ID_OPEN = 1001
        ID_TOGGLE = 1002
        ID_RESTART = 1003
        ID_UPDATES = 1004
        ID_EXIT = 1005

        WNDPROC = ctypes.WINFUNCTYPE(
            ctypes.c_ssize_t,
            wintypes.HWND,
            wintypes.UINT,
            wintypes.WPARAM,
            wintypes.LPARAM,
        )

        class WNDCLASSEXW(ctypes.Structure):
            _fields_ = [
                ("cbSize", wintypes.UINT),
                ("style", wintypes.UINT),
                ("lpfnWndProc", WNDPROC),
                ("cbClsExtra", ctypes.c_int),
                ("cbWndExtra", ctypes.c_int),
                ("hInstance", wintypes.HINSTANCE),
                ("hIcon", wintypes.HICON),
                ("hCursor", wintypes.HANDLE),
                ("hbrBackground", wintypes.HBRUSH),
                ("lpszMenuName", wintypes.LPCWSTR),
                ("lpszClassName", wintypes.LPCWSTR),
                ("hIconSm", wintypes.HICON),
            ]

        class NOTIFYICONDATAW(ctypes.Structure):
            _fields_ = [
                ("cbSize", wintypes.DWORD),
                ("hWnd", wintypes.HWND),
                ("uID", wintypes.UINT),
                ("uFlags", wintypes.UINT),
                ("uCallbackMessage", wintypes.UINT),
                ("hIcon", wintypes.HICON),
                ("szTip", wintypes.WCHAR * 128),
                ("dwState", wintypes.DWORD),
                ("dwStateMask", wintypes.DWORD),
                ("szInfo", wintypes.WCHAR * 256),
                ("uVersion", wintypes.UINT),
                ("szInfoTitle", wintypes.WCHAR * 64),
                ("dwInfoFlags", wintypes.DWORD),
            ]

        class POINT(ctypes.Structure):
            _fields_ = [("x", wintypes.LONG), ("y", wintypes.LONG)]

        user32.DefWindowProcW.argtypes = [
            wintypes.HWND,
            wintypes.UINT,
            wintypes.WPARAM,
            wintypes.LPARAM,
        ]
        user32.DefWindowProcW.restype = ctypes.c_ssize_t

        controller = self

        def wnd_proc(hwnd, msg, wparam, lparam):
            if msg == WM_TRAYICON:
                event = lparam & 0xFFFF
                if event in (WM_LBUTTONUP, WM_LBUTTONDBLCLK):
                    controller.on_open()
                elif event == WM_RBUTTONUP:
                    menu = user32.CreatePopupMenu()
                    toggle_label = "Stop Active Bot" if controller.get_bot_running() else "Start Active Bot"
                    user32.AppendMenuW(menu, MF_STRING, ID_OPEN, "Open Dashboard")
                    user32.AppendMenuW(menu, MF_STRING, ID_TOGGLE, toggle_label)
                    user32.AppendMenuW(menu, MF_STRING, ID_RESTART, "Restart Active Bot")
                    user32.AppendMenuW(menu, MF_SEPARATOR, 0, None)
                    user32.AppendMenuW(menu, MF_STRING, ID_UPDATES, "Check for Updates")
                    user32.AppendMenuW(menu, MF_STRING, ID_EXIT, "Exit HL Bot Online")

                    pt = POINT()
                    user32.GetCursorPos(ctypes.byref(pt))
                    user32.SetForegroundWindow(hwnd)
                    user32.TrackPopupMenu(
                        menu,
                        TPM_LEFTALIGN | TPM_BOTTOMALIGN | TPM_RIGHTBUTTON,
                        pt.x,
                        pt.y,
                        0,
                        hwnd,
                        None,
                    )
                    user32.DestroyMenu(menu)
                return 0
            if msg == WM_COMMAND:
                cmd_id = wparam & 0xFFFF
                if cmd_id == ID_OPEN:
                    controller.on_open()
                elif cmd_id == ID_TOGGLE:
                    controller.on_toggle_bot()
                elif cmd_id == ID_RESTART:
                    controller.on_restart_bot()
                elif cmd_id == ID_UPDATES:
                    controller.on_check_updates()
                elif cmd_id == ID_EXIT:
                    controller.on_exit()
                return 0
            if msg == WM_DESTROY:
                user32.PostQuitMessage(0)
                return 0
            return user32.DefWindowProcW(hwnd, msg, wparam, lparam)

        wnd_proc_ref = WNDPROC(wnd_proc)
        h_instance = kernel32.GetModuleHandleW(None)
        class_name = f"HLBotOnlineTray_{os.getpid()}"

        wc = WNDCLASSEXW()
        wc.cbSize = ctypes.sizeof(WNDCLASSEXW)
        wc.lpfnWndProc = wnd_proc_ref
        wc.hInstance = h_instance
        wc.lpszClassName = class_name
        user32.RegisterClassExW(ctypes.byref(wc))

        hwnd = user32.CreateWindowExW(
            0, class_name, APP_NAME, 0, 0, 0, 0, 0, None, None, h_instance, None
        )
        self._win32_hwnd = hwnd

        h_icon = user32.LoadImageW(
            None, str(self.icon_path), IMAGE_ICON, 0, 0, LR_LOADFROMFILE | LR_DEFAULTSIZE
        )

        nid = NOTIFYICONDATAW()
        nid.cbSize = ctypes.sizeof(NOTIFYICONDATAW)
        nid.hWnd = hwnd
        nid.uID = 1
        nid.uFlags = NIF_MESSAGE | NIF_ICON | NIF_TIP
        nid.uCallbackMessage = WM_TRAYICON
        nid.hIcon = h_icon
        nid.szTip = APP_NAME
        shell32.Shell_NotifyIconW(NIM_ADD, ctypes.byref(nid))

        self._nid = nid
        self._shell32 = shell32
        self._ctypes = ctypes

        msg = wintypes.MSG()
        while self._running and user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            user32.TranslateMessage(ctypes.byref(msg))
            user32.DispatchMessageW(ctypes.byref(msg))

        shell32.Shell_NotifyIconW(NIM_DELETE, ctypes.byref(nid))
        if h_icon:
            user32.DestroyIcon(h_icon)

    def notify(self, title: str, message: str) -> None:
        """Show a tray balloon/notification if supported."""
        if self._pystray_icon is not None:
            try:
                self._pystray_icon.notify(message, title)
            except Exception:  # noqa: BLE001
                pass
            return

        if sys.platform == "win32" and hasattr(self, "_nid"):
            try:
                nid = self._nid
                nid.uFlags = 0x00000010  # NIF_INFO
                nid.szInfoTitle = title[:63]
                nid.szInfo = message[:255]
                nid.dwInfoFlags = 0x00000001  # NIIF_INFO
                self._shell32.Shell_NotifyIconW(0x00000001, self._ctypes.byref(nid))
            except Exception:  # noqa: BLE001
                pass

    def stop(self) -> None:
        self._running = False
        if self._pystray_icon is not None:
            try:
                self._pystray_icon.stop()
            except Exception:  # noqa: BLE001
                pass
            self._pystray_icon = None
        if sys.platform == "win32" and self._win32_hwnd:
            try:
                import ctypes

                ctypes.windll.user32.PostMessageW(self._win32_hwnd, 0x0010, 0, 0)  # WM_CLOSE
            except Exception:  # noqa: BLE001
                pass
            self._win32_hwnd = None
