from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

from .config import Config, load
from .config.loader import SYSTEM_DIR
from .console import Console
from .constants import APP_NAME


@dataclass
class Context:
    env: Mapping[str, str]
    console: Console
    options: "dict[str, str]"
    system_dir: Path = SYSTEM_DIR
    operands: "list[str]" = field(default_factory=list)

    @property
    def system_scope(self) -> bool:
        return "system" in self.options

    @property
    def dry_run(self) -> bool:
        return "dry-run" in self.options

    def many(self, option: str) -> "list[str]":
        value = self.options.get(option)
        return [] if value is None else value.split("\0")

    @property
    def state_dir(self) -> Path:
        if self.system_scope:
            return Path("/var/lib") / APP_NAME
        return xdg(self.env, "XDG_STATE_HOME", ".local/state") / APP_NAME

    @property
    def config_file(self) -> Optional[str]:
        return self.options.get("config")

    def load_config(self) -> Config:
        return load(
            self.env,
            self.config_file,
            self.options.get("profile"),
            self.system_dir,
            self.system_scope,
        )


def xdg(env: Mapping[str, str], variable: str, fallback: str) -> Path:
    value = env.get(variable, "")
    if Path(value).is_absolute():
        return Path(value)
    return Path(env.get("HOME") or Path.home()) / fallback
