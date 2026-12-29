# Restoring

A restore writes files into a folder you choose. By default it does not replace
existing files.

## One file or folder

```sh
pdbackup list latest | grep -i notes      # find the full path
pdbackup restore --include="$HOME/Documents/notes.txt" --target="$HOME/restored"
```

The full path is kept, so the file is at
`~/restored/home/you/Documents/notes.txt`. Copy it where you want it.

`--include` also takes a folder or a pattern, and may be repeated.

## Everything

```sh
pdbackup restore --target="$HOME/restored"
```

Without `--target`, a new folder `restore-DATE-TIME` is created in the current
directory.

## An older version

```sh
pdbackup list                  # snapshot IDs and dates
pdbackup list 1a2b3c4d         # what is in one
pdbackup restore 1a2b3c4d --include="$HOME/Documents/notes.txt" --target="$HOME/restored"
```

## Previewing

```sh
pdbackup -n restore --target="$HOME/restored"
```

## On a new computer

Install the requirements and `pdbackup`, sign in, then:

```sh
pdbackup restore --from-remote --remote=/my-files/Backups/OLDHOSTNAME --target="$HOME/restored"
```

It asks for your repository password, downloads the whole repository, checks it
and restores. [Recovery](RECOVERY.md) has the details, including how to do it
without `pdbackup`.

## What a restore does not do

It only brings back files. It does **not** install packages, enable services or
put files back in their old places.

- Reinstall packages from the saved lists, see
  [Recovery](RECOVERY.md#reinstalling-packages).
- Copy files from the restored folder, ideally before opening the programs that
  use them.
- Copy from `/etc` only the files you changed. Replacing all of it on a fresh
  install can stop it from booting, because `fstab` and others describe the old
  disks.

## Continuing the same backup from the new computer

After `restore --from-remote` the repository is already local. To keep adding to
it, set up the configuration with the old folder and the same password:

```toml
# ~/.config/pdbackup/config.toml
version = 1

[profile.default.remote]
path = "/my-files/Backups/OLDHOSTNAME"

[profile.default.repository]
password_file = "/home/you/.config/pdbackup/password-default"
```

Create the password file with mode 0600 containing your saved password, then run
`pdbackup init`. Stop backing up to that folder from the old computer.
