"""Screen definitions.

Each screen edits one part of the settings record and validates only its own
fields, so an error is shown where the bad value lives.
"""

import subprocess

from . import disk as disk_module
from . import paths, preflight, settings as settings_module, tui
from . import template as template_module


def _problems_for(settings, screen):
    return [
        problem
        for problem in settings_module.validate(settings, preflight.firmware_available())
        if problem["screen"] == screen
    ]


def run_screen(app, title, fields, screen, settings, subtitle=None, footer=None):
    error = None
    error_field = None
    while True:
        action = app.run_screen(title, fields, subtitle, error, error_field, footer)
        if action != "next":
            return action
        problems = _problems_for(settings, screen)
        if not problems:
            return "next"
        error = problems[0]["message"]
        error_field = problems[0].get("field")


def welcome(app, settings, summary):
    disks = summary["disks"]
    network = "reachable" if summary["network"] else "not reachable"
    body = [
        "This ISO installs an Ojuny template to a local disk.",
        "",
        "Machine:   {}".format(summary["model"]),
        "Firmware:  {}".format(preflight.firmware_label(summary["firmware"])),
        "Memory:    {:.1f} GiB".format(summary["ram"] / 1024**3),
        "CPUs:      {}".format(summary["cpus"]),
        "Network:   {}".format(network),
        "Disks:     {} eligible".format(len(disks)),
        "",
        "The default template is ojuny-minimal-template, embedded in this ISO.",
        "Enter a repository URL on the template screen to install a fork.",
    ]
    if summary["missing"]:
        body += ["", "Missing commands: " + ", ".join(summary["missing"])]
    app.message("Welcome", "\n".join(body))

    if summary["missing"]:
        app.message(
            "Broken live image",
            "Required commands are missing: {}\nThe installer cannot continue."
            .format(", ".join(summary["missing"])),
            "press enter to quit",
        )
        return "quit"
    if summary["ram"] < paths.MIN_RAM_BYTES:
        app.message(
            "Not enough memory",
            "The installer needs at least 3.5 GiB of RAM, found {:.1f} GiB."
            .format(summary["ram"] / 1024**3),
            "press enter to quit",
        )
        return "quit"

    while not preflight.network_available():
        choice = app.prompt_choice(
            "No network. Connect a wired connection.",
            ["retry", "quit"],
            0,
        )
        if choice != "retry":
            return "quit"
    return "next"


def template(app, settings):
    fields = [
        tui.Field("template_url", "Repository URL", "text", lambda: settings.template_url,
                  lambda value: setattr(settings, "template_url", value),
                  help="empty installs the embedded ojuny-minimal-template; a URL installs that repository"),
        tui.Field("template_token", "Access token", "secret", lambda: settings.template_token,
                  lambda value: setattr(settings, "template_token", value),
                  help="HTTP(S) only; written to ~/.git-credentials with mode 0600"),
        tui.Field("template_branch", "Branch", "text", lambda: settings.template_branch,
                  lambda value: setattr(settings, "template_branch", value),
                  help="empty uses the repository default branch"),
    ]
    manual = False
    while True:
        action = run_screen(
            app,
            "Template",
            fields,
            "template",
            settings,
            "The installer generates the host, account and configuration either way.",
        )
        if action != "next":
            return action
        if manual or not settings.template_url.strip() or settings.template_branch.strip():
            return "next"
        branches = template_module.list_branches(
            settings.template_url.strip(), settings.template_token
        )
        if not branches:
            return "next"
        choice = app.prompt_choice(
            "Branch for {}".format(settings.template_url.strip()),
            branches + ["other"],
            0,
        )
        if choice is None:
            return "next"
        if choice == "other":
            manual = True
            continue
        settings.template_branch = choice
        return "next"


def origin(app, settings):
    fields = [
        tui.Field("origin_url", "Origin URL", "text", lambda: settings.origin_url,
                  lambda value: setattr(settings, "origin_url", value),
                  help="optional git remote for the installed configuration"),
        tui.Field("origin_token", "Origin token", "secret", lambda: settings.origin_token,
                  lambda value: setattr(settings, "origin_token", value),
                  help="HTTP(S) only; leaves no remote when both fields are empty"),
    ]
    return run_screen(
        app,
        "Git origin",
        fields,
        "origin",
        settings,
        "The installed flake is committed either way. The origin is optional.",
    )


def system(app, settings):
    confirmation = {"value": ""}
    fields = [
        tui.Field("locale", "Locale", "text", lambda: settings.locale,
                  lambda value: setattr(settings, "locale", value)),
        tui.Field("keymap", "Console keymap", "text", lambda: settings.keymap,
                  lambda value: setattr(settings, "keymap", value)),
        tui.Field("timezone", "Timezone", "choice", lambda: settings.timezone,
                  lambda value: setattr(settings, "timezone", value),
                  settings_module.timezone_names() or [settings.timezone],
                  help="type to filter the zone list, enter to select"),
        tui.Field("hostname", "Hostname", "text", lambda: settings.hostname,
                  lambda value: setattr(settings, "hostname", value)),
        tui.Field("username", "Username", "text", lambda: settings.username,
                  lambda value: setattr(settings, "username", value)),
        tui.Field("fullname", "Full name", "text", lambda: settings.fullname,
                  lambda value: setattr(settings, "fullname", value),
                  help="display name; defaults to the username"),
        tui.Field("password", "Password", "secret", lambda: settings.password,
                  lambda value: setattr(settings, "password", value)),
        tui.Field("confirm", "Repeat password", "secret", lambda: confirmation["value"],
                  lambda value: confirmation.__setitem__("value", value)),
    ]
    error = None
    error_field = None
    while True:
        action = app.run_screen(
            "System",
            fields,
            "Locale, keymap, timezone, hostname and the primary account.",
            error,
            error_field,
        )
        if action != "next":
            return action
        problems = _problems_for(settings, "system")
        if settings.password != confirmation["value"]:
            problems = [
                {"message": "the two passwords do not match", "field": "confirm"}
            ] + problems
        if not problems:
            return "next"
        error = problems[0]["message"]
        error_field = problems[0].get("field")


def disk(app, settings, summary):
    disk_options = []
    for candidate in summary["disks"]:
        label = "{}  {:.0f} GiB  {}".format(
            candidate["path"], candidate["size"] / 1024**3, candidate["model"]
        )
        disk_options.append(label)
    by_label = {label: candidate for label, candidate in zip(disk_options, summary["disks"])}

    home = {
        "disks": [],
        "partitions": [],
        "disk_options": ["no eligible home disk"],
        "partition_options": ["no eligible home partition"],
        "disk_labels": {},
        "partition_labels": {},
    }

    def home_partition_is_luks():
        for candidate in home["partitions"]:
            if candidate["path"] == settings.home_partition:
                return candidate.get("fstype") == "crypto_luks"
        return False

    def home_passphrase_visible():
        if settings.home_mode == "reformat":
            return bool(settings.home_encrypt and not settings.encrypt)
        if settings.home_mode == "existing":
            return home_partition_is_luks()
        return False

    def current_home_disk():
        for label, candidate in home["disk_labels"].items():
            if candidate["path"] == settings.home_disk:
                return label
        return home["disk_options"][0]

    def set_home_disk(label):
        candidate = home["disk_labels"].get(label)
        if candidate:
            settings.home_disk = candidate["path"]

    def current_home_partition():
        for label, candidate in home["partition_labels"].items():
            if candidate["path"] == settings.home_partition:
                return label
        return home["partition_options"][0]

    def set_home_partition(label):
        candidate = home["partition_labels"].get(label)
        if candidate:
            settings.home_partition = candidate["path"]

    def ensure_home_disk():
        paths_available = {candidate["path"] for candidate in home["disks"]}
        if settings.home_disk not in paths_available:
            settings.home_disk = home["disks"][0]["path"] if home["disks"] else ""

    def ensure_home_partition():
        paths_available = {candidate["path"] for candidate in home["partitions"]}
        if settings.home_partition not in paths_available:
            settings.home_partition = (
                home["partitions"][0]["path"] if home["partitions"] else ""
            )

    def refresh_home():
        try:
            home["disks"], home["partitions"] = preflight.home_candidates(settings.disk)
        except (OSError, ValueError, subprocess.SubprocessError):
            home["disks"], home["partitions"] = [], []
        home["disk_labels"] = {
            "{}  {:.0f} GiB  {}".format(
                candidate["path"], candidate["size"] / 1024**3, candidate["model"]
            ): candidate
            for candidate in home["disks"]
        }
        home["partition_labels"] = {
            "{}  {:.0f} GiB  {}".format(
                candidate["path"],
                candidate["size"] / 1024**3,
                "LUKS"
                if candidate["fstype"] == "crypto_luks"
                else candidate["fstype"],
            ): candidate
            for candidate in home["partitions"]
        }
        home["disk_options"][:] = list(home["disk_labels"]) or ["no eligible home disk"]
        home["partition_options"][:] = (
            list(home["partition_labels"]) or ["no eligible home partition"]
        )
        if settings.home_mode == "reformat":
            ensure_home_disk()
        elif settings.home_mode == "existing":
            ensure_home_partition()

    def set_home_mode(value):
        settings.home_mode = value
        if value == "reformat":
            settings.home_partition = ""
            ensure_home_disk()
        elif value == "existing":
            settings.home_disk = ""
            settings.home_encrypt = False
            ensure_home_partition()
        else:
            settings.home_disk = ""
            settings.home_partition = ""
            settings.home_encrypt = False
            settings.home_passphrase = ""

    def current_disk():
        for label, candidate in by_label.items():
            if candidate["path"] == settings.disk:
                return label
        return disk_options[0] if disk_options else "none"

    def set_disk(label):
        candidate = by_label.get(label)
        if candidate:
            settings.disk = candidate["path"]
            settings.extras["disk_real"] = candidate["real"]
            settings.extras["disk_size"] = candidate["size"]
            refresh_home()

    if disk_options and not settings.disk:
        set_disk(disk_options[0])
    else:
        refresh_home()

    fields = [
        tui.Field("firmware", "Firmware", "choice", lambda: settings.firmware,
                  lambda value: setattr(settings, "firmware", value),
                  list(settings_module.FIRMWARE_CHOICES),
                  "detected from the running machine"),
        tui.Field("disk", "Target disk", "choice", current_disk, set_disk,
                  disk_options or ["no eligible disk"]),
        tui.Field("disk_mode", "Disk mode", "choice", lambda: settings.disk_mode,
                  lambda value: setattr(settings, "disk_mode", value),
                  ["erase", "free"],
                  "erase wipes the disk; free uses unallocated space only"),
        tui.Field("free", "Free space", "info",
                  lambda: disk_module.describe_free_region(settings)),
        tui.Field("filesystem", "Filesystem", "choice", lambda: settings.filesystem,
                  lambda value: setattr(settings, "filesystem", value),
                  list(settings_module.FILESYSTEMS)),
        tui.Field("home_mode", "Home drive", "choice", lambda: settings.home_mode,
                  set_home_mode, list(settings_module.HOME_MODES),
                  help="none keeps the root home; reformat wipes a whole disk"),
        tui.Field("home_disk", "Home disk", "choice", current_home_disk, set_home_disk,
                  home["disk_options"],
                  visible=lambda: settings.home_mode == "reformat"),
        tui.Field("home_partition", "Home partition", "choice",
                  current_home_partition, set_home_partition,
                  home["partition_options"],
                  visible=lambda: settings.home_mode == "existing"),
        tui.Field("home_filesystem", "Home filesystem", "choice",
                  lambda: settings.home_filesystem,
                  lambda value: setattr(settings, "home_filesystem", value),
                  list(settings_module.FILESYSTEMS),
                  visible=lambda: settings.home_mode == "reformat"),
        tui.Field("home_encrypt", "Encrypt home", "bool",
                  lambda: settings.home_encrypt,
                  lambda value: setattr(settings, "home_encrypt", value),
                  visible=lambda: settings.home_mode == "reformat",
                  help="LUKS2 on the home partition; reuses the root passphrase when root is encrypted"),
        tui.Field("home_key_note", "Home key", "info",
                  lambda: "uses the root passphrase",
                  visible=lambda: settings.home_mode == "reformat"
                  and settings.home_encrypt
                  and settings.encrypt),
        tui.Field("home_passphrase", "Home passphrase", "secret",
                  lambda: settings.home_passphrase,
                  lambda value: setattr(settings, "home_passphrase", value),
                  visible=home_passphrase_visible,
                  help="required with plain root; empty uses the root passphrase when root is encrypted"),
        tui.Field("swap", "Swap", "choice", lambda: settings.swap,
                  lambda value: setattr(settings, "swap", value),
                  list(settings_module.SWAP_CHOICES)),
        tui.Field("encrypt", "Encrypt root", "bool", lambda: settings.encrypt,
                  lambda value: setattr(settings, "encrypt", value),
                  help="LUKS2 on the root partition; swap is not encrypted"),
        tui.Field("passphrase", "Passphrase", "secret", lambda: settings.passphrase,
                  lambda value: setattr(settings, "passphrase", value)),
        tui.Field("serial_console", "Serial console", "bool", lambda: settings.serial_console,
                  lambda value: setattr(settings, "serial_console", value),
                  help="also start a getty on ttyS0 in the installed system"),
        tui.Field("final_action", "When finished", "choice", lambda: settings.final_action,
                  lambda value: setattr(settings, "final_action", value),
                  ["reboot", "poweroff"]),
    ]
    if not disk_options:
        app.message(
            "No eligible disk",
            "No internal disk of at least 30 GiB is available.\n\n"
            + "\n".join("{}: {}".format(path, reason) for path, reason in summary["skipped"]),
            "press enter to quit",
        )
        return "quit"
    return run_screen(
        app,
        "Disk",
        fields,
        "disk",
        settings,
        "Free space installs alongside existing systems without shrinking them.",
    )


def summary(app, settings):
    region = disk_module.resolve_free_region(settings)
    settings.extras["free_region"] = region

    def home_encryption():
        if settings.home_mode == "reformat":
            if not settings.home_encrypt:
                return "none"
            if settings.encrypt:
                return "LUKS2 (root passphrase)"
            return "LUKS2"
        if settings.home_mode == "existing":
            if disk_module.blkid(settings.home_partition).lower() != "crypto_luks":
                return "none"
            if settings.encrypt:
                home_secret = settings.home_passphrase or ""
                if home_secret and home_secret != settings.passphrase:
                    return "LUKS2 (root key added)"
                return "LUKS2 (root passphrase)"
            return "LUKS2"
        return "none"

    rows = [
        ("Template", settings.template_repository()),
        ("Branch", settings.template_branch or "default"),
        ("Origin", settings.origin_url or "none"),
        ("Locale", settings.locale),
        ("Keymap", settings.keymap),
        ("Timezone", settings.timezone),
        ("Hostname", settings.hostname),
        ("User", "{} ({})".format(settings.username, settings.fullname or settings.username)),
        ("Shell", settings.shell),
        ("Firmware", settings.firmware),
        ("Disk", settings.disk),
        ("Disk mode", settings.disk_mode),
        ("Region", "whole disk" if settings.disk_mode == "erase" else disk_module.describe_region(region)),
        ("Filesystem", settings.filesystem),
        ("Home drive", settings.home_mode),
        ("Home disk", settings.home_disk or "not selected"),
        ("Home partition", settings.home_partition or "not selected"),
        ("Home filesystem", settings.home_filesystem),
        ("Home encryption", home_encryption()),
        ("Swap", settings.swap),
        ("Encryption", "LUKS2 root" if settings.encrypt else "none"),
        ("Serial console", "yes" if settings.serial_console else "no"),
        ("Finished", settings.final_action),
    ]

    def row_visibility(label):
        if label in ("Home disk", "Home filesystem"):
            return lambda: settings.home_mode == "reformat"
        if label == "Home partition":
            return lambda: settings.home_mode == "existing"
        if label == "Home encryption":
            return lambda: settings.home_mode != "none"
        return None

    fields = [
        tui.Field("summary{}".format(index), label, "info",
                  (lambda value=value: value), visible=row_visibility(label))
        for index, (label, value) in enumerate(rows)
    ]
    return run_screen(
        app,
        "Summary",
        fields,
        "summary",
        settings,
        "The target disk is written only after the final confirmation.",
    )
