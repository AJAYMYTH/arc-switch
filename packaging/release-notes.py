#!/usr/bin/python3
"""Validate a release tag and emit its section from CHANGELOG.md."""

import argparse
import re
from pathlib import Path


def notes_for(tag, changelog, spec, backend):
    match = re.fullmatch(r"v(\d+\.\d+\.\d+)", tag)
    if not match:
        raise ValueError("Release tags must use vMAJOR.MINOR.PATCH.")
    version = match[1]
    spec_version = re.search(r"^Version:[ \t]+(\S+)", spec, re.MULTILINE)
    app_version = re.search(r'^VERSION = "(\d+\.\d+\.\d+)"$', backend, re.MULTILINE)
    if not spec_version or not app_version or {spec_version[1], app_version[1]} != {version}:
        raise ValueError(f"Tag {tag} must match the RPM spec and app version.")

    heading = re.compile(rf"^## \[{re.escape(version)}\](?:[ \t]+-[^\n]+)?[ \t]*$", re.MULTILINE)
    sections = list(heading.finditer(changelog))
    if len(sections) != 1:
        raise ValueError(f"Expected one CHANGELOG.md section for {version}.")
    tail = changelog[sections[0].end():]
    next_section = re.search(r"^## ", tail, re.MULTILINE)
    notes = tail[:next_section.start()].strip() if next_section else tail.strip()
    if not notes:
        raise ValueError(f"The changelog section for {version} is empty.")
    return notes


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("tag")
    args = parser.parse_args()
    root = Path(__file__).resolve().parent.parent
    try:
        print(notes_for(args.tag, (root / "CHANGELOG.md").read_text(),
                        (root / "packaging/arc-switch.spec").read_text(),
                        (root / "backend.py").read_text()))
    except (OSError, ValueError) as error:
        parser.exit(1, f"{error}\n")


if __name__ == "__main__":
    main()
