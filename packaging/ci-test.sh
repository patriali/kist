#!/bin/sh
# Run the test suite inside a distribution's container or root filesystem.
# Usage: ci-test.sh SOURCE_DIR   (run as root; installs only what the tests need)
set -eu
source_dir=$1
restic_version=0.19.1

if command -v apk >/dev/null; then
    apk add --no-cache python3 py3-pip curl bzip2
elif command -v apt-get >/dev/null; then
    export DEBIAN_FRONTEND=noninteractive
    apt-get -o APT::Sandbox::User=root update
    apt-get -o APT::Sandbox::User=root install -y --no-install-recommends \
        python3 python3-venv ca-certificates curl bzip2
elif command -v dnf >/dev/null; then
    # RHEL 8 ships Python 3.6 as python3.
    if grep -q '^VERSION_ID="8' /etc/os-release; then
        dnf install -y python39 bzip2
    else
        dnf install -y python3 bzip2
    fi
    command -v curl >/dev/null || dnf install -y curl
elif command -v zypper >/dev/null; then
    zypper --non-interactive install python3 curl bzip2
elif command -v pacman >/dev/null; then
    pacman -Sy --noconfirm --needed python curl bzip2
elif command -v xbps-install >/dev/null; then
    xbps-install -Syu xbps || true
    xbps-install -y python3 python3-pip curl bzip2
else
    echo "unknown distribution" >&2
    exit 1
fi

python=$(command -v python3.9 || command -v python3)
case $(uname -m) in
    x86_64) arch=amd64 sum=f415415624dcc452f2a02b8c33641791a8c6d6d3b65bbb3543fcf9a25151585c ;;
    aarch64) arch=arm64 sum=a5f64aaab53d51e311fa3829124c5b703f2d14cf187d8640b6be3b2b49376465 ;;
    *) echo "unsupported CPU" >&2; exit 1 ;;
esac

work=$(mktemp -d)
cp -r "$source_dir/." "$work/src"
cd "$work"
curl -sSfL -o restic.bz2 \
    "https://github.com/restic/restic/releases/download/v$restic_version/restic_${restic_version}_linux_$arch.bz2"
echo "$sum  restic.bz2" | sha256sum -c -
bunzip2 restic.bz2
chmod 755 restic

"$python" -m venv venv
venv/bin/pip install -q pytest pytest-xdist
cd src
PDBACKUP_TEST_RESTIC="$work/restic" "$work/venv/bin/python" -m pytest -q -n auto -p no:cacheprovider
"$python" packaging/build_zipapp.py "$work/pdbackup.pyz"
sh packaging/e2e.sh "$work/pdbackup.pyz" "$work/restic" "$python"
