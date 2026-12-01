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


def partition(path, fstype, mountpoints):
    return {
        "type": "part",
        "path": path,
        "fstype": fstype,
        "mountpoints": mountpoints,
    }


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
        ]
    }
    eligible, skipped = candidates(report, live=[os.path.realpath("/dev/sdg")])
    paths = {item["path"] for item in eligible}
    reasons = dict(skipped)

    check("a disk with an existing ESP is eligible", "/dev/sda" in paths, paths)
    check("a disk with existing data is eligible", "/dev/sde" in paths, paths)
    check("a mounted partition is skipped",
          reasons.get("/dev/sdb") == "contains a mounted partition", reasons)
    check("a small disk is skipped",
          reasons.get("/dev/sdc") == "smaller than 30 GiB", reasons)
    check("a USB disk is skipped", reasons.get("/dev/sdd") == "USB or external", reasons)
    check("a removable disk is skipped", reasons.get("/dev/sdf") == "removable", reasons)
    check("the live medium is skipped", reasons.get("/dev/sdg") == "the live medium", reasons)

    if FAILURES:
        for failure in FAILURES:
            print(failure, file=sys.stderr)
        return 1
    print("disk-candidates: ok")
    return 0


if __name__ == "__main__":
    sys.exit(main())
