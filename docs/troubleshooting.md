# Troubleshooting

Start with:

```sh
pdbackup doctor
pdbackup status
journalctl --user -u pdbackup.service    # scheduled runs, systemd
```

`echo $?` right after a command prints its exit code.

## Exit code 3

The backup was made and uploaded, but some files could not be read and **are not
in it**. As a normal user this is expected for parts of `/etc`, such as
`/etc/shadow`. The timer counts it as success. To see them:

```sh
find /etc ! -type l ! -readable 2>/dev/null
```

Ignore it, remove `/etc` from `paths`, copy the few files you care about into
your home folder, or use [system scope](system-scope.md).

## Exit code 4

The configuration is invalid; the message names the file and key. Run
`pdbackup config check`.

## Exit code 5

Not signed in, or the keyring is locked. Run `proton-drive auth login` and try
`pdbackup sync`. If only scheduled runs fail, the job ran while the keyring was
locked: stay logged in, or switch to
[`credentials_store = "pass"`](configuration.md#remote).

## Exit code 6

The local backup is good; the upload is not complete. Run `pdbackup sync` again.
The message says why:

- **Stalled** on a slow connection: lower `remote.min_upload_rate`.
- **Would exceed `remote.max_size`:** raise it, or empty the Proton Drive trash
  yourself.
- **"would be moved to the trash":** more than 20% of the remote files would be
  removed. This is normal after a large cleanup. If you expected it, run
  `pdbackup sync --yes`.
- **"holds a different repository":** another computer or profile uses that
  folder. Choose another `remote.path`.

## Exit code 7

Another `pdbackup` is running. Wait for it.

## "the restic repository is locked"

A run was killed. Check nothing is still using it, then run the
`restic ... unlock` command from the message.

## "wrong repository password"

The password file or command does not match the repository. Use the password you
saved at `init`.

## "restic ... is too old"

Install 0.17.1 or newer from <https://github.com/restic/restic/releases>.

## proton-drive stops with "illegal instruction"

The CPU lacks AVX2, which Proton's build needs.

## Proton Drive shows unreadable file names

That is the encrypted repository. Do not rename, move or delete anything in it.

## Space on Proton Drive is not freed

Removed files go to the trash. `pdbackup` never empties it. Emptying it in Proton
Drive deletes **everything** in the trash, not only backup files.
