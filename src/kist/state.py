"""When things last happened, per profile. Losing this file loses nothing else."""

import json
import time
from pathlib import Path
from typing import Any


class State:
    def __init__(self, state_dir: Path, profile: str) -> None:
        self.path = state_dir / f"state-{profile}.json"

    def read(self) -> "dict[str, Any]":
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        return data if isinstance(data, dict) else {}

    def update(self, **values: Any) -> None:
        data = self.read()
        data.update(values)
        self.path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        temporary = self.path.with_suffix(".tmp")
        temporary.write_text(json.dumps(data), encoding="utf-8")
        temporary.replace(self.path)

    def stamp(self, event: str) -> None:
        self.update(**{event: time.time()})
