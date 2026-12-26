#!/bin/bash
# Builds the test image: Debian packages, our Wine, our desktop, the files in overlay/ and the branding.
# Needs root on Debian 13, with the packages named in .github/workflows/tests.yml.
# The first time it also builds Wine, which needs the packages in wine/packages.txt.
#
# Usage: image/build.sh OUTPUT-FOLDER    writes root.img, vmlinuz and initrd.img
# BRANDING=other.json builds it with another name.
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
case ${1:---help} in -*) sed -n '2,/^set /{s/^# \{0,1\}//p}' "$0"; exit 2 ;; esac
out=$1
root=$(mktemp -d)
trap 'rm -rf "$root"' EXIT
mkdir -p "$out"
out=$(realpath "$out")
# rustup installs the version of Rust named in desktop/rust-toolchain.toml.
export CARGO_TARGET_DIR=$out/desktop
(cd "$here/../desktop" && cargo build --release --locked --target x86_64-pc-windows-gnu)
wine=$(bash "$here/../wine/build.sh" "$here/../build/wine" | tail -n 1)
version=$(cat "$here/../VERSION")

brand() { python3 -c 'import json, sys; print(json.load(open(sys.argv[1]))[sys.argv[2]])' "${BRANDING:-$here/../branding/branding.json}" "$1"; }

mmdebstrap --mode=root --variant=minbase \
  --setup-hook="mkdir -p \"\$1/etc/apt\" && cp -r '$here/overlay/etc/apt/preferences.d' \"\$1/etc/apt/\"" \
  --include="$(grep -v '^#' "$here/packages.txt" | paste -sd,)" trixie "$root" - <<END
deb http://deb.debian.org/debian trixie main
deb http://deb.debian.org/debian trixie-updates main
deb http://deb.debian.org/debian trixie-backports main
deb http://security.debian.org/debian-security trixie-security main
END

tar -xzf "$wine" -C "$root"
# So that title bars can use Wine's fonts, too.
mkdir -p "$root/usr/local/share/fonts"
ln -s ../wine/fonts "$root/usr/local/share/fonts/wine"
chroot "$root" ldconfig
missing=$(chroot "$root" sh -c 'cd /usr/local && { ldd bin/wine bin/wineserver lib/wine/x86_64-unix/*.so | sed -n "s/^[[:space:]]*\(.*\) => not found.*/\1/p"
  ldconfig -p | sed "s/^[[:space:]]*//; s/ .*//" | sort -u | comm -13 - share/wine/needed-libraries; } | sort -u |
  while read -r name; do [ -e "lib/wine/x86_64-unix/$name" ] || echo "$name"; done | grep -v "^libodbc.so$"' || true)
if [ -n "$missing" ]; then echo "image/build.sh: Wine needs libraries that are not in image/packages.txt:" $missing >&2; exit 1; fi

cp -r --no-preserve=ownership "$here/overlay/." "$root/"
chmod 755 "$root/usr/local/lib/test-run/run" "$root/usr/local/lib/desktop/wait-for-screen"
cp "$CARGO_TARGET_DIR/x86_64-pc-windows-gnu/release/desktop.exe" "$root/usr/local/lib/desktop/"
rm -f "$root/etc/os-release"
cat > "$root/etc/os-release" <<END
NAME="$(brand name)"
PRETTY_NAME="$(brand name) $version test image"
VERSION_ID=$version
ID=$(brand id)
ID_LIKE=debian
VERSION_CODENAME=trixie
HOME_URL="$(brand website)"
END
brand id > "$root/etc/hostname"
chroot "$root" useradd --create-home --shell /bin/bash user
chroot "$root" systemctl enable --quiet test-run.service screen.service window-manager.service desktop.service
chroot "$root" systemctl mask --quiet getty@tty1.service
# Sets up Wine once here instead of at every first start.
chroot "$root" runuser -u user -- mkdir /home/user/Desktop
mount -t proc proc "$root/proc"
chroot "$root" runuser -u user -- env HOME=/home/user WINEDEBUG=-all "WINEDLLOVERRIDES=mscoree,mshtml=" \
  sh -c 'wineboot --init && wineserver --wait'
umount "$root/proc"

cp "$root"/boot/vmlinuz-* "$out/vmlinuz"
cp "$root"/boot/initrd.img-* "$out/initrd.img"
rm -f "$out/root.img"
mke2fs -q -t ext4 -d "$root" "$out/root.img" 6G
du -sh "$root" | sed 's/\t.*/ in the image/'
