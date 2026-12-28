#!/bin/bash
# Prints who has the keyboard and where every window is. Never fails.
export DISPLAY=:0
echo "active=$(xdotool getactivewindow getwindowname 2>&1 | head -1) | keyboard=$(xdotool getwindowfocus getwindowname 2>&1 | head -1)"
for id in $(xprop -root _NET_CLIENT_LIST_STACKING | grep -o '0x[0-9a-f]*'); do
  name=$(xprop -id $id WM_NAME 2>/dev/null | cut -d'"' -f2)
  where=$(xwininfo -id $id 2>/dev/null | awk '/Absolute/ {printf "%s ", $NF} /Width|Height/ {printf "%s ", $NF} /Map State/ {printf "%s", $NF}')
  state=$(xprop -id $id _NET_WM_STATE 2>/dev/null | sed 's/.*= *//; s/_NET_WM_STATE_//g')
  frame=$(xprop -id $id _NET_FRAME_EXTENTS 2>/dev/null | sed 's/.*= *//')
  echo "  window [$name] inside x y w h: $where [$state] edges $frame"
done
echo "  type: $(xprop -name desktop _NET_WM_WINDOW_TYPE 2>&1 | sed "s/.*= *//")"
echo "  record: $(tail -n 5 /home/user/.wine/drive_c/test-record.txt 2>/dev/null | tr -d '\r' | paste -sd';')"
echo "  desktop process: $(pgrep -f 'desktop[.]exe' | paste -sd' ')"
