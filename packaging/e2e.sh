#!/bin/sh
# Back up, then restore on a "new machine" with only restic, proton-drive (the
# stand-in), the zipapp and the password.
# Usage: e2e.sh PYZ RESTIC PYTHON   (from the source root)
set -eu
pyz=$1 restic=$2 python=$3
source_root=$(pwd)
work=$(mktemp -d)
mkdir -p "$work/bin" "$work/data/sub" "$work/proton" "$work/old" "$work/new"
ln -s "$restic" "$work/bin/restic"
ln -s "$(command -v "$python")" "$work/bin/python3"
printf '#!/bin/sh\nexec "%s" "%s" "$@"\n' "$python" "$source_root/tests/fake_proton_drive.py" \
    >"$work/bin/proton-drive"
chmod 755 "$work/bin/proton-drive"
echo hello >"$work/data/file"
echo world >"$work/data/sub/other"
ln -s file "$work/data/link"
(umask 077 && echo e2e-password >"$work/password")

run() {
    home=$1
    shift
    env -i HOME="$home" PATH="$work/bin:/usr/bin:/bin" FAKE_PD="$work/proton" \
        FAKE_PD_ROOT=/my-files/Backups/e2e \
        PDBACKUP_PATHS="$work/data" \
        PDBACKUP_REMOTE_PATH=/my-files/Backups/e2e \
        PDBACKUP_REPOSITORY_PASSWORD_FILE="$work/password" \
        PDBACKUP_REPOSITORY_MIN_FREE_SPACE=1B \
        PDBACKUP_SYSTEM_STATE_PACKAGES=false \
        PDBACKUP_SYSTEM_STATE_ENABLED_SERVICES=false \
        "$python" "$pyz" "$@"
}

run "$work/old" init --recovery-saved --quiet
run "$work/old" run
run "$work/new" restore --from-remote --target="$work/restored"
diff -r --no-dereference "$work/data" "$work/restored$work/data" 2>/dev/null ||
    diff -r "$work/data" "$work/restored$work/data"
test ! -e "$work/proton/violations"
echo "end-to-end restore: ok"
