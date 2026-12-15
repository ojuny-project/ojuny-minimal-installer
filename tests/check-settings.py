#!/usr/bin/env python3
"""Settings validation and JSON round-trip checks."""

import sys

from oj_installer import settings as settings_module

FAILURES = []


def check(name, condition, detail=""):
    if not condition:
        FAILURES.append("{}: {}".format(name, detail or "failed"))


def problems(record, firmware=None):
    return {item["screen"] for item in settings_module.validate(record, firmware)}


def fields(record, screen):
    return {
        item.get("field")
        for item in settings_module.validate(record)
        if item["screen"] == screen
    }


def base():
    return settings_module.Settings(
        username="user",
        hostname="ojuny",
        password="password12",
        disk="/dev/disk/by-id/disk",
        disk_mode="erase",
    )


def main():
    # INVENTORY: settings.3.8
    # INVENTORY: settings.5.6
    # INVENTORY: checks.13.1
    record = base()
    check("valid settings", problems(record) == set(), str(problems(record)))

    # INVENTORY: settings.3.1
    # INVENTORY: settings.3.5
    # INVENTORY: checks.13.2
    record = base()
    record.template_token = "token"
    check("token needs http", "template" in problems(record))
    check("token problem names the field", "template_token" in fields(record, "template"))
    # INVENTORY: settings.3.4
    record.template_url = "git@example.com:x/y"
    check("token rejects ssh", "template" in problems(record))

    # INVENTORY: settings.3.6
    record = base()
    record.origin_token = "token"
    check("origin token needs http", "origin" in problems(record))

    # INVENTORY: settings.4.7
    # INVENTORY: settings.4.12
    # INVENTORY: checks.13.3
    record = base()
    record.username = "Root"
    check("username rules", "system" in problems(record))
    # INVENTORY: settings.4.5
    record = base()
    record.hostname = "-bad"
    check("hostname rules", "system" in problems(record))
    # INVENTORY: settings.4.10
    record = base()
    record.password = "short"
    check("password length", "system" in problems(record))
    check("password applies to every install", "password" in fields(record, "system"))

    # INVENTORY: settings.4.3
    record = base()
    record.timezone = "No Such Zone"
    check("timezone rules", "system" in problems(record))

    # INVENTORY: settings.5.1
    # INVENTORY: settings.5.10
    # INVENTORY: checks.13.4
    record = base()
    record.disk = ""
    check("disk required", "disk" in problems(record))
    # INVENTORY: settings.5.3
    record = base()
    record.filesystem = "zfs"
    check("filesystem rules", "disk" in problems(record))
    # INVENTORY: settings.5.5
    record = base()
    record.encrypt = True
    record.passphrase = "short"
    check("passphrase length", "disk" in problems(record))
    record.passphrase = "longenough"
    check("encryption valid", problems(record) == set(), str(problems(record)))

    # INVENTORY: settings.5.7
    # INVENTORY: checks.13.5
    record = base()
    check("firmware mismatch", "disk" in problems(record, firmware="bios"))

    # INVENTORY: settings.5.11
    # INVENTORY: checks.13.8
    record = base()
    record.home_mode = "reformat"
    record.home_disk = "/dev/vdb"
    check("reformat home is valid", problems(record) == set(), str(problems(record)))
    record.home_disk = ""
    check("reformat needs a home disk", "home_disk" in fields(record, "disk"))
    record.home_disk = "/dev/vda"
    record.disk = "/dev/vda"
    check("home disk must differ from the target disk",
          "home_disk" in fields(record, "disk"))
    record = base()
    record.home_mode = "reformat"
    record.home_disk = "/dev/vdb"
    record.home_filesystem = "zfs"
    check("home filesystem rules", "home_filesystem" in fields(record, "disk"))
    # INVENTORY: settings.5.12
    record = base()
    record.home_mode = "existing"
    record.home_partition = "/dev/vdb1"
    check("existing home is valid", problems(record) == set(), str(problems(record)))
    record.home_partition = ""
    check("existing home needs a partition",
          "home_partition" in fields(record, "disk"))
    record.home_partition = "/dev/vda1"
    record.disk = "/dev/vda"
    check("existing home must not be on the target disk",
          "home_partition" in fields(record, "disk"))
    record = base()
    record.home_mode = "bogus"
    check("home mode rules", "home_mode" in fields(record, "disk"))

    # INVENTORY: settings.5.13
    record = base()
    record.home_mode = "reformat"
    record.home_disk = "/dev/vdb"
    record.home_encrypt = True
    record.home_passphrase = "short"
    check("home encryption needs a long passphrase",
          "home_passphrase" in fields(record, "disk"))
    record.home_passphrase = ""
    check("plain-root home encryption needs a passphrase",
          "home_passphrase" in fields(record, "disk"))
    record.home_passphrase = "password12"
    check("encrypted reformat home is valid",
          problems(record) == set(), str(problems(record)))
    record.home_encrypt = False
    record.home_passphrase = ""
    check("plain reformat home needs no passphrase",
          problems(record) == set(), str(problems(record)))

    record = base()
    record.home_mode = "reformat"
    record.home_disk = "/dev/vdb"
    record.encrypt = True
    record.passphrase = "rootpass12"
    record.home_encrypt = True
    record.home_passphrase = ""
    check("encrypted root shares its passphrase with reformat home",
          problems(record) == set(), str(problems(record)))

    # INVENTORY: settings.5.14
    record = base()
    record.home_mode = "existing"
    record.home_partition = "/dev/vdb1"
    check("plain existing home needs no passphrase",
          problems(record) == set(), str(problems(record)))
    record.home_encrypt = True
    check("plain-root home encryption is always validated",
          "home_passphrase" in fields(record, "disk"))
    record = base()
    record.home_mode = "existing"
    record.home_partition = "/dev/vdb1"
    record.encrypt = True
    record.passphrase = "rootpass12"
    check("encrypted root allows an empty existing home passphrase",
          problems(record) == set(), str(problems(record)))

    # INVENTORY: settings.7.1
    # INVENTORY: checks.13.6
    record = base()
    record.template_url = "https://example.com/x"
    check("repository label", record.template_repository() == "https://example.com/x")
    # INVENTORY: settings.7.2
    check("embedded label", base().template_repository() == "ojuny-minimal-template (embedded)")

    # INVENTORY: settings.2.2
    # INVENTORY: settings.2.3
    # INVENTORY: checks.13.7
    record = base()
    record.fullname = "Test User"
    record.home_encrypt = True
    record.home_passphrase = "password12"
    round_trip = settings_module.Settings.from_json(record.to_json())
    check("json round trip", round_trip.to_json() == record.to_json())
    check("json keeps home encryption",
          round_trip.home_encrypt and round_trip.home_passphrase == "password12")
    check("json ignores unknown keys",
          settings_module.Settings.from_json('{"mode": "bundled"}').to_json()
          == settings_module.Settings().to_json())

    if FAILURES:
        for failure in FAILURES:
            print(failure, file=sys.stderr)
        return 1
    print("settings: ok")
    return 0


if __name__ == "__main__":
    sys.exit(main())
