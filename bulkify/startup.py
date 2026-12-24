import os
import shutil
import sys
import time

from . import output
from .text import format_clock


def enable_windows_vt():
    if os.name != "nt" or not sys.stdout.isatty():
        return
    try:
        import ctypes
        handle = ctypes.windll.kernel32.GetStdHandle(-11)
        mode = ctypes.c_uint()
        if ctypes.windll.kernel32.GetConsoleMode(handle, ctypes.byref(mode)):
            ctypes.windll.kernel32.SetConsoleMode(handle, mode.value | 0x0004)
    except Exception:
        pass


class StartupProgress:
    frames = "|/-\\"

    def __init__(self):
        self.started = time.monotonic()
        self.percent = 0
        self.interactive = sys.stdout.isatty()
        self.frame = 0
        self.message = None

    def update(self, message, percent=None):
        if percent is not None:
            self.percent = max(self.percent, min(100, int(percent)))
        if output.mode == output.FULL:
            if message != self.message:
                output.show(f"[{self.percent:3d}%] {message}")
            self.message = message
            return
        if not self.interactive:
            return
        width = shutil.get_terminal_size(fallback=(88, 24)).columns
        bar_width = min(28, max(10, width - 58))
        filled = round(bar_width * self.percent / 100)
        bar = f"\033[96m{'#' * filled}\033[90m{'-' * (bar_width - filled)}\033[0m"
        spinner = self.frames[self.frame % len(self.frames)]
        self.frame += 1
        elapsed = format_clock(time.monotonic() - self.started)
        line = f"[{bar}] {self.percent:3d}% {spinner} {message} | {elapsed}"
        sys.stdout.write("\r\033[2K" + line[:max(20, width - 1)])
        sys.stdout.flush()

    def finish(self, message):
        self.update(message, 100)
        if self.interactive and output.mode != output.FULL:
            sys.stdout.write("\n")
            sys.stdout.flush()
        elif not self.interactive:
            print(f"[STARTUP] {message} | {format_clock(time.monotonic() - self.started)}", flush=True)
