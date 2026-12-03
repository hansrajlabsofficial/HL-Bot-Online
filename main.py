"""CLI and desktop entrypoint for HL Bot Online."""

from __future__ import annotations

import argparse
import sys

from hl_bot_online import APP_NAME, APP_VERSION


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="HL Bot Online", description="Discord Bot Manager")
    parser.add_argument(
        "--minimized",
        action="store_true",
        help="Start minimized in the system tray.",
    )
    parser.add_argument(
        "--version",
        action="store_true",
        help="Print application version and exit.",
    )
    parser.add_argument(
        "--check-update",
        action="store_true",
        help="Check GitHub Releases for a newer version and print the result.",
    )
    parser.add_argument(
        "--uninstall",
        action="store_true",
        help="Completely uninstall HL Bot Online (startup entry, shortcuts, data, and optionally app files).",
    )
    parser.add_argument(
        "--yes",
        action="store_true",
        help="Skip interactive confirmation when running --uninstall.",
    )
    parser.add_argument(
        "--remove-app-files",
        action="store_true",
        help="Also delete the application directory when running --uninstall.",
    )

    args = parser.parse_args(argv)

    if args.version:
        print(f"{APP_NAME} v{APP_VERSION}")
        return 0

    if args.check_update:
        from hl_bot_online.updater import check_for_updates

        res = check_for_updates(APP_VERSION)
        print(f"Status: {res.status}")
        print(f"Current: {res.current_version}")
        if res.latest_version:
            print(f"Latest: {res.latest_version}")
        print(f"Message: {res.message}")
        return 0

    if args.uninstall:
        from hl_bot_online.uninstaller import perform_uninstall

        if not args.yes:
            answer = input(
                f"Are you sure you want to completely uninstall {APP_NAME}? [y/N]: "
            ).strip().lower()
            if answer not in ("y", "yes"):
                print("Uninstall cancelled.")
                return 0
        report = perform_uninstall(remove_app_files=args.remove_app_files)
        print(f"Stopped bots: {report.stopped_bots}")
        print(f"Startup entry removed: {report.startup_removed}")
        print(f"Shortcuts removed: {len(report.shortcuts_removed)}")
        print(f"Data directory removed: {report.data_dir_removed}")
        if report.install_dir_scheduled_removal:
            print(f"App directory scheduled for removal: {report.install_dir_scheduled_removal}")
        if report.errors:
            print("Errors:", "; ".join(report.errors))
            return 1
        print(f"{APP_NAME} uninstalled completely.")
        return 0

    from hl_bot_online.single_instance import SingleInstanceGuard

    guard = SingleInstanceGuard()
    if not guard.try_acquire(notify_existing=not args.minimized):
        return 0

    from hl_bot_online.ui.app import HLBotOnlineApp

    try:
        app = HLBotOnlineApp(start_minimized=args.minimized)
        guard.set_activate_callback(lambda: app.root.after(0, app.show_window))
        app.run()
    finally:
        guard.release()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
