"""Names and versions. Rename the tool by changing APP_NAME.

The package directory and pyproject.toml carry the name too, because Python
packaging needs it there.
"""

from typing import Final

APP_NAME: Final = "pdbackup"
VERSION: Final = "0.1.0"
ENV_PREFIX: Final = APP_NAME.upper().replace("-", "_") + "_"
# Environment variables with the prefix that are not configuration keys.
HOOK_STATUS_ENV: Final = ENV_PREFIX + "HOOK_STATUS"
RESERVED_ENV: Final = frozenset({ENV_PREFIX + "LIVE_TEST", HOOK_STATUS_ENV})
LICENSE_NOTICE: Final = (
    f"Copyright (C) 2026 The {APP_NAME} authors\nNo license has been chosen for this software yet."
)

# 0.17.1 is the first release with all of exit codes 10 (no repository),
# 11 (lock failed) and 12 (wrong password). Without them these cases can only be
# told apart by parsing error text.
MIN_RESTIC: Final = (0, 17, 1)
# The only release whose behaviour has been checked: docs/proton-cli-notes.md.
TESTED_PROTON_CLI: Final = "0.9.0"
# Target pack size in MiB; see docs/pack-size.md.
PACK_SIZE_MIB: Final = 64
PROTON_DOWNLOAD_BASE: Final = "https://proton.me/download/drive/cli"
