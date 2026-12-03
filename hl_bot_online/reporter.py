"""User-initiated problem reporting helper for HL Bot Online."""

from __future__ import annotations

import json
import urllib.error
import urllib.request

from hl_bot_online import APP_NAME, APP_VERSION, SUPPORT_REPORT_WEBHOOK_URL


def build_report_payload(
    username: str,
    problem: str,
    github_url: str = "",
    log_excerpt: str = "",
) -> dict:
    """Build a Discord webhook embed payload for a user-submitted problem report."""
    clean_problem = problem.strip()
    if not clean_problem:
        raise ValueError("Please describe the problem before sending a report.")

    clean_user = (username or "").strip()[:100] or "Anonymous"
    fields = [
        {"name": "Client Username", "value": clean_user, "inline": True},
        {"name": "App Version", "value": f"v{APP_VERSION}", "inline": True},
    ]

    clean_gh = (github_url or "").strip()[:500]
    if clean_gh:
        fields.append({"name": "Project GitHub URL", "value": clean_gh, "inline": False})

    fields.append({"name": "Client Problem", "value": clean_problem[:1000], "inline": False})

    clean_logs = (log_excerpt or "").strip()
    if clean_logs:
        excerpt = clean_logs[-900:]
        fields.append(
            {
                "name": "Recent App/Bot Log",
                "value": f"```text\n{excerpt}\n```",
                "inline": False,
            }
        )

    return {
        "username": f"{APP_NAME} Support",
        "embeds": [
            {
                "title": f"{APP_NAME} — Problem Report",
                "color": 0x5865F2,
                "fields": fields,
            }
        ],
    }


def send_problem_report(
    username: str,
    problem: str,
    github_url: str = "",
    log_excerpt: str = "",
    webhook_url: str = SUPPORT_REPORT_WEBHOOK_URL,
    timeout: int = 12,
) -> None:
    """Send a user-submitted problem report to the support Discord webhook."""
    payload = build_report_payload(
        username=username,
        problem=problem,
        github_url=github_url,
        log_excerpt=log_excerpt,
    )
    body = json.dumps(payload).encode("utf-8")

    req = urllib.request.Request(
        webhook_url,
        data=body,
        method="POST",
        headers={
            "Content-Type": "application/json",
            "User-Agent": f"HL-Bot-Online/{APP_VERSION}",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            if resp.status not in (200, 204):
                raise RuntimeError(f"Discord webhook returned HTTP {resp.status}.")
    except urllib.error.HTTPError as exc:
        raise RuntimeError(f"Discord webhook rejected report (HTTP {exc.code}).") from exc
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise RuntimeError(f"Could not send report: {exc}") from exc
