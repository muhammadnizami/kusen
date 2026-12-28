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


@case("the guide: 'Extract files' of 7-Zip, with the folder qemu as the place")
def extract():
    tool = r"C:\Program Files\7-Zip\7zG.exe"
    downloads, name = pathlib.Path("D:/downloads"), "qemu-w64-setup-20261218"
    downloads.mkdir()
    shutil.copy(name + ".exe", str(downloads))
    goal = pathlib.Path("D:/kusen-demo/qemu")
    goal.parent.mkdir()
    process = subprocess.Popen('"%s" x "-oD:\\downloads\\%s\\" -ad -- "D:\\downloads\\%s.exe"' % (tool, name, name))
    time.sleep(5)
    subprocess.run(["powershell", "-NoProfile", "-Command",
                    "Add-Type -A System.Windows.Forms; (New-Object -ComObject WScript.Shell).AppActivate(%d) | Out-Null; Start-Sleep 1; "
                    "[Windows.Forms.SendKeys]::SendWait('^a'); [Windows.Forms.SendKeys]::SendWait('D:\\kusen-demo\\qemu'); Start-Sleep 1" % process.pid])
    screen("guide-7zip")
    subprocess.run(["powershell", "-NoProfile", "-Command", "Add-Type -A System.Windows.Forms; [Windows.Forms.SendKeys]::SendWait('{ENTER}')"])
    process.wait(150)
    say("  in the folder qemu:", sorted(path.name for path in goal.glob("*"))[:8])
    for part in ("disk.qcow2", "vmlinuz", "initrd.img"):
        os.link(str(source / part), str(goal.parent / part))
    shutil.copy(str(source / "start.cmd"), str(goal.parent))
    attempt(goal.parent, 4600)


@case("too full, and just not too full")
def full():
    port = 4610
    for text, names in (("100 files, short names", ["program%d.exe" % n for n in range(100)]),
                        ("100 files, names of 45 letters", ["The setup program of a very nice game - %04d.exe" % n for n in range(100)]),
                        ("100 files, names of 80 letters", [("The setup program of a very nice game with a long name, version 1.2.3, 64-bit - %04d.exe" % n) for n in range(100)]),
                        ("60 files, names of 120 letters", ["x" * 112 + "%04d.exe" % n for n in range(60)]),
                        ("200 files", ["program%d.exe" % n for n in range(200)])):
        folder = fresh("full-%d" % port)
        (folder / "programs").mkdir()
        for name in names:
            (folder / "programs" / name).write_bytes(b"MZ")
        say("  " + text)
        attempt(folder, port)
        port += 1
    for size in (500, 600, 2500):
        folder = fresh("full-%d" % port)
        (folder / "programs").mkdir()
        with open(str(folder / "programs" / "game.exe"), "wb") as file:
            file.truncate(size * 1000000)
        say("  one file of %d MB" % size)
        attempt(folder, port, 40)
        port += 1


@case("two double-clicks at the same moment, a third one later, and a start after the end")
def twice():
    folder = fresh("twice")
    both = [Run(folder, 4630, seconds_to_connect=0), Run(folder, 4631, seconds_to_connect=0)]
    time.sleep(25)
    third = Run(folder, 4632, seconds_to_connect=5)
    for run in both + [third]:
        say("  %d still open: %s, says: %s" % (run.port, run.process.poll() is None, run.text()))
    subprocess.run(["taskkill", "/f", "/im", "qemu-system-x86_64.exe"], stdout=subprocess.DEVNULL)
    for run in both + [third]:
        run.end()
    say("  after the end:")
    attempt(folder, 4633)


def screen_of(width, height):
    mode, number = Mode(), 0
    mode.size = ctypes.sizeof(Mode)
    while ctypes.windll.user32.EnumDisplaySettingsW(None, number, ctypes.byref(mode)):
        if (mode.width, mode.height) == (width, height):
            mode.fields = 0x180000
            return ctypes.windll.user32.ChangeDisplaySettingsW(ctypes.byref(mode), 0) == 0
        number += 1
    return False


@case("the real window on PCs with a small and a large screen")
def sizes():
    port = 4640
    for size in ((1920, 1080), (1366, 768), (1280, 720)):
        if not screen_of(*size):
            say("  no screen of", size)
            continue
        run = Run(fresh("screen-%d" % size[0]), port, display=None)
        for n in range(100):
            picture = run.machine.picture(out / ("screen-%d-machine.png" % size[0]))
            if t.colours(picture, (26, 4, 74, 52)) > 1 and picture.getpixel((3, picture.height - 3)) == (0x1E, 0x3C, 0x5A):
                break
            time.sleep(4)
        time.sleep(10)
        say("  PC", size, "machine", run.machine.picture(out / ("screen-%d-machine.png" % size[0])).size)
        screen("screen-%d-pc" % size[0])
        for window, _ in windows("QEMU"):
            place = wintypes.RECT()
            ctypes.windll.user32.GetWindowRect(window, ctypes.byref(place))
            say("  the window is at", (place.left, place.top, place.right, place.bottom))
            ctypes.windll.user32.ShowWindow(window, 3)
        time.sleep(6)
        say("  maximised: machine", run.machine.picture(out / "now.png").size)
        screen("screen-%d-pc-maximised" % size[0])
        for window, _ in windows("QEMU"):
            ctypes.windll.user32.PostMessageW(window, 0x10, 0, 0)
        run.process.communicate(b"", 60)
        say("  ended with", run.process.returncode)
        port += 1
