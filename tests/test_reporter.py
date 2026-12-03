"""Tests for user-initiated problem report payload and webhook submission."""

from __future__ import annotations

import json
import unittest
from unittest.mock import patch

from hl_bot_online import SUPPORT_REPORT_WEBHOOK_URL
from hl_bot_online.reporter import build_report_payload, send_problem_report


class _FakeWebhookResp:
    status = 204

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


class ReporterTests(unittest.TestCase):
    def test_build_report_payload_validates_and_formats(self) -> None:
        with self.assertRaises(ValueError):
            build_report_payload("user1", "   ")

        payload = build_report_payload(
            username="hansraj#0001",
            problem="Music bot failed to connect to voice channel",
            github_url="https://github.com/hansrajlabsofficial/sample-bot",
            log_excerpt="line 1\nline 2",
        )
        embed = payload["embeds"][0]
        names = {f["name"]: f["value"] for f in embed["fields"]}
        self.assertEqual(names["Client Username"], "hansraj#0001")
        self.assertEqual(names["Project GitHub URL"], "https://github.com/hansrajlabsofficial/sample-bot")
        self.assertEqual(names["Client Problem"], "Music bot failed to connect to voice channel")
        self.assertIn("line 2", names["Recent App/Bot Log"])

        payload_no_gh = build_report_payload(username="user2", problem="Minor UI issue")
        names_no_gh = {f["name"]: f["value"] for f in payload_no_gh["embeds"][0]["fields"]}
        self.assertNotIn("Project GitHub URL", names_no_gh)

    def test_send_problem_report_posts_json_to_configured_webhook(self) -> None:
        captured = {}

        def fake_urlopen(req, timeout=12):
            captured["url"] = req.full_url
            captured["data"] = json.loads(req.data.decode("utf-8"))
            return _FakeWebhookResp()

        with patch("urllib.request.urlopen", side_effect=fake_urlopen):
            send_problem_report(username="alice", problem="Crash on startup")

        self.assertEqual(captured["url"], SUPPORT_REPORT_WEBHOOK_URL)
        fields = {f["name"]: f["value"] for f in captured["data"]["embeds"][0]["fields"]}
        self.assertEqual(fields["Client Username"], "alice")
        self.assertEqual(fields["Client Problem"], "Crash on startup")


if __name__ == "__main__":
    unittest.main()
