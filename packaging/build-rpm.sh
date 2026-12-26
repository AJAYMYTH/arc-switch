#!/bin/sh
set -eu
cd "$(dirname "$0")/.."
root=$(pwd -P)
version=$(awk '$1 == "Version:" { print $2; exit }' packaging/arc-switch.spec)
test -n "$version"
build=$(mktemp -d)
trap 'rm -rf "$build"' EXIT HUP INT TERM
mkdir -p "$build/SOURCES" "$build/RPMS" "$root/dist"
tar --transform "s,^,arc-switch-$version/," -czf "$build/SOURCES/arc-switch-$version.tar.gz" \
    README.md CHANGELOG.md LICENSE arc-switch.py backend.py hardware_scene.py data packaging tests
rpmbuild -bb --define "_topdir $build" --define "_tmppath $build" --define "__python3 /usr/bin/python3" packaging/arc-switch.spec
find "$build/RPMS" -name '*.rpm' -exec cp -t "$root/dist" -- {} +
