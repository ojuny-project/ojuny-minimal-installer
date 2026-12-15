#!/usr/bin/env python3
"""The optional /home step: command sequences, safety and normalization."""

import json
import os
import sys
import tempfile
from pathlib import Path

from oj_installer import (
    disk,
    home,
    paths,
    postinstall,
    preflight,
    settings as settings_module,
    template,
)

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
                children=[
                    part_node("/dev/vdc1", "ext4"),
                    part_node("/dev/vdc2", "crypto_LUKS"),
                ],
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
        self.inputs = []
        self.on_run = None

    def set(self, owner, name, value):
        self.originals.append((owner, name, getattr(owner, name)))
        setattr(owner, name, value)

    def apply(self, live=None, mounted=None, blkid="ext4", uuids=None, on_run=None):
        if callable(blkid):
            detected = blkid
        elif isinstance(blkid, dict):
            detected = lambda device: blkid.get(device, "unknown")
        else:
            detected = lambda device: blkid
        self.on_run = on_run
        self.set(preflight, "block_report", lambda: report())
        self.set(preflight, "live_medium_disks", lambda: set(live or []))
        self.set(preflight, "is_mounted", lambda path: path in set(mounted or []))
        self.set(disk, "blkid", detected)
        self.set(disk, "uuid", lambda device: (uuids or {}).get(device, ""))
        self.set(disk, "run", self.run)
        self.set(disk, "wait_for_device", lambda device: None)
        return self

    def run(self, command, input_text=None):
        self.calls.append(list(command))
        self.inputs.append(input_text)
        if self.on_run is not None:
            self.on_run(list(command), input_text)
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
        expect_error("encrypted reformat needs a long passphrase",
                     base(home_encrypt=True, home_passphrase="short"),
                     "at least 8 characters")
        check("encrypted reformat with a passphrase is valid",
              home.validate(base(home_encrypt=True,
                                 home_passphrase="password12")) is True)
        check("encrypted root shares its passphrase with reformat home",
              home.validate(base(encrypt=True, passphrase="rootpass12",
                                 home_encrypt=True, home_passphrase="")) is True)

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

        disk.blkid = lambda device: "crypto_LUKS"
        expect_error("existing LUKS needs a passphrase",
                     base(home_mode="existing", home_disk="",
                          home_partition="/dev/vdc2"),
                     "requires a passphrase")
        check("existing LUKS with a passphrase is valid",
              home.validate(base(home_mode="existing", home_disk="",
                                 home_partition="/dev/vdc2",
                                 home_passphrase="secret")) is True)
        check("existing LUKS with encrypted root uses the root passphrase",
              home.validate(base(home_mode="existing", home_disk="",
                                 home_partition="/dev/vdc2",
                                 encrypt=True, passphrase="rootpass12",
                                 home_passphrase="")) is True)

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
        check("plain reformat is not encrypted",
              value.extras.get("home_encrypt") is False, value.extras)
        check("plain reformat has no mapper",
              value.extras.get("home_mapper") is None, value.extras)
    finally:
        patch.restore()


@with_target
def check_reformat_encrypted(target):
    patch = Patch().apply(
        uuids={
            "/dev/vdb1": "luks-parent-uuid",
            home.MAPPER_PATH: "inner-fs-uuid",
        }
    )
    try:
        value = base(home_encrypt=True, home_passphrase="password12")
        home.prepare(value, None)
        expected = [
            ["sgdisk", "--zap-all", "/dev/vdb"],
            ["sgdisk", "--new=1:0:0", "--typecode=1:8300", "/dev/vdb"],
            ["partprobe", "/dev/vdb"],
            ["udevadm", "settle"],
            ["cryptsetup", "luksFormat", "--type", "luks2", "--batch-mode",
             "--key-file", "-", "/dev/vdb1"],
            ["cryptsetup", "open", "--key-file", "-", "/dev/vdb1", "crypthome"],
            ["mkfs.ext4", "-F", "-L", "ojuny-home", "/dev/mapper/crypthome"],
            ["mount", "-t", "ext4", "/dev/mapper/crypthome", str(target / "home")],
        ]
        check("encrypted reformat command sequence", patch.calls == expected, patch.calls)
        check("luksFormat and open receive the passphrase",
              patch.inputs[4] == "password12" and patch.inputs[5] == "password12",
              patch.inputs)
        check("encrypted reformat records encryption",
              value.extras.get("home_encrypt") is True, value.extras)
        check("encrypted reformat records the mapper",
              value.extras.get("home_mapper") == home.MAPPER_PATH, value.extras)
        check("encrypted reformat records the parent UUID",
              value.extras.get("home_parent_uuid") == "luks-parent-uuid", value.extras)
        check("encrypted reformat records the inner UUID",
              value.extras.get("home_uuid") == "inner-fs-uuid", value.extras)
    finally:
        patch.restore()


@with_target
def check_reformat_encrypted_root(target):
    patch = Patch().apply(
        uuids={
            "/dev/vdb1": "luks-parent-uuid",
            home.MAPPER_PATH: "inner-fs-uuid",
        }
    )
    try:
        value = base(
            encrypt=True,
            passphrase="rootpass12",
            home_encrypt=True,
            home_passphrase="otherpass12",
        )
        home.prepare(value, None)
        expected = [
            ["sgdisk", "--zap-all", "/dev/vdb"],
            ["sgdisk", "--new=1:0:0", "--typecode=1:8300", "/dev/vdb"],
            ["partprobe", "/dev/vdb"],
            ["udevadm", "settle"],
            ["cryptsetup", "luksFormat", "--type", "luks2", "--batch-mode",
             "--key-file", "-", "/dev/vdb1"],
            ["cryptsetup", "open", "--key-file", "-", "/dev/vdb1", "crypthome"],
            ["mkfs.ext4", "-F", "-L", "ojuny-home", "/dev/mapper/crypthome"],
            ["mount", "-t", "ext4", "/dev/mapper/crypthome", str(target / "home")],
        ]
        check("root-shared reformat command sequence",
              patch.calls == expected, patch.calls)
        check("root-shared reformat uses the root passphrase",
              patch.inputs[4] == "rootpass12" and patch.inputs[5] == "rootpass12",
              patch.inputs)
        check("root-shared reformat records the key source",
              value.extras.get("home_key_source") == "root"
              and value.extras.get("home_root_key_added") is False, value.extras)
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
        check("plain existing is not encrypted",
              value.extras.get("home_encrypt") is False, value.extras)
    finally:
        patch.restore()


@with_target
def check_existing_luks(target):
    patch = Patch().apply(
        blkid={
            "/dev/vdc2": "crypto_LUKS",
            home.MAPPER_PATH: "btrfs",
        },
        uuids={
            "/dev/vdc2": "luks-parent-uuid",
            home.MAPPER_PATH: "inner-fs-uuid",
        },
    )
    try:
        value = base(home_mode="existing", home_disk="",
                     home_partition="/dev/vdc2", home_passphrase="secret")
        home.prepare(value, None)
        expected = [
            ["cryptsetup", "open", "--key-file", "-", "/dev/vdc2", "crypthome"],
            ["mount", "-t", "btrfs", "/dev/mapper/crypthome", str(target / "home")],
        ]
        check("existing LUKS opens then mounts", patch.calls == expected, patch.calls)
        check("existing LUKS receives the passphrase", patch.inputs == ["secret", None],
              patch.inputs)
        check("existing LUKS records encryption",
              value.extras.get("home_encrypt") is True, value.extras)
        check("existing LUKS records the mapper",
              value.extras.get("home_mapper") == home.MAPPER_PATH, value.extras)
        check("existing LUKS records the parent UUID",
              value.extras.get("home_parent_uuid") == "luks-parent-uuid", value.extras)
        check("existing LUKS records the inner filesystem and UUID",
              value.extras.get("home_filesystem") == "btrfs"
              and value.extras.get("home_uuid") == "inner-fs-uuid", value.extras)
    finally:
        patch.restore()


@with_target
def check_existing_luks_root(target):
    for label, home_secret in (("empty", ""), ("equal", "rootpass12")):
        patch = Patch().apply(
            blkid={
                "/dev/vdc2": "crypto_LUKS",
                home.MAPPER_PATH: "ext4",
            },
            uuids={
                "/dev/vdc2": "luks-parent-uuid",
                home.MAPPER_PATH: "inner-fs-uuid",
            },
        )
        try:
            value = base(
                home_mode="existing",
                home_disk="",
                home_partition="/dev/vdc2",
                encrypt=True,
                passphrase="rootpass12",
                home_passphrase=home_secret,
            )
            home.prepare(value, None)
            expected = [
                ["cryptsetup", "open", "--key-file", "-", "/dev/vdc2", "crypthome"],
                ["mount", "-t", "ext4", "/dev/mapper/crypthome", str(target / "home")],
            ]
            check("existing LUKS {} root opens with root".format(label),
                  patch.calls == expected, patch.calls)
            check("existing LUKS {} root receives the root passphrase".format(label),
                  patch.inputs == ["rootpass12", None], patch.inputs)
            check("existing LUKS {} root does not add a key".format(label),
                  value.extras.get("home_key_source") == "root"
                  and value.extras.get("home_root_key_added") is False, value.extras)
        finally:
            patch.restore()


@with_target
def check_existing_luks_root_different(target):
    observed = {}

    def inspect(command, input_text):
        if command[:2] == ["cryptsetup", "luksAddKey"]:
            key_path = command[-1]
            observed["path"] = key_path
            observed["exists"] = os.path.exists(key_path)
            observed["mode"] = os.stat(key_path).st_mode & 0o777
            with open(key_path, encoding="utf-8") as handle:
                observed["content"] = handle.read()

    patch = Patch().apply(
        blkid={
            "/dev/vdc2": "crypto_LUKS",
            home.MAPPER_PATH: "ext4",
        },
        uuids={
            "/dev/vdc2": "luks-parent-uuid",
            home.MAPPER_PATH: "inner-fs-uuid",
        },
        on_run=inspect,
    )
    try:
        value = base(
            home_mode="existing",
            home_disk="",
            home_partition="/dev/vdc2",
            encrypt=True,
            passphrase="rootpass12",
            home_passphrase="homepass12",
        )
        home.prepare(value, None)
        add_key = patch.calls[1]
        check("existing LUKS different passphrase opens then adds the root key",
              patch.calls[:2] == [
                  ["cryptsetup", "open", "--key-file", "-", "/dev/vdc2", "crypthome"],
                  ["cryptsetup", "luksAddKey", "--batch-mode", "--key-file", "-",
                   "/dev/vdc2", add_key[-1]],
              ], patch.calls)
        check("luksAddKey uses the home passphrase on stdin",
              patch.inputs[:2] == ["homepass12", "homepass12"], patch.inputs)
        check("the root key file is mode 0600 and holds the root passphrase",
              observed.get("exists") is True
              and observed.get("mode") == 0o600
              and observed.get("content") == "rootpass12", observed)
        check("the temporary root key file is deleted",
              "path" in observed and not os.path.exists(observed["path"]), observed)
        check("mount happens after the key is added",
              patch.calls[2] == ["mount", "-t", "ext4", "/dev/mapper/crypthome",
                                 str(target / "home")], patch.calls)
        check("adding the root key is recorded",
              value.extras.get("home_key_source") == "home"
              and value.extras.get("home_root_key_added") is True, value.extras)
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


def check_unmount_encrypted():
    patch = Patch().apply()
    original = preflight.mount_source
    value = base(home_encrypt=True, home_passphrase="password12")
    value.extras["home_encrypt"] = True
    try:
        preflight.mount_source = lambda mountpoint: "/dev/mapper/crypthome"
        check("encrypted unmount removes the home mount", home.unmount(value) is True)
        check("unmount runs umount then closes the mapper",
              patch.calls == [
                  ["umount", str(paths.TARGET / "home")],
                  ["cryptsetup", "close", "crypthome"],
              ], patch.calls)

        patch.calls.clear()
        preflight.mount_source = lambda mountpoint: ""
        check("encrypted unmount closes an unmounted mapper",
              home.unmount(value) is True)
        check("close is still after the absent mount",
              patch.calls == [["cryptsetup", "close", "crypthome"]], patch.calls)
    finally:
        preflight.mount_source = original
        patch.restore()


def check_report():
    value = base(home_mode="existing", home_disk="",
                 home_partition="/dev/vdc2", home_passphrase="secret",
                 encrypt=True, passphrase="rootsecret")
    value.extras.update(
        {
            "home_filesystem": "btrfs",
            "home_encrypt": True,
            "home_key_source": "home",
            "home_root_key_added": True,
            "home_mapper": home.MAPPER_PATH,
            "home_parent_uuid": "luks-parent-uuid",
            "home_uuid": "inner-fs-uuid",
        }
    )

    class Engine:
        pass

    engine = Engine()
    engine.settings = value
    original_report = paths.INSTALL_REPORT
    original_output = template.output
    original_revision = template.template_revision
    directory = tempfile.TemporaryDirectory()
    paths.INSTALL_REPORT = Path(directory.name) / "report.json"
    template.output = lambda command: "revision"
    template.template_revision = lambda: "revision"
    try:
        postinstall.write_report(
            engine, "/staging", "ojuny", "/home/user/repos/nix-flake"
        )
        text = paths.INSTALL_REPORT.read_text(encoding="utf-8")
        report = json.loads(text)
        check("report records home encryption", report.get("home_encrypt") is True, report)
        check("report records the mapper",
              report.get("home_mapper") == home.MAPPER_PATH, report)
        check("report records the parent UUID",
              report.get("home_parent_uuid") == "luks-parent-uuid", report)
        check("report records the inner filesystem and UUID",
              report.get("home_filesystem") == "btrfs"
              and report.get("home_uuid") == "inner-fs-uuid"
              and report.get("home_inner_uuid") == "inner-fs-uuid", report)
        check("report records the home key source and root key flag",
              report.get("home_key_source") == "home"
              and report.get("home_root_key_added") is True, report)
        check("report never contains either passphrase",
              "secret" not in text and "rootsecret" not in text, text)
    finally:
        paths.INSTALL_REPORT = original_report
        template.output = original_output
        template.template_revision = original_revision
        directory.cleanup()


def main():
    check_validation()
    check_no_mode()
    check_formats()
    check_reformat()
    check_reformat_encrypted()
    check_reformat_encrypted_root()
    check_existing()
    check_existing_luks()
    check_existing_luks_root()
    check_existing_luks_root_different()
    check_normalize()
    check_unmount()
    check_unmount_encrypted()
    check_report()
    if FAILURES:
        for failure in FAILURES:
            print(failure, file=sys.stderr)
        return 1
    print("home: ok")
    return 0


if __name__ == "__main__":
    sys.exit(main())
