"""Curses controls for the installer.

Only the standard library is used so the live image needs nothing beyond
python3. Every screen is a list of focusable controls plus a button bar:
arrows and tab move the focus, enter edits or opens a control, space toggles a
checkbox, and the buttons run back, continue or quit.
"""

import curses
import threading
import time
import traceback


class Abort(Exception):
    pass


class Field:
    def __init__(self, key, label, kind="text", get=None, set=None, options=None,
                 help="", secret=False, visible=None):
        if kind not in ("text", "secret", "choice", "bool", "info"):
            raise ValueError("unknown field kind: {}".format(kind))
        self.key = key
        self.label = label
        self.kind = kind
        self.get = get
        self.set = set
        self.options = options or []
        self.help = help
        self.secret = secret or kind == "secret"
        self.visible = visible

    def is_visible(self):
        return self.visible() if self.visible else True

    def read(self):
        value = self.get()
        if self.secret:
            return "*" * min(len(value), 24)
        if self.kind == "bool":
            return "yes" if value else "no"
        return str(value)


class App:
    ACTIONS = (("back", "Back"), ("next", "Continue"), ("quit", "Quit"))
    BLINK_MS = 500

    def __init__(self, stdscr):
        self.stdscr = stdscr
        self.scroll = 0
        try:
            curses.curs_set(0)
        except curses.error:
            pass
        self.stdscr.keypad(True)
        self.colors = False
        try:
            curses.start_color()
            curses.use_default_colors()
            curses.init_pair(1, curses.COLOR_CYAN, -1)
            curses.init_pair(2, curses.COLOR_RED, -1)
            curses.init_pair(3, curses.COLOR_GREEN, -1)
            self.colors = curses.has_colors()
        except curses.error:
            self.colors = False

    def color(self, pair):
        if self.colors:
            return curses.color_pair(pair)
        return 0

    def size(self):
        height, width = self.stdscr.getmaxyx()
        return height, width

    def put(self, row, column, text, attr=0):
        height, width = self.size()
        if row < 0 or row >= height or column >= width:
            return
        maximum = width - column - 1
        if maximum <= 0:
            return
        try:
            self.stdscr.addnstr(row, column, text, maximum, attr)
        except curses.error:
            pass

    def frame(self, title, subtitle=None):
        height, width = self.size()
        self.stdscr.erase()
        self.put(0, 0, " Ojuny installer ", curses.A_REVERSE | curses.A_BOLD)
        self.put(0, max(0, width - 16), " minimal 0.1.0 ", curses.A_REVERSE)
        self.put(2, 2, title, curses.A_BOLD | self.color(1))
        if subtitle:
            self.put(3, 2, subtitle, curses.A_DIM)
        return height, width

    def footer(self, text):
        height, _ = self.size()
        self.put(height - 1, 0, text, curses.A_REVERSE)

    def value_column(self, width):
        label_width = min(26, max(12, width // 3))
        return 3 + label_width + 1

    def field_text(self, field):
        if field.kind == "bool":
            return "[x] yes" if field.get() else "[ ] no"
        return field.read()

    def show_cursor(self, visible):
        try:
            curses.curs_set(1 if visible else 0)
        except curses.error:
            pass

    def draw_field(self, row, field, width, focused, editing=None):
        if editing is not None:
            marker = "E"
            marker_attr = curses.A_REVERSE | curses.A_BOLD
        elif focused:
            marker = ">"
            marker_attr = curses.A_REVERSE
        else:
            marker = " "
            marker_attr = 0
        label_width = min(26, max(12, width // 3))
        label = field.label[:label_width].ljust(label_width)
        attr = curses.A_BOLD if focused else 0
        self.put(row, 2, marker, marker_attr)
        self.put(row, 3, label, attr)
        column = self.value_column(width)
        if editing is None:
            text = self.field_text(field)
            if focused and field.kind in ("text", "secret"):
                text = "[ {} ]".format(text)
            self.put(row, column, text, curses.A_REVERSE if focused else 0)
            return
        text = editing["buffer"]
        shown = "*" * len(text) if field.secret else "".join(text)
        room = max(1, width - column - 1)
        inner = max(1, room - 1)
        start = 0
        if len(shown) > inner:
            start = max(0, editing["cursor"] - inner + 1)
        visible = shown[start:start + inner]
        caret = editing["cursor"] - start
        if editing.get("blink"):
            if 0 <= caret < len(visible):
                visible = visible[:caret] + "_" + visible[caret + 1:]
            else:
                visible += "_"
        self.put(row, column, visible, curses.A_REVERSE | curses.A_BOLD)

    def draw_button(self, row, width, label):
        text = "[ {} ]".format(label)
        start = max(2, (width - len(text)) // 2)
        self.put(row, start, text, curses.A_REVERSE | curses.A_BOLD)

    def draw_actions(self, row, width, focused):
        parts = ["[ {} ]".format(label) for _, label in self.ACTIONS]
        bar = "   ".join(parts)
        start = max(2, (width - len(bar)) // 2)
        self.put(row, start, bar)
        if focused is not None:
            offset = sum(len(parts[index]) + 3 for index in range(focused))
            self.put(row, start + offset, parts[focused], curses.A_REVERSE | curses.A_BOLD)

    def focused_field(self, fields, focus):
        if focus < len(fields):
            return fields[focus]
        return None

    def run_screen(self, title, fields, subtitle=None, error=None, error_field=None,
                   footer=None):
        """Draw the controls and return 'next', 'back' or 'quit'."""
        active = [field for field in fields if field.is_visible()]
        focus = 0
        for index, field in enumerate(active):
            if error_field and field.key == error_field:
                focus = index
                break
        if not active:
            focus = len(active) + 1
        self.scroll = max(0, focus - 1)
        message = error
        editing = None

        while True:
            active = [field for field in fields if field.is_visible()]
            total = len(active) + len(self.ACTIONS)
            if focus >= total:
                focus = total - 1
            height, width = self.frame(title, subtitle)
            first_row = 5
            visible = max(1, height - first_row - 3)
            selected = min(focus, len(active) - 1) if active else 0
            if active:
                if selected < self.scroll:
                    self.scroll = selected
                elif selected >= self.scroll + visible:
                    self.scroll = selected - visible + 1
                for offset, index in enumerate(
                    range(self.scroll, min(len(active), self.scroll + visible))
                ):
                    field = active[index]
                    self.draw_field(
                        first_row + offset,
                        field,
                        width,
                        focus == index,
                        editing if editing and editing["index"] == index else None,
                    )

            help_row = height - 3
            current = self.focused_field(active, focus)
            if message:
                self.put(help_row, 2, message[: width - 4], self.color(2) | curses.A_BOLD)
            elif editing:
                self.put(
                    help_row,
                    2,
                    "editing   typing fills this field   enter accept   esc cancel",
                    curses.A_DIM,
                )
            elif current and current.kind in ("text", "secret", "choice", "bool"):
                hint = {
                    "text": "enter to edit",
                    "secret": "enter to edit",
                    "choice": "enter opens the list",
                    "bool": "enter or space toggles",
                }[current.kind]
                if current.help:
                    hint = "{}   {}".format(current.help, hint)
                self.put(help_row, 2, hint[: width - 4], curses.A_DIM)
            elif current and current.help:
                self.put(help_row, 2, current.help[: width - 4], curses.A_DIM)
            elif current is None:
                self.put(help_row, 2, "enter activates the focused button", curses.A_DIM)

            action_focus = focus - len(active) if focus >= len(active) else None
            self.draw_actions(height - 2, width, action_focus)
            self.footer(
                "typing edits   enter accept   esc cancel   ctrl-u clear"
                if editing
                else (footer or "arrows move   enter edit or select   tab next   space toggle   q quit")
            )

            self.stdscr.refresh()

            if editing:
                field = active[editing["index"]]
                self.stdscr.timeout(self.BLINK_MS)
                try:
                    key = self.stdscr.get_wch()
                except curses.error:
                    editing["blink"] = not editing["blink"]
                    continue
                editing["blink"] = True
                if key in ("\n", "\r", curses.KEY_ENTER):
                    field.set("".join(editing["buffer"]))
                    editing = None
                    message = None
                    self.stdscr.timeout(-1)
                    self.show_cursor(False)
                elif key == "\x1b":
                    editing = None
                    self.stdscr.timeout(-1)
                    self.show_cursor(False)
                elif key in ("\x7f", "\b", curses.KEY_BACKSPACE):
                    if editing["cursor"] > 0:
                        del editing["buffer"][editing["cursor"] - 1]
                        editing["cursor"] -= 1
                elif key == curses.KEY_DC:
                    if editing["cursor"] < len(editing["buffer"]):
                        del editing["buffer"][editing["cursor"]]
                elif key == curses.KEY_LEFT:
                    editing["cursor"] = max(0, editing["cursor"] - 1)
                elif key == curses.KEY_RIGHT:
                    editing["cursor"] = min(len(editing["buffer"]), editing["cursor"] + 1)
                elif key == curses.KEY_HOME:
                    editing["cursor"] = 0
                elif key == curses.KEY_END:
                    editing["cursor"] = len(editing["buffer"])
                elif key == "\x15":
                    editing["buffer"] = []
                    editing["cursor"] = 0
                elif isinstance(key, str) and key.isprintable():
                    edited = editing["buffer"]
                    edited.insert(editing["cursor"], key)
                    editing["cursor"] += 1
                continue

            key = self.stdscr.getch()

            if key == curses.KEY_RESIZE:
                continue
            if key in (curses.KEY_UP, curses.KEY_BTAB):
                focus = (focus - 1) % total
                message = None
                continue
            if key in (curses.KEY_DOWN, 9):
                focus = (focus + 1) % total
                message = None
                continue
            if key in (curses.KEY_LEFT, curses.KEY_RIGHT) and focus >= len(active):
                action = focus - len(active)
                action = (action + (-1 if key == curses.KEY_LEFT else 1)) % len(self.ACTIONS)
                focus = len(active) + action
                message = None
                continue
            if key in (ord("q"), 3):
                return "quit"

            field = self.focused_field(active, focus)
            if key in (curses.KEY_ENTER, 10, 13) or (
                key == ord(" ") and (field is None or field.kind == "bool")
            ):
                message = None
                if field is None:
                    return self.ACTIONS[focus - len(active)][0]
                if field.kind in ("text", "secret"):
                    editing = {
                        "index": focus,
                        "buffer": list(str(field.get())),
                        "cursor": len(str(field.get())),
                        "blink": True,
                    }
                    self.show_cursor(False)
                elif field.kind == "choice":
                    chosen = self.choose(field.label, field.options,
                                         _index(str(field.get()), field.options))
                    if chosen is not None:
                        field.set(chosen)
                elif field.kind == "bool":
                    field.set(not field.get())

    def choose(self, label, options, index):
        """Pick one option. Returns the value, or None when cancelled."""
        if not options:
            return None
        index = max(0, min(index, len(options) - 1))
        filtering = len(options) > 12
        query = ""
        while True:
            height, width = self.size()
            self.stdscr.erase()
            self.put(2, 2, label, curses.A_BOLD | self.color(1))
            candidates = [
                option for option in options
                if not filtering or query.casefold() in str(option).casefold()
            ] if filtering else list(options)
            if filtering:
                self.put(3, 2, "filter: " + query, curses.A_DIM)
            if candidates:
                index = max(0, min(index, len(candidates) - 1))
            visible = max(1, height - 8)
            start = max(0, min(index - visible // 2, len(candidates) - visible))
            for offset, option_index in enumerate(
                range(start, min(len(candidates), start + visible))
            ):
                row = 5 + offset
                marker = ">" if option_index == index else " "
                attr = curses.A_BOLD | curses.A_REVERSE if option_index == index else 0
                self.put(row, 3, marker, attr)
                self.put(row, 5, str(candidates[option_index]), attr)
            self.footer(
                "enter select   esc cancel   arrows move   type to filter"
                if filtering
                else "enter select   esc cancel   arrows move"
            )
            self.stdscr.refresh()

            key = self.stdscr.get_wch()
            if key in ("\n", "\r", curses.KEY_ENTER):
                if candidates:
                    return candidates[index]
            elif key == "\x1b":
                return None
            elif key in (curses.KEY_UP,):
                index = (index - 1) % max(1, len(candidates))
            elif key in (curses.KEY_DOWN,):
                index = (index + 1) % max(1, len(candidates))
            elif key == curses.KEY_NPAGE:
                index = min(len(candidates) - 1, index + visible)
            elif key == curses.KEY_PPAGE:
                index = max(0, index - visible)
            elif key in ("\x7f", "\b", curses.KEY_BACKSPACE):
                if filtering and query:
                    query = query[:-1]
                    index = 0
            elif filtering and isinstance(key, str) and key.isprintable():
                query += key
                index = 0

    def prompt_choice(self, label, options, index):
        """Pick one option. Returns the value, or None when cancelled."""
        return self.choose(label, options, index)

    def message(self, title, body, footer="press enter to continue"):
        height, width = self.size()
        self.stdscr.erase()
        self.put(2, 2, title, curses.A_BOLD | self.color(1))
        row = 4
        for line in body.splitlines():
            for piece in _wrap(line, width - 6):
                self.put(row, 3, piece)
                row += 1
                if row >= height - 3:
                    break
        self.draw_button(height - 2, width, "Continue")
        self.footer(footer)
        self.stdscr.refresh()
        self.stdscr.getch()


def _index(value, options):
    try:
        return options.index(value)
    except ValueError:
        return 0


def _wrap(text, width):
    if width <= 1:
        return [text]
    words = text.split()
    if not words:
        return [""]
    lines = []
    current = ""
    for word in words:
        candidate = word if not current else current + " " + word
        if len(candidate) <= width:
            current = candidate
        else:
            lines.append(current)
            current = word
    lines.append(current)
    return lines


class Reporter:
    """Collects progress from the engine thread."""

    def __init__(self):
        self.lock = threading.Lock()
        self.phase = "starting"
        self.lines = []
        self.done = 0
        self.total = 0

    def set_phase(self, text):
        with self.lock:
            self.phase = text
            self.lines.append("## " + text)
        self.trim()

    def log(self, text):
        with self.lock:
            self.lines.append(text)

    def advance(self, done, total):
        with self.lock:
            self.done = done
            self.total = total

    def trim(self):
        with self.lock:
            if len(self.lines) > 2000:
                del self.lines[:-2000]

    def snapshot(self):
        with self.lock:
            return self.phase, list(self.lines), self.done, self.total


def run_progress(app, title, worker, reporter):
    """Run worker() in a thread and draw its progress.

    Returns (status, error) where status is 'done' or 'failed'.
    """
    result = {"error": None}

    def target():
        try:
            worker()
        except BaseException as error:  # the engine must not kill the UI
            result["error"] = error
            reporter.log("ERROR: {}".format(error))
            reporter.log(traceback.format_exc())

    thread = threading.Thread(target=target, daemon=True)
    thread.start()

    spinner = "|/-\\"
    tick = 0
    app.stdscr.timeout(250)
    try:
        while thread.is_alive():
            height, width = app.size()
            phase, lines, done, total = reporter.snapshot()
            app.stdscr.erase()
            app.put(0, 0, " Ojuny installer ", curses.A_REVERSE | curses.A_BOLD)
            app.put(2, 2, title, curses.A_BOLD | app.color(1))
            app.put(4, 2, "{} {}".format(spinner[tick % len(spinner)], phase))
            tick += 1

            bar_width = max(10, width - 24)
            if total > 0:
                fraction = min(1.0, done / float(total))
            else:
                fraction = 0.0
            filled = int(bar_width * fraction)
            bar = "[" + "#" * filled + "." * (bar_width - filled) + "]"
            counter = (
                "{}/{}".format(done, total)
                if total
                else ("{} paths".format(done) if done else "working")
            )
            app.put(6, 2, bar)
            app.put(6, 6 + bar_width, " " + counter)

            visible = max(1, height - 11)
            for offset, line in enumerate(lines[-visible:]):
                app.put(8 + offset, 2, line[: width - 4])
            app.footer("install in progress   do not power off")
            app.stdscr.refresh()
            time.sleep(0.25)
    finally:
        app.stdscr.timeout(-1)

    thread.join()
    if result["error"] is not None:
        return "failed", result["error"]
    return "done", None
