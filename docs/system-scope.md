# System scope

With `--system`, `kist` runs as root, so it can read every file. It is a
**separate backup**: its own configuration, password, repository, state and
Proton sign-in.

**Experimental.** It has been tested only with a stand-in for `proton-drive`,
never against a real account. If you only need a few root-only files, copying
them into your home folder is much less work.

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

```sh
sudo kist --system init
sudo kist --system run
sudo kist --system schedule install
```

## Its defaults

| Setting | System scope |
|---|---|
| Configuration | `/etc/kist/config.toml` |
| `paths` | `/etc`, `/root`, `/home` |
| `repository.path` | `/var/lib/kist/repo` |
| `remote.path` | `/my-files/Backups/<hostname>-system` |
| `remote.credentials_store` | `pass` |
| State | `/var/lib/kist/` |

Caches, `/home/*/Downloads` and `node_modules` are left out. To change anything
before the first run, write the file and edit it:

```sh
sudo kist --system config init
```

Your user backup already holds your home folder, so set `paths = ["/etc", "/root"]`
here if you do not want it stored twice.
