#!/usr/bin/env python3
"""Reject absolute /bin and /usr/bin paths in the installer.

NixOS has no /bin/bash. Interpreters and helpers are resolved from PATH, which
the ojuny-install wrapper builds from runtimeInputs.
"""

import argparse
import ast
import sys
from pathlib import Path

FORBIDDEN = ("/bin/", "/usr/bin/")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", default=".")
    arguments = parser.parse_args()
    root = Path(arguments.root).resolve()

    failures = []
    for path in sorted((root / "installer").rglob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(tree):
            if isinstance(node, ast.Constant) and isinstance(node.value, str):
                if node.value.startswith(FORBIDDEN):
                    failures.append(
                        "{}:{}: {}".format(path.relative_to(root), node.lineno, node.value)
                    )

    if failures:
        print("Absolute /bin paths are not allowed. Resolve the command from PATH.",
              file=sys.stderr)
        for failure in failures:
            print(failure, file=sys.stderr)
        return 1
    print("live-paths: ok")
    return 0


if __name__ == "__main__":
    sys.exit(main())
