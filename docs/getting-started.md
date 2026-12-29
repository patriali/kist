# Getting started

## 1. Install the requirements

- **Python 3.9 or newer.** Most distributions already have it.
- **restic 0.17.1 or newer.** For example `sudo pacman -S restic` or
  `sudo apt-get install restic`. Some distributions ship an older one; then take
  a build from <https://github.com/restic/restic/releases>.
- **proton-drive**, Proton's command-line program. Version 0.9.0 is the one
  `pdbackup` was checked against. Proton's
  [download page](https://proton.me/download/drive/cli/index.html) lists the
  builds and their checksums. Then:

  ```sh
  install -m 755 proton-drive ~/.local/bin/
  ```

You also need free local disk space about the size of what you back up, plus
space on Proton Drive.

## 2. Install pdbackup

```sh
git clone https://github.com/patriali/pdbackup.git
cd pdbackup
make && sudo make install
```

This installs the program, its man page and shell completions under `/usr/local`.
Without root, use `make install PREFIX="$HOME/.local"`. `pipx install .` also
works, without the man page and completions.

## 3. Sign in to Proton

```sh
proton-drive auth login
```

`pdbackup` never sees your Proton password. `proton-drive` keeps the session in
your keyring (GNOME Keyring or KWallet). Without one, see
[`credentials_store`](configuration.md#remote).

Then check everything:

```sh
pdbackup doctor
```

Before the next step it warns that no repository password is configured. That is
expected.

## 4. Set up

```sh
pdbackup init
```

This writes `~/.config/pdbackup/config.toml`, offers to generate a repository
password, creates the local repository and creates the folder on Proton Drive
(`/my-files/Backups/<hostname>`).

**It then shows the password once. Save it somewhere other than this computer**,
such as a password manager on your phone, or paper. Without it nobody can
decrypt the backup, and there is no reset.

## 5. Choose what to back up

The default is your home folder and `/etc`. Look at
[Choosing what to back up](choosing-files.md) before the first run: large folders
you do not need are easier to leave out now.

## 6. First backup

```sh
pdbackup backup     # local only; prints how much was added
pdbackup sync       # upload
```

The first upload can take many hours. If it stops, run `pdbackup sync` again; it
continues with what is missing.

`backup` may report files in `/etc` it cannot read and exit with code 3. The
backup is still made. See [Troubleshooting](troubleshooting.md#exit-code-3).

## 7. Run it daily

```sh
pdbackup schedule install
pdbackup status
```

See [Scheduling](scheduling.md).

## 8. Try a restore

A backup you have never restored is a guess. See [Restoring](restoring.md).
