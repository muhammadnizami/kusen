#!/usr/bin/env python3
"""QA: uses the demo on Windows like a person who is no expert. Usage: qa.py DEMO-FOLDER(with qemu) PROGRAM.exe OUT"""
import ctypes
import json
import os
import pathlib
import shutil
import subprocess
import sys
import threading
import time
from ctypes import wintypes

from PIL import ImageGrab

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import try_ as t

source, program, out = map(pathlib.Path, sys.argv[1:4])
source, program, out = source.resolve(), program.resolve(), out.resolve()
out.mkdir(exist_ok=True)
log = open(str(out / "demo.txt"), "w", encoding="utf-8")


def say(*words):
    line = " ".join(map(str, words))
    log.write(line + "\n")
    log.flush()
    print(line.encode("ascii", "backslashreplace").decode(), flush=True)


def fresh(name):
    """A new demo folder. The large parts are links to the same files, start.cmd is a copy."""
    folder = pathlib.Path("D:/qa") / name
    folder.mkdir(parents=True)
    for part in ("disk.qcow2", "vmlinuz", "initrd.img"):
        os.link(str(source / part), str(folder / part))
    shutil.copy(str(source / "start.cmd"), str(folder))
    subprocess.run(["cmd", "/c", "mklink", "/J", str(folder / "qemu"), str(source / "qemu")], check=True, stdout=subprocess.DEVNULL)
    return folder


class Run:
    def __init__(self, folder, port, display="none", seconds_to_connect=20):
        self.folder, self.port = folder, port
        surroundings = dict(os.environ, DEMO_OPTIONS="-qmp tcp:127.0.0.1:%d,server=on,wait=off" % port)
        if display:
            surroundings["DEMO_DISPLAY"] = display
        self.said = open(str(out / ("said-%d.txt" % port)), "wb")
        self.process = subprocess.Popen('cmd /s /c ""%s""' % (folder / "start.cmd"), env=surroundings, stdin=subprocess.PIPE,
                                        stdout=self.said, stderr=subprocess.STDOUT)
        self.machine = None
        end = time.time() + seconds_to_connect
        while time.time() < end and self.machine is None:
            try:
                self.machine = quick(port)
            except OSError:
                time.sleep(1)

    def text(self):
        return (out / ("said-%d.txt" % self.port)).read_bytes().decode("cp437", "replace").strip()

    def end(self):
        if self.machine:
            try:
                self.machine.ask("quit")
            except (OSError, ValueError, SystemExit):
                pass
        try:
            self.process.communicate(b"\r\n", 30)
        except subprocess.TimeoutExpired:
            say("  it had to be ended")
            subprocess.run(["taskkill", "/f", "/t", "/pid", str(self.process.pid)], stdout=subprocess.DEVNULL)
        return self.process.returncode


def quick(port):
    import socket
    socket.create_connection(("127.0.0.1", port), 1).close()
    return t.Machine(port)


def ready(machine, name, limit=600):
    start = time.time()
    while time.time() - start < limit:
        picture = machine.picture(out / (name + ".png"))
        if picture.size == (1280, 800) and t.colours(picture, (26, 4, 74, 52)) > 1 and t.colours(picture, (980, 770, 1280, 800)) > 1:
            say("  %s: desktop after %.0f seconds" % (name, time.time() - start))
            time.sleep(12)
            return machine.picture(out / (name + ".png"))
        time.sleep(3)
    say("  %s: NO desktop within %d seconds" % (name, limit))
    return None


def keys(machine, *names):
    machine.ask("send-key", keys=[{"type": "qcode", "data": name} for name in names])


def temp_files():
    return {str(path) for place in {os.environ["TEMP"], "C:/Windows/Temp"} for path in pathlib.Path(place).glob("*")}


def windows(only=""):
    found = []

    def each(window, _):
        text = ctypes.create_unicode_buffer(300)
        ctypes.windll.user32.GetWindowTextW(window, text, 300)
        if ctypes.windll.user32.IsWindowVisible(window) and text.value and only in text.value:
            found.append((window, text.value))
        return True
    ctypes.windll.user32.EnumWindows(ctypes.WINFUNCTYPE(ctypes.c_bool, wintypes.HWND, wintypes.LPARAM)(each), 0)
    return found


def screen(name):
    try:
        ImageGrab.grab().save(str(out / (name + ".png")))
    except OSError as problem:
        say("  no picture of the PC:", problem)


def case(name):
    def wrap(work):
        say("=== " + name)
        try:
            work()
        except (Exception, SystemExit) as problem:
            say("  the test itself had a problem:", type(problem).__name__, problem)
        subprocess.run(["taskkill", "/f", "/im", "qemu-system-x86_64.exe"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        time.sleep(2)
    return wrap


def attempt(folder, port, seconds=25):
    """Does it start at all? Says what the person sees."""
    run = Run(folder, port, seconds_to_connect=seconds)
    say("  started" if run.machine else "  NOT started", "- the window says:")
    code = run.end()
    say("   ", run.text().replace("\r", "").replace("\n", "\n    "))
    say("  ended with", code)


@case("the guide: 'Extract files' of 7-Zip, with the folder qemu as the place")
def extract():
    tool = r"C:\Program Files\7-Zip\7zG.exe"
    downloads = pathlib.Path("D:/downloads")
    downloads.mkdir()
    name = "qemu-w64-setup-20261218"
    shutil.copy(name + ".exe", str(downloads))
    goal = pathlib.Path("D:/guide/qemu")
    goal.parent.mkdir()
    # What the menu of the Explorer starts for "Extract files...".
    process = subprocess.Popen('"%s" x "-oD:\\downloads\\%s\\" -ad -- "D:\\downloads\\%s.exe"' % (tool, name, name))
    time.sleep(5)
    say("  windows:", windows())
    screen("guide-7zip-dialog")
    # The person writes the folder and presses OK.
    subprocess.run(["powershell", "-NoProfile", "-Command",
                    "Add-Type -A System.Windows.Forms; (New-Object -ComObject WScript.Shell).AppActivate(%d) | Out-Null; Start-Sleep 1; "
                    "[Windows.Forms.SendKeys]::SendWait('^a'); [Windows.Forms.SendKeys]::SendWait('D:\\guide\\qemu'); Start-Sleep 1" % process.pid])
    screen("guide-7zip-dialog-filled")
    subprocess.run(["powershell", "-NoProfile", "-Command", "Add-Type -A System.Windows.Forms; [Windows.Forms.SendKeys]::SendWait('{ENTER}')"])
    try:
        process.wait(150)
    except subprocess.TimeoutExpired:
        screen("guide-7zip-stuck")
        process.kill()
    say("  in D:\\guide\\qemu:", sorted(path.name for path in goal.glob("*"))[:8] if goal.exists() else "nothing")
    for part in ("disk.qcow2", "vmlinuz", "initrd.img"):
        os.link(str(source / part), str(goal.parent / part))
    shutil.copy(str(source / "start.cmd"), str(goal.parent))
    attempt(goal.parent, 4450)


@case("sizes")
def sizes():
    for part in ("disk.qcow2", "vmlinuz", "initrd.img", "start.cmd"):
        say("  %s = %.0f MB" % (part, (source / part).stat().st_size / 1e6))
    say("  qemu = %.0f MB" % (sum(path.stat().st_size for path in (source / "qemu").rglob("*") if path.is_file()) / 1e6))


@case("no right to write in the folder")
def rights():
    import getpass
    for port, made_before in ((4451, False), (4452, True)):
        folder = fresh("rights-%s" % made_before)
        if made_before:
            (folder / "programs").mkdir()
            (folder / "temporary").mkdir()
        subprocess.run(["icacls", str(folder), "/deny", getpass.getuser() + ":(OI)(CI)(WD,AD,WEA,WA)"], check=True, stdout=subprocess.DEVNULL)
        say("  folders made before:", made_before)
        attempt(folder, port)
        subprocess.run(["icacls", str(folder), "/remove:d", getpass.getuser()], stdout=subprocess.DEVNULL)


@case("many and large files")
def many():
    port = 4460
    for count in (100, 200, 250, 400, 1000):
        folder = fresh("many-%d" % count)
        (folder / "programs").mkdir()
        for n in range(count):
            (folder / "programs" / ("My program %d.exe" % n)).write_bytes(b"MZ")
        say("  %d small files" % count)
        port += 1
        attempt(folder, port)
    for megabytes in ((450,), (510,), (600,), (300, 300), (2500,)):
        folder = fresh("large-" + "-".join(map(str, megabytes)))
        (folder / "programs").mkdir()
        for n, size in enumerate(megabytes):
            with open(str(folder / "programs" / ("game%d.exe" % n)), "wb") as file:
                file.truncate(size * 1000000)
        say("  files of", megabytes, "MB")
        port += 1
        attempt(folder, port, 40)


@case("as a person sees it: the window, names with foreign letters, folders, then closed with its X")
def person():
    before = temp_files()
    folder = fresh("my demo")
    programs = folder / "programs"
    (programs / "Game").mkdir(parents=True)
    for name in ("clock.exe", "Ärger.exe", "Müller Büro.exe", "Игра.exe", "太極.exe", "My game (1).exe", "UPPER.EXE",
                 "a very long name of a program that does not end - version 1.2.3.exe", "Game/game.exe"):
        shutil.copy(str(program), str(programs / name))
    (programs / "readme.txt").write_text("text")
    (programs / "desktop.ini").write_text("[.ShellClassInfo]")
    subprocess.run(["powershell", "-NoProfile", "-Command",
                    "$m = (New-Object -ComObject WScript.Shell).CreateShortcut('%s\\Notepad link.lnk'); $m.TargetPath = 'C:\\windows\\system32\\notepad.exe'; $m.Save();"
                    "$m = (New-Object -ComObject WScript.Shell).CreateShortcut('%s\\PC link.lnk'); $m.TargetPath = 'C:\\Program Files\\Git\\git-bash.exe'; $m.Save()" % (programs, programs)])
    say("  programs:", sorted(path.name for path in programs.iterdir()))
    run = Run(folder, 4470, display=None)
    time.sleep(3)
    say("  windows of the PC:", windows())
    screen("person-pc-at-once")
    if not run.machine:
        say("   ", run.text())
        return
    picture = ready(run.machine, "person-desktop")
    screen("person-pc-desktop")
    memory = subprocess.run(["powershell", "-NoProfile", "-Command", "(Get-Process qemu-system-x86_64).PeakWorkingSet64 / 1MB"], stdout=subprocess.PIPE).stdout.decode().strip()
    say("  memory of QEMU in MB:", memory)
    if picture:
        # Every icon after the first column, one after the other, and Clock/clock, which are 2nd and 3rd.
        places = [(0, 1), (0, 2)] + [(1, row) for row in range(7)] + [(2, row) for row in range(6)]
        for column, row in places:
            if t.colours(t.icon(picture, column, row), (0, 0, 48, 48)) < 2:
                continue
            run.machine.double_click(50 + 100 * column, 30 + 104 * row)
            time.sleep(14)
            run.machine.picture(out / ("person-icon-%d-%d.png" % (column, row)))
            keys(run.machine, "alt", "f4")
            time.sleep(4)
    screen("person-pc-used")
    qemu = [pair for pair in windows("QEMU")]
    say("  closing:", qemu)
    for window, _ in qemu:
        ctypes.windll.user32.PostMessageW(window, 0x10, 0, 0)
    try:
        run.process.communicate(b"", 40)
    except subprocess.TimeoutExpired:
        say("  the start window is still open after 40 seconds")
        screen("person-pc-not-closed")
    say("  ended with", run.process.returncode, "- it said:", run.text())
    say("  temporary afterwards:", [(path.name, path.stat().st_size) for path in (folder / "temporary").iterdir()])
    say("  new on drive C:", sorted(temp_files() - before))


@case("started twice at once, then the first one is used")
def twice():
    folder = fresh("twice")
    first = Run(folder, 4480)
    second = Run(folder, 4481, seconds_to_connect=30)
    say("  first:", bool(first.machine), " second:", bool(second.machine))
    say("  the second says:", second.text())
    done = []
    threads = [threading.Thread(target=lambda r=run, n=name: done.append((n, bool(ready(r.machine, n, 700)))))
               for run, name in ((first, "twice-first"), (second, "twice-second")) if run.machine]
    [thread.start() for thread in threads]
    [thread.join() for thread in threads]
    say("  desktops:", done)
    say("  temporary:", [path.name for path in (folder / "temporary").iterdir()])
    say("  ends:", second.end(), first.end())
    say("  the first says:", first.text())


@case("the console window is closed with its X instead of the window of the demo")
def console():
    folder = fresh("console")
    run = Run(folder, 4490)
    time.sleep(5)
    subprocess.run(["taskkill", "/f", "/t", "/pid", str(run.process.pid)], stdout=subprocess.DEVNULL)
    time.sleep(2)
    say("  left in temporary:", [(path.name, path.stat().st_size) for path in (folder / "temporary").iterdir()])


@case("the demo's disk has not changed")
def same():
    import hashlib
    say(" ", hashlib.sha256((source / "disk.qcow2").read_bytes()).hexdigest() == os.environ["DISK_BEFORE"])
