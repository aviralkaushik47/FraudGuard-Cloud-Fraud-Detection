"""Show FraudGuard failure and recovery notices on the Windows desktop."""

import subprocess
import sys
from pathlib import Path


class NotificationError(Exception):
    """The desktop notification could not be launched."""


def show_popup(title, message, level):
    from ctypes import WinDLL, WinError, get_last_error, wintypes

    message_box = WinDLL("user32", use_last_error=True).MessageBoxW
    message_box.argtypes = [wintypes.HWND, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.UINT]
    message_box.restype = wintypes.INT
    icon = 0x30 if level == "warning" else 0x40    # MB_ICONWARNING / MB_ICONINFORMATION
    flags = icon | 0x10000 | 0x40000              # MB_SETFOREGROUND | MB_TOPMOST
    if not message_box(None, message, title, flags):
        raise WinError(get_last_error())


class DesktopNotifier:
    def __init__(self):
        self.enabled = sys.platform == "win32"
        self.notified_failures = set()
        self.status = (
            "Windows desktop alerts enabled"
            if self.enabled
            else "Desktop alerts require Windows"
        )

    def send(self, title, message, level="info", wait=False):
        if not self.enabled:
            raise NotificationError("Run this on your Windows desktop to show a pop-up")
        try:
            if wait:
                show_popup(title, message, level)
            else:
                subprocess.Popen(
                    [sys.executable, str(Path(__file__).resolve()), title, message, level],
                    creationflags=subprocess.CREATE_NO_WINDOW,
                )
        except OSError:
            raise NotificationError("Could not open the Windows alert") from None

    def observe(self, readings):
        failures = {row["name"]: row for row in readings if not row["passed"]}
        current = set(failures)
        if not self.enabled or current == self.notified_failures:
            return

        new = sorted(current - self.notified_failures)
        recovered = sorted(self.notified_failures - current)
        heading = "FraudGuard alert" if new else "FraudGuard recovery"
        lines = [
            f"{name} failed at {failures[name]['timestamp_utc']}:\n{failures[name]['detail']}"
            for name in new
        ]
        for name in recovered:
            lines.append(f"{name} recovered")
        if not current:
            lines.append(f"All {len(readings)} checks passed at {readings[-1]['timestamp_utc']}.")

        try:
            self.send(heading, "\n\n".join(lines), level="warning" if new else "info")
        except NotificationError as error:
            self.status = str(error)
        else:
            self.status = f"{heading} pop-up launched"
            self.notified_failures = current
        print(self.status, flush=True)


if __name__ == "__main__":
    show_popup(*sys.argv[1:])
