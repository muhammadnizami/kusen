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


class Mode(ctypes.Structure):
    _fields_ = [("name", ctypes.c_wchar * 32), ("versions", wintypes.WORD * 2), ("size", wintypes.WORD), ("extra", wintypes.WORD), ("fields", wintypes.DWORD),
                ("union", ctypes.c_byte * 16), ("shorts", ctypes.c_short * 5), ("form", ctypes.c_wchar * 32), ("pixels", wintypes.WORD), ("bits", wintypes.DWORD),
                ("width", wintypes.DWORD), ("height", wintypes.DWORD), ("rest", wintypes.DWORD * 10)]


def larger_screen():
    mode, best, number = Mode(), None, 0
    mode.size = ctypes.sizeof(Mode)
    while ctypes.windll.user32.EnumDisplaySettingsW(None, number, ctypes.byref(mode)):
        if (mode.width, mode.height) in ((1920, 1080), (1600, 1200), (1920, 1200)):
            best = (mode.width, mode.height)
        number += 1
    if best:
        mode.width, mode.height, mode.fields = best[0], best[1], 0x180000
        say("screen of the PC:", best, "answer", ctypes.windll.user32.ChangeDisplaySettingsW(ctypes.byref(mode), 0))
    else:
        say("screen of the PC: no larger one,", number, "modes")


larger_screen()


@case("very large, and many files in a subfolder")
def large():
    folder = fresh("large")
    (folder / "programs").mkdir()
    with open(str(folder / "programs" / "game.exe"), "wb") as file:
        file.truncate(2500000000)
    attempt(folder, 4500, 60)
    folder = fresh("deep")
    (folder / "programs" / "Game").mkdir(parents=True)
    for n in range(400):
        (folder / "programs" / "Game" / ("My file %d.dat" % n)).write_bytes(b"MZ")
    say("  400 files in one subfolder")
    attempt(folder, 4501)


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
    # The size of the screen is what we want to know, so nothing here expects one.
    time.sleep(45)
    for n in range(100):
        picture = run.machine.picture(out / "person-desktop.png")
        if t.colours(picture, (26, 4, 74, 52)) > 1 and picture.getpixel((3, picture.height - 3)) == (0x1E, 0x3C, 0x5A):
            break
        time.sleep(4)
    time.sleep(15)
    picture = run.machine.picture(out / "person-desktop.png")
    say("  screen of the machine:", picture.size)
    screen("person-pc-desktop")
    order = ["a very long", "broken", "Clock example", "own clock", "crash", "Editor", "Game", "GER~1", "hang", "MBE~1", "Minesweeper", "My game", "normal",
             "Notepad link", "PC link", "readme", "UPPER"]
    rows = (picture.height - 40) // 104
    t.WIDTH, t.HEIGHT = picture.size
    for index in (0, 2, 3, 6, 7, 9, 11, 13, 14, 15, 16):
        run.machine.double_click(50 + 100 * (index // rows), 30 + 104 * (index % rows))
        time.sleep(15)
        run.machine.picture(out / ("person-icon-%02d-%s.png" % (index, order[index].replace(" ", "-").replace("~", ""))))
        keys(run.machine, "alt", "f4")
        time.sleep(4)
    for window, _ in windows("QEMU"):
        ctypes.windll.user32.ShowWindow(window, 3)
    time.sleep(15)
    say("  after maximising the window:", run.machine.picture(out / "person-maximised.png").size)
    screen("person-pc-maximised")
    for window, _ in windows("QEMU"):
        ctypes.windll.user32.ShowWindow(window, 9)
    time.sleep(10)
    say("  and back:", run.machine.picture(out / "person-back.png").size)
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
