"""The one settings record shared by the TUI, the engine and scripted runs."""

import json
import os
import re
import subprocess
import zoneinfo
from dataclasses import asdict, dataclass, field, fields

from . import home as home_module, paths

FILESYSTEMS = ("ext4", "btrfs", "xfs", "f2fs")
HOME_MODES = home_module.HOME_MODES
SWAP_CHOICES = ("none", "small", "suspend")
DISK_MODES = ("erase", "free")
FIRMWARE_CHOICES = ("efi", "bios")
FINAL_ACTIONS = ("reboot", "poweroff")

USERNAME_RE = re.compile(r"[a-z_][a-z0-9_-]*")
HOSTNAME_RE = re.compile(r"[A-Za-z0-9]([A-Za-z0-9-]*[A-Za-z0-9])?")
TIMEZONE_RE = re.compile(r"[A-Za-z][A-Za-z0-9_+-]*(/[A-Za-z0-9_+-]+)*")
LOCALE_RE = re.compile(r"[A-Za-z]{2,3}_[A-Za-z]{2,4}(\.[A-Za-z0-9-]+)?")
KEYMAP_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]*")


@dataclass
class Settings:
    template_url: str = ""
    template_token: str = ""
    template_branch: str = ""
    origin_url: str = ""
    origin_token: str = ""

    locale: str = paths.DEFAULT_LOCALE
    keymap: str = paths.DEFAULT_KEYMAP
    timezone: str = paths.DEFAULT_TIMEZONE
    hostname: str = paths.DEFAULT_HOSTNAME

    username: str = paths.DEFAULT_USERNAME
    fullname: str = ""
    password: str = ""
    shell: str = paths.DEFAULT_SHELL

    firmware: str = "efi"
    disk: str = ""
    disk_mode: str = "erase"
    disk_free_start: int = 0
    disk_free_end: int = 0
    filesystem: str = "ext4"
    home_mode: str = "none"
    home_disk: str = ""
    home_partition: str = ""
    home_filesystem: str = "ext4"
    home_encrypt: bool = False
    home_passphrase: str = ""
    swap: str = "none"
    encrypt: bool = False
    passphrase: str = ""
    serial_console: bool = False

    clone_relative: str = paths.DEFAULT_CLONE_RELATIVE
    final_action: str = "reboot"

    extras: dict = field(default_factory=dict)

    @classmethod
    def field_names(cls):
        return [item.name for item in fields(cls)]

    def to_json(self):
        return json.dumps(asdict(self), indent=2) + "\n"

    @classmethod
    def from_json(cls, text):
        known = set(cls.field_names())
        payload = json.loads(text)
        return cls(**{key: value for key, value in payload.items() if key in known})

    @classmethod
    def load(cls, path):
        return cls.from_json(open(path, encoding="utf-8").read())

    def save(self, path):
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(self.to_json())

    def template_repository(self):
        """The repository the engine will install."""
        if self.template_url.strip():
            return self.template_url.strip()
        return "ojuny-minimal-template (embedded)"


def timezone_names():
    """The zone names available on this system, or an empty list."""
    try:
        return sorted(zoneinfo.available_timezones())
    except (OSError, zoneinfo.ZoneInfoNotFoundError):
        return []


def _require(problems, screen, condition, message, field=None):
    if not condition:
        problems.append({"screen": screen, "message": message, "field": field})


def _valid_branch(branch):
    """True when git accepts the branch name; an empty branch means default."""
    if not branch:
        return True
    try:
        result = subprocess.run(
            ["git", "check-ref-format", "--branch", branch],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
    except OSError:
        return False
    return result.returncode == 0


def _on_target_disk(device, disk):
    """True when device is the disk or one of its partitions."""
    if not device or not disk:
        return False
    real_device = os.path.realpath(device)
    real_disk = os.path.realpath(disk)
    if real_device == real_disk:
        return True
    if not real_device.startswith(real_disk):
        return False
    suffix = real_device[len(real_disk):]
    if suffix.startswith("p"):
        suffix = suffix[1:]
    return suffix.isdigit()


def validate(settings, firmware_available=None):
    """Return a list of {screen, message, field} problems. Empty means valid."""
    problems = []

    _require(
        problems,
        "template",
        not settings.template_token or settings.template_url.startswith(
            ("http://", "https://")
        ),
        "a template token needs an HTTP(S) URL",
        "template_token",
    )
    _require(
        problems,
        "template",
        _valid_branch(settings.template_branch),
        "branch must be a valid git branch name",
        "template_branch",
    )
    _require(
        problems,
        "origin",
        not settings.origin_token or settings.origin_url.startswith(("http://", "https://")),
        "an origin token needs an HTTP(S) URL",
        "origin_token",
    )

    _require(
        problems,
        "system",
        bool(LOCALE_RE.fullmatch(settings.locale)),
        "locale must look like en_US.UTF-8",
        "locale",
    )
    _require(
        problems,
        "system",
        bool(KEYMAP_RE.fullmatch(settings.keymap)),
        "keymap must be a console keymap name such as us",
        "keymap",
    )
    zones = timezone_names()
    timezone_valid = (
        settings.timezone in zones
        if zones
        else bool(TIMEZONE_RE.fullmatch(settings.timezone))
    )
    _require(
        problems,
        "system",
        timezone_valid,
        "timezone must be one of the listed zones or UTC",
        "timezone",
    )
    _require(
        problems,
        "system",
        bool(HOSTNAME_RE.fullmatch(settings.hostname)),
        "hostname must start and end with a letter or digit",
        "hostname",
    )
    _require(
        problems,
        "system",
        bool(USERNAME_RE.fullmatch(settings.username)),
        "username must start with a lower case letter or underscore",
        "username",
    )
    _require(
        problems,
        "system",
        settings.username != "root",
        "the user account must not be root",
        "username",
    )
    _require(
        problems,
        "system",
        len(settings.password) >= 8,
        "password must be at least 8 characters",
        "password",
    )
    _require(
        problems,
        "system",
        settings.shell in paths.SHELLS,
        "shell must be one of {}".format(", ".join(paths.SHELLS)),
        "shell",
    )

    _require(problems, "disk", settings.disk != "", "select a target disk", "disk")
    _require(
        problems,
        "disk",
        settings.disk_mode in DISK_MODES,
        "disk mode must be erase or free",
        "disk_mode",
    )
    _require(
        problems,
        "disk",
        settings.filesystem in FILESYSTEMS,
        "filesystem must be one of {}".format(", ".join(FILESYSTEMS)),
        "filesystem",
    )
    _require(
        problems,
        "disk",
        settings.home_mode in HOME_MODES,
        "home drive must be one of {}".format(", ".join(HOME_MODES)),
        "home_mode",
    )
    if settings.home_mode == "reformat":
        _require(
            problems,
            "disk",
            bool(settings.home_disk),
            "select a home disk",
            "home_disk",
        )
        _require(
            problems,
            "disk",
            settings.home_filesystem in FILESYSTEMS,
            "home filesystem must be one of {}".format(", ".join(FILESYSTEMS)),
            "home_filesystem",
        )
        _require(
            problems,
            "disk",
            not _on_target_disk(settings.home_disk, settings.disk),
            "the home disk must not be the target disk",
            "home_disk",
        )
    elif settings.home_mode == "existing":
        _require(
            problems,
            "disk",
            bool(settings.home_partition),
            "select an existing home partition",
            "home_partition",
        )
        _require(
            problems,
            "disk",
            not _on_target_disk(settings.home_partition, settings.disk),
            "the home partition must not be on the target disk",
            "home_partition",
        )
    _require(
        problems,
        "disk",
        not (settings.home_encrypt and not settings.encrypt)
        or len(settings.home_passphrase or "") >= 8,
        "home encryption passphrase must be at least 8 characters",
        "home_passphrase",
    )
    _require(
        problems,
        "disk",
        settings.swap in SWAP_CHOICES,
        "swap must be one of {}".format(", ".join(SWAP_CHOICES)),
        "swap",
    )
    _require(
        problems,
        "disk",
        not settings.encrypt or len(settings.passphrase) >= 8,
        "encryption passphrase must be at least 8 characters",
        "passphrase",
    )
    if firmware_available is not None:
        _require(
            problems,
            "disk",
            settings.firmware == firmware_available,
            "this machine booted {}, so firmware must be {}".format(
                firmware_available, firmware_available
            ),
            "firmware",
        )
    _require(
        problems,
        "disk",
        settings.final_action in FINAL_ACTIONS,
        "final action must be reboot or poweroff",
        "final_action",
    )
    _require(
        problems,
        "disk",
        bool(re.fullmatch(r"repos(?:/[A-Za-z0-9._-]+)+", settings.clone_relative)),
        "repository path must be a relative path such as repos/nix-flake",
        "clone_relative",
    )
    return problems
