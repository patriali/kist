from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from .config import Config, load
from .config.loader import SYSTEM_DIR
from .console import Console


@dataclass
class Context:
    env: Mapping[str, str]
    console: Console
    options: "dict[str, str]"
    system_dir: Path = SYSTEM_DIR

    @property
    def config_file(self) -> Optional[str]:
        return self.options.get("config")

    def load_config(self) -> Config:
        return load(self.env, self.config_file, self.options.get("profile"), self.system_dir)
