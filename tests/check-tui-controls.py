#!/usr/bin/env python3
"""Drive the TUI controls with scripted keys on a fake terminal."""

import curses
import sys

from oj_installer import preflight, screens, settings as settings_module, tui

FAILURES = []


def check(name, condition, detail=""):
    if not condition:
        FAILURES.append("{}: {}".format(name, detail or "failed"))


class FakeWindow:
    def __init__(self, height=24, width=80):
        self.height = height
        self.width = width
        self.grid = [[" "] * width for _ in range(height)]
        self.keys = []
        self.cursor = (0, 0)
        self.timeout_value = None
        self.frames = []

    def keypad(self, flag):
        pass

    def getmaxyx(self):
        return self.height, self.width

    def erase(self):
        self.grid = [[" "] * self.width for _ in range(self.height)]

    def addnstr(self, row, column, text, maximum, attr=0):
        if not isinstance(text, (str, bytes)):
            raise TypeError("expect bytes or str, got {}".format(type(text).__name__))
        for offset, character in enumerate(str(text)[:maximum]):
            if row < self.height and column + offset < self.width:
                self.grid[row][column + offset] = character

    def refresh(self):
        self.frames.append([self.line(row) for row in range(self.height)])

    def move(self, row, column):
        self.cursor = (row, column)

    def getch(self):
        return self.keys.pop(0)

    def get_wch(self):
        return self.keys.pop(0)

    def timeout(self, value):
        self.timeout_value = value

    def line(self, row):
        return "".join(self.grid[row])


def app_with(keys):
    window = FakeWindow()
    window.keys = list(keys)
    return tui.App(window), window


def text_fields():
    state = {"text": "", "choice": "b", "flag": False}
    fields = [
        tui.Field("text", "Text", "text", lambda: state["text"],
                  lambda value: state.__setitem__("text", value)),
        tui.Field("choice", "Choice", "choice", lambda: state["choice"],
                  lambda value: state.__setitem__("choice", value), ["a", "b", "c"]),
        tui.Field("flag", "Flag", "bool", lambda: state["flag"],
                  lambda value: state.__setitem__("flag", value)),
        tui.Field("info", "Info", "info", lambda: "read only"),
    ]
    return fields, state


def to_continue(focus, fields):
    return [curses.KEY_DOWN] * (len(fields) + 1 - focus) + [curses.KEY_ENTER]


# INVENTORY: tui.1.8
# INVENTORY: tui.3.1
# INVENTORY: tui.3.2
# INVENTORY: checks.7.1
def check_text_field():
    fields, state = text_fields()
    keys = [curses.KEY_ENTER, "h", "e", "l", "l", "o", "\n"]
    keys += to_continue(0, fields)
    app, window = app_with(keys)
    result = app.run_screen("Text", fields)
    check("text accepts typed characters", state["text"] == "hello", state["text"])
    check("text is visible on its row", "hello" in window.line(5), window.line(5))
    check("text is not drawn on the footer row", "hello" not in window.line(window.height - 1),
          window.line(window.height - 1))
    check("editing state is announced",
          any("typing edits" in line for frame in window.frames for line in frame))
    check("focused text is boxed",
          any(frame[5][2] == ">" and "[" in frame[5] and "]" in frame[5]
              for frame in window.frames if len(frame) > 5))
    check("editing row is marked",
          any(frame[5][2] == "E" for frame in window.frames if len(frame) > 5))
    check("editing shows a blinking underscore",
          any(frame[5][2] == "E" and "_" in frame[5]
              for frame in window.frames if len(frame) > 5))
    check("continue returns next", result == "next", result)


# INVENTORY: tui.4.7
# INVENTORY: checks.7.2
def check_choice():
    fields, state = text_fields()
    keys = [curses.KEY_DOWN, curses.KEY_ENTER, curses.KEY_DOWN, "\n"]
    keys += to_continue(1, fields)
    app, window = app_with(keys)
    result = app.run_screen("Choice", fields)
    check("choice opens and selects", state["choice"] == "c", state["choice"])
    check("choice value is visible", window.line(6).rstrip().endswith("c"), window.line(6))
    check("choice continue returns next", result == "next", result)


# INVENTORY: tui.5.1
# INVENTORY: tui.5.3
# INVENTORY: checks.7.3
def check_checkbox():
    fields, state = text_fields()
    keys = [curses.KEY_DOWN, curses.KEY_DOWN, ord(" ")]
    keys += to_continue(2, fields)
    app, window = app_with(keys)
    result = app.run_screen("Flag", fields)
    check("space toggles a checkbox", state["flag"] is True, state["flag"])
    check("checkbox renders checked", "[x] yes" in window.line(7), window.line(7))
    check("checkbox continue returns next", result == "next", result)


# INVENTORY: tui.4.5
# INVENTORY: checks.7.4
def check_timezone_filter():
    zones = ["Africa/Cairo", "Asia/Tokyo", "Europe/Berlin", "Europe/Oslo",
             "America/New_York", "Australia/Sydney", "Pacific/Auckland",
             "Europe/Paris", "Europe/Rome", "Europe/Madrid", "Europe/Lisbon",
             "Europe/Vienna", "Europe/Prague"]
    state = {"zone": "UTC"}
    fields = [
        tui.Field("timezone", "Timezone", "choice", lambda: state["zone"],
                  lambda value: state.__setitem__("zone", value), zones),
    ]
    keys = [curses.KEY_ENTER, "b", "e", "r", "\n",
            curses.KEY_DOWN, curses.KEY_DOWN, curses.KEY_ENTER]
    app, window = app_with(keys)
    result = app.run_screen("System", fields, error="pick a zone", error_field="timezone")
    check("timezone filter selects a zone", state["zone"] == "Europe/Berlin", state["zone"])
    check("timezone continue returns next", result == "next", result)


# INVENTORY: tui.2.5
# INVENTORY: checks.7.5
def check_buttons():
    fields, state = text_fields()
    app, window = app_with([curses.KEY_DOWN] * 4 + [curses.KEY_ENTER])
    check("back button returns back", app.run_screen("Text", fields) == "back")
    app, window = app_with([curses.KEY_DOWN] * 6 + [curses.KEY_ENTER])
    check("quit button returns quit", app.run_screen("Text", fields) == "quit")


# INVENTORY: tui.5.5
# INVENTORY: checks.7.6
def check_error_focus():
    state = {"zone": "Europe/Oslo"}
    fields = [
        tui.Field("timezone", "Timezone", "text", lambda: state["zone"],
                  lambda value: state.__setitem__("zone", value)),
    ]
    keys = [curses.KEY_ENTER, "x", "\n", curses.KEY_DOWN, curses.KEY_DOWN,
            curses.KEY_ENTER]
    app, window = app_with(keys)
    result = app.run_screen("System", fields, error="bad zone", error_field="timezone")
    check("error focus edits the named field", state["zone"] == "Europe/Oslox", state["zone"])
    check("error returns next", result == "next", result)


# INVENTORY: tui.4.8
# INVENTORY: checks.7.9
def check_hidden_fields():
    state = {"mode": "none"}
    fields = [
        tui.Field("mode", "Mode", "choice", lambda: state["mode"],
                  lambda value: state.__setitem__("mode", value), ["none", "show"]),
        tui.Field("hidden", "Hidden", "info", lambda: "secret",
                  visible=lambda: state["mode"] == "show"),
        tui.Field("last", "Last", "info", lambda: "last"),
    ]
    app, window = app_with([curses.KEY_DOWN] * 3 + [curses.KEY_ENTER])
    result = app.run_screen("Visibility", fields)
    check("hidden fields are skipped by navigation", result == "next", result)
    check("hidden fields are not drawn",
          not any("Hidden" in line for frame in window.frames for line in frame))


def fake_summary():
    return {
        "model": "test machine",
        "firmware": "efi",
        "ram": 8 * 1024**3,
        "cpus": 4,
        "network": True,
        "missing": [],
        "disks": [
            {
                "path": "/dev/vda",
                "real": "/dev/vda",
                "size": 40 * 1024**3,
                "model": "test disk",
            }
        ],
        "skipped": [],
    }


def walk(function, keys, *arguments):
    window = FakeWindow()
    window.keys = list(keys)
    app = tui.App(window)
    return function(app, *arguments), window


# INVENTORY: tui.7.6
# INVENTORY: checks.7.7
def check_run_progress():
    window = FakeWindow()
    app = tui.App(window)
    reporter = tui.Reporter()
    status, error = tui.run_progress(app, "Install", lambda: None, reporter)
    check("run_progress calls a no-argument worker", status == "done", (status, error))


# INVENTORY: checks.7.8
def check_screens():
    settings = settings_module.Settings()
    settings.firmware = preflight.firmware_available()
    summary = fake_summary()

    # INVENTORY: screens.2.7
    result, _ = walk(screens.template, [curses.KEY_DOWN] * 4 + [curses.KEY_ENTER], settings)
    check("template screen reaches Continue", result == "next", result)

    # INVENTORY: screens.3.5
    result, _ = walk(screens.origin, [curses.KEY_DOWN] * 3 + [curses.KEY_ENTER], settings)
    check("origin screen reaches Continue", result == "next", result)

    # INVENTORY: screens.4.7
    password = list("password12")
    keys = [curses.KEY_DOWN] * 6 + [curses.KEY_ENTER] + password + ["\n"]
    keys += [curses.KEY_DOWN, curses.KEY_ENTER] + password + ["\n"]
    keys += [curses.KEY_DOWN] * 2 + [curses.KEY_ENTER]
    result, _ = walk(screens.system, keys, settings)
    check("system screen reaches Continue", result == "next", result)

    # INVENTORY: screens.5.10
    result, _ = walk(screens.disk, [curses.KEY_DOWN] * 12 + [curses.KEY_ENTER],
                     settings, summary)
    check("disk screen reaches Continue", result == "next", result)

    # INVENTORY: screens.6.10
    result, _ = walk(screens.summary, [curses.KEY_DOWN] * 20 + [curses.KEY_ENTER], settings)
    check("summary screen reaches Continue", result == "next", result)


# INVENTORY: screens.5.11
# INVENTORY: checks.7.10
def check_home_screens():
    disks = [{
        "path": "/dev/vdb",
        "real": "/dev/vdb",
        "size": 100 * 1024**3,
        "model": "home disk",
    }]
    partitions = [
        {
            "path": "/dev/vdc1",
            "real": "/dev/vdc1",
            "size": 100 * 1024**3,
            "fstype": "ext4",
            "label": "",
            "disk": "/dev/vdc",
        },
        {
            "path": "/dev/vdc2",
            "real": "/dev/vdc2",
            "size": 100 * 1024**3,
            "fstype": "crypto_luks",
            "label": "",
            "disk": "/dev/vdc",
        },
    ]
    original = preflight.home_candidates
    preflight.home_candidates = lambda target: (disks, partitions)
    try:
        settings = settings_module.Settings()
        settings.firmware = preflight.firmware_available()
        settings.disk = "/dev/vda"
        settings.home_mode = "reformat"
        settings.home_disk = "/dev/vdb"
        settings.home_filesystem = "ext4"
        result, window = walk(screens.disk, [curses.KEY_DOWN] * 15 + [curses.KEY_ENTER],
                              settings, fake_summary())
        check("reformat home disk screen reaches Continue", result == "next", result)
        check("plain reformat hides the home passphrase",
              not any("Home passphrase" in line for frame in window.frames for line in frame))

        settings = settings_module.Settings()
        settings.firmware = preflight.firmware_available()
        settings.disk = "/dev/vda"
        settings.home_mode = "reformat"
        settings.home_disk = "/dev/vdb"
        settings.home_filesystem = "ext4"
        settings.home_encrypt = True
        settings.home_passphrase = "password12"
        result, window = walk(screens.disk, [curses.KEY_DOWN] * 16 + [curses.KEY_ENTER],
                              settings, fake_summary())
        check("encrypted reformat home screen reaches Continue", result == "next", result)
        check("encrypted reformat shows the home passphrase",
              any("Home passphrase" in line for frame in window.frames for line in frame))
        result, _ = walk(screens.summary, [curses.KEY_DOWN] * 23 + [curses.KEY_ENTER],
                         settings)
        check("encrypted home summary reaches Continue", result == "next", result)

        settings = settings_module.Settings()
        settings.firmware = preflight.firmware_available()
        settings.disk = "/dev/vda"
        settings.encrypt = True
        settings.passphrase = "rootpass12"
        settings.home_mode = "reformat"
        settings.home_disk = "/dev/vdb"
        settings.home_filesystem = "ext4"
        settings.home_encrypt = True
        settings.home_passphrase = ""
        result, window = walk(screens.disk, [curses.KEY_DOWN] * 16 + [curses.KEY_ENTER],
                              settings, fake_summary())
        check("root-shared encrypted reformat reaches Continue", result == "next", result)
        check("root-shared encrypted reformat hides the home passphrase",
              not any("Home passphrase" in line for frame in window.frames for line in frame))
        check("root-shared encrypted reformat names the root passphrase",
              any("root passphrase" in line for frame in window.frames for line in frame))
        result, window = walk(screens.summary, [curses.KEY_DOWN] * 23 + [curses.KEY_ENTER],
                              settings)
        check("root-shared home summary reaches Continue", result == "next", result)
        check("root-shared home summary names the root passphrase",
              any("LUKS2 (root passphrase)" in line for frame in window.frames
                  for line in frame))

        settings = settings_module.Settings()
        settings.firmware = preflight.firmware_available()
        settings.disk = "/dev/vda"
        settings.home_mode = "existing"
        settings.home_partition = "/dev/vdc1"
        result, window = walk(screens.disk, [curses.KEY_DOWN] * 13 + [curses.KEY_ENTER],
                              settings, fake_summary())
        check("existing home partition screen reaches Continue", result == "next", result)
        check("plain existing home hides the home passphrase",
              not any("Home passphrase" in line for frame in window.frames for line in frame))

        settings = settings_module.Settings()
        settings.firmware = preflight.firmware_available()
        settings.disk = "/dev/vda"
        settings.home_mode = "existing"
        settings.home_partition = "/dev/vdc2"
        settings.home_passphrase = "secret"
        result, window = walk(screens.disk, [curses.KEY_DOWN] * 14 + [curses.KEY_ENTER],
                              settings, fake_summary())
        check("existing LUKS home screen reaches Continue", result == "next", result)
        check("existing LUKS shows the home passphrase",
              any("Home passphrase" in line for frame in window.frames for line in frame))
        check("existing LUKS partition is labelled",
              any("LUKS" in line for frame in window.frames for line in frame))

        settings = settings_module.Settings()
        settings.firmware = preflight.firmware_available()
        settings.disk = "/dev/vda"
        settings.encrypt = True
        settings.passphrase = "rootpass12"
        settings.home_mode = "existing"
        settings.home_partition = "/dev/vdc2"
        settings.home_passphrase = ""
        result, window = walk(screens.disk, [curses.KEY_DOWN] * 14 + [curses.KEY_ENTER],
                              settings, fake_summary())
        check("existing LUKS with encrypted root reaches Continue", result == "next", result)
        check("existing LUKS with encrypted root keeps the optional passphrase",
              any("Home passphrase" in line for frame in window.frames for line in frame))
    finally:
        preflight.home_candidates = original


def main():
    check_text_field()
    check_choice()
    check_checkbox()
    check_timezone_filter()
    check_buttons()
    check_error_focus()
    check_hidden_fields()
    check_run_progress()
    check_screens()
    check_home_screens()
    if FAILURES:
        for failure in FAILURES:
            print(failure, file=sys.stderr)
        return 1
    print("tui-controls: ok")
    return 0


if __name__ == "__main__":
    sys.exit(main())
