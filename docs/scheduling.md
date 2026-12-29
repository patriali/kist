# Scheduling

**Nothing runs by itself until you install the schedule.**

```sh
pdbackup schedule install    # create and enable the daily job
pdbackup schedule show       # print it
pdbackup schedule remove
pdbackup -n schedule install # see what would be installed
```

The job runs `pdbackup run`: back up, upload, and apply retention when due.

## With systemd

A user timer named `pdbackup.timer` (or `pdbackup-PROFILE.timer`).

```sh
systemctl --user list-timers pdbackup.timer
journalctl --user -u pdbackup.service
```

With the default `calendar = "daily"` it starts shortly after midnight, plus a
random delay of up to `randomized_delay`. If the computer was off or asleep, it
runs when it is next on.

User timers normally run only while you are logged in. To run them otherwise:

```sh
sudo loginctl enable-linger "$USER"
```

Then a run can start before you log in, while the keyring is still locked, and
the upload fails with exit code 5. See
[Troubleshooting](troubleshooting.md#exit-code-5).

## Without systemd

A line in your crontab. cron cannot catch up on missed runs, so it starts every
hour with `--if-due`, which does nothing if a recent run succeeded. `calendar`
must be `hourly`, `daily`, `weekly` or `monthly`.

## Changing the time

```toml
[profile.default.schedule]
calendar = "*-*-* 13:00"     # any systemd OnCalendar expression
randomized_delay = "15m"
```

Run `pdbackup schedule install` again after changing it.

## Hooks

Commands that run around `pdbackup run`:

```toml
[profile.default.hooks]
pre_backup   = ["/home/you/bin/dump-database"]
post_success = ["notify-send 'Backup finished'"]
on_failure   = ["notify-send 'Backup failed'"]
```

They run without a shell, so pipes and `&&` do not work; put those in a script.
If a `pre_backup` command fails, the run stops. `PDBACKUP_HOOK_STATUS` is
`starting`, `success`, `partial` or `failure`. Each command has one hour.
