#!/bin/bash
# start.sh NAME COMMAND...   runs a command as the normal user, on the screen of the trial
name=$1; shift
exec systemd-run --quiet --unit="$name" --uid=user -p SupplementaryGroups=video -p "StandardOutput=file:/run/$name.txt" \
  --setenv=HOME=/home/user --setenv=DISPLAY=:0 --setenv=WINEDEBUG=-all --setenv=vblank_mode=0 \
  --setenv=XDG_RUNTIME_DIR=/run/trial --setenv=LIBSEAT_BACKEND=seatd --setenv=WLR_RENDERER=pixman \
  "--setenv=TEST_RECORD=Z:\\tmp\\$name.txt" \
  "--setenv=WINEDLLOVERRIDES=mscoree,mshtml=;winedbg.exe=d" "$@"
