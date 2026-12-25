"""Tests for run_vm.py. A small Python program stands in for the virtual machine."""
import pathlib
import struct
import sys
import tempfile
import unittest
import zlib
from unittest import mock

import run_vm


def picture(rows):
    """A PNG with one byte per pixel."""
    def part(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
    head = struct.pack(">IIBBBBB", len(rows[0]), len(rows), 8, 0, 0, 0, 0)
    pixels = zlib.compress(b"".join(b"\0" + row for row in rows))
    return b"\x89PNG\r\n\x1a\n" + part(b"IHDR", head) + part(b"IDAT", pixels) + part(b"IEND", b"")


BLANK = picture([b"\0" * 64] * 64)
ONE_LINE = picture([bytes([n]) * 64 for n in range(16)] + [b"\0" * 64] * 48)
FULL = picture([bytes([n]) * 64 for n in range(64)])
DONE = "RUN-BEGIN\na = 1\n# finished\n\nRUN-END 0\n"


class Run(unittest.TestCase):
    def run_machine(self, sent, then="", screen=FULL, camera=None):
        """Sends the text, runs the Python code in 'then', and returns the outcome and the results."""
        camera = camera or (lambda qmp, target: target.write_bytes(screen))
        with tempfile.TemporaryDirectory() as folder:
            out = pathlib.Path(folder)
            (out / "results.txt").write_text("a.old = result\n")
            script = "import time; open(%r, 'wb').write(%r); %s" % (str(out / "port.log"), sent.encode(), then)
            with mock.patch.multiple(run_vm, START_SECONDS=2, STOP_SECONDS=1, PAUSE_SECONDS=0.05,
                                     photograph=camera):
                problem = run_vm.run([sys.executable, "-c", script], out, 1)
            return problem, (out / "results.txt").read_bytes().decode()

    def test_normal_end(self):
        self.assertEqual(self.run_machine("noise\nRUN-BEGIN\na = 1\nb = 2\n# finished\n\nRUN-END 0\n"),
                         (None, "a = 1\nb = 2\n# finished\n"))

    def test_answers_are_not_changed(self):
        self.assertEqual(self.run_machine("RUN-BEGIN\na = 1\r\n\nRUN-END 0\n")[1], "a = 1\r\n")

    def test_c7_program_that_never_ends(self):
        self.assertIn("did not end within 1 seconds", self.run_machine("RUN-BEGIN\na = 1\n\nRUN-END 124\n")[0])

    def test_c7_program_that_crashes(self):
        self.assertIn("crashed or failed", self.run_machine("RUN-BEGIN\n\nRUN-END 5\n")[0])

    def test_c7_crash_that_looks_like_a_normal_end(self):
        for sent in ("", "a = 1\n", "a = 1\n# finished\nmore\n"):
            self.assertIn("crashed or failed", self.run_machine("RUN-BEGIN\n%s\nRUN-END 0\n" % sent)[0])

    def test_machine_that_hangs(self):
        self.assertIn("stopped or hung", self.run_machine("RUN-BEGIN\na = 1\n", "time.sleep(60)")[0])

    def test_machine_that_stops_early(self):
        problem, results = self.run_machine("RUN-BEGIN\na = 1\n")
        self.assertIn("stopped or hung", problem)
        self.assertEqual(results, "a = 1\n")

    def test_machine_that_never_starts(self):
        problem, results = self.run_machine("")
        self.assertIn("stopped or hung", problem)
        self.assertEqual(results, "")

    def test_machine_that_does_not_switch_off(self):
        self.assertIn("did not switch itself off", self.run_machine(DONE, "time.sleep(60)")[0])

    def test_no_screenshot(self):
        for error in (OSError("no answer"), ValueError("no answer")):
            problem, results = self.run_machine(DONE, camera=mock.Mock(side_effect=error))
            self.assertIn("no screenshot could be taken: no answer", problem)
            self.assertEqual(results, "a = 1\n# finished\n")

    def test_machine_has_no_network_and_does_not_change_the_image(self):
        command = run_vm.machine_command(pathlib.Path("image"), pathlib.Path("job"), pathlib.Path("out"))
        self.assertEqual(command[command.index("-nic") + 1], "none")
        self.assertEqual([part for part in command if part.startswith("file=") and "snapshot=on" not in part
                          and "readonly=on" not in part], [])

    def test_blank_screenshot(self):
        for screen in (BLANK, ONE_LINE):
            self.assertIn("screenshot is blank", self.run_machine(DONE, screen=screen)[0])


if __name__ == "__main__":
    unittest.main()
