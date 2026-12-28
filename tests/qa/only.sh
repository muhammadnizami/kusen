#!/bin/bash
# Puts exactly these programs on the desktop, and ends the others.
pkill -9 -f 'Desktop.*[.]exe'; pkill -9 -f 'notepad[.]exe'
rm -rf /home/user/Desktop/*
for name; do
  case $name in editor) cp /usr/local/lib/wine/x86_64-windows/notepad.exe /home/user/Desktop/editor.exe;; broken*) echo text > /home/user/Desktop/$name.exe;; *) cp /run/job/files/window.exe "/home/user/Desktop/$name.exe";; esac
done
chown -R user: /home/user/Desktop; rm -f /home/user/.wine/drive_c/test-record.txt; ls /home/user/Desktop
