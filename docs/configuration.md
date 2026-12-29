# Configuration

The file is `~/.config/pdbackup/config.toml`, in [TOML](https://toml.io). Every
key is optional.

```sh
pdbackup config show --origin   # effective values and where each comes from
pdbackup config check           # validate
pdbackup config path            # which files are read
```

An unknown key is an error, with a suggestion if it looks like a typo. Never put
a password or other secret in the file.

## Keys

Keys go in tables named after the profile, `[profile.default]` and
`[profile.default.SECTION]`.

### General

| Key | Default | Meaning |
|---|---|---|
| `paths` | `["~", "/etc"]` | What to back up |
| `exclude` | `["~/.cache", "~/Downloads", "**/node_modules", "**/.venv", "**/__pycache__"]` | What to leave out; see [Choosing](choosing-files.md) |
| `exclude_caches` | `true` | Skip folders tagged with `CACHEDIR.TAG` |
| `one_file_system` | `true` | Do not follow into other mounts |

### system_state

| Key | Default | Meaning |
|---|---|---|
| `system_state.packages` | `true` | Save the list of installed packages |
| `system_state.enabled_services` | `true` | Save the list of enabled services |

### repository

| Key | Default | Meaning |
|---|---|---|
| `repository.path` | `~/.local/share/pdbackup/repo` | The local repository |
| `repository.password_command` | `""` | A command that prints the password, such as `pass show pdbackup` |
| `repository.password_file` | `""` | A file holding the password, mode 0600. Set this or the command, not both |
| `repository.min_free_space` | `20GiB` | Do not back up with less free space than this |

### remote

| Key | Default | Meaning |
|---|---|---|
| `remote.path` | `/my-files/Backups/{hostname}` | Folder on Proton Drive. `pdbackup` touches nothing outside it |
| `remote.max_size` | `400GiB` | Stop before the folder, trash included, passes this |
| `remote.credentials_store` | `keychain` | Where `proton-drive` keeps the session: `keychain` or `pass` |
| `remote.stall_timeout` | `5m` | See the next key |
| `remote.min_upload_rate` | `128KiB` | An upload is stopped after `stall_timeout` plus its size at this rate per second |
| `remote.retries` | `3` | Retries per operation |

With `pass`, sign in with
`PROTON_DRIVE_CREDENTIALS_STORE=pass proton-drive auth login`.

### retention

| Key | Default | Meaning |
|---|---|---|
| `retention.keep_daily` | `7` | Daily snapshots to keep |
| `retention.keep_weekly` | `4` | Weekly |
| `retention.keep_monthly` | `12` | Monthly |
| `retention.prune_every` | `30d` | How often `run` removes old snapshots |

If all three `keep_` values are 0, everything is kept.

### schedule

| Key | Default | Meaning |
|---|---|---|
| `schedule.calendar` | `daily` | A systemd `OnCalendar` value; with cron, `hourly` to `monthly` |
| `schedule.randomized_delay` | `1h` | Random delay added by systemd |

### hooks

| Key | Default | Meaning |
|---|---|---|
| `hooks.pre_backup` | `[]` | Before a run; see [Scheduling](scheduling.md#hooks) |
| `hooks.post_success` | `[]` | After a successful run |
| `hooks.on_failure` | `[]` | After a failed run |

Sizes are written like `500MB` or `20GiB`; durations like `30s`, `5m`, `1h`,
`30d`.

## Profiles

A profile is a separate set of settings, chosen with `-p NAME`. It starts from
the built-in defaults, **not** from `[profile.default]`. Give each its own
repository and remote folder:

```toml
[profile.photos]
paths = ["~/Pictures"]
exclude = []

[profile.photos.repository]
path = "~/.local/share/pdbackup/repo-photos"

[profile.photos.remote]
path = "/my-files/Backups/myhost-photos"
```

Then `pdbackup -p photos init`.

## Where settings come from

Later ones win:

1. Built-in defaults
2. `/etc/pdbackup/config.toml`
3. `~/.config/pdbackup/config.toml` (or the file given with `--config`)
4. `conf.d/*.toml` beside 2, then beside 3, in name order
5. Environment variables: `PDBACKUP_` plus the key, such as
   `PDBACKUP_REMOTE_MAX_SIZE`. Lists are separated by `:`; hooks need a TOML
   array. `PDBACKUP_PROFILE` picks the profile
6. Command-line options

`init` puts the generated password's location in
`~/.config/pdbackup/conf.d/50-password-default.toml`.
