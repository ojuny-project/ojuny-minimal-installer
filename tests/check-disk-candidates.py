#!/usr/bin/env python3
"""A disk with existing partitions is a valid target; unsafe disks are skipped."""

import os
import sys

from oj_installer import preflight

FAILURES = []
GIB = 1024**3


def check(name, condition, detail=""):
    if not condition:
        FAILURES.append("{}: {}".format(name, detail or "failed"))


def disk(path, size, **extra):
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


def partition(path, fstype, mountpoints, **extra):
    node = {
        "type": "part",
        "path": path,
        "fstype": fstype,
        "mountpoints": mountpoints,
        "size": str(20 * GIB),
    }
    node.update(extra)
    return node


def candidates(report, live=None):
    originals = {
        "block_report": preflight.block_report,
        "live_medium_disks": preflight.live_medium_disks,
        "is_mounted": preflight.is_mounted,
        "stable_disk_path": preflight.stable_disk_path,
    }
    preflight.block_report = lambda: report
    preflight.live_medium_disks = lambda: set(live or [])
    preflight.is_mounted = lambda path: False
    preflight.stable_disk_path = lambda path: path
    try:
        return preflight.disk_candidates()
    finally:
        for name, original in originals.items():
            setattr(preflight, name, original)


def home_candidates(report, target, live=None):
    originals = {
        "block_report": preflight.block_report,
        "live_medium_disks": preflight.live_medium_disks,
        "is_mounted": preflight.is_mounted,
        "stable_disk_path": preflight.stable_disk_path,
    }
    preflight.block_report = lambda: report
    preflight.live_medium_disks = lambda: set(live or [])
    preflight.is_mounted = lambda path: False
    preflight.stable_disk_path = lambda path: path
    try:
        return preflight.home_candidates(target)
    finally:
        for name, original in originals.items():
            setattr(preflight, name, original)


def main():
    report = {
        "blockdevices": [
            disk(
                "/dev/sda",
                100 * GIB,
                children=[
                    partition("/dev/sda1", "vfat", [None]),
                    partition("/dev/sda2", "ext4", [None]),
                ],
            ),
            disk(
                "/dev/sdb",
                100 * GIB,
                children=[partition("/dev/sdb1", "ext4", ["/mnt/data"])],
            ),
            disk("/dev/sdc", 20 * GIB),
            disk("/dev/sdd", 100 * GIB, tran="usb"),
            disk("/dev/sde", 100 * GIB),
            disk("/dev/sdf", 100 * GIB, rm=True),
            disk("/dev/sdg", 100 * GIB),
            disk(
                "/dev/sdh",
                100 * GIB,
                children=[
                    partition("/dev/sdh1", "ext4", []),
                    partition("/dev/sdh2", "vfat", [],
                              parttype="c12a7328-f81f-11d2-ba4b-00a0c93ec93b"),
                    partition("/dev/sdh3", "ext4", ["/mnt/data"]),
                    partition("/dev/sdh4", "crypto_LUKS", []),
                    partition("/dev/sdh5", "ntfs", []),
                ],
            ),
        ]
    }
    eligible, skipped = candidates(report, live=[os.path.realpath("/dev/sdg")])
    paths = {item["path"] for item in eligible}
    reasons = dict(skipped)

    # INVENTORY: preflight.4.9
    # INVENTORY: checks.11.1
    check("a disk with an existing ESP is eligible", "/dev/sda" in paths, paths)
    # INVENTORY: preflight.4.10
    # INVENTORY: checks.11.2
    check("a disk with existing data is eligible", "/dev/sde" in paths, paths)
    # INVENTORY: preflight.4.8
    # INVENTORY: checks.11.3
    check("a mounted partition is skipped",
          reasons.get("/dev/sdb") == "contains a mounted partition", reasons)
    # INVENTORY: preflight.4.5
    # INVENTORY: checks.11.4
    check("a small disk is skipped",
          reasons.get("/dev/sdc") == "smaller than 30 GiB", reasons)
    # INVENTORY: preflight.4.4
    # INVENTORY: checks.11.5
    check("a USB disk is skipped", reasons.get("/dev/sdd") == "USB or external", reasons)
    # INVENTORY: preflight.4.2
    # INVENTORY: checks.11.6
    check("a removable disk is skipped", reasons.get("/dev/sdf") == "removable", reasons)
    # INVENTORY: preflight.4.6
    # INVENTORY: checks.11.7
    check("the live medium is skipped", reasons.get("/dev/sdg") == "the live medium", reasons)

    # INVENTORY: preflight.4.11
    # INVENTORY: checks.11.8
    whole, partitions = home_candidates(
        report, "/dev/sda", live=[os.path.realpath("/dev/sdg")]
    )
    whole_paths = {item["path"] for item in whole}
    check("a second whole disk is a home candidate", "/dev/sde" in whole_paths,
          whole_paths)
    check("the target disk is not a home candidate", "/dev/sda" not in whole_paths,
          whole_paths)
    check("a USB home disk is skipped", "/dev/sdd" not in whole_paths, whole_paths)
    check("a removable home disk is skipped", "/dev/sdf" not in whole_paths,
          whole_paths)
    check("the live medium is not a home disk", "/dev/sdg" not in whole_paths,
          whole_paths)
    check("a disk with a mounted child is not a home disk", "/dev/sdb" not in whole_paths,
          whole_paths)

    # INVENTORY: preflight.4.12
    # INVENTORY: checks.11.9
    partition_paths = {item["path"] for item in partitions}
    check("a supported partition is an existing home candidate",
          partition_paths == {"/dev/sdh1", "/dev/sdh4"}, partition_paths)
    check("a LUKS partition is an existing home candidate",
          "/dev/sdh4" in partition_paths, partition_paths)
    luks = {item["path"]: item for item in partitions}.get("/dev/sdh4", {})
    check("a LUKS partition keeps its type", luks.get("fstype") == "crypto_luks", luks)
    check("the target disk partition is refused", "/dev/sda2" not in partition_paths,
          partition_paths)
    check("an ESP is refused", "/dev/sdh2" not in partition_paths, partition_paths)
    check("a mounted partition is refused", "/dev/sdh3" not in partition_paths,
          partition_paths)
    check("an NTFS partition is refused", "/dev/sdh5" not in partition_paths,
          partition_paths)

    if FAILURES:
        for failure in FAILURES:
            print(failure, file=sys.stderr)
        return 1
    print("disk-candidates: ok")
    return 0


if __name__ == "__main__":
    sys.exit(main())
