#!/bin/bash
# Builds our own Wine: one fixed release and the patches in patches/ (FSD 005 in kusen-docs).
# Needs Debian 13 with the packages in packages.txt. Takes about half an hour.
#
# Usage: wine/build.sh OUTPUT-FOLDER    writes wine-VERSION-CODE.tar.gz and prints its path
# The code stands for everything in this folder except *.md, so a finished build is used again until something changes.
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
case ${1:---help} in -*) sed -n '2,/^set /{s/^# \{0,1\}//p}' "$0"; exit 2 ;; esac
mkdir -p "$1"
out=$(realpath "$1")
. "$here/release"
code=$(cd "$here" && find . -type f ! -name '*.md' -print0 | LC_ALL=C sort -z | xargs -0 sha256sum | sha256sum | cut -c1-12)
result=$out/wine-$VERSION-$code.tar.gz
if [ -s "$result" ]; then echo "$result"; exit; fi

stop() { echo "wine/build.sh: $*" >&2; exit 1; }
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
name=wine-$VERSION.tar.xz
for change in "$here"/patches/*.patch; do
  about=$(sed '/^--- /,$d' "$change")
  [[ $(basename "$change") =~ ^[0-9]{4}- ]] && grep -q '^Work item: https' <<< "$about" && grep -q '^Test: .' <<< "$about" ||
    stop "$(basename "$change") has no number, or does not say its work item and its test"
done
# Linux 6.12 already has this file, but not everything in it. Wine would leave NTSYNC out without a word.
printf '#include <linux/ntsync.h>\n#ifdef NTSYNC_IOC_EVENT_READ\ncomplete\n#endif\n' | gcc -E - 2> /dev/null | grep -qx complete ||
  stop "the kernel headers are too old for NTSYNC, install linux-libc-dev from backports"
{
  curl -fsSL --retry 3 -o "$work/$name" "https://dl.winehq.org/wine/source/${VERSION%%.*}.$([ "${VERSION#*.}" = 0 ] && echo 0 || echo x)/$name"
  echo "$SHA256  $work/$name" | sha256sum --check --status || stop "$name has another checksum than the one in wine/release"
  mkdir "$work/source"
  tar -xf "$work/$name" -C "$work/source" --strip-components=1
  cd "$work/source"
  for change in "$here"/patches/*.patch; do
    # patch also accepts lines that have moved, and says so.
    fits=$(patch -p1 --fuzz=0 --no-backup-if-mismatch < "$change") && ! grep offset <<< "$fits" ||
      stop "$(basename "$change") does not fit Wine $VERSION: $fits"
  done

  # What is named here has to be found, or configure stops. --without: see "Not included" in FSD 005.
  parts=(alsa cups dbus fontconfig freetype gettext gnutls gstreamer opengl pulse sdl udev unwind usb vulkan
    x xcomposite xcursor xfixes xinerama xinput xinput2 xrandr xrender xshape xshm xxf86vm)
  left_out=(capi ffmpeg gphoto gssapi krb5 netapi opencl oss pcap pcsclite sane v4l2 wayland)
  ./configure --quiet --prefix=/usr/local --enable-archs=i386,x86_64 --disable-tests \
    "${parts[@]/#/--with-}" "${left_out[@]/#/--without-}" CFLAGS=-O2 CROSSCFLAGS=-O2 || stop "Wine cannot be built with every part"
  # There is no --with-odbc: without the package, Wine only notes a name without a version.
  grep -q '^#define SONAME_LIBODBC "libodbc.so.[0-9]' include/config.h || stop "database support is missing, install unixodbc-dev"
  make -s -j"$(nproc)"
  make -s install-lib DESTDIR="$work/root"

  # The libraries that Wine opens by name while it runs. image/build.sh checks that they are there.
  sed -n 's/^#define SONAME_LIB[A-Z0-9_]* "\(.*\)"$/\1/p' include/config.h | sort -u > "$work/root/usr/local/share/wine/needed-libraries"
  test -s "$work/root/usr/local/share/wine/needed-libraries"
  tar -czf "$result.part" -C "$work/root" --owner=0 --group=0 .
  mv "$result.part" "$result"
} >&2
echo "$result"
