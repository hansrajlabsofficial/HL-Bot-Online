"""Application-scoped resource monitor for HL Bot Online and its managed bots."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Dict, Iterable, Optional, Set

from hl_bot_online.config import get_app_data_dir


def _subprocess_flags() -> int:
    return getattr(subprocess, "CREATE_NO_WINDOW", 0)


@dataclass
class SystemMetrics:
    """Snapshot of resource usage strictly for HL Bot Online and its bots."""

    process_count: int = 1
    cpu_percent: float = 0.0
    ram_mb: float = 0.0
    ram_percent: float = 0.0
    ram_total_gb: float = 0.0
    gpu_percent: Optional[float] = 0.0
    gpu_name: str = "App GPU"
    disk_used_mb: float = 0.0
    disk_percent: float = 0.0
    disk_io_kbps: float = 0.0
    net_sockets: int = 0
    net_up_kbps: float = 0.0
    net_down_kbps: float = 0.0


def parse_nvidia_pmon_for_pids(text: str, pids: Set[int]) -> Optional[float]:
    """Parse `nvidia-smi pmon -c 1` output and sum SM% for matching PIDs."""
    if not pids:
        return 0.0
    total = 0.0
    saw_data = False
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        parts = line.split()
        # Format: # gpu pid type sm mem enc dec command
        if len(parts) < 4:
            continue
        saw_data = True
        try:
            pid = int(parts[1])
        except ValueError:
            continue
        if pid in pids:
            sm_str = parts[3]
            if sm_str != "-":
                try:
                    total += float(sm_str)
                except ValueError:
                    pass
    return min(100.0, total) if saw_data else None


def query_app_gpu_usage(pids: Set[int]) -> tuple[str, Optional[float]]:
    """Query GPU utilization strictly for the given process IDs."""
    if not pids:
        return "App GPU", 0.0

    if sys.platform == "win32":
        pid_filters = " -or ".join(f"$_.Name -like '*pid_{pid}_*'" for pid in sorted(pids))
        ps_cmd = (
            f"$g = Get-CimInstance Win32_PerfFormattedData_GPUEngine_GPUEngine -ErrorAction SilentlyContinue | "
            f"Where-Object {{ {pid_filters} }} | "
            f"Measure-Object -Property UtilizationPercentage -Sum; "
            f"if ($g -and $g.Count -gt 0) {{ [math]::Min(100, [math]::Round($g.Sum, 1)) }} else {{ 0 }}"
        )
        try:
            proc = subprocess.run(
                ["powershell", "-NoProfile", "-Command", ps_cmd],
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                text=True,
                timeout=3,
                creationflags=_subprocess_flags(),
            )
            if proc.returncode == 0 and proc.stdout.strip():
                val = float(proc.stdout.strip())
                return "App GPU", max(0.0, min(100.0, val))
        except Exception:  # noqa: BLE001
            pass

    nvidia_smi = shutil.which("nvidia-smi")
    if nvidia_smi:
        try:
            proc = subprocess.run(
                [nvidia_smi, "pmon", "-c", "1"],
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                text=True,
                timeout=2,
                creationflags=_subprocess_flags(),
            )
            if proc.returncode == 0 and proc.stdout:
                val = parse_nvidia_pmon_for_pids(proc.stdout, pids)
                if val is not None:
                    return "NVIDIA App GPU", val
        except Exception:  # noqa: BLE001
            pass

    return "App GPU", 0.0


def compute_dir_size_bytes(directory: Path) -> int:
    """Compute total disk footprint in bytes of a directory tree."""
    if not directory.exists():
        return 0
    total = 0
    try:
        for root, _dirs, files in os.walk(directory):
            for fname in files:
                try:
                    total += (Path(root) / fname).stat().st_size
                except OSError:
                    pass
    except OSError:
        pass
    return total


class SystemResourceMonitor:
    """Samples CPU, RAM, GPU, disk, and network usage strictly for HL Bot Online."""

    def __init__(
        self,
        data_dir: Optional[Path] = None,
        extra_pids_provider: Optional[Callable[[], Iterable[int]]] = None,
    ) -> None:
        self.data_dir = Path(data_dir) if data_dir else get_app_data_dir()
        self._extra_pids_provider = extra_pids_provider
        self._proc_cache: Dict[int, object] = {}
        self._last_sample_time: Optional[float] = None
        self._last_io_by_pid: Dict[int, tuple[int, int, int]] = {}
        self._last_gpu_time: float = 0.0
        self._cached_gpu: tuple[str, Optional[float]] = ("App GPU", 0.0)
        self._last_dir_scan_time: float = 0.0
        self._cached_dir_bytes: int = 0

    def _collect_app_pids(self) -> Set[int]:
        pids: Set[int] = {os.getpid()}
        if self._extra_pids_provider:
            try:
                for pid in self._extra_pids_provider():
                    if pid and pid > 0:
                        pids.add(int(pid))
            except Exception:  # noqa: BLE001
                pass
        try:
            import psutil

            for base_pid in list(pids):
                try:
                    parent = psutil.Process(base_pid)
                    for child in parent.children(recursive=True):
                        pids.add(child.pid)
                except psutil.Error:
                    pass
        except ImportError:
            pass
        return pids

    def sample(self, include_gpu: bool = True) -> SystemMetrics:
        """Collect current resource usage strictly for HL Bot Online + its running bots."""
        metrics = SystemMetrics()
        pids = self._collect_app_pids()
        metrics.process_count = len(pids)
        now = time.monotonic()

        try:
            import psutil

            cpu_count = psutil.cpu_count(logical=True) or 1
            vm = psutil.virtual_memory()
            metrics.ram_total_gb = round(vm.total / (1024 ** 3), 2)

            # Prune exited processes
            for cached_pid in list(self._proc_cache):
                if cached_pid not in pids:
                    self._proc_cache.pop(cached_pid, None)
                    self._last_io_by_pid.pop(cached_pid, None)

            raw_cpu_sum = 0.0
            rss_bytes = 0
            socket_count = 0
            disk_delta_bytes = 0
            net_delta_bytes = 0
            dt = max(now - self._last_sample_time, 0.05) if self._last_sample_time else None

            for pid in pids:
                proc = self._proc_cache.get(pid)
                if proc is None:
                    try:
                        proc = psutil.Process(pid)
                        proc.cpu_percent(interval=None)
                        self._proc_cache[pid] = proc
                    except psutil.Error:
                        continue

                try:
                    raw_cpu_sum += float(proc.cpu_percent(interval=None))
                    rss_bytes += int(proc.memory_info().rss)
                except psutil.Error:
                    continue

                proc_conns = 0
                try:
                    proc_conns = len(proc.net_connections())
                    socket_count += proc_conns
                except psutil.Error:
                    pass

                try:
                    io = proc.io_counters()
                    cur_io = (int(io.read_bytes), int(io.write_bytes), int(getattr(io, "other_bytes", 0)))
                    prev_io = self._last_io_by_pid.get(pid)
                    if prev_io is not None and dt is not None:
                        d_read = max(0, cur_io[0] - prev_io[0])
                        d_write = max(0, cur_io[1] - prev_io[1])
                        d_other = max(0, cur_io[2] - prev_io[2])
                        disk_delta_bytes += d_read + d_write
                        if proc_conns > 0:
                            net_delta_bytes += d_other + d_read + d_write
                    self._last_io_by_pid[pid] = cur_io
                except psutil.Error:
                    pass

            self._last_sample_time = now
            metrics.cpu_percent = round(min(100.0, raw_cpu_sum / cpu_count), 1)
            metrics.ram_mb = round(rss_bytes / (1024 * 1024), 1)
            metrics.ram_percent = round((rss_bytes / vm.total) * 100.0, 2) if vm.total else 0.0
            metrics.net_sockets = socket_count

            if dt is not None:
                metrics.disk_io_kbps = round((disk_delta_bytes / dt) / 1024.0, 1)
                if socket_count > 0:
                    # Estimate active app socket I/O rate cleanly when sockets are open
                    metrics.net_down_kbps = round((net_delta_bytes / dt) / 1024.0, 1)
                    metrics.net_up_kbps = round((disk_delta_bytes / dt) / 4096.0, 1) if net_delta_bytes else 0.0

            # App disk footprint (data_dir size vs drive capacity)
            if now - self._last_dir_scan_time >= 10.0:
                self._cached_dir_bytes = compute_dir_size_bytes(self.data_dir)
                self._last_dir_scan_time = now
            metrics.disk_used_mb = round(self._cached_dir_bytes / (1024 * 1024), 1)
            du = psutil.disk_usage(str(self.data_dir if self.data_dir.exists() else Path.home()))
            metrics.disk_percent = round((self._cached_dir_bytes / du.total) * 100.0, 3) if du.total else 0.0
        except Exception:  # noqa: BLE001
            pass

        if include_gpu:
            if now - self._last_gpu_time >= 3.0:
                self._cached_gpu = query_app_gpu_usage(pids)
                self._last_gpu_time = now
            metrics.gpu_name, metrics.gpu_percent = self._cached_gpu

        return metrics
