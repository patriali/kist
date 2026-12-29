# Recovering your files

You need two things:

1. **The repository password.** Without it the backup cannot be decrypted by anyone.
2. **Your Proton account**, and the backup folder's path, for example
   `/my-files/Backups/myhost`.

## On a new machine, with pdbackup

Install `restic` (0.17.1 or newer), Proton's `proton-drive`, and `pdbackup`
(the single file `pdbackup.pyz` is enough; it needs Python 3.9). Then:

```sh
proton-drive auth login

# Put the password in a file only you can read, or leave --password-file out to be asked.
install -m 600 /dev/null ~/pdbackup-password
"${EDITOR:-vi}" ~/pdbackup-password

pdbackup restore --from-remote \
    --remote=/my-files/Backups/myhost \
    --password-file="$HOME/pdbackup-password" \
    --target="$HOME/restored"
```

This downloads the whole repository to `~/.local/share/pdbackup/repo`, checks
every file against its SHA-256 name, runs `restic check`, and only then restores.
It needs free space for the repository **and** the restored files. If it is
interrupted, run it again: files already downloaded intact are kept.

Your files appear under the target with their full old path, such as
`~/restored/home/you/Documents`.

## By hand, without pdbackup

The folder on Proton Drive is an ordinary restic repository.

```sh
proton-drive auth login
mkdir ~/recover && cd ~/recover

# Creates ./myhost. You can also download the folder in the Proton Drive web app.
proton-drive filesystem download /my-files/Backups/myhost .

# Every file but "config" is named after the SHA-256 of its contents.
# This prints only the files that are damaged or incomplete.
( cd myhost && find data index keys snapshots -type f \
    | while read -r f; do echo "${f##*/}  $f"; done | sha256sum -c | sed '/: OK$/d' )

mkdir -p myhost/locks
restic -r myhost check
restic -r myhost snapshots
restic -r myhost restore latest --target ~/restored
```

If a download was interrupted or a file failed the check, delete the bad files
and run this, which fetches only what is missing:

```sh
proton-drive filesystem download --file-conflict-strategy=skip \
    --folder-conflict-strategy=merge /my-files/Backups/myhost .
```

If `proton-drive` treats part of a local path as a wildcard (`* ? [ {`), change
into the target folder and use `.` as above.

## Reinstalling packages

Each snapshot holds the lists of what was installed, under
`~/.local/state/pdbackup/system-state/<profile>/` in the restored tree:

```sh
sudo pacman -S --needed - < pacman-native.txt     # Arch; AUR names are in pacman-aur.txt
xargs -a apt.txt sudo apt-get install             # Debian, Ubuntu
xargs -a dnf.txt sudo dnf install                 # Fedora, RHEL-compatible
xargs -a zypper.txt sudo zypper install           # openSUSE
xargs -a apk.txt sudo apk add                     # Alpine
xargs -a xbps.txt sudo xbps-install               # Void
```

`services-*.txt` lists the services that were enabled. Review it rather than
enabling everything blindly.

## Check that recovery works, before you need it

`pdbackup verify --sample=20` downloads 20 random files and checks them. Once in a
while, also restore on another machine or into an empty folder:

```sh
pdbackup restore --from-remote --repository=/tmp/drill-repo --target=/tmp/drill
```
