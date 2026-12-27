# Helpers for the QA lists of FSD 005. Source it: . /run/job/files/qa.sh
export DISPLAY=:0
D=/home/user/Desktop; F=/run/job/files
W() { xdotool search --onlyvisible --name "$1"; }
win() { runuser -u user -- env HOME=/home/user DISPLAY=:0 WINEDEBUG=-all 'WINEDLLOVERRIDES=mscoree,mshtml=;winedbg.exe=d' wine "$@"; }
bg() { setsid runuser -u user -- env HOME=/home/user DISPLAY=:0 WINEDEBUG=-all 'WINEDLLOVERRIDES=mscoree,mshtml=;winedbg.exe=d' wine "$@" < /dev/null > /dev/null 2>&1 & }
place() { xdotool search --onlyvisible --name "^Test: $1\$" windowmove --sync "$2" "$3"; }
# Every process that runs from Wine's folders.
pids() { for p in /proc/[0-9]*; do case $(readlink "$p/exe") in /usr/local/*wine*) echo "${p#/proc/}" ;; esac; done; }
snap() { pids | sort > /run/old; echo "Wine processes before: $(wc -l < /run/old)"; }
back() { W '^desktop$' > /dev/null && pgrep -f 'desktop[.]exe' > /run/now && ! grep -qxFf /run/old /run/now; }
show() { ps -u user -o pid,ppid,stat,etimes,args; systemctl is-active screen window-manager wine desktop | paste -sd' '; }
# Nothing of the earlier Wine is left, and there is exactly one of each shared part.
clean() {
  bad=0
  left=$(pids | sort | comm -12 - /run/old | paste -sd,)
  [ -z "$left" ] || { echo "LEFT OVER:"; ps -o pid,stat,args -p "$left"; bad=1; }
  [ "$(pgrep -cx wineserver)" = 1 ] || { echo "WINESERVERS: $(pgrep -cx wineserver)"; bad=1; }
  [ "$(pgrep -fc 'desktop[.]exe')" = 1 ] || { echo "DESKTOPS: $(pgrep -fc 'desktop[.]exe')"; bad=1; }
  ! W '^Test: ' > /dev/null || { echo "DEAD WINDOW"; bad=1; }
  show; return $bad
}
wait_back() { for n in $(seq 100); do back && { echo "back after about $n tenths"; return 0; }; sleep 0.1; done; echo "NOT BACK in 10 seconds"; show; return 1; }
# Ends wineserver $1 seconds after a program was started.
starting() { snap; bg $D/n64.exe; sleep "$1"; pids | sort > /run/old; pkill -9 -x wineserver; wait_back || return 1; sleep 3; clean; }
# Starts a program $1 seconds after wineserver ended, before the service is back.
gap() { snap; pkill -9 -x wineserver; sleep "$1"; bg $D/n64.exe; sleep 10; pgrep -ax wineserver; W '^desktop$' > /dev/null || { echo 'NO DESKTOP'; show; return 1; }; show; [ "$(pgrep -cx wineserver)" = 1 ]; }
again_and_again() { snap; for n in 1 2 3 4 5; do for _ in $(seq 50); do pkill -9 -x wineserver && break; sleep 0.05; done; done; wait_back; }
sync_files() { for name in "$@"; do for p in $(pgrep -f "$name[.]exe"); do echo "$name $p: $(ls -l /proc/$p/fd | grep -c ntsync) NTSYNC files; $(ls -l /proc/$p/fd | grep ntsync | sed 's/.*-> //' | sort | uniq -c | paste -sd' ')"; done; done; }
set_value() { win reg add "$1" /v "$2" /d yes /f; }
get_value() { win reg query "$1" /v "$2" | tr -d '\r' | grep yes; }
ten() { for n in 1 2 3 4 5; do cp $F/window.exe /home/user/t$n.exe; cp $F/window32.exe /home/user/u$n.exe; done; for n in 1 2 3 4 5; do bg /home/user/t$n.exe; bg /home/user/u$n.exe; done; for _ in $(seq 200); do [ "$(W '^Test: [tu][1-5]$' | wc -l)" = 10 ] && return 0; sleep 0.1; done; W '^Test: '; return 1; }
# Ends wineserver again and again, each time a little later in the return of the desktop.
later() { snap; for t in "$@"; do pkill -9 -x wineserver || echo "no wineserver before $t"; sleep "$t"; done; pids | sort > /run/old; pkill -9 -x wineserver; wait_back || return 1; sleep 3; clean; }
