"""What kind of machine this is, and how to install what is missing."""

import os
import platform
import shlex
import shutil
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from .constants import PROTON_DOWNLOAD_BASE, TESTED_PROTON_CLI

# Tool to look for, and the command that installs restic with it.
_PACKAGE_MANAGERS = (
    ("pacman", "sudo pacman -S restic"),
    ("apt-get", "sudo apt-get install restic"),
    ("dnf", "sudo dnf install restic"),
    ("zypper", "sudo zypper install restic"),
    ("apk", "sudo apk add restic"),
    ("xbps-install", "sudo xbps-install -S restic"),
    ("nix-env", "nix-env -iA nixpkgs.restic"),
)


@dataclass(frozen=True)
class System:
    distro: str
    distro_like: "tuple[str, ...]"
    package_manager: Optional[str]
    machine: str
    musl: bool
    avx2: Optional[bool]  # None where it does not apply or cannot be read

    @property
    def arch(self) -> Optional[str]:
        return {"x86_64": "x64", "amd64": "x64", "aarch64": "arm64", "arm64": "arm64"}.get(
            self.machine
        )

    @property
    def cli_build(self) -> Optional[str]:
        if self.arch is None:
            return None
        return f"linux-{self.arch}" + ("-musl" if self.musl else "")


def read_os_release(
    paths: "tuple[Path, ...]" = (Path("/etc/os-release"), Path("/usr/lib/os-release")),
) -> "dict[str, str]":
    for path in paths:
        try:
            text = path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        values = {}
        for line in text.splitlines():
            key, equals, value = line.strip().partition("=")
            if equals and not key.startswith("#"):
                try:
                    values[key] = " ".join(shlex.split(value))
                except ValueError:
                    values[key] = value
        return values
    return {}


def _is_musl() -> bool:
    try:
        return not (os.confstr("CS_GNU_LIBC_VERSION") or "").startswith("glibc")
    except (ValueError, OSError):
        return True


def _has_avx2(cpuinfo: Path = Path("/proc/cpuinfo")) -> Optional[bool]:
    try:
        text = cpuinfo.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None
    for line in text.splitlines():
        if line.startswith("flags"):
            return "avx2" in line.split()
    return None


def which(name: str, env: Mapping[str, str]) -> Optional[str]:
    return shutil.which(name, path=env.get("PATH", os.defpath))


def detect(env: Mapping[str, str]) -> System:
    release = read_os_release()
    machine = platform.machine().lower()
    return System(
        distro=release.get("ID", "unknown"),
        distro_like=tuple(release.get("ID_LIKE", "").split()),
        package_manager=next((tool for tool, _ in _PACKAGE_MANAGERS if which(tool, env)), None),
        machine=machine,
        musl=_is_musl(),
        avx2=_has_avx2() if machine in ("x86_64", "amd64") else None,
    )


def restic_instructions(system: System) -> str:
    command = dict(_PACKAGE_MANAGERS).get(system.package_manager or "")
    upstream = "https://github.com/restic/restic/releases"
    if command is None:
        return f"install restic from your distribution or from {upstream}"
    note = ""
    if system.package_manager == "dnf" and system.distro != "fedora":
        note = " (on RHEL-compatible systems, enable EPEL first)"
    return f"install it with: {command}{note}; newer builds are at {upstream}"


def proton_instructions(system: System) -> str:
    if system.cli_build is None:
        return f"Proton publishes no proton-drive build for this CPU ({system.machine})"
    if system.avx2 is False:
        return (
            "this CPU lacks AVX2 and Proton publishes no baseline build for "
            f"{TESTED_PROTON_CLI}; build the CLI from source: "
            "https://github.com/ProtonDriveApps/sdk/tree/main/cli"
        )
    return (
        f"download {PROTON_DOWNLOAD_BASE}/{TESTED_PROTON_CLI}/{system.cli_build}/proton-drive, "
        f"check its SHA-512 against {PROTON_DOWNLOAD_BASE}/index.html, then install it with: "
        "install -m 755 proton-drive ~/.local/bin/"
    )
