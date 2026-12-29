import json
import stat
from pathlib import Path

import pytest
from conftest import Sandbox

from kist.config import SCHEMA, Config, load
from kist.config.schema import TEMPLATE
from kist.config.toml import loads
from kist.errors import ConfigError
from kist.remote_path import RemoteRoot


def _load(box: Sandbox, explicit: "str | None" = None, profile: "str | None" = None) -> Config:
    return load(box.env, explicit, profile, box.system_dir)


def _retries(value: int, profile: str = "default") -> str:
    return f"[profile.{profile}.remote]\nretries = {value}\n"


def test_precedence(box: Sandbox) -> None:
    steps = [
        box.system_dir / "config.toml",
        box.user_config,
        box.system_dir / "conf.d" / "z.toml",
        box.user_config.parent / "conf.d" / "a.toml",
        box.user_config.parent / "conf.d" / "b.toml",
    ]
    assert _load(box)["remote.retries"] == 3
    for value, file in enumerate(steps, 10):
        box.write(file, _retries(value))
        config = _load(box)
        assert config["remote.retries"] == value
        assert config.origins["remote.retries"] == str(file)
    box.env["KIST_REMOTE_RETRIES"] = "99"
    assert _load(box)["remote.retries"] == 99


def test_xdg_config_home_and_explicit_file(box: Sandbox, tmp_path: Path) -> None:
    box.write(box.user_config, _retries(1))
    box.env["XDG_CONFIG_HOME"] = str(tmp_path / "xdg")
    box.write(tmp_path / "xdg" / "kist" / "config.toml", _retries(2))
    assert _load(box)["remote.retries"] == 2
    other = box.write(tmp_path / "other.toml", _retries(5))
    assert _load(box, explicit=str(other))["remote.retries"] == 5
    with pytest.raises(ConfigError, match="not found"):
        _load(box, explicit=str(tmp_path / "missing.toml"))


def test_profiles(box: Sandbox) -> None:
    box.write(box.user_config, _retries(1) + _retries(7, "work"))
    assert _load(box, profile="work")["remote.retries"] == 7
    box.env["KIST_PROFILE"] = "work"
    assert _load(box)["remote.retries"] == 7
    with pytest.raises(ConfigError, match="did you mean 'work'"):
        _load(box, profile="wrok")


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("[profile.default]\nexclud = []", "unknown key 'profile.default.exclud'.*'exclude'"),
        ("[profile.default.remote]\nretrys = 1", "remote.retrys'.*'retries'"),
        ("[profle.default]", "unknown key 'profle'.*'profile'"),
        ("[profile.other]\nbogus = 1", "profile.other.bogus"),
        ("version = 2", "unsupported version"),
        ("version = ", "Invalid"),
        ("[profile.default]\npaths = 'x'", "must be a list of strings"),
        ("[profile.default]\npaths = []", "must not be empty"),
        ("[profile.default.remote]\nretries = true", "must be an integer"),
        ("[profile.default.remote]\nmax_size = 'lots'", "invalid size"),
        ("[profile.default.remote]\nstall_timeout = '5'", "invalid duration"),
        ("[profile.default.remote]\npath = '/my-files'", "below /my-files/"),
        ("[profile.default.remote]\ncredentials_store = 'unsafe_file'", "keychain"),
        ("[profile.default]\nremote = 1", "must be a table"),
        ("[profile.default.hooks]\npre_backup = ['  ']", "empty strings"),
    ],
)
def test_rejects(box: Sandbox, text: str, message: str) -> None:
    box.write(box.user_config, text)
    with pytest.raises(ConfigError, match=message) as caught:
        _load(box)
    assert str(box.user_config) in str(caught.value)


def test_secret_in_password_command_is_not_echoed(box: Sandbox) -> None:
    box.write(box.user_config, "[profile.default.repository]\npassword_command = 'echo hunter2'")
    run = box.run("config", "check")
    assert run.code == 4
    assert "hunter2" not in run.out + run.err


def test_two_password_sources(box: Sandbox) -> None:
    box.write(
        box.user_config,
        "[profile.default.repository]\npassword_command = 'pass show x'\npassword_file = '/x'",
    )
    with pytest.raises(ConfigError, match="only one"):
        _load(box)


def test_environment(box: Sandbox) -> None:
    box.env.update(
        KIST_PATHS="/a:/b",
        KIST_EXCLUDE="[]",
        KIST_EXCLUDE_CACHES="false",
        KIST_HOOKS_PRE_BACKUP='["true a:b"]',
        KIST_LIVE_TEST="1",
    )
    config = _load(box)
    assert config["paths"] == ["/a", "/b"]
    assert config["exclude"] == []
    assert config["exclude_caches"] is False
    assert config["hooks.pre_backup"] == ["true a:b"]


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("KIST_REMOTE_RETRIE", "1"),
        ("KIST_REMOTE_RETRIES", "many"),
        ("KIST_HOOKS_PRE_BACKUP", "a:b"),
        ("KIST_EXCLUDE_CACHES", "maybe"),
    ],
)
def test_bad_environment(box: Sandbox, name: str, value: str) -> None:
    box.env[name] = value
    with pytest.raises(ConfigError, match=name):
        _load(box)


@pytest.mark.parametrize(
    "path",
    [
        "/",
        "/my-files",
        "/my-files/",
        "/my-filesx/a",
        "my-files/a",
        "/trash/a",
        "/my-files/a/../b",
        "/my-files//a",
        "/my-files/a\\/b",
        "/my-files/a\nb",
    ],
)
def test_remote_root_rejects(path: str) -> None:
    with pytest.raises(ConfigError):
        RemoteRoot.parse(path)


def test_remote_paths_cannot_leave_the_root() -> None:
    root = RemoteRoot.parse("/my-files/Backups/host/")
    assert root.path() == "/my-files/Backups/host"
    assert root.path("data", "ab") == "/my-files/Backups/host/data/ab"
    for segment in ("..", ".", "", "a/b", "a\\"):
        with pytest.raises(ConfigError):
            root.path(segment)


def test_template_matches_schema(box: Sandbox) -> None:
    box.write(box.user_config, TEMPLATE)
    config = _load(box)
    assert config.values == {name: key.default for name, key in SCHEMA.items()}
    assert set(config.origins.values()) == {str(box.user_config)}


def test_config_init(box: Sandbox) -> None:
    assert box.run("config", "init", "--dry-run").code == 0
    assert not box.user_config.exists()
    assert box.run("config", "init").code == 0
    assert stat.S_IMODE(box.user_config.stat().st_mode) == 0o600
    box.user_config.write_text("version = 1\n")
    refused = box.run("config", "init")
    assert refused.code == 1 and "--yes" in refused.err
    assert box.user_config.read_text() == "version = 1\n"
    assert box.run("config", "init", "--yes").code == 0
    assert box.user_config.read_text() == TEMPLATE
    assert list(box.user_config.parent.iterdir()) == [box.user_config]


def test_config_show_is_loadable_toml(box: Sandbox) -> None:
    box.write(box.user_config, "[profile.default.remote]\nretries = 9")
    run = box.run("config", "show", "--origin")
    assert run.code == 0
    assert f"retries = 9  # {box.user_config}" in run.out
    assert "# built-in default" in run.out
    parsed = loads(run.out)["profile"]["default"]
    assert parsed["remote"]["retries"] == 9
    assert parsed["paths"] == ["~", "/etc"]
    as_json = json.loads(box.run("config", "show", "--json").out)
    assert as_json["values"]["remote.retries"] == 9


def test_config_check_and_path(box: Sandbox) -> None:
    assert box.run("config", "check").code == 0
    listing = box.run("config", "path").out.splitlines()
    assert listing == [
        f"{box.system_dir / 'config.toml'}  (missing)",
        f"{box.user_config}  (missing)",
    ]
    box.write(box.user_config, "nonsense = 1")
    bad = box.run("config", "check")
    assert bad.code == 4 and str(box.user_config) in bad.err


def test_system_scope_has_its_own_defaults_and_file(
    box: Sandbox, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("os.geteuid", lambda: 0)
    box.run("--system", "config", "init")
    written = box.system_dir / "config.toml"
    assert written.is_file() and not box.user_config.exists()
    shown = box.run("--system", "config", "show", "--json").out
    values = json.loads(shown)["values"]
    assert values["paths"] == ["/etc", "/root", "/home"]
    assert values["repository.path"] == "/var/lib/kist/repo"
    assert values["remote.path"].endswith("-system")
    assert values["remote.credentials_store"] == "pass"
    # The written file says the same as the built-in defaults.
    written.unlink()
    assert json.loads(box.run("--system", "config", "show", "--json").out)["values"] == values
