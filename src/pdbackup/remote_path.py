"""The one gate every Proton Drive path must pass through.

Nothing outside the configured remote folder may be read, changed or deleted, so
remote paths are built only by RemoteRoot.path().
"""

from dataclasses import dataclass

from .errors import ConfigError

MY_FILES = "my-files"


def _check_segment(segment: str) -> None:
    if segment in ("", ".", ".."):
        raise ConfigError(f"remote path segment {segment!r} is not allowed")
    if "/" in segment or "\\" in segment:
        raise ConfigError(f"remote path segment {segment!r} must not contain a slash or backslash")
    if any(ord(c) < 32 or ord(c) == 127 for c in segment):
        raise ConfigError("remote path must not contain control characters")


@dataclass(frozen=True)
class RemoteRoot:
    segments: "tuple[str, ...]"

    @classmethod
    def parse(cls, path: str) -> "RemoteRoot":
        parts = path.rstrip("/").split("/")
        if len(parts) < 3 or parts[0] != "" or parts[1] != MY_FILES:
            raise ConfigError(f"remote path must be a folder below /{MY_FILES}/, not {path!r}")
        for part in parts[1:]:
            _check_segment(part)
        return cls(tuple(parts[1:]))

    def path(self, *below: str) -> str:
        """Return an absolute remote path at or below the root."""
        for segment in below:
            _check_segment(segment)
        return "/" + "/".join(self.segments + below)

    def ancestors(self) -> "list[tuple[str, str]]":
        """(parent, name) pairs needed to create the root folder itself.

        This is the only access above the root: creating the configured folder
        means naming its parents. Nothing is listed, changed or removed there.
        """
        return [
            ("/" + "/".join(self.segments[:i]), self.segments[i])
            for i in range(1, len(self.segments))
        ]
