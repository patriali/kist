import json

import pytest
from conftest import Sandbox

from pdbackup import doctor, system

VERSION = 'echo "Proton Drive CLI cli-drive@0.9.0+75612299"'


def _tools(box: Sandbox, info: str = "exit 0", restic: str = "0.19.1") -> None:
    box.stub("restic", f'echo "restic {restic} compiled with go1.26.0"')
    box.stub(
        "proton-drive",
        f'if [ "$1" = version ]; then {VERSION}; exit 0; fi\n'
        f'echo "$PROTON_DRIVE_CREDENTIALS_STORE $PROTON_DRIVE_LOG_LEVEL $*" >> "$HOME/calls"\n'
        f"{info}",
    )
    box.env["DBUS_SESSION_BUS_ADDRESS"] = "unix:path=/nonexistent"
    box.write(
        box.user_config,
        "[profile.default]\npaths = ['~']\n"
        "[profile.default.repository]\nmin_free_space = '1B'\n"
        "[profile.default.remote]\npath = '/my-files/Backups/box'\n",
    )


def _checks(box: Sandbox) -> "tuple[int, dict[str, dict[str, str]]]":
    run = box.run("doctor", "--json")
    return run.code, {check["name"]: check for check in json.loads(run.out)["checks"]}


def test_healthy_and_touches_only_the_configured_folder(box: Sandbox) -> None:
    _tools(box)
    code, checks = _checks(box)
    assert code == 0, checks
    assert checks["login"]["status"] == "ok"
    calls = (box.home / "calls").read_text().splitlines()
    assert calls == ["keychain INFO filesystem info --json /my-files/Backups/box"]


def test_nothing_installed(box: Sandbox) -> None:
    code, checks = _checks(box)
    assert code == 1
    assert "not found" in checks["restic"]["message"]
    assert "not found" in checks["proton-drive"]["message"]
    assert checks["login"]["status"] == "skip"


@pytest.mark.parametrize(
    ("stderr", "code", "status"),
    [
        ("You need to login first", 5, "fail"),
        ("Failed to load session from secrets (x): locked", 5, "fail"),
        ("Node not found: box", 0, "ok"),
        ("something else", 1, "fail"),
    ],
)
def test_login_states(box: Sandbox, stderr: str, code: int, status: str) -> None:
    _tools(box, info=f'echo "{stderr}" >&2; exit 1')
    got, checks = _checks(box)
    assert (got, checks["login"]["status"]) == (code, status)


def test_hanging_cli(box: Sandbox, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(doctor, "LOGIN_TIMEOUT", 0.5)
    _tools(box, info="/bin/sleep 30")
    code, checks = _checks(box)
    assert code == 1
    assert "did not answer" in checks["login"]["message"]


def test_old_restic(box: Sandbox) -> None:
    _tools(box, restic="0.16.4")
    code, checks = _checks(box)
    assert code == 1
    assert "too old" in checks["restic"]["message"]


def test_password_file_mode(box: Sandbox) -> None:
    _tools(box)
    secret = box.write(box.home / "pw", "s3cret")
    secret.chmod(0o644)
    box.env["PDBACKUP_REPOSITORY_PASSWORD_FILE"] = str(secret)
    code, checks = _checks(box)
    assert code == 4 and "chmod 600" in checks["password"]["message"]
    secret.chmod(0o600)
    assert _checks(box)[0] == 0


def test_broken_config_is_reported(box: Sandbox) -> None:
    box.write(box.user_config, "nonsense = 1")
    code, checks = _checks(box)
    assert code == 4
    assert checks["configuration"]["status"] == "fail"
    assert "restic" in checks


def test_plain_output(box: Sandbox) -> None:
    _tools(box)
    assert "ok    restic: 0.19.1" in box.run("doctor").out
    assert "restic" not in box.run("doctor", "--quiet").out


def test_instructions_follow_the_machine() -> None:
    def make(manager: str, machine: str, musl: bool, avx2: "bool | None") -> system.System:
        return system.System("x", (), manager, machine, musl, avx2)

    alpine = make("apk", "aarch64", True, None)
    assert "apk add restic" in system.restic_instructions(alpine)
    assert "/0.9.0/linux-arm64-musl/proton-drive" in system.proton_instructions(alpine)
    old = make("dnf", "x86_64", False, False)
    assert "EPEL" in system.restic_instructions(old)
    assert "lacks AVX2" in system.proton_instructions(old)
    assert "no proton-drive build" in system.proton_instructions(
        make("apt-get", "riscv64", False, None)
    )


def test_os_release(box: Sandbox) -> None:
    file = box.write(box.home / "os-release", '# c\nID=alpine\nID_LIKE="a b"\nBROKEN="\n')
    values = system.read_os_release((box.home / "missing", file))
    assert values["ID"] == "alpine" and values["ID_LIKE"] == "a b"
