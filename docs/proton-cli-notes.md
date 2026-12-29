# `proton-drive` CLI notes (Phase 0)

Checked on 2026-12-29, on Arch Linux x86-64.

- Binary: `Proton Drive CLI cli-drive@0.9.0+75612299`, SDK `js@0.22.2+75612299`
- Download: <https://proton.me/download/drive/cli/0.9.0/linux-x64/proton-drive>
  (SHA-512 matched the download page)
- Source read: <https://github.com/ProtonDriveApps/sdk> at `59dd809c`, the 0.9.0
  changelog commit. The binary's own commit, `75612299`, is not in the public
  repository, so source-derived claims are strong evidence but not proof.
- `main` already differs from 0.9.0. Do not use it to describe the release.

Evidence tags: **[ran]** observed from the binary, **[source]** read in the
source, **[unverified]** needs a logged-in test.

No login was done and nothing was written to any Proton account. The binary ran
with an empty `HOME` and no reachable D-Bus.

## Decisions needed before Phase 1

### 1. Permanent deletion is unsafe to automate

- `delete` accepts only items already in the trash. `trash` moves them there. **[ran]**
- A trashed item is addressed as `/trash/<name>`. The CLI walks the **whole
  account trash** and takes the **first name match**. **[source]**

This reads outside the configured folder, and names such as `config` are not
unique, so it could permanently delete an unrelated file. UID addressing for
trash exists only in an unreleased commit (`d6a55d5b`).

**Proposal:** `pdbackup` only ever calls `trash`. It never calls `delete` or
`empty-trash`. Space is reclaimed when the user empties the trash.

Related: `max_size = "450GiB"` is about 483 GB, which leaves about 17 GB of the
500 GB free for trash and old revisions. A lower default such as `400GiB` leaves
more room. Whether trash counts towards quota is **[unverified]**.

### 2. `create-new-revision` does not repair a damaged file

On a name conflict the CLI compares the remote file's *claimed* SHA-1 with the
local one and skips if equal, before looking at the conflict strategy.
**[source]** The claimed SHA-1 is metadata written by the uploader, so damaged
stored bytes would still be skipped.

**Proposal:** when `verify` finds a bad file, trash it, then upload it again.

The same limit applies to sync rule 6: a matching size and SHA-1 in a listing
shows that the revision was committed with those claims. Only a download proves
the bytes.

### 3. No progress signal to detect a stall

- With `--json`, upload prints nothing until the end. Without it, progress is
  drawn only when stdout is a terminal. **[source]**
- "Offline" errors are retried every 5 s **with no attempt limit**. **[source]**
  This is one way to hang forever.
- Request timeouts are 30 s for metadata and 600 s for file data. **[source]**

**Proposal:** upload in bounded batches with a deadline of `stall_timeout` plus
`batch bytes / minimum rate`. A finer signal (the CLI's log file, or
`/proc/<pid>/io`) can be tried in the live test.

### 4. No `x64-baseline` download for 0.9.0

The README at 0.9.0 tells users to use `linux/x64-baseline`, but the download
page does not list it and both baseline URLs return 404. **[ran]** Listed Linux
builds: `x64`, `arm64`, `x64-musl`, `arm64-musl`.

So machines without AVX2 may have no official binary. That the `x64` build fails
on them is Proton's statement, **[unverified]** here.

**Proposal:** `doctor` detects missing AVX2, explains this, and points to
building from source. No download URL is invented.

## Corrections to the brief

| Brief says | Found |
|---|---|
| Size is at `activeRevision.value.claimedSize` | `activeRevision.claimedSize`, and `activeRevision.claimedDigests.sha1` (changed in 0.7.0) **[source]** |
| `delete` may be permanent or go through trash | Permanent, trashed items only **[ran]** |
| `x64-baseline` build exists | Not published for 0.9.0 **[ran]** |
| Escape `{ } [ ] * ?` | Escaping does not work reliably. Avoid it (below) |

## Commands and options [ran]

```
auth login
auth logout
filesystem list [-t TYPE] path          TYPE: file, folder, album, photo
filesystem info path
filesystem size path
filesystem create-folder parentPath name
filesystem upload [-f S] [-d S] [-t] localPath... parentPath
filesystem download [-f S] [-d S] path... localFolder
filesystem rename path newName
filesystem copy [-n NAME] sourcePath... targetParentPath
filesystem move sourcePath... targetParentPath
filesystem trash path...
filesystem restore path...
filesystem delete path...
filesystem empty-trash                  (never to be used)
version
```

Every command takes `-h/--help`, `-j/--json`, `-v/--verbose`. Command names may
be abbreviated; always spell them out. There is no `auth status`.

- Upload `-f`: `create-new-revision`, `rename`, `replace`, `skip`
- Upload `-d`: `merge`, `rename`, `replace`, `skip`
- Download `-f`: `rename`, `remove`, `skip`; `-d` adds `merge`
- Upload `-t/--skip-thumbnails`
- `replace` trashes the remote item. `pdbackup` should never pass it.
- With `--json` and no strategy, a conflict is a failure. **[source]**
- Download has no timestamp preservation in 0.9.0. restic does not need it.
- Running with no arguments starts an interactive shell. Always pass a command.

## Exit codes and errors

| Situation | Exit | Output |
|---|---|---|
| Success | 0 | |
| Not logged in | 1 | stderr `You need to login first` **[ran]** |
| Usage error, unknown command | 1 | usage on **stdout**, reason on stderr **[ran]** |
| Keyring unreachable | 1 | stderr `Failed to load session from secrets (...)` **[ran]** |
| `pass` missing | 1 | stderr `Failed to load session from pass (...)` **[ran]** |
| Any transfer item failed | 1 | details on stdout, count on stderr **[source]** |

- Everything that fails exits 1, so `pdbackup` must classify by stderr text.
  `2` is an internal signal and not a useful code.
- **`trash` and `delete` exit 0 even if individual items fail.** Parse each
  result's `ok` field. **[source]**
- A locked (as opposed to unreachable) keyring is **[unverified]**.

## JSON output [source]

- Upload and download print one summary object:
  `{transferredItems, transferredBytes, skippedItems, failedItems, failures: [{name, nodeUid?, error}]}`.
  Skipped items are counted, not named.
- `list` streams an array: `[`, items, `]`. A failure part way leaves
  **unterminated JSON** and exit 1. Accept a listing only if the exit code is 0
  **and** the whole output parses.
- A node has `uid`, `name: {ok, value}`, `type`, `totalStorageSize` and
  `activeRevision: {claimedSize, claimedDigests: {sha1, sha1Verified}, storageSize, ...}`.
  `name.ok` is false if the name cannot be decrypted.

## Behaviour

**Listing.** Child IDs always come from the API, but node details may come from a
local cache that is refreshed by events. **[source]** Whether a one-shot call can
show stale details after a change from another device is **[unverified]**.

**Path resolution reads parent folders.** To resolve
`/my-files/Backups/host`, the CLI lists `/my-files` and then `Backups` to find
each name, so sibling names are decrypted on this machine. A path segment that
is a node UID is fetched directly instead. **[source]** Phase 3 should try
storing the remote folder's UID and addressing it that way, after checking the
UID still points at the configured folder.

**Folder upload** recurses. **[source]** It fails on symlinks, special files and
mount points, and such a failure drops the rest of that folder's entries. Up to
5 files upload at once, in 4 MiB blocks.

**Interrupted upload** leaves a draft. The next upload of the same name deletes
the draft automatically only if it has the same client UID. **[source]** The UID
is stored in `clientUid.json`, so that file must persist. Another machine would
get a name conflict. **[unverified]** live.

**Maximum file size:** no client-side limit found. **[source]** Server limit
**[unverified]**.

**Throttling.** The SDK honours `retry-after` on HTTP 429 and gives up after 50
in a row. **[source]**

**Quota.** No command reports account free space. `filesystem size` returns
`{size, numberOfDescendants}` for one folder, **including trashed items**. **[ran]**
help, **[source]** shape. This is one call, inside the configured folder, and
suits sync rule 10.

**File names.** Local arguments containing `*?[{` are glob-expanded, including
the `download` target folder. A leading `~` is expanded. **[source]** Tested
against the binary's own runtime **[ran]**:

- wrapping characters in `[...]` fails for `{` and for backslash-containing paths;
- backslash escaping fails for most names, and `{a,b}` silently matched a
  *different* file, `a`.

So never pass a local path that needs escaping: run the CLI with `cwd` set to the
source or target folder and pass relative names. restic repository names are
plain hex, and the download target can be `.`. Remote paths are not globbed; only
`\/` is special.

**Login.** `auth login` opens or prints a browser URL. Session storage is set by
`PROTON_DRIVE_CREDENTIALS_STORE`: `keychain`, `pass` or `unsafe_file`. **[ran]**
`keychain` needs libsecret and a Secret Service.

**Files the CLI writes** (Linux, XDG). **[ran]**

| What | Where |
|---|---|
| Cache | `~/.cache/proton-drive-cli/` |
| Client UID, events | `~/.local/share/proton-drive-cli/` |
| Log | `~/.local/state/proton-drive-cli/proton-drive.log` |

`PROTON_DRIVE_CACHE_DIR` puts all three in one folder. The log level defaults to
`DEBUG` and the log was created world-readable (0644), so `pdbackup` should set
`PROTON_DRIVE_LOG_LEVEL=INFO` and a `077` umask.

`version` also contacts proton.me to check for updates. **[source]**

## Design notes that follow

- Upload each phase from a staging tree of hard links (`data/xx/<name>`) with
  folder strategy `merge`, so one call covers many subfolders instead of up to
  256 calls. Phase order stays `config`/`keys`, `data`, `index`, `snapshots`.
  To be measured against per-folder batches.
- Record the tested CLI version (0.9.0) and warn on any other.
- The fake CLI must copy these quirks: exit 1 for all errors, truncated JSON on
  failed listings, exit 0 on failed `trash` items, skip-by-claimed-SHA-1, drafts.

## Still to test with your account (needs permission)

1. Real JSON from `list`, `info`, `size` and the upload summary.
2. Whether trash and old revisions count towards quota.
3. What an interrupted upload leaves, and draft cleanup.
4. Locked keyring behaviour.
5. Listing freshness after a change made elsewhere.
6. Call latency and throughput, for batching and `--pack-size`.
7. `/trash` is **not** to be listed during these tests.

## Not yet tested at all

The arm64 and musl binaries were not downloaded or run.
