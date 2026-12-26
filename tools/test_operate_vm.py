"""Tests for operate_vm.py. A small Python program stands in for the virtual machine."""
import contextlib
import io
import pathlib
import sys
import tempfile
import time
import unittest

import operate_vm as operate

# Answers like QEMU on the first port and like the test image on the second, and writes down what it was asked.
MACHINE = r'''
import base64, json, socket, sys, threading, time
control, commands, seen = int(sys.argv[1]), int(sys.argv[2]), open(sys.argv[3], "a")
def note(text): seen.write(text + "\n"); seen.flush()
off = threading.Event()
def answer_commands():
    line = socket.create_connection(("127.0.0.1", commands)).makefile("rwb", buffering=0)
    line.write(b"noise\nREADY\n")
    count = 0
    for sent in line:
        command = base64.b64decode(sent).decode(); note("command " + command); count += 1
        if command == "stop answering": time.sleep(60)
        status = 0 if command != "false" and not (command.startswith("third") and count % 3) else 1
        line.write(("answer to %s\nEND %d\n" % (command, status)).encode())
threading.Thread(target=answer_commands, daemon=True).start()
line = socket.create_connection(("127.0.0.1", control)).makefile("rwb", buffering=0)
line.write(b'{"QMP": {}}\n')
pictures = 0
for sent in line:
    asked = json.loads(sent); name = asked["execute"]
    if name == "screendump":
        pictures += 1
        open(asked["arguments"]["filename"], "wb").write(b"picture %d" % min(pictures, 4))
    note(json.dumps(asked))
    line.write(b'{"event": "SOMETHING"}\n')
    if name == "send-key" and "nonsense" in sent.decode():
        line.write(b'{"error": {"desc": "no such key"}}\n'); continue
    line.write(b'{"return": {}}\n')
    if name == "system_powerdown" and "stays-on" not in sys.argv: sys.exit(0)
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
        with contextlib.redirect_stdout(io.StringIO()):
            problem = operate.operate(operate.read_steps(steps), command, self.out, (1280, 800))
        return problem, (self.out / "seen").read_text(), (self.out / "steps.txt").read_text(encoding="utf-8")

    def test_every_kind_of_step(self):
        problem, seen, record = self.operate(
            "# a comment\n\nrun echo one two\nexpect to echo one\nclick 0 0\ndouble-click 1279 799\nright-click 5 5\n"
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
        self.assertIn("answer to echo one two", record)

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

    def test_c4_a_machine_that_stays_on(self):
        self.fails("power-button\noff 1", "off 1", "still on", "stays-on")

    def test_a_machine_that_stops_too_early(self):
        self.fails("power-button\nwait 1\npicture x", "picture x", "machine has stopped")

    def test_a_machine_that_never_answers(self):
        operate.START_SECONDS, before = 1, operate.START_SECONDS
        self.addCleanup(setattr, operate, "START_SECONDS", before)
        (self.out / "machine.py").write_text("import time; time.sleep(60)")
        (self.out / "seen").write_text("")
        self.fails("wait 1", "start", "did not start within 1 seconds")

    def test_c3_wrong_steps_are_refused(self):
        for steps in ("clik 1 2", "click 1", "click a b", "click 1 2 3", "still", "until 5", "until x y", "type é", "run", "off -1",
                      "picture ../x", "keys"):
            with self.assertRaises(ValueError, msg=steps) as caught:
                operate.read_steps("wait 1\n" + steps)
            self.assertIn("line 2", str(caught.exception))
        with self.assertRaises(ValueError):
            operate.read_steps("# nothing")


if __name__ == "__main__":
    unittest.main()
