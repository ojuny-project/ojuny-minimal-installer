#!/usr/bin/env python3
"""Build parallelism is capped from memory and CPU count."""

import sys

from oj_installer import install, settings

FAILURES = []
GIB = 1024**3


def check(name, condition, detail=""):
    if not condition:
        FAILURES.append("{}: {}".format(name, detail or "failed"))


def option_value(command, name):
    try:
        index = command.index(name)
    except ValueError:
        return None
    if index + 1 >= len(command):
        return None
    return command[index + 1]


class Reporter:
    def set_phase(self, text):
        pass

    def log(self, text):
        pass

    def advance(self, done, total):
        pass


class FakeProcess:
    def __init__(self):
        self.stdout = []

    def wait(self):
        return 0


def check_table():
    # INVENTORY: checks.12.1
    cases = [
        # INVENTORY: engine.5.1
        (4, 12, (1, 1)),
        (7, 12, (1, 1)),
        # INVENTORY: engine.5.2
        (8, 12, (1, 2)),
        (16, 12, (1, 2)),
        (23, 12, (1, 2)),
        # INVENTORY: engine.5.3
        (24, 12, (1, 4)),
        (47, 12, (1, 4)),
        # INVENTORY: engine.5.4
        (48, 12, (1, 4)),
        (96, 8, (1, 4)),
        (96, 32, (2, 4)),
        (16, 1, (1, 1)),
        # INVENTORY: engine.5.5
        (0, 12, (1, 1)),
    ]
    for memory, cpus, expected in cases:
        actual = install.build_limits(memory * GIB, cpus)
        check(
            "{} GiB on {} CPUs".format(memory, cpus),
            actual == expected,
            "{} != {}".format(actual, expected),
        )
    # INVENTORY: engine.5.6
    # INVENTORY: checks.12.2
    for memory in (4, 16, 64):
        for cpus in (1, 2, 12):
            jobs, cores = install.build_limits(memory * GIB, cpus)
            check("limits are positive", jobs >= 1 and cores >= 1, (jobs, cores))
            # INVENTORY: checks.12.3
            check("cores fit the CPU count", cores <= cpus, (cores, cpus))


def check_command():
    captured = {}
    original_popen = install.subprocess.Popen
    original_limits = install.build_limits

    def fake_popen(command, **kwargs):
        captured["command"] = command
        return FakeProcess()

    install.subprocess.Popen = fake_popen
    install.build_limits = lambda memory, cpus: (1, 2)
    try:
        install.Engine(settings.Settings(), Reporter()).nixos_install("/staging", "ojuny")
    finally:
        install.subprocess.Popen = original_popen
        install.build_limits = original_limits

    command = captured.get("command", [])
    # INVENTORY: engine.5.7
    # INVENTORY: checks.12.4
    check("max-jobs is passed", option_value(command, "max-jobs") == "1", command)
    check("cores is passed", option_value(command, "cores") == "2", command)
    # INVENTORY: engine.5.8
    # INVENTORY: checks.12.5
    check("the build directory is kept",
          option_value(command, "build-dir") == "/nix/var/nix/builds", command)


def main():
    check_table()
    check_command()
    if FAILURES:
        for failure in FAILURES:
            print(failure, file=sys.stderr)
        return 1
    print("build-limits: ok")
    return 0


if __name__ == "__main__":
    sys.exit(main())
