"""Tests for application-scoped SystemResourceMonitor (CPU, RAM, GPU, disk, network)."""

from __future__ import annotations

import os
import tempfile
import time
import unittest
from pathlib import Path

from hl_bot_online.resource_monitor import SystemResourceMonitor, parse_nvidia_pmon_for_pids


class ResourceMonitorTests(unittest.TestCase):
    def test_parse_nvidia_pmon_filters_only_target_pids(self) -> None:
        sample_out = (
            "# gpu        pid  type    sm   mem   enc   dec   command\n"
            "    0       1111     C    65     8     0     0   chrome.exe\n"
            "    0       2222     C    12     4     0     0   python.exe\n"
            "    0       3333     C     5     2     0     0   python.exe\n"
        )
        # Only count PIDs 2222 and 3333 (12 + 5 = 17%), ignoring PID 1111 (65%)
        util = parse_nvidia_pmon_for_pids(sample_out, {2222, 3333})
        self.assertEqual(util, 17.0)

        zero_util = parse_nvidia_pmon_for_pids(sample_out, {9999})
        self.assertEqual(zero_util, 0.0)

    def test_sample_counts_only_app_footprint_and_processes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            data_dir = Path(tmp)
            # Write exactly 1 MiB inside the app data dir
            (data_dir / "bot_payload.bin").write_bytes(b"x" * (1024 * 1024))

            mon = SystemResourceMonitor(data_dir=data_dir, extra_pids_provider=lambda: [os.getpid()])
            time.sleep(0.06)
            m = mon.sample(include_gpu=False)

            self.assertGreaterEqual(m.process_count, 1)
            self.assertGreaterEqual(m.cpu_percent, 0.0)
            self.assertLessEqual(m.cpu_percent, 100.0)
            self.assertGreater(m.ram_mb, 1.0)
            self.assertGreater(m.ram_total_gb, 0.0)
            self.assertAlmostEqual(m.disk_used_mb, 1.0, places=1)
            self.assertGreaterEqual(m.disk_io_kbps, 0.0)
            self.assertGreaterEqual(m.net_sockets, 0)


if __name__ == "__main__":
    unittest.main()
