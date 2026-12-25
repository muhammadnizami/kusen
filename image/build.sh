#!/bin/bash
# Builds the test image: Debian packages, the files in overlay/ and the branding.
# Needs root on Debian 13. CI uses a debian:trixie container.
#
# Usage: image/build.sh OUTPUT-FOLDER    writes root.img, vmlinuz and initrd.img
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
out=${1:?usage: image/build.sh OUTPUT-FOLDER}
root=$(mktemp -d)
trap 'rm -rf "$root"' EXIT
mkdir -p "$out"

brand() { python3 -c 'import json, sys; print(json.load(open(sys.argv[1]))[sys.argv[2]])' "$here/../branding/branding.json" "$1"; }

mmdebstrap --mode=root --variant=minbase \
  --include="$(grep -v '^#' "$here/packages.txt" | paste -sd,)" trixie "$root"

cp -r --no-preserve=ownership "$here/overlay/." "$root/"
chmod 755 "$root/usr/local/lib/test-run/run"
rm -f "$root/etc/os-release"
cat > "$root/etc/os-release" <<END
NAME="$(brand name)"
PRETTY_NAME="$(brand name) test image"
ID=$(brand id)
ID_LIKE=debian
VERSION_CODENAME=trixie
HOME_URL="$(brand website)"
END
brand id > "$root/etc/hostname"
chroot "$root" useradd --create-home --shell /bin/bash user
chroot "$root" systemctl enable --quiet test-run.service
chroot "$root" systemctl mask --quiet getty@tty1.service

cp "$root"/boot/vmlinuz-* "$out/vmlinuz"
cp "$root"/boot/initrd.img-* "$out/initrd.img"
rm -f "$out/root.img"
mke2fs -q -t ext4 -d "$root" "$out/root.img" 6G
du -sh "$root" | sed 's/\t.*/ in the image/'
