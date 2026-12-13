#!/usr/bin/env python3
"""The optional /home step: command sequences, safety and normalization."""

import os
import sys
import tempfile
from pathlib import Path

from oj_installer import disk, home, paths, preflight, settings as settings_module

FAILURES = []
GIB = 1024**3


def check(name, condition, detail=""):
    if not condition:
        FAILURES.append("{}: {}".format(name, detail or "failed"))


def disk_node(path, size=100 * GIB, **extra):
    node = {
        "type": "disk",
        "path": path,
        "name": os.path.basename(path),
        "size": str(size),
        "rm": False,
        "ro": False,
        "tran": "sata",
        "model": "test",
    }
    node.update(extra)
    return node


def part_node(path, fstype, mountpoints=None, **extra):
    node = {
        "type": "part",
        "path": path,
        "name": os.path.basename(path),
        "size": str(20 * GIB),
        "fstype": fstype,
        "mountpoints": mountpoints or [],
        "parttype": "",
        "label": "",
    }
    node.update(extra)
    return node


def report():
    return {
        "blockdevices": [
            disk_node(
                "/dev/vda",
                children=[
                    part_node("/dev/vda1", "vfat", ["/boot"],
                              parttype=home.ESP_TYPE),
                    part_node("/dev/vda2", "ext4", ["/"]),
                ],
            ),
            disk_node("/dev/vdb"),
            disk_node(
                "/dev/vdc",
                children=[part_node("/dev/vdc1", "ext4")],
            ),
            disk_node("/dev/vdd", tran="usb"),
            disk_node(
                "/dev/vde",
                children=[part_node("/dev/vde1", "ext4", ["/mnt/data"])],
            ),
            disk_node(
                "/dev/vdf",
                children=[part_node("/dev/vdf1", "vfat", parttype=home.ESP_TYPE)],
            ),
        ]
    }


def base(**extra):
    values = {
        "disk": "/dev/vda",
        "username": "user",
        "home_mode": "reformat",
        "home_disk": "/dev/vdb",
        "home_filesystem": "ext4",
    }
    values.update(extra)
    return settings_module.Settings(**values)


class Patch:
    def __init__(self):
        self.originals = []
        self.calls = []

    def set(self, owner, name, value):
        self.originals.append((owner, name, getattr(owner, name)))
        setattr(owner, name, value)

    def apply(self, live=None, mounted=None, blkid="ext4"):
        self.set(preflight, "block_report", lambda: report())
        self.set(preflight, "live_medium_disks", lambda: set(live or []))
        self.set(preflight, "is_mounted", lambda path: path in set(mounted or []))
        self.set(disk, "blkid", lambda device: blkid)
        self.set(disk, "run", self.run)
        self.set(disk, "wait_for_device", lambda device: None)
        return self

    def run(self, command, input_text=None):
        self.calls.append(list(command))
        return ""

    def restore(self):
        for owner, name, original in reversed(self.originals):
            setattr(owner, name, original)


def with_target(function):
    """Run function with an isolated /mnt tree."""

    def wrapped():
        original = paths.TARGET
        original_passwd = paths.TARGET_PASSWD
        directory = tempfile.TemporaryDirectory()
        paths.TARGET = Path(directory.name)
        paths.TARGET_PASSWD = Path(directory.name) / "etc/passwd"
        try:
            return function(Path(directory.name))
        finally:
            paths.TARGET = original
            paths.TARGET_PASSWD = original_passwd
            directory.cleanup()

    return wrapped


def expect_error(name, value, fragment):
    try:
        home.validate(value)
    except home.HomeError as error:
        check(name, fragment in str(error), str(error))
        return
    check(name, False, "no error")


def check_validation():
    patch = Patch().apply(blkid="ext4")
    try:
        # INVENTORY: home.1.1
        expect_error("a partition is not a reformat target",
                     base(home_disk="/dev/vdc1"), "reformat requires a whole disk")
        expect_error("the target disk is refused",
                     base(home_disk="/dev/vda"), "root disk")
        expect_error("a mounted disk is refused",
                     base(home_disk="/dev/vde"), "mounted device")
        expect_error("a USB disk is refused",
                     base(home_disk="/dev/vdd"), "removable or USB")
        expect_error("an unsupported home filesystem is refused",
                     base(home_filesystem="zfs"), "home filesystem must be")

        existing = base(home_mode="existing", home_disk="", home_partition="/dev/vdc1")
        check("a supported existing partition is valid", home.validate(existing) is True)
        expect_error("a whole disk is not an existing partition",
                     base(home_mode="existing", home_disk="", home_partition="/dev/vdb"),
                     "existing home requires a partition")
        expect_error("an existing partition on the target disk is refused",
                     base(home_mode="existing", home_disk="",
                          home_partition="/dev/vda2"), "root disk")
        expect_error("an ESP is refused",
                     base(home_mode="existing", home_disk="",
                          home_partition="/dev/vdf1"), "EFI system partition")
        expect_error("a mounted existing partition is refused",
                     base(home_mode="existing", home_disk="",
                          home_partition="/dev/vde1"), "mounted device")

        disk.blkid = lambda device: "vfat"
        expect_error("an unsupported existing filesystem is refused",
                     base(home_mode="existing", home_disk="",
                          home_partition="/dev/vdc1"),
                     "existing /home must be")
    finally:
        patch.restore()


def check_no_mode():
    patch = Patch().apply()
    try:
        check("none is a no-op", home.prepare(base(home_mode="none")) is None)
        check("none runs no commands", patch.calls == [], patch.calls)
    finally:
        patch.restore()


def check_formats():
    expected = {
        "ext4": ["mkfs.ext4", "-F", "-L", "ojuny-home", "/dev/vdb1"],
        "btrfs": ["mkfs.btrfs", "-f", "-L", "ojuny-home", "/dev/vdb1"],
        "xfs": ["mkfs.xfs", "-f", "-L", "ojuny-home", "/dev/vdb1"],
        "f2fs": ["mkfs.f2fs", "-f", "-l", "ojuny-home", "/dev/vdb1"],
    }
    for filesystem, command in expected.items():
        patch = Patch()
        patch.set(disk, "run", patch.run)
        try:
            home.format_home("/dev/vdb1", filesystem)
        finally:
            patch.restore()
        check("{} formats a home partition".format(filesystem),
              patch.calls == [command], patch.calls)


@with_target
def check_reformat(target):
    patch = Patch().apply()
    try:
        value = base()
        home.prepare(value, None)
        expected = [
            ["sgdisk", "--zap-all", "/dev/vdb"],
            ["sgdisk", "--new=1:0:0", "--typecode=1:8300", "/dev/vdb"],
            ["partprobe", "/dev/vdb"],
            ["udevadm", "settle"],
            ["mkfs.ext4", "-F", "-L", "ojuny-home", "/dev/vdb1"],
            ["mount", "-t", "ext4", "/dev/vdb1", str(target / "home")],
        ]
        check("reformat command sequence", patch.calls == expected, patch.calls)
        check("reformat records the home partition",
              value.extras.get("home_partition") == "/dev/vdb1", value.extras)
    finally:
        patch.restore()


@with_target
def check_existing(target):
    patch = Patch().apply(blkid="xfs")
    try:
        value = base(home_mode="existing", home_disk="", home_partition="/dev/vdc1",
                     home_filesystem="xfs")
        home.prepare(value, None)
        expected = [
            ["mount", "-t", "xfs", "/dev/vdc1", str(target / "home")],
        ]
        check("existing mounts without formatting", patch.calls == expected, patch.calls)
        check("existing keeps the detected filesystem",
              value.extras.get("home_filesystem") == "xfs", value.extras)
    finally:
        patch.restore()


@with_target
def check_normalize(target):
    mount = target / "home"
    mount.mkdir()
    (mount / "lost+found").mkdir()
    (mount / ".cache").mkdir()
    (mount / "olduser").mkdir()
    (mount / "olduser" / "file").write_text("data", encoding="utf-8")

    chowns = []
    original_chown = home.chown_tree
    original_home = home.target_home
    home.chown_tree = lambda path, uid, gid: chowns.append((str(path), uid, gid))
    patch = Patch().apply()
    try:
        result = home.normalize(base(), None)
        check("one differing directory is renamed",
              result == mount / "user" and (mount / "user" / "file").exists(), result)
        check("renamed home is mode 0700", (mount / "user").stat().st_mode & 0o777 == 0o700)
        check("renamed home is chowned to 1000:100",
              chowns == [(str(mount / "user"), 1000, 100)], chowns)
        check("lost+found and hidden directories are ignored",
              not (mount / "lost+found" / "user").exists())

        empty = target / "empty"
        empty.mkdir()
        home.target_home = lambda: empty
        home.normalize(base(), None)
        check("an empty home gets the user directory", (empty / "user").is_dir())

        multiple = target / "multiple"
        (multiple / "alice").mkdir(parents=True)
        (multiple / "bob").mkdir()
        home.target_home = lambda: multiple
        try:
            home.normalize(base(), None)
        except home.HomeError as error:
            check("multiple directories stop with a named error",
                  "multiple user directories" in str(error)
                  and "alice, bob" in str(error), str(error))
        else:
            check("multiple directories stop with a named error", False, "no error")

        matched = target / "matched"
        (matched / "user").mkdir(parents=True)
        (matched / "other").mkdir()
        home.target_home = lambda: matched
        home.normalize(base(), None)
        check("an existing username wins over other directories",
              (matched / "user").is_dir() and (matched / "other").is_dir())
    finally:
        home.target_home = original_home
        home.chown_tree = original_chown
        patch.restore()


def check_unmount():
    patch = Patch().apply()
    original = preflight.mount_source
    try:
        preflight.mount_source = lambda mountpoint: "/dev/vdb1"
        check("unmount removes the home mount", home.unmount() is True)
        check("unmount runs umount", patch.calls == [["umount", str(paths.TARGET / "home")]],
              patch.calls)
        preflight.mount_source = lambda mountpoint: ""
        check("unmount ignores an absent mount", home.unmount() is False)
    finally:
        preflight.mount_source = original
        patch.restore()


def main():
    check_validation()
    check_no_mode()
    check_formats()
    check_reformat()
    check_existing()
    check_normalize()
    check_unmount()
    if FAILURES:
        for failure in FAILURES:
            print(failure, file=sys.stderr)
        return 1
    print("home: ok")
    return 0


if __name__ == "__main__":
    sys.exit(main())
