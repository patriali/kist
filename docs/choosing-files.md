# Choosing what to back up

## The default

| Included | Left out |
|---|---|
| Your home folder, hidden files too | `~/.cache`, `~/Downloads` |
| `/etc` (what your user can read) | `node_modules`, `.venv`, `__pycache__` |
| Lists of installed packages and enabled services | Folders tagged as caches |
| | The backup repository itself |

Your home folder includes secrets such as SSH and GPG keys and browser profiles.
They are encrypted before they leave the computer.

Virtual machines, games and container images are **not** left out by default.

## Changing it

Edit `~/.config/pdbackup/config.toml`:

```toml
[profile.default]
paths = ["~", "/etc", "/srv/data"]
exclude = [
    "~/.cache", "~/Downloads", "**/node_modules", "**/.venv", "**/__pycache__",
    "~/VirtualMachines",
    "~/.local/share/Steam",
    "**/*.iso",
]
```

**Your `exclude` list replaces the default one**, so keep the entries you still
want.

Patterns are [restic's](https://restic.readthedocs.io/en/stable/040_backup.html#excluding-files):
`*` matches within one name, `**` matches any number of folders, and a leading `~`
is your home folder.

`one_file_system = true` (the default) does not follow into other mounted file
systems, such as an external disk inside your home folder. List such a path in
`paths` to include it.

## Seeing the effect

```sh
pdbackup -n backup                                          # how much would be added
pdbackup list latest ~ --max-depth=1 -lS --human-readable   # biggest folders
pdbackup list latest --type=f -lS --human-readable | head   # biggest files
pdbackup list latest | grep -i name                         # is this file in it?
```

The `list` commands show the last snapshot, so they reflect a change to
`exclude` only after the next backup.

Excluding something does not remove it from earlier snapshots. It disappears when
[retention](configuration.md#retention) drops those snapshots.
