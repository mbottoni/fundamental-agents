#!/usr/bin/env python3
"""
Check that an image holds exactly the locked Python packages.

    docker run --rm <image> pip freeze | ops/check-packages.py backend/requirements.txt

A package that is missing, extra or at another version fails. Entries with an
environment marker (`; sys_platform == 'win32'`) may be absent.
"""

import re
import sys


def normal(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def read(lines) -> dict[str, tuple[str, bool]]:
    """name -> (version, has an environment marker)"""
    found = {}
    for line in lines:
        match = re.match(r"([A-Za-z0-9_.-]+)(?:\[[^\]]*\])?==([^\s;\\]+)(.*)", line)
        if match:
            found[normal(match[1])] = (match[2], ";" in match[3])
        elif line.strip() and not line.startswith((" ", "#")):
            sys.exit(f"Not a pinned package: {line.strip()}")
    return found


def main() -> None:
    with open(sys.argv[1]) as f:
        locked = read(f)
    installed = read(sys.stdin)
    if not locked or not installed:
        sys.exit("Nothing to compare: one of the two lists is empty.")

    problems = [
        f"{name} {version} is installed but not locked"
        for name, (version, _) in installed.items()
        if name not in locked
    ]
    for name, (version, optional) in locked.items():
        if name in installed:
            if installed[name][0] != version:
                problems.append(f"{name}: locked {version}, installed {installed[name][0]}")
        elif not optional:
            problems.append(f"{name} {version} is locked but not installed")

    if problems:
        sys.exit("\n".join(sorted(problems)))
    print(f"{len(installed)} packages, all as locked")


if __name__ == "__main__":
    main()
