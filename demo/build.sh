#!/bin/bash
# Makes the demo from the finished test image: a disk with example programs, a start file for Windows
# and an empty folder for the user's own programs. It needs root on Debian 13.
#
# Usage: demo/build.sh IMAGE-FOLDER OUTPUT-FOLDER
# Specification: FSD 006 in kusen-docs.
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
image=$(realpath "$1")
mkdir -p "$2/programs"
out=$(realpath "$2")
work=$(mktemp -d)
trap 'mountpoint -q "$work/disk" && umount "$work/disk"; rm -rf "$work"' EXIT
export CARGO_TARGET_DIR=$work/target
# The version of Rust that building the image has installed.
export RUSTUP_TOOLCHAIN=$(sed -n 's/^channel = "\(.*\)"/\1/p' "$here/../desktop/rust-toolchain.toml")
(cd "$here/../tests/conformance" && cargo build --release --locked --target x86_64-pc-windows-gnu --bin window)
window=$CARGO_TARGET_DIR/x86_64-pc-windows-gnu/release/window.exe

cp --sparse=always "$image/root.img" "$work/root.img"
mkdir "$work/disk"
mount -o loop "$work/root.img" "$work/disk"
desktop=$work/disk/home/user/Desktop
wine=$(dirname "$(find "$work/disk/usr/local/lib" -path '*x86_64-windows/notepad.exe')")
cp "$wine/notepad.exe" "$desktop/Editor.exe"
cp "$wine/winemine.exe" "$desktop/Minesweeper.exe"
cp "$wine/clock.exe" "$desktop/Clock.exe"
for example in normal hang crash; do cp "$window" "$desktop/$example.exe"; done
echo 'This is no program.' > "$desktop/broken.exe"
chown --reference="$work/disk/home/user" "$desktop"/*
install -m 755 "$here/copy-programs" "$work/disk/usr/local/lib/desktop/copy-programs"
cp "$here/copy-programs.service" "$work/disk/etc/systemd/system/"
chroot "$work/disk" systemctl enable --quiet copy-programs.service
# This belongs to the tests. Without its disk it switches the machine off.
chroot "$work/disk" systemctl disable --quiet test-run.service
# QEMU's window offers a small screen at first, so say which size it should have.
mkdir -p "$work/disk/etc/X11/xorg.conf.d"
cat > "$work/disk/etc/X11/xorg.conf.d/screen-size.conf" <<END
Section "Monitor"
  Identifier "Virtual-1"
  Modeline "1280x800" 83.50 1280 1352 1480 1680 800 803 809 831 -hsync +vsync
  Option "PreferredMode" "1280x800"
EndSection
END
umount "$work/disk"

qemu-img convert -c -f raw -O qcow2 "$work/root.img" "$out/disk.qcow2"
cp "$image/vmlinuz" "$image/initrd.img" "$out/"
sed 's/$/\r/' "$here/start.cmd" > "$out/start.cmd"
ls -lh "$out"
