# How it works

```text
your files --restic--> local repository --proton-drive--> Proton Drive
              encrypt,                     mirror
              deduplicate
```

1. `restic` encrypts and deduplicates your files into a repository on local disk.
   A snapshot stores only what changed, and each one can be restored in full.
2. `pdbackup` compares the repository with what it knows is on Proton Drive and
   uploads the difference with `proton-drive`.
3. Retention removes old snapshots locally; the next sync mirrors that.

`pdbackup` does no encryption or deduplication of its own and does not talk to
Proton's API.

## Safety rules

- Data is uploaded before the indexes and snapshots that refer to it, so the
  remote copy never points at data that is not there.
- An upload counts only when a listing shows the right size and SHA-1.
- A failed listing is an error, never "the folder is empty".
- Remote files are removed only after the new ones are confirmed and
  `restic check` passes, and only by moving them to the trash.
- Removing more than 20% needs your confirmation.
- A folder holding a different repository is never overwritten.
- Nothing outside `remote.path` is read or changed, apart from creating the
  parent folders of that path.
- One instance runs at a time.

## What is checked, and what is not

A listing shows the size and hash recorded when a file was uploaded. It does not
prove the stored bytes are still good. `pdbackup verify --sample=20` downloads 20
files, checks them and re-uploads damaged ones from the local copy.

## What protects what

| Threat | Covered? |
|---|---|
| Deleted or changed file | Yes, restore an earlier snapshot |
| Dead disk, lost or stolen computer | Yes, from Proton Drive with your password |
| Someone reads your Proton Drive | The content is encrypted by restic |
| You lose the password | **No. Nothing can recover it** |
| You lose your Proton account and this computer | **No** |
| Someone controls your computer | No: they can reach the backup too |

## Files on your computer

| Path | What |
|---|---|
| `~/.config/pdbackup/` | Configuration and generated password |
| `~/.local/share/pdbackup/repo` | Local repository |
| `~/.local/state/pdbackup/` | Upload record, last-run times, lock, package lists |

Losing the upload record is harmless; the next sync lists Proton Drive again.
