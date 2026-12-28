#!/usr/bin/env python3
"""Starts the demo on Windows with its own start file, uses it like a person and takes pictures.

Usage: try.py DEMO-FOLDER PICTURES-FOLDER    Specification: FSD 006 in kusen-docs.
"""
import hashlib
import json
import os
import pathlib
import socket
import subprocess
import sys
import time

from PIL import Image, ImageGrab

WIDTH, HEIGHT = 1280, 800
LONGEST_START = 420  # seconds


class Machine:
    def __init__(self, port):
        for _ in range(60):
            try:
                self.connection = socket.create_connection(("127.0.0.1", port), 5)
                break
            except OSError:
                time.sleep(1)
        else:
            raise SystemExit("the machine did not start")
        self.connection.settimeout(60)
        self.answers = self.connection.makefile("r", encoding="utf-8")
        self.answers.readline()
        self.ask("qmp_capabilities")

    def ask(self, command, **arguments):
        self.connection.sendall((json.dumps({"execute": command, "arguments": arguments}) + "\n").encode())
        while True:
            answer = json.loads(self.answers.readline())
            if "error" in answer:
                raise SystemExit("%s: %s" % (command, answer["error"]))
            if "return" in answer:
                return answer["return"]

    def picture(self, path):
        self.ask("screendump", filename=str(path.with_suffix(".ppm")))
        with Image.open(str(path.with_suffix(".ppm"))) as picture:
            picture = picture.convert("RGB")
        path.with_suffix(".ppm").unlink()
        picture.save(str(path))
        return picture

    def double_click(self, x, y):
        place = [{"type": "abs", "data": {"axis": axis, "value": value * 32767 // length}}
                 for axis, value, length in (("x", x, WIDTH), ("y", y, HEIGHT))]
        self.ask("input-send-event", events=place)
        for down in (True, False, True, False):
            self.ask("input-send-event", events=[{"type": "btn", "data": {"button": "left", "down": down}}])
            time.sleep(0.05)


def colours(picture, area):
    return len(picture.crop(area).getcolors(WIDTH * HEIGHT) or ())


def icon(picture, column, row):
    left, top = column * 100 + 26, row * 104 + 4
    return picture.crop((left, top, left + 48, top + 48))


def share(picture, area, colour):
    """How much of an area has exactly this colour."""
    part = picture.crop(area)
    return dict((value, count) for count, value in part.getcolors(WIDTH * HEIGHT)).get(colour, 0) / (part.width * part.height)


def need(text, right):
    print("%s %s" % ("ok     " if right else "PROBLEM", text), flush=True)
    if not right:
        raise SystemExit(1)


class Demo:
    """Starts the demo and closes it again."""

    def __init__(self, folder, out):
        self.folder, self.out = folder, out

    def __enter__(self):
        surroundings = dict(os.environ, DEMO_OPTIONS="-qmp tcp:127.0.0.1:4444,server=on,wait=off")
        # Like a double-click in the Explorer.
        self.process = subprocess.Popen('cmd /s /c ""%s""' % (self.folder / "start.cmd"), env=surroundings, stdin=subprocess.DEVNULL)
        self.machine = Machine(4444)
        # The first icon and the name in the corner are there.
        self.wait_for("desktop", lambda picture: colours(picture, (26, 4, 74, 52)) > 1 and colours(picture, (980, 770, 1280, 800)) > 1, LONGEST_START)
        time.sleep(10)
        return self

    def __exit__(self, *problem):
        self.machine.ask("quit")
        self.process.wait(60)

    def wait_for(self, what, good, limit):
        start = time.time()
        while time.time() - start < limit:
            picture = self.machine.picture(self.out / (what + ".png"))
            if picture.size == (WIDTH, HEIGHT) and good(picture):
                print("%s = %.0f seconds" % (what, time.time() - start), flush=True)
                return
            time.sleep(1)
        raise SystemExit("%s: not within %d seconds" % (what, limit))


def main():
    folder, out = (pathlib.Path(name).resolve() for name in sys.argv[1:])
    out.mkdir(parents=True, exist_ok=True)

    def checksum():
        return hashlib.sha256((folder / "disk.qcow2").read_bytes()).hexdigest()

    original = checksum()
    with Demo(folder, out) as demo:
        machine = demo.machine
        icons = machine.picture(out / "icons.png")
        # The examples fill the first column. The user's own program is the first in the second one.
        usual = icon(icons, 0, 6)
        need("the examples are there", all(colours(icon(icons, 0, row), (0, 0, 48, 48)) > 1 for row in range(7)))
        need("the user's program has its own picture", colours(icon(icons, 1, 0), (0, 0, 48, 48)) > 1
             and icon(icons, 1, 0).tobytes() != usual.tobytes())
        parts = json.dumps(machine.ask("query-pci"))
        need("there is no network card", "thernet" not in parts and "etwork" not in parts)
        disks = {disk["device"]: disk["inserted"] for disk in machine.ask("query-block") if disk.get("inserted")}
        need("only the demo's disk and the folder with programs are connected", set(disks) == {"disk", "programs"})
        need("the folder can only be read", disks["programs"]["ro"])
        need("temporary files are next to the start file", any((folder / "temporary").iterdir()))
        ImageGrab.grab().save(str(out / "the-pc.png"))
        second = subprocess.run('cmd /s /c ""%s""' % (folder / "start.cmd"), stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, timeout=60)
        need("a second start says that it is already running", b"already running" in second.stdout)
        # The editor is the fourth in the alphabet. Its large white page is no error message.
        machine.double_click(50, 364)
        demo.wait_for("editor", lambda picture: share(picture, (20, 80, 730, 530), (255, 255, 255)) > 0.95, 180)
        machine.double_click(50, 590)  # on the game's name, because the editor covers its picture
        demo.wait_for("game", lambda picture: share(picture, (0, 0, WIDTH, HEIGHT), (255, 255, 0)) > 0, 180)  # its yellow face
        time.sleep(5)
        machine.picture(out / "game.png")
    with Demo(folder, out) as demo:
        again = demo.machine.picture(out / "second-start.png")
        need("the second start looks like the first", again.tobytes() == icons.tobytes())
    need("the demo's disk has not changed", checksum() == original)


if __name__ == "__main__":
    main()
