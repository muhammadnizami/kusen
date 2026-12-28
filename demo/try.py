#!/usr/bin/env python3
"""Starts the demo on Windows with its own start file, uses it like a person and takes pictures.

Usage: try.py DEMO-FOLDER PICTURES-FOLDER    Specification: FSD 006 in kusen-docs.
"""
import json
import os
import pathlib
import socket
import subprocess
import sys
import time

from PIL import Image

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


def main():
    demo, out = (pathlib.Path(name).resolve() for name in sys.argv[1:])
    out.mkdir(parents=True, exist_ok=True)
    surroundings = dict(os.environ, DEMO_DISPLAY="none", DEMO_OPTIONS="-qmp tcp:127.0.0.1:4444,server=on,wait=off")
    began = time.time()
    process = subprocess.Popen(["cmd", "/c", str(demo / "start.cmd")], env=surroundings, stdin=subprocess.DEVNULL)
    machine = Machine(4444)

    def wait_for(what, good, limit):
        start = time.time()
        while time.time() - start < limit:
            picture = machine.picture(out / (what + ".png"))
            if picture.size == (WIDTH, HEIGHT) and good(picture):
                print("%s = %.0f seconds" % (what, time.time() - start), flush=True)
                return
            time.sleep(1)
        raise SystemExit("%s: not within %d seconds" % (what, limit))

    # The first icon and the name in the corner are there.
    wait_for("desktop", lambda picture: colours(picture, (26, 4, 74, 52)) > 5 and colours(picture, (980, 770, 1280, 800)) > 5, LONGEST_START)
    print("from the start = %.0f seconds" % (time.time() - began))
    time.sleep(10)
    before = machine.picture(out / "icons.png")
    # Names in the order of the alphabet, with the user's own program among them: Editor is the fourth.
    machine.double_click(50, 364)
    wait_for("program", lambda picture: picture.crop((300, 0, 1280, 700)).tobytes() != before.crop((300, 0, 1280, 700)).tobytes(), 180)
    time.sleep(15)
    machine.picture(out / "program.png")
    machine.ask("quit")
    process.wait(60)


if __name__ == "__main__":
    main()
