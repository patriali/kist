# System scope

With `--system`, `pdbackup` runs as root, so it can read every file. It is a
**separate backup**: its own configuration, password, repository, state and
Proton sign-in.

It has been tested only with a stand-in for `proton-drive`, not against a real
account. If you only need a few root-only files, copying them into your home
folder is much less work.

## Set up

`proton-drive` and `restic` must be where root can find them, for example:

```sh
sudo install -m 755 ~/.local/bin/proton-drive /usr/local/bin/
```

Root usually has no desktop keyring, so keep the session in
[`pass`](https://www.passwordstore.org), with a GPG key that unlocks without a
prompt:

```sh
sudo PROTON_DRIVE_CREDENTIALS_STORE=pass proton-drive auth login
```

**Write `/etc/pdbackup/config.toml` yourself before running `init`:**

```toml
version = 1

[profile.default]
paths = ["/etc", "/root", "/home"]

[profile.default.repository]
path = "/var/lib/pdbackup/repo"

[profile.default.remote]
path = "/my-files/Backups/myhost-system"
credentials_store = "pass"
```

Two settings matter:

- **`remote.path`** must differ from your user backup's folder. The default is the
  same for both, and the upload is then refused.
- **`paths`** must name `/home` if you want it. `~` means `/root` here.

Do not use `pdbackup --system config init`: it writes the user configuration.

```sh
sudo pdbackup --system init
sudo pdbackup --system run
sudo pdbackup --system schedule install
```

The state is in `/var/lib/pdbackup/`.
