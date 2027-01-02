# Commands

`kist [OPTION]... COMMAND [OPERAND]...`. `man kist` is the full
reference, and `kist COMMAND --help` lists a command's options.

| Command | What it does |
|---|---|
| `init` | Set up configuration, repository, password and remote folder. Safe to repeat. `--recovery-saved` confirms without a terminal. |
| `run` | Back up, upload, and apply retention if due. `--if-due` skips if a recent run succeeded. |
| `backup` | Take a local snapshot only. |
| `sync` | Upload what Proton Drive is missing. `--reconcile` lists the remote folder again first. |
| `list` | Show snapshots, or the files in one (below). |
| `restore [SNAPSHOT]` | Restore files, see [Restoring](restoring.md). |
| `verify` | Check the local repository and compare the remote copy. `--sample=N` also downloads N files and checks them. |
| `prune` | Apply retention now, locally and then remotely. |
| `status` | Last success, sizes, files waiting. Uses no password or network. |
| `schedule install`, `remove`, `show` | Manage the daily job. |
| `config init`, `check`, `show`, `path` | Write, validate and inspect the configuration. `show --origin` says where each value comes from. |
| `doctor` | Check what is installed, the login, disk space and permissions. |

`config init` overwrites the configuration with the defaults, after asking.

## list

```sh
kist list                      # snapshots
kist list latest               # every file in the newest one
kist list latest ~/Documents   # below one folder
```

| Option | Effect |
|---|---|
| `-l`, `--long` | Permissions, owner IDs, size, date |
| `--human-readable` | KiB, MiB, ... (`-h` means help) |
| `-S`, `--sort-size` | Largest first |
| `-t`, `--sort-time` | Newest first |
| `-X`, `--sort-extension` | By extension |
| `-U`, `--unsorted` | Snapshot order |
| `--sort=WORD` | `name`, `size`, `time`, `extension`, `none` |
| `-r`, `--reverse` | Reverse |
| `--group-directories-first` | Folders first |
| `-d`, `--directory` | The folder itself, not its contents |
| `--max-depth=N` | At most N levels down; 1 is like `ls` |
| `--type=TYPE` | `f` files, `d` folders, `l` links |

Unlike `ls`, everything below is listed, and a folder's size is the total of the
files inside it.

`kist list latest` on its own prints at once: each backup saves the file names to
`~/.cache/kist` (`/var/cache/kist` in system scope), unencrypted and readable
only by you. With a path or options, the list is read from the repository.

## restore

| Option | Effect |
|---|---|
| `-t`, `--target=DIR` | Where to restore |
| `-i`, `--include=PATTERN` | Only matching paths; repeatable |
| `--overwrite` | Allow replacing files |
| `--from-remote` | Download the repository from Proton Drive first |
| `--remote=PATH` | Proton Drive folder |
| `--repository=DIR` | Local repository to use |
| `--password-file=FILE` | Read the password from a file |

## Options for every command

| Option | Effect |
|---|---|
| `-c`, `--config=FILE` | Read FILE instead of the user configuration |
| `-p`, `--profile=NAME` | Use a named profile |
| `-n`, `--dry-run` | Show what would happen |
| `-q`, `--quiet` | Only problems |
| `-v`, `--verbose` | More detail |
| `-y`, `--yes` | Answer yes to confirmations |
| `--system` | [System scope](system-scope.md) |
| `--json` | Results as JSON |
| `-h`, `--help`, `-V`, `--version` | |

## Exit codes

| Code | Meaning |
|---|---|
| 0 | Success |
| 1 | General failure |
| 2 | Wrong usage |
| 3 | Backup made, but some files could not be read |
| 4 | Invalid configuration |
| 5 | Not signed in, or the keyring is locked |
| 6 | Local backup is good, upload is incomplete |
| 7 | Another instance is running |
| 130 | Interrupted |
