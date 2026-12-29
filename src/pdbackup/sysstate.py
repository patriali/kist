"""Lists of installed packages and enabled services, saved with each backup."""

from collections.abc import Callable, Mapping
from pathlib import Path

from . import proc
from .system import which

Warn = Callable[[str], None]

# File name, then the command whose output is saved.
PACKAGE_COMMANDS: "tuple[tuple[str, tuple[str, ...]], ...]" = (
    ("pacman-native.txt", ("pacman", "-Qqen")),
    ("pacman-aur.txt", ("pacman", "-Qqem")),
    ("apt.txt", ("apt-mark", "showmanual")),
    ("dnf.txt", ("dnf", "repoquery", "--userinstalled", "--qf", "%{name}\n")),
    ("xbps.txt", ("xbps-query", "-m")),
    ("flatpak.txt", ("flatpak", "list", "--app", "--columns=application,origin,installation")),
)


def _capture(env: Mapping[str, str], argv: "tuple[str, ...]", warn: Warn) -> "str | None":
    path = which(argv[0], env)
    if path is None:
        return None
    try:
        result = proc.run([path, *argv[1:]], {**env, "LC_ALL": "C"}, timeout=120)
    except OSError as error:
        warn(f"cannot run {argv[0]}: {error}")
        return None
    # pacman -Q exits 1 when the query matches nothing, such as no AUR packages.
    empty = argv[0] == "pacman" and result.returncode == 1 and not result.stderr.strip()
    if result.returncode != 0 and not empty:
        warn(f"{argv[0]} failed, so its list is not saved: {result.stderr.strip()[:200]}")
        return None
    lines = [line for line in result.stdout.splitlines() if line.strip()]
    return "".join(f"{line}\n" for line in lines)


def _zypper(env: Mapping[str, str], warn: Warn, auto: Path) -> "str | None":
    # zypper cannot list explicit installs: subtract its automatic ones from all.
    if which("zypper", env) is None:
        return None
    installed = _capture(env, ("rpm", "-qa", "--qf", "%{NAME}\n"), warn)
    if installed is None:
        warn("cannot list zypper packages")
        return None
    try:
        dependencies = set(auto.read_text().split())
    except OSError:
        dependencies = set()
    return "".join(f"{n}\n" for n in sorted(installed.split()) if n not in dependencies)


def _apk(env: Mapping[str, str], warn: Warn, world: Path) -> "str | None":
    if which("apk", env) is None:
        return None
    try:
        return world.read_text()
    except OSError as error:
        warn(f"cannot read {world}: {error}")
        return None


def _services(env: Mapping[str, str], warn: Warn, runit: Path) -> "dict[str, str]":
    found: dict[str, str] = {}
    listing = ("list-unit-files", "--state=enabled", "--no-legend", "--no-pager")
    if which("systemctl", env) and Path("/run/systemd/system").is_dir():
        for name, extra in (("services-system.txt", ()), ("services-user.txt", ("--user",))):
            text = _capture(env, ("systemctl", *extra, *listing), warn)
            if text is not None:
                found[name] = text
    if which("rc-update", env):
        text = _capture(env, ("rc-update", "show"), warn)
        if text is not None:
            found["services-openrc.txt"] = text
    if runit.is_dir():
        found["services-runit.txt"] = "".join(f"{p.name}\n" for p in sorted(runit.iterdir()))
    return found


def collect(
    env: Mapping[str, str],
    destination: Path,
    packages: bool,
    services: bool,
    warn: Warn,
    root: Path = Path("/"),
) -> None:
    found: dict[str, str] = {}
    if packages:
        for name, argv in PACKAGE_COMMANDS:
            text = _capture(env, argv, warn)
            if text is not None:
                found[name] = text
        for name, extra in (
            ("zypper.txt", _zypper(env, warn, root / "var/lib/zypp/AutoInstalled")),
            ("apk.txt", _apk(env, warn, root / "etc/apk/world")),
        ):
            if extra is not None:
                found[name] = extra
    if services:
        found.update(_services(env, warn, root / "var/service"))
    destination.mkdir(mode=0o700, parents=True, exist_ok=True)
    for old in destination.glob("*.txt"):
        if old.name not in found:
            old.unlink()
    for name, text in found.items():
        (destination / name).write_text(text, encoding="utf-8")
