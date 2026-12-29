#!/bin/sh
# Build dist/pdbackup_VERSION_all.deb. Run from the source root via "make deb".
set -eu
version=$1
stage=$(mktemp -d)
make install DESTDIR="$stage" PREFIX=/usr
# Debian keeps zsh completions here.
mkdir -p "$stage/usr/share/zsh/vendor-completions"
mv "$stage/usr/share/zsh/site-functions/_pdbackup" "$stage/usr/share/zsh/vendor-completions/"
rmdir "$stage/usr/share/zsh/site-functions"
gzip -9n "$stage/usr/share/man/man1/pdbackup.1"
mkdir -p "$stage/DEBIAN" dist
# restic is only recommended: several releases ship one older than 0.17.1.
cat > "$stage/DEBIAN/control" <<CONTROL
Package: pdbackup
Version: $version
Architecture: all
Maintainer: The pdbackup authors <noreply@invalid>
Depends: python3 (>= 3.9)
Recommends: restic
Section: utils
Priority: optional
Description: encrypted Linux backups to Proton Drive
 Uses restic for encrypted, deduplicated snapshots and Proton's proton-drive
 program, which must be installed separately, for the upload.
CONTROL
chmod 755 "$stage"
dpkg-deb --root-owner-group --build "$stage" "dist/pdbackup_${version}_all.deb"
