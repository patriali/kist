# pdbackup

Encrypted Linux backups to Proton Drive.

1. [`restic`](https://restic.net) writes encrypted, deduplicated snapshots to a
   repository on local disk.
2. `pdbackup` mirrors that repository to Proton Drive using Proton's
   [`proton-drive`](https://proton.me/download/drive/cli/index.html) CLI.
3. A systemd timer, or cron, runs it daily.

**Status:** early. The automated tests use a stand-in for `proton-drive`; a live
round trip against a real Proton account has passed once. No licence has been
chosen yet.

## Requirements

- Python 3.9 or newer
- restic 0.17.1 or newer (some distributions ship older ones)
- proton-drive 0.9.0 (the only version whose behaviour was checked)
- Free local disk space about the size of your backup, for the repository

`pdbackup doctor` says what is missing and how to install it.

## Install

```sh
pipx install .                        # or
make install PREFIX="$HOME/.local"    # includes man page and completions, or
make                                  # builds dist/pdbackup.pyz, a single file
```

Packages: `make deb`, `make rpm`, and `packaging/PKGBUILD`.

## Set up

```sh
proton-drive auth login
pdbackup init                # configuration, password, repository, remote folder
pdbackup run                 # first backup and upload
pdbackup schedule install    # daily
pdbackup status
```

**Save the password somewhere off this computer.** `init` shows it once and asks
you to confirm. See [docs/RECOVERY.md](docs/RECOVERY.md).

## See what is backed up

```sh
pdbackup list                                # snapshots
pdbackup list latest                         # every file in the newest one
pdbackup list latest ~/Documents -l          # details, below one folder
pdbackup list latest -S --type=f -l | head   # biggest files
pdbackup list latest ~ --max-depth=1 -lS --human-readable   # biggest folders
```

## Configuration

`pdbackup config init` writes every key with its default;
`pdbackup config show --origin` shows the effective values and where they come from.
See `man pdbackup` for commands, files and exit codes.

Hooks are commands run without a shell, for example
`on_failure = ["notify-send 'Backup failed'"]`. They get `PDBACKUP_HOOK_STATUS`.

## Things to know

- **Trash.** Files removed from the backup are moved to the Proton Drive trash,
  never deleted. Empty the trash yourself to free the space.
- **Large removals.** If more than 20% of the remote files would be removed, a
  scheduled run stops with exit code 6. Check why, then run `pdbackup sync --yes`.
- **Unreadable files.** As a normal user, parts of `/etc` cannot be read, so a run
  exits 3. The backup is still made and uploaded. For all of `/etc`, use system
  scope.
- **Locked keyring.** A user timer that runs while you are not logged in may find
  the keyring locked (exit 5). Use `credentials_store = "pass"` there.
- **Stalls.** `proton-drive` reports no progress, so an upload is stopped when it
  takes longer than `stall_timeout` plus its size at `min_upload_rate`. On a slow
  connection, lower `min_upload_rate`.
- **What a listing proves.** Sync checks the size and SHA-1 recorded on Proton
  Drive. Only `verify --sample=N` downloads and checks the stored bytes.

## System scope

Runs as root, reads `/etc/pdbackup/`, and needs its own Proton login, normally
through `pass` with a GPG key that unlocks without a prompt:

```sh
sudo PROTON_DRIVE_CREDENTIALS_STORE=pass proton-drive auth login
sudo pdbackup --system init
sudo pdbackup --system schedule install
```

Set `credentials_store = "pass"` in `/etc/pdbackup/config.toml`.

## Development

```sh
python3 -m venv .venv && .venv/bin/pip install -e ".[dev]"
PDBACKUP_TEST_RESTIC=$(command -v restic) make check
```

Design notes: [proton-drive behaviour](docs/proton-cli-notes.md),
[pack size](docs/pack-size.md).
