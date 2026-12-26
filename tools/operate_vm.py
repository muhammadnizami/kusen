#!/usr/bin/env python3
"""Operates the test virtual machine: clicks, types, takes pictures and runs commands.

The steps come from a text file, one per line. FSD 004 in kusen-docs lists them.
Needs the image from image/build.sh, QEMU and mke2fs. The machine has no network
and the image is not changed. Writes the pictures, steps.txt and console.log to --out.
Exit code 0 = every step worked, 1 = one did not, with the reason.

Specification: FSD 004 in kusen-docs.
"""
import argparse
import base64
import json
import pathlib
import re
import socket
import subprocess
import sys
import time

import run_vm

START_SECONDS = 240
ANSWER_SECONDS = 60  # for one answer of the machine
DOUBLE_CLICK_PAUSE = 0.05  # seconds between the clicks; Windows allows 0.5
NUMBER = r"\d{1,5}(?:\.\d{1,3})?"
POINT = r"\d{1,5} \d{1,5}"
STEPS = {
    "click": POINT, "double-click": POINT, "right-click": POINT, "drag": POINT + " " + POINT,
    "keys": r"[a-z0-9_]+(?:\+[a-z0-9_]+)*", "type": r"[ -~]+", "picture": r"[A-Za-z0-9-]+", "still": NUMBER,
    "wait": NUMBER, "run": r".+", "expect": r".+", "until": NUMBER + r" .+", "power-button": "", "off": NUMBER,
}
# Keys of an American keyboard, by their QEMU names.
KEYS = {" ": "spc", "-": "minus", "=": "equal", "[": "bracket_left", "]": "bracket_right", ";": "semicolon", "'": "apostrophe",
        "`": "grave_accent", "\\": "backslash", ",": "comma", ".": "dot", "/": "slash"}
SHIFTED = dict(zip('~!@#$%^&*()_+{}|:"<>?', "`1234567890-=[]\\;',./"))


class Problem(Exception):
    """A step did not work."""


def read_steps(text):
    """Returns (line number, step, its details) for each line, and refuses what does not exist."""
    steps = []
    for number, line in enumerate(text.splitlines(), 1):
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        name, _, rest = line.partition(" ")
        if name not in STEPS or not re.fullmatch(STEPS[name], rest.strip()):
            raise ValueError("line %d is not a step: %s" % (number, line))
        steps.append((number, name, rest.strip()))
    if not steps:
        raise ValueError("there are no steps")
    return steps


def keys_for(character):
    """The keys that type one character."""
    if character in SHIFTED:
        return ["shift"] + keys_for(SHIFTED[character])
    if character.isupper():
        return ["shift", character.lower()]
    return [KEYS.get(character, character)]


class Connection:
    """Lines of text from and to the machine. The machine calls us, so no fixed port is needed."""

    def __init__(self):
        self.listener = socket.socket()
        self.listener.bind(("127.0.0.1", 0))
        self.listener.listen(1)
        self.port = self.listener.getsockname()[1]
        self.socket, self.received = None, b""

    def accept(self, deadline):
        self.listener.settimeout(max(deadline - time.time(), 0.01))
        self.socket = self.listener.accept()[0]

    def send(self, line):
        self.socket.sendall(line.encode() + b"\n")

    def read_line(self, deadline):
        while b"\n" not in self.received:
            left = deadline - time.time()
            if left <= 0:
                raise socket.timeout()
            self.socket.settimeout(left)
            data = self.socket.recv(65536)
            if not data:
                raise ConnectionError()
            self.received += data
        line, _, self.received = self.received.partition(b"\n")
        return line.decode("utf-8", "replace").rstrip("\r")

    def close(self):
        for each in (self.socket, self.listener):
            if each:
                each.close()


class Machine:
    def __init__(self, command, out, size):
        self.out, self.size, self.answer = out, size, ""
        self.control, self.commands = Connection(), Connection()
        self.process = subprocess.Popen(command(self.control.port, self.commands.port))

    def start(self):
        deadline = time.time() + START_SECONDS
        try:
            self.control.accept(deadline)
            self.control.read_line(deadline)
            self.ask("qmp_capabilities")
            self.commands.accept(deadline)
            while self.commands.read_line(deadline) != "READY":
                pass
        except (socket.timeout, ConnectionError):
            raise Problem("the machine did not start within %d seconds" % START_SECONDS)

    def close(self):
        self.process.kill()
        self.process.wait()
        self.control.close()
        self.commands.close()

    def ask(self, name, **arguments):
        """Gives QEMU an order and waits until it is carried out."""
        try:
            self.control.send(json.dumps({"execute": name, "arguments": arguments}))
            while True:
                answer = json.loads(self.control.read_line(time.time() + ANSWER_SECONDS))
                if "error" in answer:
                    raise Problem(answer["error"]["desc"])
                if "return" in answer:
                    return
        except socket.timeout:
            raise Problem("no answer from the machine")
        except (ConnectionError, OSError):
            raise Problem("the machine has stopped")

    def command(self, command, seconds):
        """Runs a command in the machine. Returns whether it succeeded, and keeps its answer."""
        lines, deadline = [], time.time() + seconds
        try:
            self.commands.send(base64.b64encode(command.encode()).decode())
            while True:
                line = self.commands.read_line(deadline)
                end = re.fullmatch(r"END (\d+)", line)
                if end:
                    self.answer = "\n".join(lines).strip("\n")
                    return end.group(1) == "0"
                lines.append(line)
        except socket.timeout:
            raise Problem("no answer to the command within %d seconds" % seconds)
        except (ConnectionError, OSError):
            raise Problem("the machine has stopped")

    def move(self, x, y):
        place = [("x", x, self.size[0]), ("y", y, self.size[1])]
        self.ask("input-send-event", events=[
            {"type": "abs", "data": {"axis": axis, "value": round(min(at, length - 1) * 32767 / (length - 1))}}
            for axis, at, length in place])

    def button(self, button, down):
        self.ask("input-send-event", events=[{"type": "btn", "data": {"button": button, "down": down}}])
        time.sleep(DOUBLE_CLICK_PAUSE)

    def click(self, x, y, button="left", times=1):
        self.move(x, y)
        for _ in range(times):
            self.button(button, True)
            self.button(button, False)

    def press(self, keys):
        self.ask("send-key", keys=[{"type": "qcode", "data": key} for key in keys])
        time.sleep(0.15)  # QEMU holds keys for 0.1 seconds and would mix up the next ones

    def picture(self, name):
        path = self.out / (name + ".png")
        self.ask("screendump", filename=str(path), format="png")
        return path.read_bytes()

    def step(self, name, details):
        words = details.split()
        if name in ("click", "right-click", "double-click"):
            self.click(int(words[0]), int(words[1]), "right" if name == "right-click" else "left", 2 if name == "double-click" else 1)
        elif name == "drag":
            x, y, x2, y2 = map(int, words)
            self.move(x, y)
            self.button("left", True)
            for part in range(1, 11):
                self.move(x + (x2 - x) * part // 10, y + (y2 - y) * part // 10)
                time.sleep(0.02)
            self.button("left", False)
        elif name == "keys":
            self.press(details.split("+"))
        elif name == "type":
            for character in details:
                self.press(keys_for(character))
        elif name == "picture":
            self.picture(details)
        elif name == "still":
            self.still(float(details))
        elif name == "wait":
            time.sleep(float(details))
        elif name == "run":
            if not self.command(details, ANSWER_SECONDS):
                raise Problem("the command failed")
        elif name == "expect":
            if details not in self.answer:
                raise Problem("the last answer does not contain this")
        elif name == "until":
            self.until(float(words[0]), details.partition(" ")[2])
        elif name == "power-button":
            self.ask("system_powerdown")
        elif name == "off":
            self.off(float(details))

    def still(self, seconds):
        deadline, before = time.time() + seconds, None
        while True:
            now = self.picture("now")
            if now == before:
                (self.out / "now.png").unlink()
                return
            if time.time() > deadline:
                raise Problem("the screen kept changing for %g seconds" % seconds)
            before = now
            time.sleep(1)

    def until(self, seconds, command):
        deadline = time.time() + seconds
        while not self.command(command, max(deadline - time.time(), 1)):
            if time.time() > deadline:
                raise Problem("it did not succeed within %g seconds" % seconds)
            time.sleep(0.2)

    def off(self, seconds):
        try:
            if self.process.wait(seconds) != 0:
                raise Problem("the virtual machine ended with an error")
        except subprocess.TimeoutExpired:
            raise Problem("the machine is still on after %g seconds" % seconds)


def operate(steps, command, out, size):
    """Carries out the steps. Returns what went wrong, or None."""
    begin = time.time()
    with open(str(out / "steps.txt"), "w", encoding="utf-8") as record:
        def note(text):
            print(text, flush=True)
            record.write(text + "\n")
            record.flush()

        machine, where = Machine(command, out, size), "start"
        try:
            machine.start()
            for number, name, details in steps:
                where = ("line %d: %s %s" % (number, name, details)).strip()
                note(("%6.1f s  %s %s" % (time.time() - begin, name, details)).rstrip())
                answer, machine.answer = machine.answer, None
                try:
                    if name == "expect":
                        machine.answer = answer
                    machine.step(name, details)
                finally:
                    if name in ("run", "until") and machine.answer:
                        note("            " + machine.answer.replace("\n", "\n            "))
                    machine.answer = answer if machine.answer is None else machine.answer
            return None
        except Problem as problem:
            note("%6.1f s  PROBLEM at %s: %s" % (time.time() - begin, where, problem))
            try:
                machine.picture("problem")
            except (Problem, AttributeError, OSError):
                pass  # there is no screen without a machine
            return "%s: %s" % (where, problem)
        finally:
            machine.close()


def machine_command(image, job, out, size):
    def command(control, commands):
        return run_vm.hardware(image, job, out) + [
            "-device", "virtio-vga,xres=%d,yres=%d" % size, "-device", "virtio-tablet-pci", "-device", "virtio-keyboard-pci",
            "-serial", "tcp:127.0.0.1:%d" % commands, "-qmp", "tcp:127.0.0.1:%d" % control]
    return command


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--image", type=pathlib.Path, required=True, help="folder written by image/build.sh")
    parser.add_argument("--steps", type=pathlib.Path, required=True, help="text file with the steps")
    parser.add_argument("--out", type=pathlib.Path, required=True, help="folder for the pictures and the record")
    parser.add_argument("--files", type=pathlib.Path, help="folder that appears in the machine as /run/job/files")
    parser.add_argument("--size", default="1280x800", help="of the screen, for example 1920x1080")
    args = parser.parse_args()
    size = tuple(int(length) for length in args.size.split("x"))
    try:
        steps = read_steps(args.steps.read_text(encoding="utf-8"))
    except ValueError as problem:
        print("operate_vm: FAIL, %s" % problem)
        return 1
    out = args.out.resolve()
    out.mkdir(parents=True, exist_ok=True)
    job = run_vm.make_job_disk(out, {"operate": ""}, args.files)
    problem = operate(steps, machine_command(args.image.resolve(), job, out, size), out, size)
    print("operate_vm: " + ("FAIL, " + problem if problem else "every step worked"))
    return 1 if problem else 0


if __name__ == "__main__":
    sys.exit(main())
