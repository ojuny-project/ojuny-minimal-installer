#!/usr/bin/env python3
"""Layout planner checks. Runs without a disk."""

import sys

from oj_installer import disk, paths

GIB = 1024**3
FAILURES = []


def check(name, condition, detail=""):
    if not condition:
        FAILURES.append("{}: {}".format(name, detail or "failed"))


def expect_error(name, start, end, sector, swap):
    try:
        disk.plan_layout(start, end, sector, swap)
    except disk.DiskError:
        return
    FAILURES.append("{}: expected DiskError".format(name))


def positions(layout):
    return [(part["role"], part["start"], part["end"]) for part in layout]


def main():
    sectors = 512
    start = 2048
    end = 30 * GIB // sectors + start
    # INVENTORY: checks.10.1
    layout = disk.plan_layout(start, end, sectors, 0)
    check("three partitions", len(layout) == 3, str(positions(layout)))
    # INVENTORY: disk.1.1
    check("roles", [part["role"] for part in layout] == [
        disk.ROLE_BIOS_BOOT, disk.ROLE_ESP, disk.ROLE_ROOT
    ])
    # INVENTORY: disk.1.2
    check("bios boot 1 MiB", layout[0]["size"] == paths.BIOS_BOOT_BYTES)
    # INVENTORY: disk.1.3
    check("esp 4 GiB", layout[1]["size"] == paths.ESP_BYTES)
    # INVENTORY: disk.1.4
    check("root ends at region end", layout[2]["end"] == end)
    # INVENTORY: disk.1.5
    check("contiguous", all(
        layout[index]["end"] + 1 == layout[index + 1]["start"] for index in range(2)
    ))
    # INVENTORY: disk.1.14
    check("root is the remainder", layout[2]["size"] == (end - layout[2]["start"] + 1) * sectors)

    # INVENTORY: disk.1.8
    # INVENTORY: checks.10.2
    layout = disk.plan_layout(start, end, sectors, 4 * GIB)
    check("swap added", len(layout) == 4)
    check("swap 4 GiB", layout[2]["size"] == 4 * GIB)

    # INVENTORY: disk.2.3
    # INVENTORY: checks.10.3
    layout = disk.plan_layout(start, start + 60 * GIB // sectors, sectors, disk.swap_bytes("suspend", 16 * GIB))
    check("suspend swap is RAM size", layout[2]["size"] == 16 * GIB)
    # INVENTORY: disk.2.4
    # INVENTORY: checks.10.4
    check("suspend swap rounds up", disk.swap_bytes("suspend", 3 * GIB) == 4 * GIB)

    # INVENTORY: disk.1.7
    # INVENTORY: checks.10.5
    layout = disk.plan_layout(1000, end, sectors, 0)
    check("start is aligned", layout[0]["start"] == paths.ALIGN_SECTORS)

    # INVENTORY: disk.1.12
    # INVENTORY: checks.10.6
    layout = disk.plan_layout(start, end, 4096, 4 * GIB)
    check("4k sector esp", layout[1]["size"] == paths.ESP_BYTES)
    check("4k sector alignment", layout[0]["start"] % paths.ALIGN_SECTORS == 0)

    # INVENTORY: disk.1.9
    # INVENTORY: disk.1.10
    # INVENTORY: disk.1.11
    # INVENTORY: checks.10.7
    expect_error("region too small", start, start + 10 * GIB // sectors, sectors, 0)
    expect_error("empty region", start, start, sectors, 0)
    expect_error("zero sector size", start, end, 0, 0)

    # INVENTORY: disk.3.2
    # INVENTORY: checks.10.8
    check("free region description", "GiB" in disk.describe_region(
        {"start": 2048, "end": 2048 + 1024, "bytes": 1024 * 512}
    ))
    # INVENTORY: disk.3.1
    check("no region", disk.describe_region(None) == "not selected")

    if FAILURES:
        for failure in FAILURES:
            print(failure, file=sys.stderr)
        return 1
    print("layout-plan: ok")
    return 0


if __name__ == "__main__":
    sys.exit(main())
