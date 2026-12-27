"""Tests for operate_vm.py. A small Python program stands in for the virtual machine."""
import contextlib
import io
import pathlib
import re
import sys
import tempfile
import time
import unittest
from unittest import mock

import operate_vm as operate

# Answers like QEMU on the first port and like the test image on the second, and writes down what it was asked.
MACHINE = r'''
import base64, json, os, socket, sys, threading, time
control, commands, seen = int(sys.argv[1]), int(sys.argv[2]), open(sys.argv[3], "a")
def note(text): seen.write(text + "\n"); seen.flush()
off = threading.Event()
def answer_commands():
    line = socket.create_connection(("127.0.0.1", commands)).makefile("rwb", buffering=0)
    line.write(b"noise\nREADY\n")
    count = 0
    for sent in line:
        number, command, end = sent.decode().split()
        command = base64.b64decode(command).decode(); note("command " + command); count += 1
        if command == "stop answering": time.sleep(60)
        status = 0 if command != "false" and not (command.startswith("third") and count % 3) else 1
        answer = command[5:] + "\nEND 0\n" if command.startswith("echo ") else "answer to " + command
        if command == "late": line.write(b"999 0 b2xk .\n"); status = 1
        if command == "no full stop": line.write(("%s 0 b2s= ,\n" % number).encode()); continue
        if command == "cut off": line.write(("%s 0 \n" % number).encode()); continue
        line.write(("%s %d %s .\n" % (number, status, base64.b64encode(answer.encode()).decode())).encode())
threading.Thread(target=answer_commands, daemon=True).start()
line = socket.create_connection(("127.0.0.1", control)).makefile("rwb", buffering=0)
line.write(b'{"QMP": {}}\n')
pictures = 0
for sent in line:
    asked = json.loads(sent); name = asked["execute"]
    if name == "screendump":
        pictures += 1
        if "no-picture" not in sys.argv: open(asked["arguments"]["filename"], "wb").write(b"picture %d" % min(pictures, 4))
    note(json.dumps(asked))
    if "garbage" in sent.decode(): line.write(b"not json\n"); continue
    if "endless" in sent.decode():
        while True: line.write(b'{"event": "SOMETHING"}\n'); time.sleep(0.05)
    line.write(b'{"event": "SOMETHING"}\n')
    if name == "send-key" and "nonsense" in sent.decode():
        line.write(b'{"error": {"desc": "no such key"}}\n'); continue
    line.write(b'{"return": {}}\n')
    if name == "system_powerdown" and "stays-on" not in sys.argv:
        if "says-nothing" not in sys.argv: open(os.path.join(os.path.dirname(sys.argv[3]), "console.log"), "a").write("[ 9.1] reboot: %s\r\n" % ("Restarting system" if "restarts" in sys.argv else "Power down"))
        os._exit(3 if "ends-badly" in sys.argv else 0)
'''


class Operate(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.out = pathlib.Path(folder.name)
        (self.out / "machine.py").write_text(MACHINE)

    def operate(self, steps, *options):
        """Returns why it failed or None, what the machine was asked, and the record."""
        def command(control, commands):
            return [sys.executable, str(self.out / "machine.py"), str(control), str(commands), str(self.out / "seen"), *options]
        if (self.out / "console.log").exists():
            (self.out / "console.log").unlink()
        with contextlib.redirect_stdout(io.StringIO()):
            problem = operate.operate(operate.read_steps(steps, (1280, 800)), command, self.out, (1280, 800))
        return problem, (self.out / "seen").read_text(), (self.out / "steps.txt").read_text(encoding="utf-8")

    def test_every_kind_of_step(self):
        problem, seen, record = self.operate(
            "# a comment\n\nrun echo one two\nexpect one two\nclick 0 0\ndouble-click 1279 799\nright-click 5 5\n"
            "drag 0 0 1279 799\nkeys alt+f4\ntype aB:\npicture desktop\nstill 20\nwait 0.1\nuntil 9 third\npower-button\noff 9\n")
        self.assertIsNone(problem)
        self.assertIn("command echo one two", seen)
        self.assertEqual(seen.count('"button": "left"'), 2 + 4 + 2)
        self.assertEqual(seen.count('"button": "right"'), 2)
        self.assertIn('"axis": "x", "value": 32767', seen)
        self.assertIn('[{"type": "qcode", "data": "alt"}, {"type": "qcode", "data": "f4"}]', seen)
        self.assertIn('[{"type": "qcode", "data": "shift"}, {"type": "qcode", "data": "b"}]', seen)
        self.assertIn('[{"type": "qcode", "data": "shift"}, {"type": "qcode", "data": "semicolon"}]', seen)
        self.assertTrue((self.out / "desktop.png").exists())
        self.assertEqual(seen.count("command third"), 2)
        for step in ("run echo one two", "click 0 0", "off 9"):  # C5
            self.assertRegex(record, r"(?m)^ *\d+\.\d s  " + step)
        self.assertIn("            one two\n", record)
        presses = [line.split('"down": ')[1][:4] for line in seen.splitlines() if '"down"' in line]
        self.assertEqual(presses, ["true", "fals"] * 5)
        self.assertGreater(operate.DOUBLE_CLICK_PAUSE, 0.01)  # a program must notice each of the two clicks

    def test_measures_count_from_the_start_or_the_last_mark(self):
        self.assertIsNone(self.operate("wait 1\nmeasure since the start\nmark\nwait 0.3\nmeasure since the mark")[0])
        first, second = (self.out / "measures.txt").read_text().splitlines()
        self.assertRegex(first, r"^since the start = [1-9]\d*\.\d seconds$")
        self.assertRegex(second, r"^since the mark = 0\.[3-6] seconds$")

    def test_typed_text_keeps_its_spaces(self):
        seen = self.operate("type  a b")[1]
        self.assertEqual(re.findall(r'"data": "(\w+)"', seen), ["spc", "a", "spc", "b"])

    def test_an_answer_that_looks_like_an_end(self):
        self.fails("run echo END 0\nrun false", "line 2: run false", "failed")
        self.fails("run late", "run late", "failed")
        self.fails("run cut off", "run cut off", "cannot be read")
        self.fails("run no full stop", "run no full stop", "cannot be read")

    def fails(self, steps, step, reason, *options):
        start = time.time()
        problem, _, record = self.operate(steps, *options)
        self.assertIn(step, problem or "")
        self.assertIn(reason, problem)
        self.assertIn(reason, record)
        self.assertLess(time.time() - start, 20)

    def test_c2_the_first_problem_stops_the_run(self):
        self.fails("run true\nrun false\nrun never", "line 2: run false", "failed")
        self.assertNotIn("never", (self.out / "seen").read_text())
        self.assertTrue((self.out / "problem.png").exists())

    def test_c2_other_problems(self):
        self.fails("run echo a\nexpect b", "line 2: expect b", "does not contain")
        self.fails("until 1 false", "until 1 false", "within 1 seconds")
        self.fails("keys nonsense", "keys nonsense", "no such key")
        self.fails("until 1 stop answering", "stop answering", "no answer")
        self.fails("still 1", "still 1", "kept changing")
        self.fails("keys garbage", "keys garbage", "cannot be read")
        self.fails("picture a", "picture a", "no picture", "no-picture")

    def test_a_limit_counts_for_everything_until_the_answer(self):
        operate.ANSWER_SECONDS, before = 1, operate.ANSWER_SECONDS
        self.addCleanup(setattr, operate, "ANSWER_SECONDS", before)
        self.fails("keys endless", "keys endless", "no answer")

    def test_c4_a_machine_that_stays_on(self):
        self.fails("power-button\noff 1", "off 1", "still on", "stays-on")
        self.fails("power-button\noff 5", "off 5", "ended with an error", "ends-badly")
        self.fails("power-button\noff 5", "off 5", "did not switch itself off", "restarts")
        self.fails("power-button\noff 5", "off 5", "did not switch itself off", "says-nothing")

    def test_a_machine_that_stops_too_early(self):
        self.fails("power-button\nwait 1\npicture x", "picture x", "machine has stopped")
        self.fails("power-button\nwait 1", "end", "machine has stopped")

    def test_a_machine_that_ends_at_once(self):
        (self.out / "machine.py").write_text("")
        (self.out / "seen").write_text("")
        self.fails("wait 1", "start", "ended before it was ready")

    def test_a_machine_that_never_answers(self):
        operate.START_SECONDS, before = 1, operate.START_SECONDS
        self.addCleanup(setattr, operate, "START_SECONDS", before)
        (self.out / "machine.py").write_text("import time; time.sleep(60)")
        (self.out / "seen").write_text("")
        self.fails("wait 1", "start", "did not start within 1 seconds")

    def test_c3_wrong_steps_are_refused(self):
        for steps in ("clik 1 2", "click 1", "click a b", "click 1 2 3", "still", "until 5", "until x y", "type é", "run", "off -1",
                      "picture ../x", "keys", "click 1280 5", "click 5 800", "drag 0 0 1280 5", "type a ", "run   ", "until 5   ", "expect  "):
            with self.assertRaises(ValueError, msg=steps) as caught:
                operate.read_steps("wait 1\n" + steps, (1280, 800))
            self.assertIn("line 2", str(caught.exception))
        with self.assertRaises(ValueError):
            operate.read_steps("# nothing", (1280, 800))

    def main(self, steps, problem=None):
        """Runs the whole tool without a machine. Returns its exit code and what it would start."""
        (self.out / "steps").write_text(steps)
        with mock.patch.object(sys, "argv", ["operate_vm.py", "--image", "image", "--steps", str(self.out / "steps"),
                                             "--out", str(self.out), "--size", "1920x1080"]), \
                mock.patch.object(operate.run_vm, "make_job_disk", return_value="job.img"), \
                mock.patch.object(operate, "operate", return_value=problem) as started, contextlib.redirect_stdout(io.StringIO()):
            return operate.main(), started.call_args and " ".join(map(str, started.call_args[0][1](1, 2)))

    def test_exit_code_and_screen_size(self):
        code, command = self.main("click 1900 1000")
        self.assertEqual(code, 0)
        self.assertIn("virtio-vga,xres=1920,yres=1080", command)
        self.assertIn("-nic none", command)
        self.assertIn("snapshot=on", command)
        self.assertEqual(self.main("wait 1", "it failed")[0], 1)
        self.assertEqual(self.main("nonsense"), (1, None))

    def test_results_of_an_earlier_run_are_removed(self):
        for steps in ("wait 1", "nonsense"):
            for name in ("problem.png", "desktop.png", "steps.txt", "console.log", "measures.txt", "job.img"):
                (self.out / name).write_text("old")
            (self.out / "job").mkdir()
            (self.out / "job" / "operate").write_text("old")
            self.main(steps)
            self.assertEqual([path.name for path in self.out.iterdir() if path.name not in ("steps", "machine.py")], [])


if __name__ == "__main__":
    unittest.main()
