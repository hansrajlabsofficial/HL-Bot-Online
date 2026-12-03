"""Local system resource monitor for CPU, RAM, GPU, disk, and network usage."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import time
from dataclasses import dataclass
from typing import Optional


def _subprocess_flags() -> int:
    return getattr(subprocess, "CREATE_NO_WINDOW", 0)


@dataclass
class SystemMetrics:
    """Snapshot of local host resource usage."""

    cpu_percent: float = 0.0
    ram_percent: float = 0.0
    ram_used_gb: float = 0.0
    ram_total_gb: float = 0.0
    gpu_percent: Optional[float] = None
    gpu_name: str = "Unavailable"
    disk_percent: float = 0.0
    disk_used_gb: float = 0.0
    disk_total_gb: float = 0.0
    net_up_kbps: float = 0.0
    net_down_kbps: float = 0.0


def parse_nvidia_smi_output(text: str) -> tuple[str, Optional[float]]:
    """Parse 'name, utilization' CSV output from nvidia-smi."""
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line or "," not in line:
            continue
        name_part, util_part = line.rsplit(",", 1)
        try:
            util = float(util_part.strip().rstrip("%"))
            return name_part.strip() or "NVIDIA GPU", max(0.0, min(100.0, util))
        except ValueError:
            continue
    return "Unavailable", None


def query_gpu_usage() -> tuple[str, Optional[float]]:
    """Query local GPU utilization using nvidia-smi when available."""
    nvidia_smi = shutil.which("nvidia-smi")
    if nvidia_smi:
        try:
            proc = subprocess.run(
                [
                    nvidia_smi,
                    "--query-gpu=name,utilization.gpu",
                    "--format=csv,noheader,nounits",
                ],
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                text=True,
                timeout=2,
                creationflags=_subprocess_flags(),
            )
            if proc.returncode == 0 and proc.stdout:
                name, util = parse_nvidia_smi_output(proc.stdout)
                if util is not None:
                    return name, util
        except Exception:  # noqa: BLE001
            pass

    if sys.platform == "win32":
        # Lightweight Windows GPU engine utilization fallback via PowerShell CIM
        ps_cmd = (
            "$g = Get-CimInstance Win32_PerfFormattedData_GPUEngine_GPUEngine -ErrorAction SilentlyContinue | "
            "Where-Object { $_.Name -like '*engtype_3D*' } | "
            "Measure-Object -Property UtilizationPercentage -Sum; "
            "if ($g -and $g.Count -gt 0) { [math]::Min(100, [math]::Round($g.Sum, 1)) }"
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
                return "Windows GPU", max(0.0, min(100.0, val))
        except Exception:  # noqa: BLE001
            pass

    return "Unavailable", None


class SystemResourceMonitor:
    """Samples local CPU, RAM, GPU, disk, and network bandwidth deltas."""

    def __init__(self, disk_path: Optional[str] = None) -> None:
        self.disk_path = disk_path or (os.environ.get("SystemDrive", "C:") + "\\" if sys.platform == "win32" else "/")
        self._last_net_time: Optional[float] = None
        self._last_bytes_sent: Optional[int] = None
        self._last_bytes_recv: Optional[int] = None
        self._last_gpu_time: float = 0.0
        self._cached_gpu: tuple[str, Optional[float]] = ("Unavailable", None)

        try:
            import psutil

            psutil.cpu_percent(interval=None)
            net = psutil.net_io_counters()
            if net is not None:
                self._last_net_time = time.monotonic()
                self._last_bytes_sent = net.bytes_sent
                self._last_bytes_recv = net.bytes_recv
        except Exception:  # noqa: BLE001
            pass

    def sample(self, include_gpu: bool = True) -> SystemMetrics:
        """Collect a current snapshot of local system metrics."""
        metrics = SystemMetrics()
        try:
            import psutil

            metrics.cpu_percent = float(psutil.cpu_percent(interval=None))

            vm = psutil.virtual_memory()
            gb = 1024 ** 3
            metrics.ram_percent = float(vm.percent)
            metrics.ram_used_gb = round(vm.used / gb, 2)
            metrics.ram_total_gb = round(vm.total / gb, 2)

            du = psutil.disk_usage(self.disk_path)
            metrics.disk_percent = float(du.percent)
            metrics.disk_used_gb = round(du.used / gb, 1)
            metrics.disk_total_gb = round(du.total / gb, 1)

            now = time.monotonic()
            net = psutil.net_io_counters()
            if net is not None:
                if (
                    self._last_net_time is not None
                    and self._last_bytes_sent is not None
                    and self._last_bytes_recv is not None
                ):
                    dt = max(now - self._last_net_time, 0.05)
                    up_bps = max(0, net.bytes_sent - self._last_bytes_sent) / dt
                    down_bps = max(0, net.bytes_recv - self._last_bytes_recv) / dt
                    metrics.net_up_kbps = round(up_bps / 1024.0, 1)
                    metrics.net_down_kbps = round(down_bps / 1024.0, 1)
                self._last_net_time = now
                self._last_bytes_sent = net.bytes_sent
                self._last_bytes_recv = net.bytes_recv
        except Exception:  # noqa: BLE001
            pass

        if include_gpu:
            now = time.monotonic()
            if now - self._last_gpu_time >= 3.0:
                self._cached_gpu = query_gpu_usage()
                self._last_gpu_time = now
            metrics.gpu_name, metrics.gpu_percent = self._cached_gpu

        return metrics
