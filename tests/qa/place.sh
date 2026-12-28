#!/bin/bash
# place.sh NAME X Y
export DISPLAY=:0
for n in $(seq 100); do id=$(xdotool search --onlyvisible --name "^Test: $1\$" | tail -1); [ -n "$id" ] && break; sleep 0.1; done
[ -n "$id" ] && xdotool windowmove --sync $id $2 $3; echo "$1 = $id"
