#!/usr/bin/env python3
"""The attended UI path must pass a tui.App, not a raw curses window.

curses.wrapper hands interface a _curses.window. Every screen method lives on
tui.App, so run_ui must construct it. The shell fallback must also resolve a
shell from PATH because NixOS has no /bin/bash.
"""

import contextlib
import io
import sys

from oj_installer import main, settings as settings_module, tui

FAILURES = []


def check(name, condition, detail=""):
    if not condition:
        FAILURES.append("{}: {}".format(name, detail or "failed"))


class FakeWindow:
    def __init__(self):
        self.keypad_flags = []

    def keypad(self, flag):
        self.keypad_flags.append(flag)


def patch(attribute, value):
    owner, name = attribute
    original = getattr(owner, name)
    setattr(owner, name, value)
    return owner, name, original


def run_ui_with(screen, shell_events, window):
    originals = [
        patch((main.curses, "wrapper"), lambda function, *args: function(window, *args)),
        patch((main.preflight, "summary"), lambda: {}),
        patch((main.screens, "welcome"), screen),
        patch((main, "drop_to_shell"), lambda: shell_events.append("shell")),
    ]
    try:
        return main.run_ui(settings_module.Settings())
    finally:
        for owner, name, original in reversed(originals):
            setattr(owner, name, original)


# INVENTORY: checks.6.1
# INVENTORY: checks.6.2
def check_window_wiring():
    window = FakeWindow()
    seen = {}
    shell_events = []

    def screen(app, settings, summary):
        seen["app"] = app
        seen["stdscr"] = app.stdscr if isinstance(app, tui.App) else None
        return "quit"

    status = run_ui_with(screen, shell_events, window)

    check("run_ui hands tui.App to interface", isinstance(seen.get("app"), tui.App),
          type(seen.get("app")).__name__)
    check("tui.App wraps the curses window", seen.get("stdscr") is window)
    check("run_ui returns 0", status == 0, status)
    check("run_ui drops to the shell", shell_events == ["shell"], shell_events)


# INVENTORY: checks.6.3
def check_screen_failure():
    window = FakeWindow()
    shell_events = []

    def screen(app, settings, summary):
        raise RuntimeError("screen failed")

    output = io.StringIO()
    with contextlib.redirect_stderr(output):
        status = run_ui_with(screen, shell_events, window)

    check("a screen failure reaches the shell", shell_events == ["shell"], shell_events)
    check("a screen failure returns 0", status == 0, status)
    check("a screen failure reports the cause",
          "the installer UI could not start" in output.getvalue(), output.getvalue())


# INVENTORY: cli.5.7
# INVENTORY: cli.5.10
# INVENTORY: checks.6.4
def check_shell_resolution():
    originals = [
        patch((main.shutil, "which"), lambda name: {"bash": "/fake/bin/bash"}.get(name)),
    ]
    executed = []
    originals.append(patch((main.os, "execv"), lambda path, argv: executed.append((path, argv))))
    try:
        main.drop_to_shell()
    finally:
        for owner, name, original in reversed(originals):
            setattr(owner, name, original)
    check("drop_to_shell execs bash from PATH",
          executed == [("/fake/bin/bash", ["/fake/bin/bash", "-i"])], executed)


# INVENTORY: cli.5.8
# INVENTORY: checks.6.5
def check_shell_fallback():
    originals = [
        patch((main.shutil, "which"), lambda name: {"sh": "/fake/bin/sh"}.get(name)),
    ]
    executed = []
    originals.append(patch((main.os, "execv"), lambda path, argv: executed.append((path, argv))))
    try:
        main.drop_to_shell()
    finally:
        for owner, name, original in reversed(originals):
            setattr(owner, name, original)
    check("drop_to_shell falls back to sh",
          executed == [("/fake/bin/sh", ["/fake/bin/sh", "-i"])], executed)


# INVENTORY: cli.5.9
# INVENTORY: checks.6.6
def check_missing_shell():
    originals = [
        patch((main.shutil, "which"), lambda name: None),
    ]
    code = None
    output = io.StringIO()
    try:
        with contextlib.redirect_stderr(output):
            main.drop_to_shell()
    except SystemExit as exit_error:
        code = exit_error.code
    finally:
        for owner, name, original in reversed(originals):
            setattr(owner, name, original)
    check("a missing shell exits 1", code == 1, code)
    check("a missing shell names the problem", "no shell found" in output.getvalue(),
          output.getvalue())


def main_check():
    check_window_wiring()
    check_screen_failure()
    check_shell_resolution()
    check_shell_fallback()
    check_missing_shell()
    if FAILURES:
        for failure in FAILURES:
            print(failure, file=sys.stderr)
        return 1
    print("tui-wiring: ok")
    return 0


if __name__ == "__main__":
    sys.exit(main_check())
