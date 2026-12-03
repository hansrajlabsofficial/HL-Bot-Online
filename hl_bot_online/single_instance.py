"""Single-instance application guard with existing-window activation."""

from __future__ import annotations

import hashlib
import socket
import sys
import threading
from pathlib import Path
from typing import Callable, Optional

from hl_bot_online.config import get_app_data_dir

ERROR_ALREADY_EXISTS = 183


class SingleInstanceGuard:
    """Prevents multiple HL Bot Online instances from running simultaneously."""

    def __init__(
        self,
        data_dir: Optional[Path] = None,
        on_activate: Optional[Callable[[], None]] = None,
    ) -> None:
        self.data_dir = Path(data_dir) if data_dir else get_app_data_dir()
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.port_file = self.data_dir / "instance.port"
        self._on_activate = on_activate
        self._pending_activate = False
        self._mutex_handle: Optional[int] = None
        self._server_sock: Optional[socket.socket] = None
        self._running = False

        key_hash = hashlib.sha1(str(self.data_dir.resolve()).lower().encode("utf-8")).hexdigest()[:12]
        self._mutex_name = f"Local\\HL_Bot_Online_Lock_{key_hash}"

    def set_activate_callback(self, callback: Callable[[], None]) -> None:
        """Attach callback invoked when a second launch requests showing the window."""
        self._on_activate = callback
        if self._pending_activate:
            self._pending_activate = False
            callback()

    def try_acquire(self, notify_existing: bool = True) -> bool:
        """Acquire the single-instance lock. Returns False if already running."""
        if sys.platform == "win32":
            import ctypes

            kernel32 = ctypes.windll.kernel32
            kernel32.SetLastError(0)
            handle = kernel32.CreateMutexW(None, False, self._mutex_name)
            last_err = kernel32.GetLastError()
            if not handle:
                return True  # Failsafe: allow launch if OS refused mutex creation
            if last_err == ERROR_ALREADY_EXISTS:
                kernel32.CloseHandle(handle)
                if notify_existing:
                    self._notify_running_instance()
                return False
            self._mutex_handle = handle

        self._start_activation_listener()
        return True

    def _start_activation_listener(self) -> None:
        try:
            srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            srv.bind(("127.0.0.1", 0))
            srv.listen(4)
            srv.settimeout(0.5)
            port = srv.getsockname()[1]
            self.port_file.write_text(str(port), encoding="utf-8")
            self._server_sock = srv
            self._running = True
            threading.Thread(
                target=self._listen_loop,
                daemon=True,
                name="SingleInstanceListener",
            ).start()
        except OSError:
            self._server_sock = None

    def _listen_loop(self) -> None:
        while self._running and self._server_sock is not None:
            try:
                conn, _addr = self._server_sock.accept()
            except socket.timeout:
                continue
            except OSError:
                break
            with conn:
                try:
                    data = conn.recv(64).decode("utf-8", errors="replace").strip()
                except OSError:
                    data = ""
                if data == "SHOW":
                    if self._on_activate is not None:
                        self._on_activate()
                    else:
                        self._pending_activate = True

    def _notify_running_instance(self) -> bool:
        try:
            if not self.port_file.exists():
                return False
            port = int(self.port_file.read_text(encoding="utf-8").strip())
            with socket.create_connection(("127.0.0.1", port), timeout=1.5) as sock:
                sock.sendall(b"SHOW\n")
            return True
        except (OSError, ValueError):
            return False

    def release(self) -> None:
        """Stop activation listener and release OS single-instance lock."""
        self._running = False
        if self._server_sock is not None:
            try:
                self._server_sock.close()
            except OSError:
                pass
            self._server_sock = None

        try:
            self.port_file.unlink(missing_ok=True)
        except OSError:
            pass

        if sys.platform == "win32" and self._mutex_handle is not None:
            try:
                import ctypes

                ctypes.windll.kernel32.CloseHandle(self._mutex_handle)
            except Exception:  # noqa: BLE001
                pass
            self._mutex_handle = None
