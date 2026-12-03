"""Tests for local SystemResourceMonitor (CPU, RAM, GPU, disk, network)."""

from __future__ import annotations

import time
import unittest

from hl_bot_online.resource_monitor import SystemResourceMonitor, parse_nvidia_smi_output


class ResourceMonitorTests(unittest.TestCase):
    def test_parse_nvidia_smi_output(self) -> None:
        name, util = parse_nvidia_smi_output("NVIDIA GeForce RTX 4060, 37\n")
        self.assertEqual(name, "NVIDIA GeForce RTX 4060")
        self.assertEqual(util, 37.0)

        bad_name, bad_util = parse_nvidia_smi_output("invalid line")
        self.assertEqual(bad_name, "Unavailable")
        self.assertIsNone(bad_util)

    def test_sample_returns_valid_system_metrics(self) -> None:
        mon = SystemResourceMonitor()
        time.sleep(0.06)
        m = mon.sample(include_gpu=False)
        self.assertGreaterEqual(m.cpu_percent, 0.0)
        self.assertLessEqual(m.cpu_percent, 100.0)
        self.assertGreater(m.ram_total_gb, 0.0)
        self.assertGreaterEqual(m.ram_percent, 0.0)
        self.assertGreater(m.disk_total_gb, 0.0)
        self.assertGreaterEqual(m.disk_percent, 0.0)
        self.assertGreaterEqual(m.net_up_kbps, 0.0)
        self.assertGreaterEqual(m.net_down_kbps, 0.0)


if __name__ == "__main__":
    unittest.main()
