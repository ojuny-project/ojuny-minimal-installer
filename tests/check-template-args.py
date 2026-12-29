#!/usr/bin/env python3
"""A repository URL prepares its clone in place; the embedded template is copied."""

import sys

from oj_installer import paths, settings as settings_module, template

FAILURES = []


def check(name, condition, detail=""):
    if not condition:
        FAILURES.append("{}: {}".format(name, detail or "failed"))


class Reporter:
    def log(self, text):
        pass


def capture(settings):
    calls = []
    original_available = template.helper_available
    original_run = template.run_template_app
    template.helper_available = lambda staging, name: True
    template.run_template_app = lambda staging, name, arguments: calls.append(
        (staging, name, list(arguments))
    )
    try:
        prepared = template.prepare_with_helper(
            "/staging", settings, "/home/user/repos/nix-flake", "26.11", "hash", Reporter()
        )
    finally:
        template.helper_available = original_available
        template.run_template_app = original_run
    return prepared, calls


def capture_seed(available):
    calls = []
    original_available = template.helper_available
    original_run = template.run_template_app
    template.helper_available = lambda staging, name: (
        available and name == "seed-home"
    )
    template.run_template_app = lambda staging, name, arguments: calls.append(
        (staging, name, list(arguments))
    )
    try:
        ran = template.seed_home(
            "/staging",
            "/mnt/home/user",
            "/home/user/repos/nix-flake",
            "user",
            "ojuny",
            "zsh",
            Reporter(),
        )
    finally:
        template.helper_available = original_available
        template.run_template_app = original_run
    return ran, calls


def main():
    # INVENTORY: template.7.4
    # INVENTORY: template.7.9
    # INVENTORY: checks.8.1
    settings = settings_module.Settings(template_url="https://example.com/template")
    prepared, calls = capture(settings)
    check("a URL runs prepare-repo", prepared is True)
    check("a URL runs prepare-repo once", len(calls) == 1, calls)
    if calls:
        arguments = calls[0][2]
        check("a URL uses the staged root", arguments[:2] == ["--root", "/staging"], arguments)
        check("a URL does not copy the template into itself",
              "--template" not in arguments, arguments)
        # INVENTORY: checks.8.3
        check("a URL passes the account", "--username" in arguments, arguments)

    # INVENTORY: template.7.3
    # INVENTORY: checks.8.2
    embedded = settings_module.Settings()
    prepared, calls = capture(embedded)
    check("the embedded template runs prepare-repo", prepared is True)
    if calls:
        arguments = calls[0][2]
        check("the embedded template copies from the live input",
              "--template" in arguments
              and arguments[arguments.index("--template") + 1] == str(paths.LIVE_TEMPLATE),
              arguments)

    ran, calls = capture_seed(False)
    check("a template without seed-home is left alone", ran is False)
    check("no seed-home app means no call", calls == [], calls)

    ran, calls = capture_seed(True)
    check("a template with seed-home runs it", ran is True)
    check("seed-home runs once", len(calls) == 1, calls)
    if calls:
        check("seed-home runs from the staged flake",
              calls[0][:2] == ("/staging", "seed-home"), calls)
        check("seed-home receives the contract arguments",
              calls[0][2] == [
                  "--home", "/mnt/home/user",
                  "--flake-path", "/home/user/repos/nix-flake",
                  "--username", "user",
                  "--hostname", "ojuny",
                  "--shell", "zsh",
              ], calls[0][2])

    if FAILURES:
        for failure in FAILURES:
            print(failure, file=sys.stderr)
        return 1
    print("template-args: ok")
    return 0


if __name__ == "__main__":
    sys.exit(main())
