# Pack size

`pdbackup` passes `--pack-size=64` to restic (restic's default is 16 MiB).

Measured on 2026-12-29 with restic 0.19.1, 12 CPUs, a RAM-backed disk and about
620 MiB of generated data (6000 small files, ten 64 MiB files):

| Pack size | First backup | Pack files | Repository | After a small change |
|---|---|---|---|---|
| 16 MiB | 1.9 s | 35 | 550 MiB | +2 files, +4 MiB |
| 32 MiB | 1.8 s | 18 | 553 MiB | +2 files, +4 MiB |
| 64 MiB | 1.7 s | 10 | 556 MiB | +2 files, +4 MiB |
| 128 MiB | 1.8 s | 6 | 559 MiB | +2 files, +4 MiB |

Speed and size barely change; the file count does. Every file costs Proton API
requests (and each CLI call 1 to 8 seconds), and Proton may throttle heavy use.
At 400 GiB, 16 MiB packs are about 25,000 files and 64 MiB packs about 6,400.

128 MiB halves that again, but each retry after a stall would resend more, pruning
rewrites more data per pack, and restic needs more memory. 64 MiB is the
compromise.

**Not measured:** upload speed to Proton Drive. That needs the live test.
