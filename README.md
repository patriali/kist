<p align="center">
  <img src="docs/assets/banner.png" alt="Kist: encrypted Linux backups to Proton Drive" width="100%">
</p>

<p align="center">
  <a href="https://github.com/patriali/kist/actions/workflows/ci.yml"><img src="https://github.com/patriali/kist/actions/workflows/ci.yml/badge.svg" alt="CI"></a>
  <img src="https://img.shields.io/badge/version-0.1.0-8b5cf6" alt="Version 0.1.0">
  <img src="https://img.shields.io/badge/python-3.9%2B-8b5cf6" alt="Python 3.9 or newer">
  <img src="https://img.shields.io/badge/platform-linux-8b5cf6" alt="Linux">
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-8b5cf6" alt="MIT license"></a>
</p>

<p align="center">
  <a href="#-quick-start"><b>Quick start</b></a> ·
  <a href="#-everyday-use"><b>Everyday use</b></a> ·
  <a href="docs/README.md"><b>Documentation</b></a> ·
  <a href="docs/troubleshooting.md"><b>Troubleshooting</b></a>
</p>

---

**Kist** backs up your Linux machine to your own Proton Drive, encrypted before
anything leaves your computer. Set it up once and it runs every day.

|     |     |
| --- | --- |
| 🔒 **Encrypted** | Your files are encrypted locally, with a password only you have |
| 🧩 **Deduplicated** | Each run stores only what changed |
| ⏱️ **Automatic** | A daily job with systemd or cron |
| 🔎 **Browsable** | List your backed-up files like with `ls`, without downloading |
| ♻️ **Recoverable** | Get back one file, or everything on a new computer |
| 🗑️ **Careful** | Remote files go to the trash, never permanently deleted |

## 🧭 How it works

```mermaid
flowchart LR
    A["💻 Your files"] -->|restic encrypts| B["📦 Local repository"]
    B -->|proton-drive uploads| C["☁️ Proton Drive"]
```

[restic](https://restic.net) makes the encrypted snapshots, Proton's
[`proton-drive`](https://proton.me/download/drive/cli/index.html) CLI carries
them, and `kist` ties the two together. [More detail](docs/how-it-works.md).

> [!WARNING]
> Kist is young (0.1.0). It has passed a live round trip with a real Proton
> account, but has not had long use. Keep another copy of anything you cannot
> afford to lose.

## 🚀 Quick start

**You need** Python 3.9+, [restic](https://restic.net) 0.17.1+, `proton-drive`
0.9.0, and free disk space about the size of your backup.

**1. Install**

```sh
git clone https://github.com/patriali/kist.git && cd kist
make install PREFIX="$HOME/.local"    # or: pipx install .
```

**2. Set up**

```sh
proton-drive auth login
kist init                # password, configuration, remote folder
kist run                 # first backup
kist schedule install    # then every day
```

> [!IMPORTANT]
> **Save your password somewhere off this computer.** `init` shows it once.
> Without it, nobody can restore your backup.

Something missing? `kist doctor` tells you what, and how to install it. The full
walkthrough is in [Getting started](docs/getting-started.md).

## 💡 Everyday use

```sh
kist status                             # did the last backup work?
kist list                               # your snapshots
kist list latest                        # every file in the newest one
kist list latest ~/Documents -l         # details for one folder
kist restore --include="$HOME/Documents/notes.txt" --target="$HOME/restored"
```

New computer? Sign in to Proton Drive, then:

```sh
kist restore --from-remote --remote=/my-files/Backups/HOSTNAME --target="$HOME/restored"
```

See [Restoring](docs/restoring.md) and [Recovery](docs/RECOVERY.md).

## 📂 What gets backed up

Your home folder and `/etc`, plus the lists of installed packages and enabled
services. Caches, `~/Downloads`, `node_modules` and virtual environments are
skipped. [Change what is included](docs/choosing-files.md).

- Secrets such as SSH and GPG keys are included, encrypted.
- Some files in `/etc` can only be read by root, so they are left out. The
  experimental [system scope](docs/system-scope.md) covers them.

## 📚 Documentation

| Guide | When you want to |
| --- | --- |
| [Getting started](docs/getting-started.md) | Install and make the first backup |
| [Commands](docs/commands.md) | Look up a command or option |
| [Configuration](docs/configuration.md) | Change settings |
| [Scheduling](docs/scheduling.md) | Control when it runs |
| [Troubleshooting](docs/troubleshooting.md) | Fix a failed run |

[All guides →](docs/README.md)

## 🛠️ Development

```sh
python3 -m venv .venv && .venv/bin/pip install -e ".[dev]"
KIST_TEST_RESTIC=$(command -v restic) make check
```

## 📄 License

[MIT](LICENSE). Kist is not affiliated with Proton or restic.
